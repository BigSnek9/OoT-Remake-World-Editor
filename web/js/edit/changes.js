// The change store: the mod document (tasks\README.md 2.1, oot\build.py's change list) held in the browser, with
// coalescing, no-op removal, undo/redo, per-change revert and the "current" object (original + changes).
// Pure logic: no DOM, no three.js, so web\tests.html can test it without a server.
//
//   const store = new ChangeStore({ doc, original });
//   original(set, hash) -> the object as in the game, in the viewer's shape ({hash, type, file, p, r, s, hasScale,
//                          raw, links, cond}), or null/undefined when that set isn't loaded (then no-op detection
//                          for it waits until it is).
//   store.scope = "KokiriForest/KokiriForest_Child"   // the set operations apply to unless {set} is given
//   store.move(hash, {p, r, s})   set(hash, key, value, {in: ""})   add(spec) -> "@c7"   remove(hash)
//   store.link(hash, to, {name, type})   unlink(hash, to, {name})   revert(id)   undo()   redo()
//   store.begin(label) ... store.end()          // one gesture = one undo step
//   store.of(hash) / list() / current(set, hash) / added(set) / isDeleted(set, hash)
//   store.on("changes:updated", fn)             // fn({reason})
//   store.readOnly = "reason"                   // every edit, undo and redo then throws Error(reason)
//
// Rules (README section 3): hashes are strings ("0x" + 16 hex digits, or "@<change id>" for an added object);
// rotations are radians; a component of a move is written only if it differs from the original (float tolerance
// 1e-5, relative for big coordinates; rotations compared as matrices); a change that returns an object to the
// original is removed; absent fields stay absent.

import { History } from "./history.js";
import { cleanSteps } from "./cutsteps.js";
import { isCheck, checkSay } from "./checks.js";
import { ENEMY_ORDERS, ORDER_NUM, FOE_DETAIL, CHANNEL_THEN, CHANNEL, channelOk, channelSay } from "./wireicons.js";
import { detailOk, foeDid, orderSay, amountOk } from "./foewords.js";
import { firstRules, keepRules, rulesOf, nextRuleId, sameRules, normWhen, whenKey, termOf } from "./logicrules.js";

export const TOL = 1e-5;
export const NO_SET = new Set(["Gyaml", "Hash", "SRTHash", "Phive", "Links", "Translate", "Rotate", "Scale"]);
// the parts of the document the user makes (undo restores them; the server's fields, base, version, name, stay current)
const OWN = new Set(["changes", "characters", "words", "labels", "storyNames", "logicRules", "unlocked", "held", "talkSteps", "ground", "cubes", "rooms"]);
// YOUR ROOMS (tasks/ROOMS_PLAN.md Step C0; a design decision, 2026-11-27: a room number picked at all times, which every placed thing gets):
// doc.rooms {map key: [{n, name}]}, an added object's (and a character's) `roomNo`. No number = Outside, as the game's outdoor objects carry none
// [files: Death Mountain Crater]. The game's room numbers are under 64 [program], 0 is the outdoors' "Field": a room here is 1 to ROOM_MAX.
export const ROOM_MAX = 63;
export const ROOM_NAME_MAX = 80;      // (a name longer is cut: the picker clips any name with the full one on hover)
const roomNoOk = (n) => Number.isInteger(n) && n >= 1 && n <= ROOM_MAX;
const SPIKE_SLIDERS = /^Obj_MoveSpike_A_0[13](_MkS)?$/;   // (the spike discs that slide on a rail: oot/movespike.py SLIDERS)
const KEY_WORDS = { Drop__DropActor: "Gives" };   // friendly names for the ledger (more come from the inspector)

// ---- small pure helpers ------------------------------------------------------------------------------------------

export function normHash(h) {
  if (typeof h === "string" && h.startsWith("@")) return h;
  let n;
  if (typeof h === "bigint") n = h;
  else if (typeof h === "number") {
    if (!Number.isSafeInteger(h)) throw new Error(`hash ${h} is not exact as a number`);
    n = BigInt(h);
  } else if (typeof h === "string" && /^(0x[0-9a-f]+|\d+)$/i.test(h.trim())) n = BigInt(h.trim());
  else throw new Error(`not a hash: ${JSON.stringify(h)}`);
  if (n <= 0n || n >= 1n << 64n) throw new Error(`hash ${h} is not a 64-bit value`);
  return "0x" + n.toString(16).padStart(16, "0");
}

// Equal as the game's float32 would store them: 1e-5 absolute, or two float32 steps for big values (a coordinate of
// 1000 m is only exact to 6e-5 m).
export function near(a, b, tol = TOL) {
  return Math.abs(a - b) <= Math.max(tol, 2.4e-7 * Math.max(Math.abs(a), Math.abs(b)));
}
// names counted: ["Red Tektite", "Red Tektite", "Keese"] → "Red Tektite ×2 and Keese" (sep between the groups; the
// last with `last`); more than three kinds: "5 enemies" (`many`)
export function countNames(names, { sep = ", ", last = sep, many = null } = {}) {
  const m = new Map();
  for (const n of names) m.set(n, (m.get(n) || 0) + 1);
  if (many && m.size > 3) return `${names.length} ${many}`;
  const g = [...m].map(([n, k]) => (k > 1 ? `${n} ×${k}` : n));
  return g.length > 1 ? g.slice(0, -1).join(sep) + last + g[g.length - 1] : g.join("");
}
export function nearVec(a, b, tol = TOL) {
  return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((x, i) => near(x, b[i], tol));
}

function mul3(a, b) {
  const o = new Array(9).fill(0);
  for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) for (let k = 0; k < 3; k++) o[i * 3 + j] += a[i * 3 + k] * b[k * 3 + j];
  return o;
}
// The rotation matrix of [x, y, z] radians as the viewer builds it: three.js Euler order "ZYX", i.e. Rz · Ry · Rx.
export function rotMatrix(r) {
  const [x, y, z] = r.map(Number);
  const cx = Math.cos(x), sx = Math.sin(x), cy = Math.cos(y), sy = Math.sin(y), cz = Math.cos(z), sz = Math.sin(z);
  const Rx = [1, 0, 0, 0, cx, -sx, 0, sx, cx];
  const Ry = [cy, 0, sy, 0, 1, 0, -sy, 0, cy];
  const Rz = [cz, -sz, 0, sz, cz, 0, 0, 0, 1];
  return mul3(Rz, mul3(Ry, Rx));
}
export function sameRotation(a, b) {
  const A = rotMatrix(a), B = rotMatrix(b);
  return A.every((x, i) => Math.abs(x - B[i]) <= TOL);
}
// The angle in degrees between two rotations.
export function rotationAngle(a, b) {
  const A = rotMatrix(a), B = rotMatrix(b);
  let tr = 0;
  for (let i = 0; i < 3; i++) for (let k = 0; k < 3; k++) tr += A[k * 3 + i] * B[k * 3 + i];
  return Math.acos(Math.max(-1, Math.min(1, (tr - 1) / 2))) * 180 / Math.PI;
}
export const deg = (rad) => rad * 180 / Math.PI;
export const rad = (d) => d * Math.PI / 180;

// A value as the comparison sees it: build.py's explicit types ({u32: n}, {u64: "0x.."}, ...) unwrapped, hex strings
// normalised.
function plain(v) {
  if (v && typeof v === "object" && !Array.isArray(v)) {
    const ks = Object.keys(v);
    if (ks.length === 1 && ["u32", "i64", "u64", "f64", "binary"].includes(ks[0])) return plain(v[ks[0]]);
  }
  if (typeof v === "string" && /^0x[0-9a-f]+$/i.test(v)) return "0x" + BigInt(v).toString(16).padStart(16, "0");
  return v;
}
export function sameValue(a, b) {
  a = plain(a); b = plain(b);
  if (a === undefined || a === null) return b === undefined || b === null;
  if (typeof a === "number" && typeof b === "number") return near(a, b);
  if (Array.isArray(a)) return Array.isArray(b) && a.length === b.length && a.every((x, i) => sameValue(x, b[i]));
  if (a && typeof a === "object") {
    if (!b || typeof b !== "object" || Array.isArray(b)) return false;
    const ka = Object.keys(a), kb = Object.keys(b);
    return ka.length === kb.length && ka.every((k) => sameValue(a[k], b[k]));
  }
  return a === b;
}

// the trigger change's kinds (the server's oot\trigger.py) and the undo step's name
// (MAKER 21: "chest" = a chest is opened, and "door_unlock" = a locked door unlocks: the server's lock option, as it lands)
// (MAKER 24: "enemy_appear" = an enemy appears: the server's new Then, as it lands)
// (MAKER 36, the server's d487392: a Trigger Box ("near"), and the Thens of the second slots: a fire wall turns on / off, a gate
// closes, a door locks, an enemy goes. A target has one or two slots (on / off); a wire goes into a slot, and a second
// wire into the same slot joins it: several trigger changes for one target, joined by `then.needs` all / any.)
// ("load": Link enters the area, a When with no piece, `on` empty: oot/trigger.py LOAD; a design decision, 2026-11-16)
export const CAMERA_LEAD = [0, 8, 2];      // (then.camera_lead, seconds: least, most, the usual. oot/trigger.py CAMERA_LEAD)
export const WAIT = [0.1, 30];      // (then.wait, seconds: oot/trigger.py WAIT, the Logic graph's Wait node)
// (every When the build takes, oot/trigger.py WHEN_KINDS: tests/story.test.js checks it against GET /api/triggers. Until 2026-11-24 Broken, Hit Box and the enemy
// Triggers were missing, so the store refused every wire from them; and the door, Link going through one: oot/trigger.py DOOR)
export const TRIGGER_WHEN = ["switch", "torch", "enemies", "chest", "near", "broken", "struck", "door", "song", "foe_hit", "foe_hurt", "foe_stun", "foe_low", "foe_by", "foe_aware", "foe_calm", "foe_guard", "foe_react", "load", "talk", "flag", "check"];
// (a door that locks once Link has gone through it: the room that shuts behind him. The one wire whose object is its own Trigger: oot/signals.py)
// (and an enemy that tells itself: hit, then heal it; low on health, then it can't be hurt. oot/signals.py)
const ORDER_SET = new Set([...ENEMY_ORDERS, CHANNEL_THEN]);      // (and a door's TP Channel: a Then with a number, its slot the door, the Then and the channel)
const selfOk = (when, then) => (when === "door" && (then === "door_lock" || then === CHANNEL_THEN)) || (/^foe_/.test(when) && ORDER_SET.has(then));
// AN ENEMY WHEN'S DETAIL (oot/enemywhen.py DETAIL, since 2026-11-25): low health's percent ("hp%:30"), the attack ("fire"), the reaction ("down"), kept in the
// When's `flag` as Link's state's check is, so every path that carries a flag carries it. Checked; null when the When takes none
function foeFlag(kind, flag) {
  if (!FOE_DETAIL.has(kind)) return null;
  if (!detailOk(kind, flag ?? null)) throw new Error(kind === "foe_react" ? "An enemy reacts: pick the reaction" : kind === "foe_low" ? "Low health: a percent from 1 to 99" : "Hit by: pick the attack");
  return flag ?? null;
}
// TALKED TO and A FLAG (oot/trigger.py TALK, FLAG; a design decision, 2026-11-23): Whens with no piece, as
// "load" is: {kind: "talk", on: [], who: a person's id} (on once Link has talked to them), {kind: "flag", on: [], flag: a name, not?: true} (on while it is set)
// LINK'S STATE (oot/trigger.py CHECK, checks.js; a design decision, 2026-11-25): {kind: "check", on: [], flag: a check ("hearts:3", "child", "has:bombs" ...), not?: true}
const NO_PIECE = ["load", "talk", "flag", "check"];
const FLAG_NAME = /^[A-Za-z][A-Za-z0-9_.]{0,79}$/;      // (oot/trigger.py FLAG_NAME)
// a When with no piece as the store keeps it, checked
function noPieceWhen(kind, x = {}) {
  if (kind === "talk") {
    if (typeof x.who !== "string" || !x.who.trim()) throw new Error("Talked to: pick one of your people");
    return { kind, on: [], who: x.who };
  }
  if (kind === "flag") {
    if (typeof x.flag !== "string" || !FLAG_NAME.test(x.flag)) throw new Error("Flag: a name of letters, digits, _ and . (a letter first)");
    return { kind, on: [], flag: x.flag, ...(x.not ? { not: true } : {}) };
  }
  if (kind === "check") {
    if (!isCheck(x.flag)) throw new Error("Link's state: hearts, rupees, tokens, ammo, age, day or night, or the Iron Boots");
    return { kind, on: [], flag: x.flag, ...(x.not ? { not: true } : {}) };
  }
  return { kind, on: [] };
}
const sameWhen = (a, b) => a.kind === b.kind && (a.who || null) === (b.who || null) && (a.flag || null) === (b.flag || null) && !!a.not === !!b.not;
const whenKeys = (w) => ({ ...(w.who ? { who: w.who } : {}), ...(w.flag ? { flag: w.flag, not: !!w.not } : {}) });      // (what a talk's or a flag's When says besides its kind)
const TRIGGER_THEN = ["chest_appear", "gate_open", "platform_start", "door_unlock", "enemy_appear", "firewall_on", "firewall_off", "gate_close", "door_lock", "enemy_disappear", "seal_on", "seal_off", "box_on", "rupeegate_on", "ladder_fall", "ladder_up", "log_fall", "torch_light", "torch_out", "box_off", "rupeegate_off", "platform_stop", "chest_disappear", "teleport", ...ENEMY_ORDERS, CHANNEL_THEN];   // (ladder_fall / log_fall: the Deku Tree's Falling Ladder and Falling Log, oot/falls.py; torch_light: a torch lit from a wire; seal_*: Seal Bars, the game's enemy counter; rupeegate_on: a Silver Rupee Gate that appears; teleport: Link is put on a Link Spot)
const TRIGGER_LABEL = { chest_appear: "Chest appears", gate_open: "Gate opens", platform_start: "Platform starts", door_unlock: "Door unlocks", enemy_appear: "Enemy appears",
  firewall_on: "Fire wall turns on", firewall_off: "Fire wall turns off", gate_close: "Gate closes", door_lock: "Door locks", enemy_disappear: "Enemy goes", seal_on: "Seal bars appear", seal_off: "Seal bars open", box_on: "Trigger Box appears", rupeegate_on: "Silver Rupee Gate appears",
  ladder_fall: "Ladder falls", ladder_up: "Ladder goes back up", log_fall: "Log falls", torch_light: "Torch lights", torch_out: "Torch goes out", box_off: "Trigger Box goes away", rupeegate_off: "Silver Rupee Gate goes away", platform_stop: "Lift stops", chest_disappear: "Chest disappears", teleport: "Teleport Link",
  foe_dmg: "Enemy is hurt", foe_heal: "Enemy is healed", foe_life: "Enemy's health is set", foe_full: "Enemy's health is filled", foe_kill: "Enemy is defeated",
  foe_shield: "Enemy can't be hurt", foe_unshield: "Enemy can be hurt again", foe_blind: "Enemy can't see Link", foe_see: "Enemy can see Link again",
  foe_home: "Enemy goes home", foe_angry: "Enemy attacks Link", door_channel: "TP Channel changes" };
// (a slot's call on an order's row, opts.amount: only the wires of that amount, story.js; any other slot: every wire)
const sameAmount = (c, opts) => opts.amount === undefined || !ORDER_SET.has(c.then.kind) || (c.then.amount || null) === (opts.amount || null);
// an order's amount (oot/enemywhen.py ORDERS, then.amount: of the enemy's own life units), checked; null for an order with none
function orderAmount(then, amount) {
  if (then === CHANNEL_THEN) { if (!channelOk(amount)) throw new Error(`${TRIGGER_LABEL[then]}: a channel from ${CHANNEL[0]} to ${CHANNEL[1]}`); return amount; }      // (a door's TP Channel)
  if (!ORDER_NUM.has(then)) return null;
  if (!amountOk(amount)) throw new Error(`${TRIGGER_LABEL[then]}: an amount from 1 to 9999`);
  return amount;
}
// THE LINK SPOT (a design decision, 2026-11-16: an Action that fades to black, warps Link to a set spot and fades back in, as a void-out does): an added
// DestinationAnchor whose add says `spot: "link"` (the Toolbox's Link Spot tile, kit piece link_spot). Teleport Link (then "teleport") is a wire INTO it: the build
// puts Link on it, facing its way (oot/trigger.py TELEPORT, oot/cutscene.py place_warp). The 3D view draws it as a standing figure with an arrow (scene.js spotGeo)
export const SPOT = "link";
// A LOAD ZONE's destination as the level file keeps it (oot/loadzone.py MARK): {child, adult, start}, the two maps' names and the arrival point's; {} = not picked yet
// (a Cut Box's shape, oot/cut.py world_boxes: kind doorway | arch | round | brush | outline. "outline": a door's own outline (the kit's cut_door_* tiles),
// its points [x, y] as fractions of the box's half sizes (3 to CUT_POINTS), the door it fits, and `through`: it grows through every layer of the
// wall (oot/cut.py through). A brush stroke's dabs [x, y, radius] in metres on the box's face, at most CUT_DABS. Anything else is the plain box)
export const CUT_SHAPES = ["doorway", "arch", "round", "brush", "outline"], CUT_DABS = 96, CUT_POINTS = 64;
export const cutShapeOf = (v) => {
  if (!v || typeof v !== "object" || !CUT_SHAPES.includes(v.kind)) return null;
  if (v.kind === "outline") {
    const pts = (Array.isArray(v.points) ? v.points : []).filter((q) => Array.isArray(q) && q.length >= 2 && q.slice(0, 2).every((x) => typeof x === "number" && Number.isFinite(x)))
      .slice(0, CUT_POINTS).map((q) => [+Math.max(-1, Math.min(1, q[0])).toFixed(4), +Math.max(-1, Math.min(1, q[1])).toFixed(4)]);
    if (pts.length < 3) return null;
    return { kind: "outline", points: pts, ...(typeof v.door === "string" && v.door ? { door: v.door } : {}), ...(v.through === true ? { through: true } : {}) };
  }
  if (v.kind !== "brush") return { kind: v.kind };
  const dabs = (Array.isArray(v.dabs) ? v.dabs : []).filter((d) => Array.isArray(d) && d.length >= 3 && d.slice(0, 3).every((x) => typeof x === "number" && Number.isFinite(x)) && d[2] > 0.01)
    .slice(0, CUT_DABS).map((d) => [+d[0].toFixed(3), +d[1].toFixed(3), +d[2].toFixed(3)]);
  return { kind: "brush", dabs };
};
// (a Cut Box's Cutting list, oot/cut.py reach: the pieces it leaves whole, as the editor names them ("@c7" an add, "0x…" the game's), at most CUT_SKIP)
export const CUT_SKIP = 500;
const cutSkipOf = (v) => [...new Set((Array.isArray(v) ? v : []).filter((x) => typeof x === "string" && /^(@[\w-]+|0x[0-9a-f]{1,16})$/i.test(x)))].slice(0, CUT_SKIP);
const zoneOf = (z) => { const o = {}; for (const k of ["child", "adult", "start"]) if (z && typeof z[k] === "string" && z[k]) o[k] = z[k]; return o; };
// a Light Zone's look (oot/lightzone.py): {look: "kind/name", full: share of the radius at full strength, tweak: {field: number}}. The server checks the rest
export const lookZoneOf = (z) => {
  const o = {};
  if (z && typeof z.look === "string" && /^(place|time|fixed|weather)\/[\w.-]+$/.test(z.look)) o.look = z.look;
  if (z && Number.isFinite(+z.full) && +z.full >= 0.05 && +z.full <= 1) o.full = Math.round(+z.full * 1000) / 1000;
  if (z && z.tweak && typeof z.tweak === "object") {
    const t = {};
    for (const [k, v] of Object.entries(z.tweak)) if (/^\w+$/.test(k) && Number.isFinite(+v)) t[k] = +v;
    if (Object.keys(t).length) o.tweak = t;
  }
  return o;
};
// A DOOR'S TP CHANNEL (setTp): a whole number TP_CHANNELS[0]..[1] (oot/trigger.py CHANNELS); a camera spot {pos, at}, each three finite numbers
export const TP_CHANNELS = [1, 99];
export const tpChannelOk = (v) => Number.isInteger(v) && v >= TP_CHANNELS[0] && v <= TP_CHANNELS[1];
const tpSpotOk = (v) => !!v && typeof v === "object" && ["pos", "at"].every((k) => Array.isArray(v[k]) && v[k].length === 3 && v[k].every((x) => typeof x === "number" && Number.isFinite(x)));
export const OFF_THENS = new Set(["firewall_off", "gate_close", "door_lock", "enemy_disappear", "seal_off", "torch_out", "box_off", "rupeegate_off", "platform_stop", "chest_disappear"]);
export const slotOfThen = (then) => (OFF_THENS.has(then) ? "off" : ENEMY_ORDERS.includes(then) || then === CHANNEL_THEN ? then : "on");      // (an order is a slot of its own: oot/enemywhen.py ORDERS)
// THE CAMERA PIECE (a design decision, 2026-11-15: a Camera object with a clear cone in the 3D view, placed by hand, where the camera goes and the way it looks;
// with Focus Cutscene on, one is put next to the thing it films, to be positioned): an added DestinationAnchor whose add
// says what it films, `camera: {for: <the thing>, slot: "on" | "off" | "open"}` (oot/multi.py camera_piece: the Focus cutscene's camera stands on it and looks the way
// it is turned). One per thing and moment ("open": a Silver Rupee Gate opening, the tick on its card). camerapiece.js places it and draws its cone.
export const CAMERA_TYPE = "DestinationAnchor";
export const CAMERA_SLOTS = ["on", "off", "open"];

function checkValue(v, path = "value") {
  if (v === null || typeof v === "boolean" || typeof v === "string") return;
  if (typeof v === "number") {
    if (!Number.isFinite(v)) throw new Error(`${path}: ${v} is not a finite number`);
    if (Number.isInteger(v) && !Number.isSafeInteger(v)) throw new Error(`${path}: ${v} is too big a number`);
    return;
  }
  if (Array.isArray(v)) { v.forEach((x, i) => checkValue(x, `${path}[${i}]`)); return; }
  if (typeof v === "object") { for (const [k, x] of Object.entries(v)) checkValue(x, `${path}.${k}`); return; }
  throw new Error(`${path}: can't store ${typeof v}`);
}
function vec3(v, what) {
  if (!Array.isArray(v) || v.length !== 3 || !v.every((x) => typeof x === "number" && Number.isFinite(x)))
    throw new Error(`${what}: expected [x, y, z] numbers, got ${JSON.stringify(v)}`);
  return v.map(Number);
}
const clone = (x) => x === undefined ? undefined : JSON.parse(JSON.stringify(x));
// An add `x` copied `from` an add that goes (revert): made from what that one was made from instead, so the build (oot/build.py add) gives the same
// object. A copy of s was deepcopy(s's built object), never cleaned; s's object was its template (s.from's object, or the type's conventions) cleaned when
// s is, Dynamic from {} (replace, or clean with "dynamic") or from the template's, then s.dynamic; its layout file from s (never its Name). So x takes s.from, cleaned
// as s was, s's settings under its own (its add's, then its Dynamic sets made before x was), s's file when it has none; again while what it is made
// from goes too. list: the document's changes; addOf("@id") → the add.
function standAlone(x, gone, list, addOf) {
  for (let n = 0; n < 64 && typeof x.from === "string" && gone.has(x.from); n++) {
    const s = addOf(x.from);
    if (!s) { delete x.from; break; }
    const sClean = s.clean === undefined ? typeof s.from !== "string" : s.clean !== false;
    const clean = sClean || x.clean === true;
    let sDyn = s.dynamic ? { ...s.dynamic } : null;
    for (let i = 0, end = list.indexOf(x); i < end; i++) {      // (s's sets before x: in the object x was copied from)
      const c = list[i];
      if (c.op === "set" && c.hash === "@" + s.id && c.in !== "") (sDyn || (sDyn = {}))[c.key] = c.value;      // (a top-level one: Name, which a copy never takes)
    }
    const sEmpty = !!s.dynamic && (s.replace_dynamic === true || (sClean && s.replace_dynamic !== false));   // (s's Dynamic started empty)
    const xEmpty = !!x.dynamic && (x.replace_dynamic === true || (x.clean === true && x.replace_dynamic !== false));   // (x's own did: s's never showed)
    if (xEmpty) x.replace_dynamic = true;
    else if (sDyn || x.dynamic) {
      x.dynamic = { ...(sDyn || {}), ...(x.dynamic || {}) };
      if (sEmpty) x.replace_dynamic = true;
      else if (clean) x.replace_dynamic = false;      // (the template's Dynamic, cleaned as s's was, under them)
      else delete x.replace_dynamic;
    }
    if (x.file === undefined && s.file !== undefined) x.file = s.file;
    // (s made solid (oot/solid.py: a part's "solid": true): its object had no Presence and Bakeable false, which x took; x is the solid copy now)
    if (x.solid === undefined && s.solid === true) x.solid = true;
    if (typeof s.from === "string") x.from = s.from; else delete x.from;
    if (clean === (typeof x.from !== "string")) delete x.clean; else x.clean = clean;      // (written only when it is not the build's default)
  }
}
const fmt = (x, d = 1) => (Math.round(x * 10 ** d) / 10 ** d).toString();
function show(v) {
  v = plain(v);
  if (v === undefined || v === null) return "(not set)";
  if (typeof v === "string") return v || '""';
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : String(Math.round(v * 1e4) / 1e4);
  return JSON.stringify(v);
}

// ---- the store ---------------------------------------------------------------------------------------------------

export class ChangeStore {
  constructor({ doc, original } = {}) {
    this.original = original || (() => undefined);
    this.history = new History();
    this.listeners = new Map();
    this.scope = null;
    this.keyWords = { ...KEY_WORDS };
    this.activeRooms = new Map();      // (map key -> the active room's number: the editor's, never saved; roomActive)
    this.activeWas = new Map();      // (map key -> the room active before it: roomActive falls back to it when the active one is undone away)
    this.load(doc || { format: "oot-mod-changes", version: 2, name: "", changes: [] });
  }

  // events
  on(name, fn) {
    if (!this.listeners.has(name)) this.listeners.set(name, new Set());
    this.listeners.get(name).add(fn);
    return () => this.listeners.get(name).delete(fn);
  }
  emit(name, detail) {
    for (const fn of this.listeners.get(name) || []) { try { fn(detail); } catch (e) { console.error(e); } }
  }

  // the document
  load(doc, { keepHistory = false } = {}) {
    if (!doc || typeof doc !== "object") throw new Error("a mod document is a JSON object");
    if (doc.format !== undefined && doc.format !== "oot-mod-changes") throw new Error(`format ${doc.format} is not oot-mod-changes`);
    const d = clone(doc);
    d.format = "oot-mod-changes";
    if (d.version === undefined) d.version = 1;
    if (!Array.isArray(d.changes)) d.changes = [];
    for (const c of d.changes) {
      if (c.hash !== undefined) c.hash = normHash(c.hash);
      if (c.to !== undefined) c.to = normHash(c.to);
      if (c.from !== undefined) c.from = normHash(c.from);
    }
    if (this.d && this.d.name !== d.name && this.activeRooms) { this.activeRooms.clear(); this.activeWas.clear(); }      // (another mod: its own active rooms)
    this.d = d;
    this.nextId = 1 + Math.max(0, ...d.changes.map((c) => /^c(\d+)$/.test(String(c.id)) ? +String(c.id).slice(1) : 0));
    this._aim = null;      // (no rule aimed at: logicrules.js; a load never works the rules out, so nothing reads as changed)
    if (!keepHistory) { this.history.clear(); this._gSig = null; }
    this.savedContent = this.content();
    this.readOnly = null;
    this.emit("changes:updated", { reason: "load" });
  }
  get doc() { return this.d; }
  toJSON() { return clone(this.d); }
  json() { return JSON.stringify(this.d); }
  // What the user made (changes and characters), as one string: what "dirty" and the emergency copy compare.
  // (`words`: the level's changed lines of the game's own text, [{file, label, text}]: oot/words.py; left out of the string while there are none, so a level
  // saved before the Words panel reads as unchanged)
  // (`labels`: the user's own names for pieces, {hash: "name"}: the editor's only, never built; left out while there are none, as words)
  content() { return JSON.stringify({ changes: this.d.changes, characters: this.d.characters || [], ...(this.d.words && this.d.words.length ? { words: this.d.words } : {}),
    ...(this.d.labels && Object.keys(this.d.labels).length ? { labels: this.d.labels } : {}), ...(this.d.unlocked && this.d.unlocked.length ? { unlocked: this.d.unlocked } : {}),
    ...(this.d.storyNames && Object.keys(this.d.storyNames).length ? { storyNames: this.d.storyNames } : {}),      // (`storyNames`: the Logic panel's own names for stories, setStoryName)
    ...(this.d.logicRules && Object.keys(this.d.logicRules).length ? { logicRules: this.d.logicRules } : {}),      // (`logicRules`: the Logic page's rules, kept; left out while there are none: logicrules.js)
    ...(this.d.held && this.d.held.length ? { held: this.d.held } : {}),      // (`held`: pieces the user locked by hand, setHeld)
    ...(this.d.talkSteps && this.d.talkSteps.length ? { talkSteps: this.d.talkSteps } : {}),
    ...(this.d.ground && Object.keys(this.d.ground).length ? { ground: this.d.ground } : {}),      // (`ground`: the level's raised and lowered ground, oot/ground.py)
    ...(this.d.cubes && Object.keys(this.d.cubes).length ? { cubes: this.d.cubes } : {}),      // (`cubes`: cubes painted by hand, oot/voxels.py _paint)
    ...(this.d.rooms && Object.keys(this.d.rooms).length ? { rooms: this.d.rooms } : {}) }); }      // (`rooms`: your rooms, newRoom; left out while there are none)
  get dirty() { return this.content() !== this.savedContent; }
  markSaved(content) { this.savedContent = content === undefined ? this.content() : content; this.emit("changes:updated", { reason: "saved" }); }
  get changes() { return this.d.changes; }
  // Fields the server owns (base, version, name, ...): updated without an undo step or a change of "dirty".
  setMeta(fields) {
    for (const [k, v] of Object.entries(fields)) {
      if (OWN.has(k)) continue;
      if (v === undefined) delete this.d[k]; else this.d[k] = clone(v);
    }
    this.emit("changes:updated", { reason: "meta" });
  }
  // Replace what the user made with another copy of it: one undo step (a test's reset). An emergency copy restored is restoreContent.
  replaceContent(content, label = "Restore unsaved edits") {
    this._noKeep = true;      // (the copy is taken as it is: its rules with it, none worked out)
    try { return this._mutate(label, () => this._takeContent(content)); } finally { this._noKeep = false; }
  }
  // An emergency copy restored (save.js restoreEmergency): the copy becomes where this session starts, as a load does. No undo step back past it
  // and the history cleared: a reported bug, 2026-11-23, where one undo wiped a restored map (one Ctrl+Z after Restore & Load went back to
  // the server's copy, empty for a mod never saved, and the saver then dropped the emergency copy as nothing was unsaved). Still unsaved: it saves.
  restoreContent(content) {
    if (this.readOnly) throw new Error(this.readOnly);
    this._takeContent(content);
    this.history.clear();
    this.emit("changes:updated", { reason: "restore" });
    return true;
  }
  _takeContent(content) {
    const c = typeof content === "string" ? JSON.parse(content) : content;
    this.d.changes = clone(c.changes || []);
    if (c.characters && c.characters.length) this.d.characters = clone(c.characters); else delete this.d.characters;
    if (c.words && c.words.length) this.d.words = clone(c.words); else delete this.d.words;
    if (c.labels && Object.keys(c.labels).length) this.d.labels = clone(c.labels); else delete this.d.labels;
    if (c.storyNames && Object.keys(c.storyNames).length) this.d.storyNames = clone(c.storyNames); else delete this.d.storyNames;
    if (c.logicRules && Object.keys(c.logicRules).length) this.d.logicRules = clone(c.logicRules); else delete this.d.logicRules;
    if (c.unlocked && c.unlocked.length) this.d.unlocked = clone(c.unlocked); else delete this.d.unlocked;
    if (c.held && c.held.length) this.d.held = clone(c.held); else delete this.d.held;
    if (c.talkSteps && c.talkSteps.length) this.d.talkSteps = clone(c.talkSteps); else delete this.d.talkSteps;
    if (c.ground && Object.keys(c.ground).length) this.d.ground = clone(c.ground); else delete this.d.ground;
    if (c.cubes && Object.keys(c.cubes).length) this.d.cubes = clone(c.cubes); else delete this.d.cubes;
    if (c.rooms && Object.keys(c.rooms).length) this.d.rooms = clone(c.rooms); else delete this.d.rooms;
    this.nextId = Math.max(this.nextId, 1 + Math.max(0, ...this.d.changes.map((x) => /^c(\d+)$/.test(String(x.id)) ? +String(x.id).slice(1) : 0)));
    return true;
  }

  // gestures and undo
  // (a gesture's wires as they were before it: the Logic page's rules are kept up to date once, at its end, from there: _keepRules)
  begin(label) { if (!this.history.inGesture) this._gSig = this._trigSig(); this.history.begin(label); }
  end() {
    if (this.history.depth === 1) {
      const was = this._gSig;
      this._gSig = null;
      if (was && this.history.gestureRecorded && !this.readOnly) this._keepRules(was);
      this._aim = null;
    }
    this.history.end(this.json());
    this.emit("changes:updated", { reason: "gesture" });
  }
  get canUndo() { return this.history.canUndo; }
  get canRedo() { return this.history.canRedo; }
  undo() { return this._restore(this.history.undo(this.json()), "undo"); }
  redo() { return this._restore(this.history.redo(this.json()), "redo"); }
  _restore(json, reason) {
    if (json == null) return false;
    if (this.readOnly) throw new Error(this.readOnly);
    const d = JSON.parse(json);
    for (const k of Object.keys(this.d)) if (!OWN.has(k)) d[k] = this.d[k];   // (server-owned fields stay current)
    this.d = d;
    this.nextId = Math.max(this.nextId, 1 + Math.max(0, ...d.changes.map((c) => /^c(\d+)$/.test(String(c.id)) ? +String(c.id).slice(1) : 0)));
    this.emit("changes:updated", { reason });
    return true;
  }
  // Run fn on the document; one undo step if it changed anything. Returns fn's result.
  _mutate(label, fn) {
    if (this.readOnly) throw new Error(this.readOnly);
    if (this._batching) return fn();   // (inside batch(): its own snapshot, compare and update cover this edit)
    const before = this.json();
    const sig = this.history.inGesture || this._noKeep ? null : this._trigSig();      // (in a gesture: its end keeps the rules, once)
    let out;
    try { out = fn(); } catch (e) { this.d = JSON.parse(before); if (sig) this._aim = null; throw e; }
    const after = this.json();
    if (after !== before) {
      if (sig) this._keepRules(sig);      // (the Logic page's rules follow the wires in the same undo step)
      this.history.record(before, label);
      this.emit("changes:updated", { reason: label });
    }
    if (sig) this._aim = null;
    return out;
  }

  // ---- THE LOGIC PAGE'S RULES, KEPT (doc.logicRules {"Area/Set": [rule]}, logicrules.js; a design decision, 2026-12-02). The editor's only, as labels: the
  // build never reads it. A map's rules are written with the first edit to its wires (from the wires as they were BEFORE that edit, so the edit itself moves no
  // rule), never on open: a mod from before opens with the same rules and unchanged. Every edit to a map's wires keeps them up to date in the same undo step.
  // (one string per map of its trigger changes: what tells which maps' wires an edit changed)
  _trigSig() {
    const m = new Map();
    for (const c of this.d.changes) if (c.op === "trigger") { const s = String(c.set); m.set(s, (m.get(s) || "") + JSON.stringify(c) + "\n"); }
    return m;
  }
  _visibleTrigs(scope) { return this.d.changes.filter((c) => c.op === "trigger" && c.when && c.then && this._in(c, scope)); }
  // (a map's wires as a signature kept them: its own, then the other age's that are in both maps)
  _trigsFromSig(sig, scope) {
    const read = (s) => String(sig.get(s) || "").split("\n").filter(Boolean).map((l) => JSON.parse(l)).filter((c) => c.when && c.then);
    const sib = this.siblingOf(scope);
    return [...read(scope), ...(sib ? read(sib).filter((c) => this._bothOnly(c)) : [])];
  }
  // (a map's old story names, {When key in the view's hashes: name}: what its first rules are named; sceneOf, index.js, gives the view's hash of an added object)
  _oldNameOf(scope) {
    const m = this.d.storyNames && this.d.storyNames[scope];
    if (!m || !Object.keys(m).length) return null;
    const sc = this.sceneOf || ((x) => x);
    return (when) => m[whenKey(normWhen(when.terms.map((t) => ({ ...termOf(t), on: t.on.map((x) => String(sc(x))) })), when.join))] || null;
  }
  _keepRules(was) {
    try {
      const now = this._trigSig(), sets = new Set();
      for (const s of new Set([...was.keys(), ...now.keys()])) if (was.get(s) !== now.get(s)) sets.add(s);
      const scopes = new Set();
      for (const s of sets) { scopes.add(s); const o = this.siblingOf(s); if (o) scopes.add(o); }
      for (const scope of scopes) {
        const all = this.d.logicRules || {}, kept = all[scope];
        const base = Array.isArray(kept) ? kept : firstRules(this._trigsFromSig(was, scope), this._oldNameOf(scope));
        const next = keepRules(base, this._visibleTrigs(scope), this._aim && this._aim.scope === scope ? this._aim : null);
        if (Array.isArray(kept) ? sameRules(kept, next) : !next.length) continue;
        all[scope] = next;
        this.d.logicRules = all;
        if (this.d.storyNames && this.d.storyNames[scope]) {      // (its old names are in its rules now)
          delete this.d.storyNames[scope];
          if (!Object.keys(this.d.storyNames).length) delete this.d.storyNames;
        }
      }
    } catch (e) { console.error(e); }      // (the rules are the page's own: a fault there never stops an edit)
  }
  // a map's rules: kept, or (none kept yet) the first ones from its wires. Copies.
  rulesFor(scope = this.scope) {
    const kept = this.d.logicRules && this.d.logicRules[scope];
    return clone(rulesOf(kept, this._visibleTrigs(scope), Array.isArray(kept) ? null : this._oldNameOf(scope)));
  }
  hasRulesKept(scope = this.scope) { return !!(this.d.logicRules && Array.isArray(this.d.logicRules[scope])); }
  newRuleId(scope = this.scope) { return nextRuleId(this.rulesFor(scope)); }
  // the rule an edit is for: effects new to the map go to it ({id, name?, when?, join?, after?}; a rule of that id not kept yet is made). For one gesture or
  // one edit only: cleared at its end. ruleEdit(scope, aim, label, fn): fn's edits as one undo step, for that rule
  aimRule(scope, aim) { this._aim = aim ? { ...clone(aim), scope } : null; }
  ruleEdit(scope, aim, label, fn) {
    this.begin(label);
    this._aim = aim ? { ...clone(aim), scope } : null;
    try { return fn(); } finally { this.end(); }
  }
  // (the kept list of a map, made now when none is kept yet: from the wires as they were before the gesture this edit is in)
  _rulesData(scope) {
    const all = this.d.logicRules = this.d.logicRules || {};
    if (!Array.isArray(all[scope])) {
      const base = this._gSig ? this._trigsFromSig(this._gSig, scope) : this._visibleTrigs(scope);
      all[scope] = keepRules(firstRules(base, this._oldNameOf(scope)), this._visibleTrigs(scope));
      if (this.d.storyNames && this.d.storyNames[scope]) { delete this.d.storyNames[scope]; if (!Object.keys(this.d.storyNames).length) delete this.d.storyNames; }
    }
    return all[scope];
  }
  _ruleOf(scope, id) { return this.rulesFor(scope).find((r) => r.id === id) || null; }
  // a rule's own name (blank: its first trigger's words again). One undo step
  setRuleName(scope, id, text) {
    const t = typeof text === "string" ? text.replace(/\s+/g, " ").trim().slice(0, 80) : "", r = this._ruleOf(scope, id);
    if (!r || (r.name || "") === t) return false;
    return this._mutate(t ? `Name the rule ${t}` : "Take the rule's name away", () => {
      const k = this._rulesData(scope).find((x) => x.id === id);
      if (!k) return false;
      if (t) k.name = t; else delete k.name;
      return true;
    });
  }
  // a rule's own triggers, the ones its steps share ([{kind, on, needs?, who?, flag?, not?}] as a trigger change's When, and the join). The wires are the
  // page's to change, in the same gesture. One undo step
  setRuleWhen(scope, id, terms, join = "all") {
    const when = (terms || []).map((t) => ({ kind: t.kind, on: (t.on || []).map(String), ...(t.on && t.on.length > 1 && t.needs === "any" ? { needs: "any" } : {}), ...(t.who ? { who: t.who } : {}), ...(t.flag ? { flag: t.flag } : {}), ...(t.not ? { not: true } : {}) }));
    return this._mutate("Rule's triggers", () => {
      const L = this._rulesData(scope);
      let k = L.find((x) => x.id === id);
      if (!k) { k = { id, when: [], fx: [] }; L.push(k); }
      if (JSON.stringify([k.when, k.join || "all"]) === JSON.stringify([when, when.length > 1 && join === "any" ? "any" : "all"])) return false;
      k.when = when;
      if (when.length > 1 && join === "any") k.join = "any"; else delete k.join;
      return true;
    });
  }
  // a rule taken out of the list (its wires are the page's to take off, in the same gesture). One undo step
  removeRule(scope, id) {
    if (!this._ruleOf(scope, id)) return false;
    return this._mutate("Delete rule", () => {
      const L = this._rulesData(scope), i = L.findIndex((x) => x.id === id);
      if (i < 0) return false;
      L.splice(i, 1);
      return true;
    });
  }
  // an effect ({t, k, a?} or {c}) moved to another rule (made when it is not there yet: {id, name?, when, join?}). One undo step
  moveEffect(scope, ref, to) {
    const key = (f) => (f && f.c !== undefined ? `c:${f.c}` : `s:${f && f.t}|${f && f.k}|${(f && f.a) || ""}`), k0 = key(ref), dest = typeof to === "string" ? { id: to } : to;
    return this._mutate("Move it here", () => {
      const L = this._rulesData(scope);
      let d = L.find((x) => x.id === dest.id);
      if (!d) { d = { id: dest.id, ...(dest.name ? { name: dest.name } : {}), when: dest.when || [], ...(dest.join === "any" ? { join: "any" } : {}), fx: [] }; L.push(d); }
      for (const r of L) r.fx = (r.fx || []).filter((f) => key(f) !== k0);
      d.fx.push(clone(ref));
      return true;
    });
  }

  // Many edits as one (a Full Room's hundreds of parts, oot/fullrooms.py): fn's edits run straight on the document, with one snapshot
  // before them, one compare after and one changes:updated, not one each (777 parts were 777 whole-document snapshots: 7 s to place,
  // 2026-11-23). All or nothing: if fn throws, the document is as it was before the batch. Nested: the outer batch covers it.
  batch(label, fn) {
    if (this._batching) return fn();
    return this._mutate(label, () => { this._batching = true; try { return fn(); } finally { this._batching = false; } });
  }

  // ---- Both ages ("both" by default: a design decision, 2026-11-15; oot/ages.py builds by the same rule) -------------------------------------
  // A piece added with ages "both", in a Child or Adult map of an area that has the other one, is in both maps; so is any change that names only such
  // pieces (a wire between two, a setting of one): it shows, and is built, in both. A change naming a game piece ("0x…") stays in its own map.
  //   siblingOf(set) → the other age's "Area/Set", or null (index.js gives it the area list)
  siblingOf() { return null; }
  _bothAdd(c, seen = 0) {
    if (!c || c.op !== "add" || c.ages !== "both" || !this.siblingOf(c.set) || seen > 20) return false;
    if (typeof c.from !== "string") return true;
    return c.from.startsWith("@") ? this._bothAdd(this._addOf(c.from), seen + 1) : false;      // (a copy of a game piece stays in its map; of a Both piece, both)
  }
  _bothOnly(c) {
    const refs = [];
    const walk = (v) => { if (typeof v === "string") { if (v.startsWith("@") || /^0x[0-9a-f]+$/i.test(v)) refs.push(v); } else if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === "object") Object.values(v).forEach(walk); };
    for (const [k, v] of Object.entries(c)) if (k !== "id" && k !== "set" && k !== "op") walk(v);
    return refs.length > 0 && refs.every((r) => r.startsWith("@") && this._bothAdd(this._addOf("@" + r.slice(1).split(/[:#]/)[0])));
  }
  // is change c seen in `set`: its own, or the other age's when it is in both maps
  _in(c, set) {
    if (c.set === set) return true;
    if (!set || this.siblingOf(c.set) !== set) return false;
    return c.op === "add" && "ages" in c ? this._bothAdd(c) : this._bothOnly(c);
  }
  // a piece's ages as the panel's toggle shows it: "both", "Child" or "Adult" for an added piece (an added piece kept before ages were asked is its map's
  // age), null for a game piece (it is in its own map only)
  agesOf(hash) {
    const a = typeof hash === "string" && hash.startsWith("@") ? this._addOf(hash) : null;
    if (!a || !this.siblingOf(a.set)) return null;      // (a one-map area: no ages to pick, whatever an old save says)
    if (a.ages === "both") return this._bothAdd(a) ? "both" : null;
    return a.ages || (this.siblingOf(a.set) && this.siblingKind ? this.siblingKind(a.set) : null);
  }
  // set an added piece's ages: "both" (in both maps), or the age of the map being edited (this map only: a Both piece kept in the other map comes here,
  // with what names it and no longer fits both). The other age is refused: a piece is never sent off to the map you are not in (a design decision, 2026-11-18:
  // an Adult piece is never placed in a Child map, so there is no "send to the Adult map"). One undo step. Returns the set it is in now,
  // false when nothing changed
  setAges(hash, ages) {
    const a = this._addOf(normHash(hash));
    if (!a) throw new Error(`${hash} is not an added object`);
    const other = this.siblingOf(a.set);
    if (!other) throw new Error("this area has one map for both ages");
    if (typeof a.from === "string" && /^0x/i.test(a.from) && ages === "both") throw new Error("a game object's copy stays in this map");
    if (!["both", "Child", "Adult"].includes(ages)) throw new Error(`ages: "both", "Child" or "Adult", not ${ages}`);
    const kindOf = (s) => (this.siblingKind ? this.siblingKind(s) : null) || (/_Adult$/.test(s) ? "Adult" : /_Child$/.test(s) ? "Child" : null);
    const here = this.scope === a.set || this.scope === other ? kindOf(this.scope) : null;
    if (ages !== "both" && here && ages !== here) throw new Error(`This is the ${here} map: an object here is ${here} only or both ages.`);
    const home = ages === "both" ? a.set : kindOf(a.set) === ages ? a.set : other;
    if (a.ages === ages && a.set === home) return false;
    return this._mutate(ages === "both" ? "Both ages" : `${ages} only`, () => {
      const was = new Set(this.d.changes.filter((c) => c !== a && (c.set === a.set || c.set === other) && this._bothOnly(c)));
      a.ages = ages;
      a.set = home;
      // (what named it in both maps and now fits only one goes with it to its map)
      for (const c of was) if (!this._bothOnly(c)) c.set = home;
      // (a merged piece's parts go with it)
      for (const c of this.d.changes) if (c !== a && c.op === "add" && c.editor && c.editor.group === "@" + a.id) { c.ages = ages; c.set = home; }
      return home;
    });
  }

  _set(opts) {
    const s = (opts && opts.set) || this.scope;
    if (!s) throw new Error("no set: give {set} or store.scope");
    return s;
  }
  _id() { return "c" + this.nextId++; }
  _addOf(h) { return this.d.changes.find((c) => c.op === "add" && "@" + c.id === h); }
  _orig(set, h) { return h.startsWith("@") ? null : this.original(set, h); }
  isDeleted(set, hash) {
    const h = normHash(hash);
    return this.d.changes.some((c) => c.op === "delete" && this._in(c, set) && c.hash === h);
  }

  // move: absolute translate / rotate (radians) / scale for the components given
  move(hash, { p, r, s } = {}, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    if (p !== undefined) p = vec3(p, "translate");
    if (r !== undefined) r = vec3(r, "rotate");
    if (s !== undefined) s = typeof s === "number" ? [s, s, s] : vec3(s, "scale");
    if (p === undefined && r === undefined && s === undefined) return false;
    return this._mutate("Move", () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (p) { this._carryRail(set, h, p); this._carryOrbit(set, h, p); }   // (a platform's path moves with it: its first point is where it stands; a spike's circle too)
      if (h.startsWith("@")) {
        const a = this._addOf(h);
        if (!a) throw new Error(`no add change for ${h}`);
        if (p) a.translate = p;
        if (r) { if (sameRotation(r, [0, 0, 0])) delete a.rotate; else a.rotate = r; }
        if (s) { if (nearVec(s, [1, 1, 1])) delete a.scale; else a.scale = s; }
        return true;
      }
      const o = this._orig(set, h);
      let c = this.d.changes.find((x) => x.op === "move" && this._in(x, set) && x.hash === h);
      const isNew = !c;
      if (isNew) c = { id: this._id(), set, op: "move", hash: h };
      if (p) { if (o && nearVec(p, o.p)) delete c.translate; else c.translate = p; }
      if (r) { if (o && sameRotation(r, o.r)) delete c.rotate; else c.rotate = r; }
      if (s) { if (o && nearVec(s, o.s)) delete c.scale; else c.scale = s; }
      const empty = !("translate" in c || "rotate" in c || "scale" in c);
      if (empty && !isNew) this.d.changes.splice(this.d.changes.indexOf(c), 1);
      else if (!empty && isNew) this.d.changes.push(c);
      return true;
    });
  }

  // set: Dynamic[key] (default) or a top-level field ({in: ""}); null removes the key
  set(hash, key, value, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    const where = opts.in === "" ? "" : "Dynamic";
    if (typeof key !== "string" || !key) throw new Error("set: no key");
    if (where === "" && NO_SET.has(key)) throw new Error(`${key} can't be set here`);
    if (value === undefined) value = null;
    checkValue(value);
    return this._mutate("Set " + key, () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (h.startsWith("@") && where === "Dynamic") {
        const a = this._addOf(h);
        if (!a) throw new Error(`no add change for ${h}`);
        a.dynamic = a.dynamic || {};
        a.dynamic[key] = clone(value);
        return true;
      }
      const o = this._orig(set, h);
      const was = o ? (where === "" ? (o.raw || {})[key] : ((o.raw || {}).Dynamic || {})[key]) : undefined;
      const same = (x) => x.op === "set" && this._in(x, set) && x.hash === h && x.key === key && (x.in === "" ? "" : "Dynamic") === where;
      let c = this.d.changes.find(same);
      if (o && sameValue(value, was)) {
        if (c) this.d.changes.splice(this.d.changes.indexOf(c), 1);
        return true;
      }
      if (!c) {
        c = { id: this._id(), set, op: "set", hash: h, key };
        if (where === "") c.in = "";
        this.d.changes.push(c);
      }
      c.value = clone(value);
      return true;
    });
  }

  // add: a new object; spec {type, p, r?, s?, from?, file?, dynamic?, links?, name?, hash?, solid?, group?, floorBox?, spot?}
  // (spot: "link", a Link Spot: where Teleport Link puts Link)
  // (floorBox: a Trigger Box, the server's 0b4eea6: the build puts its centre on the floor so it fires). Returns
  // "@<id>". A merged piece's parts share a group (`editor.group`, ignored by the build): the anchor's own "@<id>"
  // (group: true on the anchor), so a part names its anchor and a revert of the anchor takes the parts.
  add(spec, opts = {}) {
    const set = this._set(opts);
    if (!spec || typeof spec.type !== "string" || !spec.type) throw new Error("add: no type");
    const p = vec3(spec.p || spec.translate, "translate");
    const r = spec.r || spec.rotate, s = spec.s ?? spec.scale;
    return this._mutate("Add " + spec.type, () => {
      const c = { id: this._id(), set, op: "add", type: spec.type, translate: p };
      if (r !== undefined && !sameRotation(vec3(r, "rotate"), [0, 0, 0])) c.rotate = vec3(r, "rotate");
      if (s !== undefined) {
        const sv = typeof s === "number" ? [s, s, s] : vec3(s, "scale");
        if (!nearVec(sv, [1, 1, 1])) c.scale = sv;
      }
      if (spec.from !== undefined) c.from = normHash(spec.from);
      if (spec.file !== undefined) c.file = spec.file;
      if (spec.dynamic !== undefined) { checkValue(spec.dynamic, "dynamic"); c.dynamic = clone(spec.dynamic); }
      if (spec.replace_dynamic) c.replace_dynamic = true;
      // (ChangeStore.onAdd(spec, set) -> more Dynamic keys for a new piece, in the same undo step: the Rooms panel gives it the room shown, rooms.js)
      const more = typeof ChangeStore.onAdd === "function" ? ChangeStore.onAdd(spec, set) : null;
      if (more && typeof more === "object") { checkValue(more, "dynamic"); c.dynamic = { ...(c.dynamic || {}), ...clone(more) }; }
      if (spec.links) c.links = spec.links.map((l) => ({ ...clone(l), to: normHash(l.to) }));
      if (spec.name !== undefined) c.name = String(spec.name);
      if (spec.hash !== undefined) c.hash = normHash(spec.hash);
      if (typeof spec.solid === "boolean") c.solid = spec.solid;
      if (spec.floorBox === true) c.floorBox = true;
      if (spec.cutBox === true) c.cutBox = true;      // (a Cut Box: the build never places it, it cuts what reaches into it. oot/cut.py)
      if (spec.cutBox === true && cutShapeOf(spec.cutShape)) c.cutShape = cutShapeOf(spec.cutShape);      // (a Wall Eraser's shape: the plain box without one)
      if (spec.cutBox === true && cutSkipOf(spec.cutSkip).length) c.cutSkip = cutSkipOf(spec.cutSkip);      // (its Cutting list's unticked pieces)
      if (spec.cutBox === true && spec.cutGround === false) c.cutGround = false;      // (and the ground kept)
      if (spec.walkBox === true) c.walkBox = true;      // (a Walk Map Box: the build never places it, it makes the walk map inside it. oot/navbake.py)
      if (spec.oob === "safe" || spec.oob === "kill") c.oob = spec.oob;      // (a Safe Box, never placed; a Kill Box, the game's void-out box. oot/bounds.py)
      if (spec.loadZone && typeof spec.loadZone === "object") c.loadZone = zoneOf(spec.loadZone);      // (a Load Zone: where it leads, oot/loadzone.py)
      if (spec.lightZone && typeof spec.lightZone === "object") c.lightZone = lookZoneOf(spec.lightZone);      // (a Light Zone: its look, oot/lightzone.py)
      if (spec.spot === SPOT) c.spot = SPOT;
      if (spec.group) c.editor = { group: spec.group === true ? "@" + c.id : normHash(spec.group) };
      // (pivot: a Full Room's middle in its model's own space, oot/fullrooms.py: grabbed and turned about it, grab.js, rotate.js; the build ignores it)
      if (Array.isArray(spec.pivot)) c.editor = { ...(c.editor || {}), pivot: vec3(spec.pivot, "pivot") };
      // (room: a Full Room's kit id, oot/fullrooms.py: its name in the ledger, edit/index.js addLabel)
      if (typeof spec.room === "string" && spec.room) c.editor = { ...(c.editor || {}), room: spec.room };
      if (c.from && this.isDeleted(set, c.from)) throw new Error(`${c.from} is deleted`);
      // (Link's age: both by default where the area has a Child and an Adult map, a design decision, 2026-11-15; a copy of a game piece stays in its map)
      if (spec.ages !== undefined) c.ages = spec.ages;
      else if (this.siblingOf(set)) { c.ages = "both"; if (!this._bothAdd(c)) c.ages = /_Adult$/.test(set) ? "Adult" : "Child"; }
      this._giveRoom(c, set, spec.roomNo);      // (your room: the one given, else the active room; none = Outside)
      if (spec.roomChange === true) c.roomChange = true;      // (a Room Change box: never placed, its two halves set Link's room. oot/roomdoors.py)
      this._giveSides(c, set, spec);      // (a door's two sides: the ones given, else ChangeStore.doorSides' defaults. DOOR SIDES below)
      this.d.changes.push(c);
      return "@" + c.id;
    });
  }

  // delete. Earlier changes to the object are dropped and kept inside the delete (`editor.dropped`) so a revert of
  // the delete brings them back. Deleting an added object reverts its add (and what depends on it) instead.
  remove(hash, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    if (h.startsWith("@")) {
      const a = this._addOf(h);
      if (!a) return false;
      return this.revert(a.id, "Delete " + a.type);
    }
    return this._mutate("Delete", () => {
      if (this.isDeleted(set, h)) return false;
      const dropped = [];
      this.d.changes = this.d.changes.filter((c, i) => {
        const mine = this._in(c, set) && ((c.hash === h && ["move", "set", "link", "unlink", "text", "rail", "orbit", "lock", "tune"].includes(c.op)) ||
          (c.op === "condition" && (c.chest === h || c.gate === h || (c.on || []).includes(h))) ||   // (a condition goes with its chest / gate or switch)
          (c.op === "add" && c.camera && c.camera.for === h) ||   // (a Camera piece goes with what it films)
          (c.op === "trigger" && (c.then.target === h || (c.when.on.includes(h) && c.when.on.length === 1))));   // (a trigger: with its piece, or its only switch)
        if (mine) dropped.push(c);
        return !mine;
      });
      const shrunk = [];   // (a trigger waiting for several pieces loses only this one; a revert of the delete puts it back)
      for (const t of this.d.changes) if (t.op === "trigger" && this._in(t, set) && t.when.on.includes(h)) { shrunk.push(t.id); t.when.on = t.when.on.filter((x) => x !== h); }
      const cut = [];   // (a cutscene loses its shots of the piece, and goes when it has no step left; a revert of the delete puts them back)
      for (const t of [...this.d.changes]) {
        if (t.op !== "trigger" || !this._in(t, set) || !t.then || t.then.kind !== "cutscene" || !((t.then.steps || []).some((x) => x.look === h) || (t.then.also || []).some((a) => a.on.includes(h)))) continue;
        cut.push({ ...JSON.parse(JSON.stringify(t)), at: this.d.changes.indexOf(t) });
        t.then.steps = t.then.steps.filter((x) => x.look !== h);
        if (t.then.also) {      // (a more Trigger loses the piece, and goes when it waits for none)
          t.then.also = t.then.also.map((a) => ({ ...a, on: a.on.filter((x) => x !== h) })).filter((a) => a.on.length);
          if (!t.then.also.length) { delete t.then.also; delete t.then.join; }
        }
        if (!t.then.steps.length) this.d.changes.splice(this.d.changes.indexOf(t), 1);
      }
      const c = { id: this._id(), set, op: "delete", hash: h };
      if (dropped.length || shrunk.length || cut.length) c.editor = { ...(dropped.length ? { dropped } : {}), ...(shrunk.length ? { shrunk } : {}), ...(cut.length ? { cut } : {}) };
      this.d.changes.push(c);
      return true;
    });
  }

  // retype: an added piece made into another kit piece IN PLACE (Logic Boxes, a design decision, 2026-11-16: a Trigger Box, Link Spot, Invisible Wall or Horse
  // Wall changed into another from its right-click menu, edit/logicbox.js). Its id stays, so every wire, Logic graph node and cutscene shot that names it
  // still does. spec {type, p?, s?, dynamic?, replace_dynamic?, floorBox?, spot?}: the add's own fields as the placer writes them (what is not given goes);
  // its rotation, ages and group stay. A copy forgets what it was copied from (another type's settings). fits(change, "source" | "target") → false for
  // each wire the new piece can't take: a wire it was the target of goes; as a source it leaves that wire (the wire goes when nothing else sets it off).
  // One undo step.
  retype(hash, spec, { fits = () => true, ...opts } = {}) {
    const set = this._set(opts), h = normHash(hash);
    if (!h.startsWith("@")) throw new Error("retype: only an object added in this editor");
    if (!spec || typeof spec.type !== "string" || !spec.type) throw new Error("retype: no type");
    return this._mutate("Change to " + spec.type, () => {
      const a = this._addOf(h);
      if (!a || !this._in(a, set)) throw new Error(`no add change for ${h}`);
      a.type = spec.type;
      if (spec.p !== undefined) a.translate = vec3(spec.p, "translate");
      const sv = spec.s === undefined || spec.s === null ? null : typeof spec.s === "number" ? [spec.s, spec.s, spec.s] : vec3(spec.s, "scale");
      if (!sv || nearVec(sv, [1, 1, 1])) delete a.scale; else a.scale = sv;
      if (spec.dynamic !== undefined) { checkValue(spec.dynamic, "dynamic"); a.dynamic = clone(spec.dynamic); } else delete a.dynamic;
      if (spec.replace_dynamic) a.replace_dynamic = true; else delete a.replace_dynamic;
      if (spec.floorBox === true) a.floorBox = true; else delete a.floorBox;
      if (spec.cutBox === true) a.cutBox = true; else delete a.cutBox;
      if (spec.cutBox === true && cutShapeOf(spec.cutShape)) a.cutShape = cutShapeOf(spec.cutShape); else delete a.cutShape;
      if (spec.cutBox === true && cutSkipOf(spec.cutSkip).length) a.cutSkip = cutSkipOf(spec.cutSkip); else delete a.cutSkip;
      if (spec.cutBox === true && spec.cutGround === false) a.cutGround = false; else delete a.cutGround;
      if (spec.walkBox === true) a.walkBox = true; else delete a.walkBox;
      if (spec.oob === "safe" || spec.oob === "kill") a.oob = spec.oob; else delete a.oob;
      if (spec.loadZone && typeof spec.loadZone === "object") a.loadZone = zoneOf(spec.loadZone); else delete a.loadZone;
      if (spec.lightZone && typeof spec.lightZone === "object") a.lightZone = lookZoneOf(spec.lightZone); else delete a.lightZone;
      if (spec.spot === SPOT) a.spot = SPOT; else delete a.spot;
      for (const k of ["from", "solid", "name", "camera"]) delete a[k];
      for (const c of [...this.d.changes]) {
        if (c.op !== "trigger" || !this._in(c, set) || !c.when) continue;
        if (c.then && c.then.target === h && !fits(c, "target")) { this.d.changes.splice(this.d.changes.indexOf(c), 1); continue; }
        if (!(c.when.on || []).includes(h) || fits(c, "source")) continue;
        c.when.on = c.when.on.filter((x) => x !== h);
        if (!c.when.on.length) this.d.changes.splice(this.d.changes.indexOf(c), 1);
        else if (c.when.on.length < 2) delete c.when.needs;
      }
      return true;
    });
  }

  // signText: a sign's own text (the server's {"op": "text", "set", "hash", "text"}; pages split by a blank line). One
  // change per sign: a later text replaces it. Empty text removes it, and the same text again changes nothing.
  // Returns true when the document changed. (Which types are signs, and the game's limits, are checked by the server.)
  // where a Load Zone leads (edit/loadzone.js): zone {child, adult, start}. One undo step
  setLoadZone(hash, zone, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    return this._mutate("Load Zone leads to", () => {
      const a = this._addOf(h);
      if (!a || !this._in(a, set) || !a.loadZone) throw new Error(`no Load Zone ${h}`);
      a.loadZone = zoneOf(zone);
      return true;
    });
  }

  // a Wall Eraser's shape (edit/eraser.js; oot/cut.py world_boxes): {kind, dabs}, or null for the plain box. One undo step
  setCutShape(hash, shape, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    return this._mutate("Eraser shape", () => {
      const a = this._addOf(h);
      if (!a || !this._in(a, set) || a.cutBox !== true) throw new Error(`no Wall Eraser cut ${h}`);
      const next = cutShapeOf(shape);
      if (JSON.stringify(next) === JSON.stringify(a.cutShape || null)) return false;
      if (next) a.cutShape = next; else delete a.cutShape;
      return true;
    });
  }

  // a Cut Box's Cutting list (edit/cutview.js; oot/cut.py reach): one piece ticked (cut) or not (left whole), or the ground (ref "ground"). One undo step
  setCutKeep(hash, ref, cut, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    return this._mutate(cut ? "Cut it" : "Leave it whole", () => {
      const a = this._addOf(h);
      if (!a || !this._in(a, set) || a.cutBox !== true) throw new Error(`no Cut Box ${h}`);
      if (ref === "ground") {
        if ((a.cutGround !== false) === !!cut) return false;
        if (cut) delete a.cutGround; else a.cutGround = false;
        return true;
      }
      const now = cutSkipOf(a.cutSkip), has = now.includes(ref);
      if (has === !cut) return false;
      const next = cut ? now.filter((x) => x !== ref) : cutSkipOf([...now, ref]);
      if (next.length) a.cutSkip = next; else delete a.cutSkip;
      return true;
    });
  }

  // a Light Zone's look (edit/lightzone.js): {look, full, tweak}. One undo step
  setLightZone(hash, look, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    return this._mutate("Light Zone look", () => {
      const a = this._addOf(h);
      if (!a || !this._in(a, set) || !a.lightZone) throw new Error(`no Light Zone ${h}`);
      const next = lookZoneOf(look);
      if (JSON.stringify(next) === JSON.stringify(a.lightZone)) return false;
      a.lightZone = next;
      return true;
    });
  }

  signText(hash, text, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    if (typeof text !== "string") throw new Error("signText: the text must be a string");
    const t = text.replace(/\r\n?/g, "\n").replace(/^(?:[ \t]*\n)+|\s+$/g, "");
    return this._mutate("Sign text", () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (h.startsWith("@") && !this._addOf(h)) throw new Error(`no add change for ${h}`);
      const c = this.d.changes.find((x) => x.op === "text" && this._in(x, set) && x.hash === h);
      if (!t.trim()) { if (c) { this.d.changes.splice(this.d.changes.indexOf(c), 1); return true; } return false; }
      if (c) { if (c.text === t) return false; c.text = t; return true; }
      this.d.changes.push({ id: this._id(), set, op: "text", hash: h, text: t });
      return true;
    });
  }
  // the text this mod gives a sign, or null
  textOf(hash, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    const c = this.d.changes.find((x) => x.op === "text" && this._in(x, set) && x.hash === h);
    return c ? c.text : null;
  }

  link(hash, to, { name, type, ...opts } = {}) {
    const set = this._set(opts), h = normHash(hash), t = normHash(to);
    return this._mutate("Link", () => {
      if (this.isDeleted(set, h) || this.isDeleted(set, t)) throw new Error("can't link a deleted object");
      // linking what an earlier unlink removed just cancels that unlink
      const un = this.d.changes.find((c) => c.op === "unlink" && this._in(c, set) && c.hash === h && c.to === t &&
        (c.name === undefined || c.name === name));
      if (un) { this.d.changes.splice(this.d.changes.indexOf(un), 1); return true; }
      const c = { id: this._id(), set, op: "link", hash: h, to: t };
      if (name !== undefined) c.name = name;
      if (type !== undefined) c.type = type;
      this.d.changes.push(c);
      return true;
    });
  }

  unlink(hash, to, { name, ...opts } = {}) {
    const set = this._set(opts), h = normHash(hash), t = normHash(to);
    return this._mutate("Unlink", () => {
      // unlinking a link this mod added just removes that link change
      const ln = this.d.changes.find((c) => c.op === "link" && this._in(c, set) && c.hash === h && c.to === t &&
        (name === undefined || c.name === name));
      if (ln) { this.d.changes.splice(this.d.changes.indexOf(ln), 1); return true; }
      const c = { id: this._id(), set, op: "unlink", hash: h, to: t };
      if (name !== undefined) c.name = name;
      this.d.changes.push(c);
      return true;
    });
  }

  // condition: a chest that appears, or a gate that opens, when its switch is done (the server's {"op": "condition", "set",
  // "chest" | "gate", "on": [switch]}; one per piece; opts.key "chest" (default) or "gate"). on [] removes it: an ordinary
  // chest, a gate that stays shut. Which pieces may count, and how many, the server validates (today: one switch of the
  // kit's kinds). One undo step; the same list again is no change.
  // opts.style (a chest): "drop" (the default, not written) or "materialize" (the server's second style: it appears by magic).
  condition(target, on, opts = {}) {
    const set = this._set(opts), h = normHash(target), key = opts.key === "gate" ? "gate" : "chest";
    const style = key === "chest" && opts.style && opts.style !== "drop" ? String(opts.style) : null;
    if (!Array.isArray(on)) throw new Error("condition: on must be a list of hashes");
    const list = [...new Set(on.map(normHash))];
    const label = key === "gate" ? (list.length ? "Gate opens" : "Gate stays shut") : (list.length ? "Chest appears" : "Ordinary chest");
    return this._mutate(label, () => {
      for (const x of [h, ...list]) {
        if (this.isDeleted(set, x)) throw new Error(`${x} is deleted`);
        if (x.startsWith("@") && !this._addOf(x)) throw new Error(`no add change for ${x}`);
      }
      if (list.includes(h)) throw new Error(`a ${key} can't be its own condition`);
      const c = this._conditionChange(set, h);
      if (!list.length) { if (c) { this.d.changes.splice(this.d.changes.indexOf(c), 1); return true; } return false; }
      if (c && c[key] === h) {
        if (c.on.length === list.length && c.on.every((x, i) => x === list[i]) && (c.style || null) === style) return false;
        c.on = list;
        if (style) c.style = style; else delete c.style;
        return true;
      }
      if (c) this.d.changes.splice(this.d.changes.indexOf(c), 1);
      this.d.changes.push({ id: this._id(), set, op: "condition", [key]: h, on: list, ...(style ? { style } : {}) });
      return true;
    });
  }
  _conditionChange(set, h) { return this.d.changes.find((x) => x.op === "condition" && this._in(x, set) && (x.chest === h || x.gate === h)); }
  // what a chest or a gate waits for (hashes), [] for none
  conditionOf(target, opts = {}) {
    const c = this._conditionChange(this._set(opts), normHash(target));
    return c ? c.on.slice() : [];
  }

  // trigger: "When … then …" (the server's {"op": "trigger", "set", "when": {"kind", "on": [piece, ...]}, "then": {"kind",
  // "target", "how"?}}; one per target piece). spec {when: "switch" | "torch" | "enemies", on: [hashes], then:
  // "chest_appear" | "gate_open" | "platform_start", how?: "drop" | "magic"} or null / an empty `on` (removes it). An old
  // condition change for the same piece is replaced by it. What can be built, and with which pieces, the server says
  // (GET /api/triggers) and validates. One undo step; the same trigger again is no change.
  trigger(target, spec, opts = {}) {
    const set = this._set(opts), h = normHash(target);
    if (spec !== null && (typeof spec !== "object" || Array.isArray(spec))) throw new Error("trigger: spec must be an object or null");
    const list = spec && spec.when !== "load" ? [...new Set((spec.on || []).map(normHash))] : [];
    if (spec && !Array.isArray(spec.on) && spec.when !== "load") throw new Error("trigger: on must be a list of hashes");
    const keepIt = list.length > 0 || !!(spec && spec.when === "load");      // (Link enters the area: kept with no piece)
    if (keepIt) {
      if (!TRIGGER_WHEN.includes(spec.when)) throw new Error(`trigger: when must be one of ${TRIGGER_WHEN.join(", ")}`);
      if (!TRIGGER_THEN.includes(spec.then)) throw new Error(`trigger: then must be one of ${TRIGGER_THEN.join(", ")}`);
      if (spec.how !== undefined && spec.how !== null && !["drop", "magic"].includes(spec.how)) throw new Error("trigger: how must be drop or magic");
      if (spec.needs !== undefined && spec.needs !== null && !["all", "any"].includes(spec.needs)) throw new Error("trigger: needs must be all or any");
      if (spec.latch !== undefined && spec.latch !== null && !["stays", "resets"].includes(spec.latch)) throw new Error("trigger: latch must be stays or resets");
    }
    const label = keepIt ? TRIGGER_LABEL[spec.then] : "Remove trigger";
    // (the slot it writes: spec.then's, or opts.then's for a removal; a removal without one takes every wire into it)
    const slot = spec && spec.then ? slotOfThen(spec.then) : opts.then ? slotOfThen(opts.then) : null;
    return this._mutate(label, () => {
      for (const x of [h, ...list]) {
        if (this.isDeleted(set, x)) throw new Error(`${x} is deleted`);
        if (x.startsWith("@") && !this._addOf(x)) throw new Error(`no add change for ${x}`);
      }
      if (list.includes(h) && !selfOk(spec.when, spec.then)) throw new Error("an object can't be its own trigger");
      const c = this._triggerChange(set, h, slot), old = this._conditionChange(set, h);
      if (!keepIt) {
        const gone = this._triggerChanges(set, h).filter((x) => slot === null || slotOfThen(x.then.kind) === slot);
        if (old && (slot === null || slot === "on")) gone.push(old);
        for (const x of gone) this.d.changes.splice(this.d.changes.indexOf(x), 1);
        return gone.length > 0;
      }
      // (MAKER 30 C2: with 2 or more pieces, "needs": "any" (one is enough; "all", the default, left out); one piece: not
      // kept. "latch" (any number of pieces): the server's then.stays, "solved" | "resets", what the build reads (it ignored
      // the then.latch written before; one met there is read as stays "resets"); not given, the slot's own is kept)
      // (opts.keepNeeds: one piece plus the enemy's own "comes near" (the server: near.joinsOtherWhens) still needs any / all)
      const many = list.length > 1 || !!opts.keepNeeds;
      const fl = foeFlag(spec.when, spec.flag), amt = orderAmount(spec.then, spec.amount ?? (c && c.then.amount));
      const when = { kind: spec.when, on: list, ...(fl ? { flag: fl } : {}), ...(many && spec.needs === "any" ? { needs: "any" } : {}) };
      const was = c ? c.then.stays || (c.then.latch === "resets" ? "resets" : null) : null;
      const stays = spec.latch === "resets" ? "resets" : spec.latch === "stays" ? "solved" : was;
      const then = { kind: spec.then, target: h, ...(spec.how ? { how: spec.how } : {}), ...(amt ? { amount: amt } : {}), ...(stays ? { stays } : {}),
        ...(c && c.then.needs ? { needs: c.then.needs } : {}), ...(c && c.then.remember ? { remember: c.then.remember } : {}), ...(c && c.then.wait ? { wait: c.then.wait } : {}) };   // (the slot's join, Stays done and wait stay)
      if (old) this.d.changes.splice(this.d.changes.indexOf(old), 1);
      if (c) {
        if (!old && JSON.stringify([c.when, c.then]) === JSON.stringify([when, then])) return false;
        c.when = when; c.then = then;
        return true;
      }
      this.d.changes.push({ id: this._id(), set, op: "trigger", when, then });
      return true;
    });
  }
  _triggerChange(set, h, slot = null) { return this.d.changes.find((x) => x.op === "trigger" && this._in(x, set) && x.then && x.then.target === h && (slot === null || slotOfThen(x.then.kind) === slot)); }
  _triggerChanges(set, h) { return this.d.changes.filter((x) => x.op === "trigger" && this._in(x, set) && x.then && x.then.target === h); }
  // every wire into a piece (MAKER 36): [{id, slot, when, on, then, needs (then.needs, or null), whenNeeds, remember}]
  triggersOf(target, opts = {}) {
    const set = this._set(opts), h = normHash(target);
    return this._triggerChanges(set, h).map((c) => ({ id: c.id, slot: slotOfThen(c.then.kind), when: c.when.kind, on: c.when.on.slice(), then: c.then.kind, ...whenKeys(c.when),
      needs: c.then.needs || null, whenNeeds: c.when.needs || "all", remember: c.then.remember || null, how: c.then.how || null, camera: !!c.then.camera, cameraLead: c.then.camera_lead === undefined ? null : c.then.camera_lead,
      scene: c.then.scene !== false, stays: c.then.stays || (c.then.latch === "resets" ? "resets" : null), wait: c.then.wait || null, amount: c.then.amount || null }));
  }
  // every trigger change of the set at once, in the order kept: [{id, when, then}] (copies). The Logic panel (story.js) reads an area's wires this way, never piece
  // by piece (every piece's triggersOf is a pass over the change list each: 6,000 of them in Hyrule Field)
  triggers(opts = {}) {
    const set = this._set(opts);
    return this.d.changes.filter((c) => c.op === "trigger" && this._in(c, set) && c.when && c.then).map((c) => ({ id: c.id, when: JSON.parse(JSON.stringify(c.when)), then: JSON.parse(JSON.stringify(c.then)) }));
  }
  // a wire from `from` into the slot of `then` on `target` (MAKER 36 rule 1): a second wire JOINS the slot, as its own
  // trigger change (the server's model: one change per wire, the slot's join on then.needs), keeping the slot's join and
  // Stays done; the same wire again is no change. One undo step.
  // ("load", Link enters the area: no `from`; one such wire per slot. "talk" with `who`, "flag" with `flag` and `not`: no `from` either; one per person or flag)
  wireInto(target, { when, from, then, who, flag, not, amount }, opts = {}) {
    const load = NO_PIECE.includes(when), set = this._set(opts), h = normHash(target), f = load ? null : normHash(from);
    if (!TRIGGER_WHEN.includes(when)) throw new Error(`wireInto: when must be one of ${TRIGGER_WHEN.join(", ")}`);
    const wspec = load ? noPieceWhen(when, { who, flag, not }) : null, fl = load ? null : foeFlag(when, flag);      // (an enemy When's detail: foeFlag)
    if (!TRIGGER_THEN.includes(then)) throw new Error(`wireInto: then must be one of ${TRIGGER_THEN.join(", ")}`);
    return this._mutate(TRIGGER_LABEL[then], () => {
      for (const x of load ? [h] : [h, f]) {
        if (this.isDeleted(set, x)) throw new Error(`${x} is deleted`);
        if (x.startsWith("@") && !this._addOf(x)) throw new Error(`no add change for ${x}`);
      }
      if (h === f && !selfOk(when, then)) throw new Error("an object can't be its own trigger");
      const mates = this._triggerChanges(set, h).filter((x) => x.then.kind === then);
      // (an order: one source may tell one enemy on two Whens, or one When with two details; the same When twice is the one wire. Its other options come from
      // the wires of the same amount: they are one row of the Logic panel, story.js)
      const order = ORDER_SET.has(then), same = (x) => x.when.on.includes(f) && (!order || (x.when.kind === when && (x.when.flag || null) === (fl || null)));
      if (load ? mates.some((x) => sameWhen(x.when, wspec)) : mates.some(same)) return false;
      const first = order && amount !== undefined && amount !== null ? mates.find((x) => x.then.amount === amount) : mates[0];
      const amt = orderAmount(then, amount ?? (first ? first.then.amount : undefined));      // (an order's amount: given, else the slot's own)
      const extra = { ...(amt ? { amount: amt } : {}), ...(first && first.then.needs ? { needs: first.then.needs } : {}), ...(first && first.then.remember ? { remember: first.then.remember } : {}),
        ...(first && first.then.camera ? { camera: true } : {}), ...(first && first.then.camera && first.then.camera_lead !== undefined ? { camera_lead: first.then.camera_lead } : {}), ...(first && first.then.stays ? { stays: first.then.stays } : {}), ...(first && first.then.wait ? { wait: first.then.wait } : {}),
        ...(first && first.then.scene === false ? { scene: false } : {}) };      // (a chest's own scene turned off: the new wire too)
      this.d.changes.push({ id: this._id(), set, op: "trigger", when: load ? wspec : { kind: when, on: [f], ...(fl ? { flag: fl } : {}) }, then: { kind: then, target: h, ...extra } });
      return true;
    });
  }
  // the "Link enters the area" wire taken off a piece (opts.then: only the one into that slot; opts.when "talk" with opts.who, "flag" with opts.flag and opts.not:
  // that wire with no piece instead). One undo step
  unwireLoad(target, opts = {}) {
    const set = this._set(opts), h = normHash(target), want = noPieceWhen(opts.when && NO_PIECE.includes(opts.when) ? opts.when : "load", opts);
    return this._mutate("Remove connection", () => {
      const gone = this._triggerChanges(set, h).filter((c) => sameWhen(c.when, want) && (!opts.then || c.then.kind === opts.then));
      for (const c of gone) this.d.changes.splice(this.d.changes.indexOf(c), 1);
      return gone.length > 0;
    });
  }
  // a source taken off every wire into a piece (a wire's Remove): a wire left with no source goes. One undo step.
  // opts.then: only the wires into that one slot (the Logic graph takes one line away, not every wire between the two pieces)
  // (an enemy's order, opts.when / opts.flag / opts.amount: only the wire of that When, detail and amount, as one enemy may tell another two things into one slot)
  unwire(target, from, opts = {}) {
    const set = this._set(opts), h = normHash(target), f = normHash(from);
    return this._mutate("Remove connection", () => {
      let changed = false;
      for (const c of this._triggerChanges(set, h)) {
        if (!c.when.on.includes(f) || (opts.then && c.then.kind !== opts.then)) continue;
        if (opts.when && c.when.kind !== opts.when) continue;
        if (opts.flag !== undefined && (c.when.flag || null) !== (opts.flag || null)) continue;
        if (opts.amount !== undefined && (c.then.amount || null) !== (opts.amount || null)) continue;
        changed = true;
        c.when.on = c.when.on.filter((x) => x !== f);
        if (!c.when.on.length) this.d.changes.splice(this.d.changes.indexOf(c), 1);
        else if (c.when.on.length < 2) delete c.when.needs;
      }
      return changed;
    });
  }
  // YOUR OWN CUTSCENE (oot/cutscene.py; a design decision, 2026-11-16): a trigger change with no target piece, {when: {kind, on}, then: {kind: "cutscene", steps}}
  // (cutsteps.js). The Logic graph's Cutscene node makes and changes it.
  //   cutscenes() → [{id, when, on, needs, steps, repeat, also, join}]   (repeat: it plays each time its Trigger goes off, not once; oot/trigger.py)
  //   also: more Triggers [{when, on, needs}] of any kind but Link entering the area, joined with the first by join ("all" or "any"): the Logic graph's AND / OR node
  //   cutscene(null, {when, on, needs?, steps, repeat?}) → the new change's id; cutscene(id, {…}) → its id (changed or not); cutscene(id, null) → true when it went. One undo step.
  cutscenes(opts = {}) {
    const set = this._set(opts);
    return this.d.changes.filter((c) => c.op === "trigger" && this._in(c, set) && c.then && c.then.kind === "cutscene" && !c.then.studio)      // (a studio cutscene is the studio's: cutStudios)
      .map((c) => ({ id: c.id, when: c.when.kind, on: c.when.on.slice(), ...whenKeys(c.when), needs: c.when.needs || null, steps: JSON.parse(JSON.stringify(c.then.steps || [])), repeat: !!c.then.repeat,
        also: (c.then.also || []).map((a) => ({ when: a.kind, on: a.on.slice(), ...whenKeys(a), needs: a.needs || null })), join: c.then.join === "any" ? "any" : "all" }));
  }
  cutscene(id, spec, opts = {}) {
    const set = this._set(opts);
    const c = id ? this.d.changes.find((x) => x.op === "trigger" && String(x.id) === String(id) && x.then && x.then.kind === "cutscene" && !x.then.studio) : null;
    if (id && !c) throw new Error(`no cutscene ${id}`);
    if (!spec) return c ? this._mutate("Remove cutscene", () => { this.d.changes.splice(this.d.changes.indexOf(c), 1); return true; }) : false;
    if (!TRIGGER_WHEN.includes(spec.when)) throw new Error(`cutscene: when must be one of ${TRIGGER_WHEN.join(", ")}`);
    const none = NO_PIECE.includes(spec.when);      // (Link enters the area, a talk, a flag: no piece, oot/trigger.py NO_PIECE)
    if (!Array.isArray(spec.on) || (none ? spec.on.length : !spec.on.length)) throw new Error(none ? "cutscene: this Trigger takes no object" : "cutscene: on must be a list of hashes");
    const w0 = none ? noPieceWhen(spec.when, spec) : null;
    if (spec.needs !== undefined && spec.needs !== null && !["all", "any"].includes(spec.needs)) throw new Error("cutscene: needs must be all or any");
    const on = [...new Set(spec.on.map(normHash))], steps = cleanSteps(spec.steps, normHash);
    if (spec.also !== undefined && spec.also !== null && (!Array.isArray(spec.also) || spec.also.length > 7)) throw new Error("cutscene: also is a list of at most 7 Triggers");
    const also = (spec.also || []).map((a) => {
      if (!a || !TRIGGER_WHEN.includes(a.when)) throw new Error(`cutscene: each of also is a Trigger, one of ${TRIGGER_WHEN.join(", ")}`);
      if (NO_PIECE.includes(a.when)) { if (Array.isArray(a.on) && a.on.length) throw new Error("cutscene: a Trigger with no object takes no object"); return noPieceWhen(a.when, a); }
      if (!Array.isArray(a.on) || !a.on.length) throw new Error("cutscene: each of also waits for one or more objects");
      const o = [...new Set(a.on.map(normHash))];
      return { kind: a.when, on: o, ...(o.length > 1 && a.needs === "any" ? { needs: "any" } : {}) };
    });
    if (spec.join !== undefined && spec.join !== null && !["all", "any"].includes(spec.join)) throw new Error("cutscene: join must be all or any");
    return this._mutate(c ? "Cutscene" : "Add a cutscene", () => {
      for (const x of [...on, ...also.flatMap((a) => a.on), ...steps.filter((st) => "look" in st).flatMap((st) => [st.look, ...(st.acts || [])])]) {
        if (this.isDeleted(set, x)) throw new Error(`${x} is deleted`);
        if (x.startsWith("@") && !this._addOf(x)) throw new Error(`no add change for ${x}`);
      }
      const when = w0 || { kind: spec.when, on, ...(on.length > 1 && spec.needs === "any" ? { needs: "any" } : {}) }, then = { kind: "cutscene", steps, ...(spec.repeat && spec.when !== "load" ? { repeat: true } : {}),
        ...(also.length ? { also, ...(spec.join === "any" ? { join: "any" } : {}) } : {}) };      // (2 or more pieces: "any" is one of them; "all", the default, left out)
      if (c) {
        if (JSON.stringify([c.when, c.then]) !== JSON.stringify([when, then])) { c.when = when; c.then = then; }
        return c.id;
      }
      const n = { id: this._id(), set, op: "trigger", when, then };
      this.d.changes.push(n);
      return n.id;
    });
  }
  // THE CUTSCENE STUDIO (oot/cutstudio.py, edit/cutstudio.js; a design decision, 2026-11-23): a trigger change whose then is {kind: "cutscene", studio: {...}}, its
  // lanes made on the track strip. Its When is the start: a piece's Trigger (a box: "near"), Link entering the area ("load") or a person's talk ending ("talk",
  // when.who a person's id, the Logic's). Kept apart from cutscenes() above (the Logic graph's), which never lists or rewrites one.
  //   cutStudios({all}) → [{id, set, when, on, who, flag, studio, repeat}] (all: every area's; else this set's)
  //   cutStudio(null, {when, on, who?, flag?, studio, repeat?}) → the new id; cutStudio(id, {…}) → id; cutStudio(id, null) → true when it went. One undo step.
  cutStudios(opts = {}) {
    const set = opts.all ? null : this._set(opts);
    return this.d.changes.filter((c) => c.op === "trigger" && (set === null || this._in(c, set)) && c.then && c.then.kind === "cutscene" && c.then.studio)
      .map((c) => ({ id: c.id, set: c.set, when: c.when.kind, on: (c.when.on || []).slice(), who: c.when.who || null, flag: c.when.flag || null, not: !!c.when.not, studio: JSON.parse(JSON.stringify(c.then.studio)), repeat: !!c.then.repeat }));
  }
  cutStudio(id, spec, opts = {}) {
    const c = id ? this.d.changes.find((x) => x.op === "trigger" && String(x.id) === String(id) && x.then && x.then.kind === "cutscene" && x.then.studio) : null;
    if (id && !c) throw new Error(`no studio cutscene ${id}`);
    if (!spec) return c ? this._mutate("Remove cutscene", () => { this.d.changes.splice(this.d.changes.indexOf(c), 1); return true; }) : false;
    const set = c ? c.set : this._set(opts);
    const kinds = TRIGGER_WHEN;
    if (!kinds.includes(spec.when)) throw new Error(`cutscene: its start is one of ${kinds.join(", ")}`);
    const none = NO_PIECE.includes(spec.when);
    if (!Array.isArray(spec.on) || (none ? spec.on.length : !spec.on.length)) throw new Error(none ? "cutscene: this start takes no object" : "cutscene: pick the objects that start it");
    if (spec.when === "talk" && (typeof spec.who !== "string" || !spec.who)) throw new Error("cutscene: pick whose talk starts it");
    if (spec.when === "flag" && (typeof spec.flag !== "string" || !/^[A-Za-z0-9_.-]{1,96}$/.test(spec.flag))) throw new Error("cutscene: name the flag that starts it");
    if (spec.when === "check" && !isCheck(spec.flag)) throw new Error("cutscene: pick what about Link starts it");
    if (!spec.studio || typeof spec.studio !== "object" || Array.isArray(spec.studio)) throw new Error("cutscene: studio is an object");
    const on = [...new Set(spec.on.map(normHash))], studio = JSON.parse(JSON.stringify(spec.studio));
    return this._mutate(c ? "Cutscene" : "Add a cutscene", () => {
      for (const x of on) {
        if (this.isDeleted(set, x)) throw new Error(`${x} is deleted`);
        if (x.startsWith("@") && !this._addOf(x)) throw new Error(`no add change for ${x}`);
      }
      const when = { kind: spec.when, on, ...(spec.when === "talk" ? { who: spec.who } : {}), ...(spec.when === "flag" || spec.when === "check" ? { flag: spec.flag, ...(spec.not ? { not: true } : {}) } : {}) }, then = { kind: "cutscene", studio, ...(spec.repeat && !none ? { repeat: true } : {}) };
      if (c) {
        if (JSON.stringify([c.when, c.then]) !== JSON.stringify([when, then])) { c.when = when; c.then = then; }
        return c.id;
      }
      const n = { id: this._id(), set, op: "trigger", when, then };
      this.d.changes.push(n);
      return n.id;
    });
  }
  // the join of a slot (ALL / ANY, MAKER 36): then.needs on every wire into it, and the same for a wire waiting for
  // several pieces of one kind (when.needs), so one toggle says it all. One undo step.
  slotNeeds(target, then, needs, opts = {}) {
    const set = this._set(opts), h = normHash(target), slot = slotOfThen(then);
    if (!["all", "any"].includes(needs)) throw new Error("slotNeeds: needs must be all or any");
    return this._mutate(needs === "any" ? "Needs any one" : "Needs all of them", () => {
      const cs = this._triggerChanges(set, h).filter((x) => slotOfThen(x.then.kind) === slot && sameAmount(x, opts));
      let changed = false;
      for (const c of cs) {
        if (c.then.needs !== needs) { c.then.needs = needs; changed = true; }
        const w = needs === "any" && c.when.on.length > 1 ? "any" : undefined;
        if (c.when.needs !== w) { if (w) c.when.needs = w; else delete c.when.needs; changed = true; }
      }
      return changed;
    });
  }
  // THE WAIT (the Logic graph's Wait node; oot/trigger.py WAIT, then.wait): a slot acts `seconds` after its Whens turn on, written on every wire into it; null: at
  // once. One undo step.
  slotWait(target, then, seconds, opts = {}) {
    if (seconds !== null && !(typeof seconds === "number" && seconds >= WAIT[0] && seconds <= WAIT[1])) throw new Error(`slotWait: seconds is ${WAIT[0]} to ${WAIT[1]}, or null`);
    const set = this._set(opts), h = normHash(target), slot = slotOfThen(then), want = seconds === null ? null : Math.round(seconds * 10) / 10;
    return this._mutate(want ? `Wait ${want} s` : "No wait", () => {
      let changed = false;
      for (const c of this._triggerChanges(set, h).filter((x) => slotOfThen(x.then.kind) === slot && sameAmount(x, opts))) {
        if (want && c.then.wait !== want) { c.then.wait = want; changed = true; }
        if (!want && c.then.wait) { delete c.then.wait; changed = true; }
      }
      return changed;
    });
  }
  // AN ORDER'S AMOUNT (oot/enemywhen.py ORDERS: hurt, heal, set health; of the enemy's own life units): on the wires into it of opts.was's amount (all when not given).
  // One undo step; false when nothing changed
  slotAmount(target, then, amount, opts = {}) {
    if (!ORDER_NUM.has(then) && then !== CHANNEL_THEN) throw new Error("slotAmount: only an enemy's hurt, heal or set health, or a door's TP Channel, takes an amount");
    const amt = orderAmount(then, amount), set = this._set(opts), h = normHash(target);
    return this._mutate(`${TRIGGER_LABEL[then]}: ${amt}`, () => {
      let changed = false;
      for (const c of this._triggerChanges(set, h).filter((x) => x.then.kind === then && (opts.was === undefined || (x.then.amount || null) === (opts.was || null)))) {
        if (c.then.amount !== amt) { c.then.amount = amt; changed = true; }
      }
      return changed;
    });
  }
  // Stays done on a slot (MAKER 36: on the outcome; the server's then.remember "done"): on every wire into it. One undo step.
  // (the server's load rule: then.remember "done" always remembers, "back" never; left out, a wire that stays solved
  // remembers and one that resets doesn't. So ticking writes "done", unticking "back"; null takes it off)
  slotStays(target, then, done, opts = {}) {
    const set = this._set(opts), h = normHash(target), slot = slotOfThen(then);
    const want = done === null ? null : done ? "done" : "back";
    return this._mutate(done === null ? "Stays done: default" : done ? "Stays done" : "Doesn't stay done", () => {
      let changed = false;
      for (const c of this._triggerChanges(set, h).filter((x) => slotOfThen(x.then.kind) === slot)) {
        if (want && c.then.remember !== want) { c.then.remember = want; changed = true; }
        if (!want && c.then.remember) { delete c.then.remember; changed = true; }
      }
      return changed;
    });
  }
  // "Stays solved" / "Resets if turned off" on a slot (the server's then.stays; null: the sources' default) on every wire into
  // it. One undo step.
  slotLatch(target, then, stays, opts = {}) {
    if (stays !== null && !["solved", "resets"].includes(stays)) throw new Error("slotLatch: stays is solved, resets or null");
    const set = this._set(opts), h = normHash(target), slot = slotOfThen(then);
    return this._mutate(stays === "resets" ? "Resets if turned off" : stays === "solved" ? "Stays solved" : "Stays: default", () => {
      let changed = false;
      for (const c of this._triggerChanges(set, h).filter((x) => slotOfThen(x.then.kind) === slot)) {
        if (c.then.latch !== undefined) { delete c.then.latch; changed = true; }
        if (stays && c.then.stays !== stays) { c.then.stays = stays; changed = true; }
        if (!stays && c.then.stays) { delete c.then.stays; changed = true; }
      }
      return changed;
    });
  }
  // "Show it with the camera" on a slot (MAKER 33 / 36; the server's then.camera: the game's FocusOnGimmick moment on the
  // thing as it happens): on every wire into it. One undo step.
  // With opts.place ({p, r, hash?}: camerapiece.js placeFor) turning it on also puts a Camera piece there for the slot, if it has none; turning it off takes the slot's
  // Camera piece away (with its own moves). The same undo step.
  slotCamera(target, then, on, opts = {}) {
    const set = this._set(opts), h = normHash(target), slot = slotOfThen(then);
    return this._mutate(on ? "Show it with the camera" : "No camera", () => {
      let changed = false;
      for (const c of this._triggerChanges(set, h).filter((x) => slotOfThen(x.then.kind) === slot)) {
        if (on && !c.then.camera) { c.then.camera = true; changed = true; }
        if (!on && c.then.camera) { delete c.then.camera; changed = true; }
        if (!on && c.then.camera_lead !== undefined) { delete c.then.camera_lead; changed = true; }
      }
      changed = this._cameraPiece(set, h, slot, !!on, opts.place) || changed;
      return changed;
    });
  }
  // How long after the Focus cutscene's camera starts the thing acts, e.g. enemies that appear as the camera passes (a design decision, 2026-11-17): then.camera_lead,
  // seconds, on every wire of the slot that has the camera; null: the build's 2 seconds. One undo step. oot/trigger.py CAMERA_LEAD
  slotCameraLead(target, then, seconds, opts = {}) {
    if (seconds !== null && !(typeof seconds === "number" && seconds >= CAMERA_LEAD[0] && seconds <= CAMERA_LEAD[1])) throw new Error(`slotCameraLead: seconds is ${CAMERA_LEAD[0]} to ${CAMERA_LEAD[1]}, or null`);
    const set = this._set(opts), h = normHash(target), slot = slotOfThen(then), want = seconds === null || seconds === CAMERA_LEAD[2] ? null : Math.round(seconds * 10) / 10;
    return this._mutate(want === null ? "Camera lead: the usual" : `Acts ${want} s after the camera`, () => {
      let changed = false;
      for (const c of this._triggerChanges(set, h).filter((x) => slotOfThen(x.then.kind) === slot && x.then.camera)) {
        if (want !== null && c.then.camera_lead !== want) { c.then.camera_lead = want; changed = true; }
        if (want === null && c.then.camera_lead !== undefined) { delete c.then.camera_lead; changed = true; }
      }
      return changed;
    });
  }
  // A CHEST'S OWN SCENE (a design decision, 2026-11-23: it can be turned off, so Link need not watch a chest drop in): on (the default, nothing written) the chest
  // drops in or sparkles in its own short scene; off (then.scene false, on every wire of the slot) it is simply there, the game's own way when its room is loaded
  // (oot/ainb_gen.py make_chest_module). Only a chest that appears has one. One undo step.
  slotScene(target, then, on, opts = {}) {
    if (then !== "chest_appear") throw new Error("slotScene: only a chest that appears has its own scene");
    const set = this._set(opts), h = normHash(target);
    return this._mutate(on ? "Chest scene on" : "Chest scene off", () => {
      let changed = false;
      for (const c of this._triggerChanges(set, h).filter((x) => x.then.kind === then)) {
        if (on && c.then.scene !== undefined) { delete c.then.scene; changed = true; }
        if (!on && c.then.scene !== false) { c.then.scene = false; changed = true; }
      }
      return changed;
    });
  }
  // a Camera piece for a moment that is not a wire's (the Silver Rupee Gate's "When it opens" tick: slot "open"). One undo step.
  pieceCamera(target, slot, on, opts = {}) {
    if (!CAMERA_SLOTS.includes(slot)) throw new Error("pieceCamera: slot is on, off or open");
    const set = this._set(opts), h = normHash(target);
    return this._mutate(on ? "Camera object" : "No camera object", () => {
      if (on && this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      return this._cameraPiece(set, h, slot, !!on, opts.place);
    });
  }
  // A FOCUS CAMERA (the Logic graph's Focus node; a design decision, 2026-11-17): a Camera piece that films no one
  // thing, `camera: {focus: true}`; a Focus node's shot stands the camera on it (oot/cutscene.py focus_shot). place {p, r, hash?} -> its store hash ("@id"). One undo step.
  focusCamera(place, opts = {}) {
    const set = this._set(opts);
    if (!place || !Array.isArray(place.p)) throw new Error("focusCamera: needs a place {p, r}");
    let id = null;
    this._mutate("Focus camera", () => {
      const c = { id: this._id(), set, op: "add", type: CAMERA_TYPE, translate: vec3(place.p, "translate"), file: "Static", camera: { focus: true } };
      if (place.r && !sameRotation(vec3(place.r, "rotate"), [0, 0, 0])) c.rotate = vec3(place.r, "rotate");
      if (place.hash) c.hash = normHash(place.hash);
      this._giveRoom(c, set);      // (the active room, as anything placed)
      this.d.changes.push(c);
      id = c.id;
      return true;
    });
    return id === null ? null : "@" + id;
  }
  // the Camera piece of a thing's moment (slot "on" | "off" | "open", or a Then: its slot): its store hash ("@id"), or null
  cameraOf(target, slotOrThen, opts = {}) {
    const set = this._set(opts), a = this._cameraAdd(set, normHash(target), CAMERA_SLOTS.includes(slotOrThen) ? slotOrThen : slotOfThen(slotOrThen));
    return a ? "@" + a.id : null;
  }
  _cameraAdd(set, h, slot) {
    return this.d.changes.find((c) => c.op === "add" && this._in(c, set) && c.camera && c.camera.for === h && (c.camera.slot || "on") === slot) || null;
  }
  // (inside a _mutate) on: a Camera piece for (h, slot) at place {p, r, hash?}, unless it has one or there is no place; off: its Camera piece goes, with the changes
  // that name it. True when it changed.
  _cameraPiece(set, h, slot, on, place) {
    const a = this._cameraAdd(set, h, slot);
    if (on) {
      if (a || !place) return false;
      const c = { id: this._id(), set, op: "add", type: CAMERA_TYPE, translate: vec3(place.p, "translate"), file: "Static", camera: { for: h, slot } };
      if (place.r && !sameRotation(vec3(place.r, "rotate"), [0, 0, 0])) c.rotate = vec3(place.r, "rotate");
      if (place.hash) c.hash = normHash(place.hash);
      const of = h.startsWith("@") ? this._addOf(h) : null;      // (the room of what it films, when that is yours; else the active room)
      this._giveRoom(c, set, of ? (roomNoOk(of.roomNo) ? of.roomNo : null) : undefined);
      this.d.changes.push(c);
      return true;
    }
    if (!a) return false;
    const me = "@" + a.id;
    this.d.changes = this.d.changes.filter((c) => c !== a && !(this._in(c, set) && (c.hash === me || c.to === me)));
    return true;
  }
  // what a piece's trigger is: {when, on: [hashes], then, how} or null. An old condition change reads as the trigger it
  // stands for (with `legacy: true`; the server's trigger.from_condition): its switch's type says switch or torch.
  triggerOf(target, opts = {}) {
    const set = this._set(opts), h = normHash(target);
    const c = this._triggerChange(set, h, opts.slot === "on" || opts.slot === "off" ? opts.slot : null);   // (opts.slot: that slot's first wire only)
    // (latch: "stays" | "resets" when set (then.stays solved | resets), null: the sources' default)
    if (c) return { when: c.when.kind, on: c.when.on.slice(), then: c.then.kind, how: c.then.how || null, needs: c.when.needs || "all",
      latch: c.then.stays === "resets" || c.then.latch === "resets" ? "resets" : c.then.stays === "solved" ? "stays" : null };
    const o = this._conditionChange(set, h);
    if (!o || !o.on.length) return null;
    const t = this._typeOf(set, o.on[0]) || "";
    return { when: /CandleStick/.test(t) ? "torch" : /^Enemy_/.test(t) ? "enemies" : "switch", on: o.on.slice(),
      then: o.gate !== undefined ? "gate_open" : "chest_appear", how: o.gate !== undefined ? null : o.style === "materialize" ? "magic" : "drop", legacy: true };
  }
  _typeOf(set, x) {
    if (typeof x !== "string") return null;
    if (x.startsWith("@")) { const a = this._addOf(x); return a ? a.type : null; }
    const o = this.original(set, x);
    return o ? o.type : null;
  }

  // rail: a platform that moves along a path (the server's {"op": "rail", "set", "hash", "points": [[x, y, z], ...],
  // "closed"?, "wait"?, "speed"?}; one per platform). spec {points (2 to 32), closed?, wait? (frames), speed?
  // ("slow" | "normal" | "fast" | m/s)}; null removes it. Which pieces may move the server validates. One undo step; the
  // same path again is no change. The first point is where the platform stands (the build moves it there).
  rail(target, spec, opts = {}) {
    const set = this._set(opts), h = normHash(target);
    let n = null;
    if (spec) {
      if (!Array.isArray(spec.points) || spec.points.length < 2 || spec.points.length > 32) throw new Error("rail: 2 to 32 points");
      n = { points: spec.points.map((q, i) => vec3(q, `point ${i}`)) };
      if (spec.closed) n.closed = true;
      if (spec.wait !== undefined && spec.wait !== 0) {
        const w = spec.wait;
        if (!(Array.isArray(w) ? w.length === n.points.length && w.every((x) => typeof x === "number" && x >= 0 && x <= 3600) : typeof w === "number" && w >= 0 && w <= 3600)) throw new Error("rail: wait is 0 to 3600 frames");
        n.wait = Array.isArray(w) ? w.slice() : w;
      }
      // (a spike disc goes up to 12 m/s: the game's own go to 11, oot/movespike.py SPEED; a platform up to 8)
      const top = SPIKE_SLIDERS.test(this._typeOf(set, h) || "") ? 12 : 8;
      if (spec.speed !== undefined && spec.speed !== "normal") {
        if (!(["slow", "fast"].includes(spec.speed) || (typeof spec.speed === "number" && spec.speed >= 0.5 && spec.speed <= top))) throw new Error(`rail: speed is slow, normal, fast, 0.5-${top} m/s`);
        n.speed = spec.speed;
      }
    }
    return this._mutate(n ? "Path" : "No path", () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (h.startsWith("@") && !this._addOf(h)) throw new Error(`no add change for ${h}`);
      const c = this._railChange(set, h);
      if (!n) { if (c) { this.d.changes.splice(this.d.changes.indexOf(c), 1); return true; } return false; }
      if (c) {
        const was = JSON.stringify([c.points, !!c.closed, c.wait || 0, c.speed || "normal"]);
        if (was === JSON.stringify([n.points, !!n.closed, n.wait || 0, n.speed || "normal"])) return false;
        for (const k of ["closed", "wait", "speed"]) delete c[k];
        Object.assign(c, n);
        return true;
      }
      this.d.changes.push({ id: this._id(), set, op: "rail", hash: h, ...n });
      return true;
    });
  }
  _railChange(set, h) { return this.d.changes.find((x) => x.op === "rail" && this._in(x, set) && x.hash === h); }
  // orbit: the circling spike disc (Obj_MoveSpike_A_02) round a centre (the server's {"op": "orbit", "set", "hash", "center": [x, y, z], "reverse"?,
  // "speed"?}; oot/movespike.py). The game keeps the centre as a DestinationAnchor the spike links to; its radius is how far the spike stands from it
  // (across, not up). spec {center, reverse? (true: anticlockwise seen from above), speed? (m/s, 0.5-12)}; null removes it. One undo step; the same
  // again is no change. Moving the spike moves its centre with it (the same circle, somewhere else).
  orbit(target, spec, opts = {}) {
    const set = this._set(opts), h = normHash(target);
    let n = null;
    if (spec) {
      n = { center: vec3(spec.center, "center") };
      if (spec.reverse !== undefined && typeof spec.reverse !== "boolean") throw new Error("orbit: reverse is true or false");
      if (spec.reverse) n.reverse = true;
      if (spec.speed !== undefined && spec.speed !== null) {
        if (!(typeof spec.speed === "number" && spec.speed >= 0.5 && spec.speed <= 12)) throw new Error("orbit: speed is 0.5-12 m/s");
        n.speed = Math.round(spec.speed * 100) / 100;
      }
    }
    return this._mutate(n ? "Circle" : "No circle", () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (h.startsWith("@") && !this._addOf(h)) throw new Error(`no add change for ${h}`);
      const c = this._orbitChange(set, h);
      if (!n) { if (c) { this.d.changes.splice(this.d.changes.indexOf(c), 1); return true; } return false; }
      if (c) {
        if (JSON.stringify([c.center, !!c.reverse, c.speed ?? null]) === JSON.stringify([n.center, !!n.reverse, n.speed ?? null])) return false;
        for (const k of ["reverse", "speed"]) delete c[k];
        Object.assign(c, n);
        return true;
      }
      this.d.changes.push({ id: this._id(), set, op: "orbit", hash: h, ...n });
      return true;
    });
  }
  _orbitChange(set, h) { return this.d.changes.find((x) => x.op === "orbit" && this._in(x, set) && x.hash === h); }
  // a circling spike's circle: {center, reverse, speed (null: its own, the game's 5 m/s for a new one)}, or null
  orbitOf(target, opts = {}) {
    const c = this._orbitChange(this._set(opts), normHash(target));
    return c ? { center: c.center.slice(), reverse: !!c.reverse, speed: typeof c.speed === "number" ? c.speed : null } : null;
  }
  // WORDS: a line of the game's own text, changed (oot/words.py; a design decision, 2026-11-15). The level's `words` list holds
  // one entry per changed line; `text` null, or the game's own words again (`own`), takes the change away. One undo step each.
  words() { return (this.d.words || []).map((e) => ({ ...e })); }
  // YOUR OWN GROUND (oot/ground.py; a design decision, 2026-11-16): {terrain scene: [[x, z, r, dh], ...]}, stamps in the scene's own metres. A brush stroke is
  // one addGround (one undo step); clearGround puts a scene's ground back as the game's
  groundOf(scene) { return ((this.d.ground || {})[scene] || []).map((s) => s.slice()); }
  addGround(scene, stamps) {
    if (typeof scene !== "string" || !/^\w+$/.test(scene)) throw new Error("addGround: a terrain scene name");
    const r2 = (v) => Math.round(v * 100) / 100;
    // (a flatten stamp has five numbers [x, z, r, k, to]: a share k, over 0 and up to 1, of the way to the height `to`; a slope stamp seven,
    // [x, z, r, k, to, gx, gz]: the same to a surface rising gx a metre in x, gz in z, the Smooth brush's; a hard stamp nine, [x, z, r, a, to, gx,
    // gz, hard, mode]: mode 0 raises a metres, 1 goes a share a toward that surface, with an edge sharp by `hard` (0 to 1); oot/ground.py)
    const r3 = (v) => Math.round(v * 1000) / 1000, cl = (v, m) => Math.max(-m, Math.min(m, v));
    const list = (stamps || []).filter((s) => Array.isArray(s) && [4, 5, 7, 9].includes(s.length) && s.every(Number.isFinite) && s[2] > 0 && s[3] !== 0)
      .filter((s) => s.length !== 9 || ((s[8] === 0 || s[8] === 1) && s[7] >= 0 && s[7] <= 1 && (s[8] === 0 || s[3] > 0)))
      .map((s) => s.length === 9
        ? [r2(s[0]), r2(s[1]), Math.min(400, r2(s[2])), s[8] === 1 ? Math.min(1, r2(s[3])) : cl(r2(s[3]), 200), cl(r2(s[4]), 5000),
          cl(r3(s[5]), 20), cl(r3(s[6]), 20), r2(s[7]), s[8]]
        : s.length >= 5
        ? [r2(s[0]), r2(s[1]), Math.min(400, r2(s[2])), Math.min(1, r2(s[3])), Math.max(-5000, Math.min(5000, r2(s[4]))),
          ...(s.length === 7 ? [Math.max(-20, Math.min(20, r3(s[5]))), Math.max(-20, Math.min(20, r3(s[6])))] : [])]
        : [r2(s[0]), r2(s[1]), Math.min(400, r2(s[2])), Math.max(-200, Math.min(200, r2(s[3])))]).filter((s) => s[2] > 0 && s[3] !== 0 && (s.length === 4 || (s.length === 9 && s[8] === 0) || s[3] > 0));
    if (!list.length) return false;
    return this._mutate("Shape the ground", () => {
      const g = this.d.ground || (this.d.ground = {});
      (g[scene] || (g[scene] = [])).push(...list);
      return true;
    });
  }
  clearGround(scene) {
    if (!this.d.ground || !this.d.ground[scene]) return false;
    return this._mutate("Ground back as the game's", () => {
      delete this.d.ground[scene];
      if (!Object.keys(this.d.ground).length) delete this.d.ground;
      return true;
    });
  }
  // CUBES PAINTED BY HAND (the Ground panel's Cubes brush, for testing; oot/voxels.py _paint; a design decision, 2026-11-19): {"Area/Set": [[mode, x, y, z, r],
  // ...]}, world metres, done in order after the build's own rule: mode 1 lays the game's ground cubes on the point, 0 erases a column's from just under
  // it up, 2 only what hangs over it. A stroke is one addCubes (one undo step); clearCubes takes a set's away
  cubesOf(key) { return ((this.d.cubes || {})[key] || []).map((d) => d.slice()); }
  addCubes(key, dabs) {
    if (typeof key !== "string" || !/^[\w.-]+\/[\w.-]+$/.test(key)) throw new Error("addCubes: an Area/Set");
    const r2 = (v) => Math.round(v * 100) / 100;
    const list = (dabs || []).filter((d) => Array.isArray(d) && d.length === 5 && d.every(Number.isFinite) && [0, 1, 2].includes(d[0]) && d[4] > 0
      && Math.abs(d[1]) < 1e5 && Math.abs(d[2]) < 1e5 && Math.abs(d[3]) < 1e5)
      .map((d) => [d[0], r2(d[1]), r2(d[2]), r2(d[3]), Math.max(0.01, Math.min(40, r2(d[4])))]);
    if (!list.length) return false;
    if (((this.d.cubes || {})[key] || []).length + list.length > 50000) throw new Error("Too many painted cubes in this area: Put back some first");
    return this._mutate(list[0][0] === 1 ? "Paint cubes" : "Erase cubes", () => {
      const c = this.d.cubes || (this.d.cubes = {});
      (c[key] || (c[key] = [])).push(...list);
      return true;
    });
  }
  clearCubes(key) {
    if (!this.d.cubes || !this.d.cubes[key]) return false;
    return this._mutate("Painted cubes taken away", () => {
      delete this.d.cubes[key];
      if (!Object.keys(this.d.cubes).length) delete this.d.cubes;
      return true;
    });
  }
  wordOf(file, label) { const e = (this.d.words || []).find((x) => x.file === file && x.label === label); return e ? e.text : null; }
  setWord(file, label, text, opts = {}) {
    if (typeof file !== "string" || typeof label !== "string" || !file || !label) throw new Error("a line is a file and a label");
    return this._mutate(opts.label || (text === null ? "Words: put back" : "Words: change a line"), () => {
      const list = (this.d.words || []).filter((x) => !(x.file === file && x.label === label));
      const gone = text === null || text === undefined || (typeof opts.own === "string" && text === opts.own);
      if (!gone) list.push({ file, label, text: String(text) });
      if (JSON.stringify(list) === JSON.stringify(this.d.words || [])) return false;
      if (list.length) this.d.words = list; else delete this.d.words;
      return true;
    });
  }
  // several lines at once, as one undo step ([{file, label, text, own?}]: the Words panel's Replace in all)
  setWords(list, opts = {}) {
    return this._mutate(opts.label || "Words: change lines", () => {
      let next = (this.d.words || []).slice();
      for (const e of list || []) {
        if (!e || typeof e.file !== "string" || typeof e.label !== "string") continue;
        next = next.filter((x) => !(x.file === e.file && x.label === e.label));
        if (e.text !== null && e.text !== undefined && !(typeof e.own === "string" && e.text === e.own)) next.push({ file: e.file, label: e.label, text: String(e.text) });
      }
      if (JSON.stringify(next) === JSON.stringify(this.d.words || [])) return false;
      if (next.length) this.d.words = next; else delete this.d.words;
      return true;
    });
  }
  // TALK STEPS: steps of the level's own in a game person's talk (oot/gametalk.py; a design decision, 2026-11-16).
  // [{flow, at: {after, case?} | {entry}, steps}]: NPC Dialogue writes one talk file's whole list at a time (a list with no steps left goes). One undo step.
  talkSteps(flow = null) { return clone((this.d.talkSteps || []).filter((e) => flow === null || e.flow === flow)); }
  setTalkSteps(flow, list, opts = {}) {
    if (typeof flow !== "string" || !flow) throw new Error("a talk file's name");
    return this._mutate(opts.label || "NPC Dialogue: steps in their talk", () => {
      const mine = (list || []).filter((e) => e && e.at && Array.isArray(e.steps) && e.steps.length).map((e) => ({ flow, at: clone(e.at), steps: clone(e.steps) }));
      const next = (this.d.talkSteps || []).filter((e) => e.flow !== flow).concat(mine);
      if (JSON.stringify(next) === JSON.stringify(this.d.talkSteps || [])) return false;
      if (next.length) this.d.talkSteps = next; else delete this.d.talkSteps;
      return true;
    });
  }
  clearWords(opts = {}) {
    return this._mutate(opts.label || "Words: put every line back", () => { if (!(this.d.words && this.d.words.length)) return false; delete this.d.words; return true; });
  }
  // lock: a door that opens with a small key (MAKER 18; {"op": "lock", "set", "hash", "key": "small"}, one per door;
  // the server builds it). on false unlocks (removes it). One undo step; locking a locked door is no change.
  lock(target, on = true, opts = {}) {
    const set = this._set(opts), h = normHash(target);
    return this._mutate(on ? "Lock" : "Unlock", () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (h.startsWith("@") && !this._addOf(h)) throw new Error(`no add change for ${h}`);
      const c = this.d.changes.find((x) => x.op === "lock" && this._in(x, set) && x.hash === h);
      if (!on) { if (!c) return false; this.d.changes.splice(this.d.changes.indexOf(c), 1); return true; }
      if (c) return false;
      this.d.changes.push({ id: this._id(), set, op: "lock", hash: h, key: "small" });
      return true;
    });
  }
  // tune: a piece's settings and options (MAKER 24 and 25; {"op": "tune", "set", "hash", "values": {behaviour?:
  // "guard" | "patrol", range?, hp?, size?, speed?, damage?, options?: {<option id>: value}}}, one per piece; the server
  // builds it). A key left out is the game's default. patch: the keys to change; null takes one back to its default;
  // `options` merges by option id the same way. One undo step; no values left removes the change.
  tune(target, patch = {}, opts = {}) {
    const set = this._set(opts), h = normHash(target);
    return this._mutate(opts.label || "Settings", () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (h.startsWith("@") && !this._addOf(h)) throw new Error(`no add change for ${h}`);
      let c = this.d.changes.find((x) => x.op === "tune" && this._in(x, set) && x.hash === h);
      const v = c ? JSON.parse(JSON.stringify(c.values || {})) : {};
      for (const [k, x] of Object.entries(patch || {})) {
        if (k === "options" && x && typeof x === "object") {
          const o = { ...(v.options || {}) };
          for (const [id, y] of Object.entries(x)) { if (y === null || y === undefined) delete o[id]; else o[id] = y; }
          if (Object.keys(o).length) v.options = o; else delete v.options;
        } else if (x === null || x === undefined) delete v[k];
        else if (typeof x === "number" && !Number.isFinite(x)) throw new Error(`${k}: not a number`);
        else v[k] = x;
      }
      if (JSON.stringify(v) === JSON.stringify((c && c.values) || {})) return false;
      if (!Object.keys(v).length && !(c && (c.remember || c.light || c.tp))) { if (c) this.d.changes.splice(this.d.changes.indexOf(c), 1); return true; }
      if (!c) { c = { id: this._id(), set, op: "tune", hash: h }; this.d.changes.push(c); }
      c.values = v;
      return true;
    });
  }
  // remember: "When Link comes back" on an enemy (the server's 93cf70c, oot/remember.py): "back" (there again every visit) |
  // "done" (stays gone), kept on the piece's tune change beside its values ({"op": "tune", ..., "values": {...},
  // "remember": "back"}); null takes it off (the game's own rule). One undo step; the same value again is no change.
  remember(target, value = null, opts = {}) {
    if (value !== null && value !== "back" && value !== "done") throw new Error("When Link comes back is 'back' or 'done'");
    const set = this._set(opts), h = normHash(target);
    return this._mutate(opts.label || "When Link comes back", () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (h.startsWith("@") && !this._addOf(h)) throw new Error(`no add change for ${h}`);
      let c = this.d.changes.find((x) => x.op === "tune" && this._in(x, set) && x.hash === h);
      if (((c && c.remember) || null) === value) return false;
      if (value === null) {
        delete c.remember;
        if (!Object.keys(c.values || {}).length && !c.light && !c.tp) this.d.changes.splice(this.d.changes.indexOf(c), 1);
        return true;
      }
      if (!c) { c = { id: this._id(), set, op: "tune", hash: h, values: {} }; this.d.changes.push(c); }
      c.remember = value;
      return true;
    });
  }
  // an object's Light (oot/objlight.py; a design decision, 2026-11-24): "live" (lit from the light probes, no baked
  // shadow on the ground) | "baked" (an entry in the area's baked light; a piece you added only) | "none" (no light of its own from the build, no baked
  // shadow), kept on the piece's tune change beside its values ({"op": "tune", ..., "light": "live"}); null takes it off (Auto). One undo step.
  light(target, value = null, opts = {}) {
    if (value !== null && value !== "live" && value !== "baked" && value !== "none") throw new Error("Light is live, baked or none");
    const set = this._set(opts), h = normHash(target);
    if (value === "baked" && !h.startsWith("@")) throw new Error("A game object already has the game's baked light");
    return this._mutate(opts.label || `Light: ${value === null ? "Auto" : value[0].toUpperCase() + value.slice(1)}`, () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (h.startsWith("@") && !this._addOf(h)) throw new Error(`no add change for ${h}`);
      let c = this.d.changes.find((x) => x.op === "tune" && this._in(x, set) && x.hash === h);
      if (((c && c.light) || null) === value) return false;
      if (value === null) {
        delete c.light;
        if (!Object.keys(c.values || {}).length && !c.remember && !c.tp) this.d.changes.splice(this.d.changes.indexOf(c), 1);
        return true;
      }
      if (!c) { c = { id: this._id(), set, op: "tune", hash: h, values: {} }; this.d.changes.push(c); }
      c.light = value;
      return true;
    });
  }
  // A DOOR'S TP CHANNEL (edit/tpdoor.js, oot/tpdoor.py; a design decision, 2026-12-02): kept on the door's tune change beside its values, as Light is:
  // {"op": "tune", ..., "tp": {ch: 1..99, out?: "back", enter?: {pos, at}, exit?: {pos, at}}} (no out: Front, the door's +z side). patch: the keys to change, null
  // takes one away; patch null (or ch null) turns it off. A door you placed or one of the game's. One undo step; the same again is no change
  setTp(target, patch, opts = {}) {
    const set = this._set(opts), h = normHash(target);
    const off = patch === null || (patch && patch.ch === null);
    return this._mutate(opts.label || (off ? "TP Channel off" : "TP Channel"), () => {
      if (this.isDeleted(set, h)) throw new Error(`${h} is deleted`);
      if (h.startsWith("@") && !this._addOf(h)) throw new Error(`no add change for ${h}`);
      let c = this.d.changes.find((x) => x.op === "tune" && this._in(x, set) && x.hash === h);
      const was = c && c.tp ? c.tp : null;
      let next = null;
      if (!off) {
        next = { ...(was || {}) };
        for (const [k, v] of Object.entries(patch || {})) {
          if (!["ch", "out", "enter", "exit"].includes(k)) throw new Error(`TP Channel: no setting ${k}`);
          if (v === null || v === undefined || (k === "out" && v === "front")) { delete next[k]; continue; }
          if (k === "ch" && !tpChannelOk(v)) throw new Error(`TP Channel: a whole number from ${TP_CHANNELS[0]} to ${TP_CHANNELS[1]}`);
          if (k === "out" && v !== "back") throw new Error("TP Channel: comes out front or back");
          if ((k === "enter" || k === "exit") && !tpSpotOk(v)) throw new Error("TP Channel: a camera spot is {pos, at}, each three numbers");
          next[k] = k === "enter" || k === "exit" ? { pos: v.pos.map(Number), at: v.at.map(Number) } : v;
        }
        if (next.ch === undefined) throw new Error("TP Channel: give it a channel first");
        next = { ch: next.ch, ...(next.out ? { out: next.out } : {}), ...(next.enter ? { enter: next.enter } : {}), ...(next.exit ? { exit: next.exit } : {}) };
      }
      if (JSON.stringify(next) === JSON.stringify(was)) return false;
      if (!next) {
        delete c.tp;
        if (!Object.keys(c.values || {}).length && !c.remember && !c.light) this.d.changes.splice(this.d.changes.indexOf(c), 1);
        return true;
      }
      if (!c) { c = { id: this._id(), set, op: "tune", hash: h, values: {} }; this.d.changes.push(c); }
      c.tp = next;
      return true;
    });
  }
  // a door's TP Channel {ch, out?, enter?, exit?} (a copy), or null when it is off
  tpOf(target, opts = {}) {
    const set = this._set(opts), h = normHash(target), c = this.d.changes.find((x) => x.op === "tune" && this._in(x, set) && x.hash === h);
    return c && c.tp ? JSON.parse(JSON.stringify(c.tp)) : null;
  }
  // every door of a set with a TP Channel on: [{hash (store), ch}]. One pass over the changes (edit/tpdoor.js keeps it, rebuilt on changes:updated)
  tpDoors(opts = {}) {
    const set = this._set(opts);
    return this.d.changes.filter((x) => x.op === "tune" && this._in(x, set) && x.tp && tpChannelOk(x.tp.ch) && !this.isDeleted(set, x.hash)).map((x) => ({ hash: x.hash, ch: x.tp.ch }));
  }
  lightOf(target, opts = {}) {
    const set = this._set(opts), h = normHash(target), c = this.d.changes.find((x) => x.op === "tune" && this._in(x, set) && x.hash === h);
    return (c && c.light) || null;
  }
  // a chest you added that stays opened (the server's oot/chestmem.py, MAKER 36: `"remember": "done"` on its add; the build
  // gives it the memory of a spare game chest of the room, else it refills). on: true | false. One undo step; the same
  // value again is no change. Only a piece you added ("@id").
  addStays(hash, on, opts = {}) {
    const h = normHash(hash);
    return this._mutate(opts.label || (on ? "When Link comes back: Stays opened" : "When Link comes back: Refills"), () => {
      const a = h.startsWith("@") ? this._addOf(h) : null;
      if (!a) throw new Error("only a chest you added can stay opened");
      if (!!on === (a.remember === "done")) return false;
      if (on) a.remember = "done"; else delete a.remember;
      return true;
    });
  }
  addStaysOf(hash) { const h = normHash(hash), a = h.startsWith("@") ? this._addOf(h) : null; return !!(a && a.remember === "done"); }
  // WHERE A FALLING LADDER LANDS (oot/falls.py; a design decision, 2026-11-23): `"fall": {drop, speed}` on the ladder's
  // own add, how far down it goes (m, 0.1 to 100) and how fast (m/s, 0.5 to 20); either left out is the build's default (its own height; 7.5 m/s). spec null
  // (or {}) takes it away. One undo step; the same again is no change. Only a piece you added ("@id"); falls.js draws it
  fall(hash, spec, opts = {}) {
    const h = normHash(hash);
    const n = {};
    for (const [k, lo, hi] of [["drop", 0.1, 100], ["speed", 0.5, 20]]) {
      const v = spec ? spec[k] : undefined;
      if (v === undefined || v === null) continue;
      if (typeof v !== "number" || !(v >= lo && v <= hi)) throw new Error(`fall: ${k} is ${lo} to ${hi}`);
      n[k] = Math.round(v * 1000) / 1000;
    }
    return this._mutate(opts.label || (n.drop !== undefined ? `Falls ${n.drop} m` : "Falls its own height"), () => {
      const a = h.startsWith("@") ? this._addOf(h) : null;
      if (!a) throw new Error("only a ladder you placed can be given where it lands");
      const now = Object.keys(n).length ? n : null;
      if (JSON.stringify(a.fall || null) === JSON.stringify(now)) return false;
      if (now) a.fall = now; else delete a.fall;
      return true;
    });
  }
  fallOf(hash) { const h = normHash(hash), a = h.startsWith("@") ? this._addOf(h) : null; return a && a.fall ? { ...a.fall } : null; }
  // a piece's "When Link comes back": "back" | "done", or null (the game's own rule)
  rememberOf(target, opts = {}) {
    const set = this._set(opts), h = normHash(target), c = this.d.changes.find((x) => x.op === "tune" && this._in(x, set) && x.hash === h);
    return (c && c.remember) || null;
  }
  // a piece's settings ({} for the game's defaults)
  tuneOf(target, opts = {}) {
    const set = this._set(opts), h = normHash(target), c = this.d.changes.find((x) => x.op === "tune" && this._in(x, set) && x.hash === h);
    return c ? JSON.parse(JSON.stringify(c.values || {})) : {};
  }
  isLocked(target, opts = {}) { const set = this._set(opts), h = normHash(target); return this.d.changes.some((x) => x.op === "lock" && this._in(x, set) && x.hash === h); }
  // the locked doors of a set (store hashes)
  locksIn(set = this.scope) { return this.d.changes.filter((x) => x.op === "lock" && this._in(x, set)).map((x) => x.hash); }
  // a platform's path: {points, closed, wait, speed} (defaults filled in), or null
  railOf(target, opts = {}) {
    const c = this._railChange(this._set(opts), normHash(target));
    return c ? { points: c.points.map((q) => q.slice()), closed: !!c.closed, wait: Array.isArray(c.wait) ? c.wait.slice() : c.wait || 0, speed: c.speed || "normal" } : null;
  }
  // (inside a move: shift the platform's path by how far it moves)
  _carryRail(set, h, p) {
    const c = this._railChange(set, h), o = c && this.current(set, h);
    if (!o) return;
    const d = [0, 1, 2].map((i) => p[i] - o.p[i]);
    if (d.every((x) => Math.abs(x) < 1e-9)) return;
    c.points = c.points.map((q) => q.map((x, i) => x + d[i]));
  }
  // (inside a move: a circling spike's centre moves with it, the same circle)
  _carryOrbit(set, h, p) {
    const c = this._orbitChange(set, h), o = c && this.current(set, h);
    if (!o) return;
    const d = [0, 1, 2].map((i) => p[i] - o.p[i]);
    if (d.every((x) => Math.abs(x) < 1e-9)) return;
    c.center = c.center.map((x, i) => x + d[i]);
  }

  // Revert one change (not the last undo step). An add takes everything that names "@<its id>" with it; a delete
  // puts back what it dropped, where it stood.
  revert(id, label = "Revert") {
    return this._mutate(label, () => {
      const c = this.d.changes.find((x) => String(x.id) === String(id));
      if (!c) return false;
      if (c.op === "add") {
        const gone = new Set(["@" + c.id]);
        let grew = true;
        while (grew) {   // (a merged piece's parts go with it, a Camera piece with what it films, and what names them)
          grew = false;
          for (const x of this.d.changes) {
            if (x.op === "add" && !gone.has("@" + x.id) && ((x.editor && gone.has(x.editor.group)) || (x.camera && gone.has(x.camera.for)))) { gone.add("@" + x.id); grew = true; }
          }
        }
        // (a COPY of what goes stays: a reported bug, 2026-11-25, deleting one of a duplicated or copy-pasted pair also erased the other. It
        // was made `from` it; it is now made from what that one was made from, with that one's own settings under its own: it builds as it did)
        for (const x of this.d.changes) if (x.op === "add" && !gone.has("@" + x.id) && gone.has(x.from)) standAlone(x, gone, this.d.changes, (h) => this._addOf(h));
        this.d.changes = this.d.changes.filter((x) => !(
          (x.op === "add" && gone.has("@" + x.id)) || gone.has(x.hash) || gone.has(x.to) || gone.has(x.from) ||
          (x.op === "condition" && (gone.has(x.chest) || gone.has(x.gate) || (x.on || []).some((o) => gone.has(o)))) ||
          (x.op === "trigger" && (gone.has(x.then.target) || (x.when.on.length > 0 && x.when.on.every((o) => gone.has(o)))))));      // (a wire with no piece, Link enters the area: only with its target)
        for (const x of this.d.changes) if (x.op === "add" && x.links) {
          x.links = x.links.filter((l) => !gone.has(l.to));
          if (!x.links.length) delete x.links;
        }
        for (const x of this.d.changes) if (x.op === "trigger") x.when.on = x.when.on.filter((o) => !gone.has(o));
        for (const x of [...this.d.changes]) {      // (a cutscene's shots of what goes, and the cutscene when no step is left)
          if (x.op !== "trigger" || !x.then || x.then.kind !== "cutscene" || x.then.studio) continue;      // (a studio cutscene has no shots of pieces: its own points)
          x.then.steps = (x.then.steps || []).filter((st) => !gone.has(st.look));
          if (x.then.also) {
            x.then.also = x.then.also.map((a) => ({ ...a, on: a.on.filter((o) => !gone.has(o)) })).filter((a) => a.on.length);
            if (!x.then.also.length) { delete x.then.also; delete x.then.join; }
          }
          if (!x.then.steps.length) this.d.changes.splice(this.d.changes.indexOf(x), 1);
        }
        return true;
      }
      const i = this.d.changes.indexOf(c);
      this.d.changes.splice(i, 1);
      if (c.op === "delete" && c.editor && c.editor.dropped) this.d.changes.splice(i, 0, ...c.editor.dropped);
      if (c.op === "delete" && c.editor && c.editor.shrunk) for (const id of c.editor.shrunk) {
        const t = this.d.changes.find((x) => x.op === "trigger" && x.id === id);
        if (t && !t.when.on.includes(c.hash)) t.when.on.push(c.hash);
      }
      if (c.op === "delete" && c.editor && c.editor.cut) for (const { at, ...was } of c.editor.cut) {      // (the cutscenes as they were, shots of the piece and all)
        const t = this.d.changes.find((x) => x.op === "trigger" && x.id === was.id);
        if (t) t.then = was.then;
        else this.d.changes.splice(Math.min(at, this.d.changes.length), 0, was);
      }
      return true;
    });
  }

  // ---- a piece's own name (doc.labels: {hash: "name"}; a design decision, 2026-11-15).
  // The editor's only: shown wherever the piece is named (the panel, the Logic graph, wire sentences); the build never reads it. Blank: the kit name again.
  labelOf(hash) { const l = this.d.labels, h = normHash(hash); return (l && typeof l[h] === "string" && l[h]) || null; }
  setLabel(hash, text) {
    const h = normHash(hash), t = typeof text === "string" ? text.replace(/\s+/g, " ").trim().slice(0, 60) : "";
    if ((this.labelOf(h) || "") === t) return false;
    return this._mutate(t ? `Name it ${t}` : "Take its name away", () => {
      this.d.labels = this.d.labels || {};
      if (t) this.d.labels[h] = t; else delete this.d.labels[h];
      if (!Object.keys(this.d.labels).length) delete this.d.labels;
      return true;
    });
  }

  // ---- a story's own name (doc.storyNames: {scope: {story key: "name"}}; a design decision, 2026-11-25).
  // The Logic panel's only, as labels: the build never reads it. Keyed by the map (`scope`, "Area/Set") and the story's key (story.js whenKey: its When, the
  // order of its parts left out), so a story keeps its name while its When stays; the panel moves the name with the When in the same undo step
  // (moveStoryName). A name whose story is gone stays until the story is taken off by its menu (Undo can bring the story, and so the name, back).
  storyNameOf(scope, key) { const m = this.d.storyNames && this.d.storyNames[scope]; return (m && typeof m[key] === "string" && m[key]) || null; }
  setStoryName(scope, key, text, label = null) {
    const t = typeof text === "string" ? text.replace(/\s+/g, " ").trim().slice(0, 80) : "";
    if (!scope || !key || (this.storyNameOf(scope, key) || "") === t) return false;
    return this._mutate(label || (t ? `Name the story ${t}` : "Take the story's name away"), () => {
      const all = this.d.storyNames = this.d.storyNames || {}, m = all[scope] = all[scope] || {};
      if (t) m[key] = t; else delete m[key];
      if (!Object.keys(m).length) delete all[scope];
      if (!Object.keys(all).length) delete this.d.storyNames;
      return true;
    });
  }
  // the story's When changed (its key with it): the name goes with it, unless the story it joins has its own
  moveStoryName(scope, from, to) {
    const t = this.storyNameOf(scope, from);
    if (!t || from === to) return false;
    if (this.storyNameOf(scope, to)) return this.setStoryName(scope, from, "", "Story name");
    return this._mutate("Story name", () => { const m = this.d.storyNames[scope]; delete m[from]; m[to] = t; return true; });
  }

  // ---- a locked piece unlocked (doc.unlocked: [hash]; a design decision, 2026-11-16). The editor's only, as
  // labels: the build never reads it. A piece listed here is free of the editor's locks (the scenery lock, the build's "can't be removed"): it picks,
  // moves and deletes like any other. Saved with the level, so it stays unlocked; one undo step, so Undo puts the lock back.
  isUnlocked(hash) { const l = this.d.unlocked; return !!l && l.includes(normHash(hash)); }
  setUnlocked(hash, on = true, label = null) {
    const h = normHash(hash);
    if (this.isUnlocked(h) === !!on) return false;
    return this._mutate(label || (on ? "Unlock" : "Lock again"), () => {
      const l = (this.d.unlocked || []).filter((x) => x !== h);
      if (on) l.push(h);
      if (l.length) this.d.unlocked = l; else delete this.d.unlocked;
      return true;
    });
  }

  // ---- a piece locked by hand (doc.held: [hash]; a design decision, 2026-11-24, for the Safe Boxes that took every click: Lock in the right-click menu so
  // a piece is not picked by accident, and only its Unlock lets it be edited and moved again). The editor's only, as
  // `unlocked`: the build never reads it. A held piece is drawn as ever but a click in the view goes through it, and nothing moves or deletes it;
  // its right-click menu offers Unlock (tools.js lockOf "hand"). Saved with the level; one undo step each way.
  isHeld(hash) { const l = this.d.held; return !!l && l.includes(normHash(hash)); }
  setHeld(hash, on = true, label = null) {
    const h = normHash(hash);
    if (this.isHeld(h) === !!on) return false;
    return this._mutate(label || (on ? "Lock" : "Unlock"), () => {
      const l = (this.d.held || []).filter((x) => x !== h);
      if (on) l.push(h);
      if (l.length) this.d.held = l; else delete this.d.held;
      return true;
    });
  }

  // (a talk's person as the user knows them: your person's name, the game's through the studio's hook (its people list); never an id when a name exists)
  _whoLabel(who) {
    const w = String(who || "");
    if (this.whoLabel) { try { const n = this.whoLabel(w); if (n) return n; } catch (e) { /* */ } }
    const c = (this.d.characters || []).find((x) => x && x.id === w);
    return c ? c.name || c.id : w.startsWith("game:") ? "one of the game's people" : w;
  }

  // ---- YOUR ROOMS (tasks/ROOMS_PLAN.md Step C0): a room is a number on each object, and a name; not a shape ---------------------------------------
  // doc.rooms {map key: [{n, name}]} (left out while there are none); an add's and a character's `roomNo` (none: Outside, always there, never renamed).
  // The map key: a Child and an Adult map of one area share their rooms, as the game's two ages share one scene's rooms [files: the scene's rooms are
  // per scene, the ages are its setups]: the Child map's key. The ACTIVE ROOM (activeRooms) is the editor's, never saved: what is placed takes it.
  roomKey(set = this.scope) {
    if (!set) return null;
    const sib = this.siblingOf(set);
    return sib && this.siblingKind && this.siblingKind(set) === "Adult" ? sib : sib && !this.siblingKind && /_Adult$/.test(set) ? sib : set;
  }
  _roomSets(key) { const s = new Set([key]), sib = this.siblingOf(key); if (sib) s.add(sib); return s; }
  roomsOf(set = this.scope) {
    const k = this.roomKey(set), l = k && this.d.rooms && this.d.rooms[k];
    return Array.isArray(l) ? l.map((r) => ({ n: r.n, name: r.name })).sort((a, b) => a.n - b.n) : [];
  }
  roomName(n, set = this.scope) {
    if (n === null || n === undefined) return "Outside";
    const r = this.roomsOf(set).find((x) => x.n === n);
    return r ? r.name || `Room ${n}` : `Room ${n}`;
  }
  _roomExists(set, n) { const k = this.roomKey(set), l = k && this.d.rooms && this.d.rooms[k]; return !!(roomNoOk(n) && Array.isArray(l) && l.some((r) => r.n === n)); }
  // the active room of a map: its number, or null for Outside (also when the room it named has gone: undone or deleted)
  roomActive(set = this.scope) {
    const k = this.roomKey(set);
    if (!k) return null;
    const n = this.activeRooms.get(k);
    if (n === undefined) return null;      // (Outside, picked)
    if (this._roomExists(set, n)) return n;
    const was = this.activeWas.get(k);     // (a New room undone, a placed Full Room undone: the room active before it, if it is still there)
    return was !== undefined && this._roomExists(set, was) ? was : null;
  }
  // make n (null: Outside) the active room. Not an edit: no undo step, no "dirty". Emits rooms:active. Returns true when it changed
  setRoomActive(n, set = this.scope) {
    const k = this.roomKey(set);
    if (!k) return false;
    if (n !== null && !this._roomExists(set, n)) throw new Error(`there is no room ${n} here`);
    const was = this.roomActive(set);
    if (was === null) this.activeWas.delete(k); else this.activeWas.set(k, was);
    if (n === null) this.activeRooms.delete(k); else this.activeRooms.set(k, n);
    if (was === n) return false;
    this.emit("rooms:active", { key: k, n });
    return true;
  }
  // (inside a _mutate) give a new add or character its room: `given` (a number, or null for Outside) else the active room. Nothing written for Outside
  _giveRoom(c, set, given) {
    const n = given === undefined ? this.roomActive(set) : given;
    if (n !== null && n !== undefined && this._roomExists(set, n)) c.roomNo = n; else delete c.roomNo;
  }
  _cleanName(name, n) {
    const t = String(name === undefined || name === null ? "" : name).replace(/\s+/g, " ").trim().slice(0, ROOM_NAME_MAX);
    return t || `Room ${n}`;
  }
  // a new room: the lowest number free, named `name` (empty: "Room n"); made active unless {activate: false}. One undo step. Returns its number;
  // throws when the map has ROOM_MAX rooms (the game's limit)
  newRoom(name, opts = {}) {
    const set = this._set(opts), k = this.roomKey(set);
    const used = new Set(this.roomsOf(set).map((r) => r.n));
    let n = 1;
    while (used.has(n)) n++;
    if (n > ROOM_MAX) throw new Error(`A map has at most ${ROOM_MAX} rooms (the game's limit).`);
    const nm = this._cleanName(name, n);
    this._mutate(opts.label || `New room ${nm}`, () => {
      const all = this.d.rooms = this.d.rooms || {};
      (all[k] = all[k] || []).push({ n, name: nm });
      all[k].sort((a, b) => a.n - b.n);
      return true;
    });
    if (opts.activate !== false) this.setRoomActive(n, set);
    return n;
  }
  renameRoom(n, name, opts = {}) {
    const set = this._set(opts), k = this.roomKey(set);
    if (!this._roomExists(set, n)) throw new Error(`there is no room ${n} here`);
    const nm = this._cleanName(name, n);
    const r = this.d.rooms[k].find((x) => x.n === n);
    if (r.name === nm) return false;
    return this._mutate(`Rename room to ${nm}`, () => { r.name = nm; return true; });
  }
  // the objects in a room ({adds: [add changes], chars: [characters]}); n null: Outside
  _inRoom(set, n) {
    const sets = this._roomSets(this.roomKey(set));
    const of = (x) => (roomNoOk(x.roomNo) ? x.roomNo : null);
    return { adds: this.d.changes.filter((c) => c.op === "add" && sets.has(c.set) && of(c) === n), chars: (this.d.characters || []).filter((c) => sets.has(c.set) && of(c) === n) };
  }
  // how many objects each room has: Map(n | null -> count)
  roomCounts(set = this.scope) {
    const sets = this._roomSets(this.roomKey(set)), out = new Map();
    const bump = (x) => { const n = roomNoOk(x.roomNo) ? x.roomNo : null; out.set(n, (out.get(n) || 0) + 1); };
    for (const c of this.d.changes) if (c.op === "add" && sets.has(c.set)) bump(c);
    for (const c of this.d.characters || []) if (sets.has(c.set)) bump(c);
    return out;
  }
  // delete a room: its objects go Outside, in the same undo step (an undo brings the room and their numbers back). The active room, if it was this, is Outside
  deleteRoom(n, opts = {}) {
    const set = this._set(opts), k = this.roomKey(set);
    if (!this._roomExists(set, n)) return false;
    const nm = this.roomName(n, set);
    const out = this._mutate(`Delete room ${nm}`, () => {
      const { adds, chars } = this._inRoom(set, n);
      for (const c of [...adds, ...chars]) delete c.roomNo;
      this._sidesOff(set, n);      // (a door side in it goes Outside, the same step: DOOR SIDES)
      this.d.rooms[k] = this.d.rooms[k].filter((r) => r.n !== n);
      if (!this.d.rooms[k].length) delete this.d.rooms[k];
      if (!Object.keys(this.d.rooms).length) delete this.d.rooms;
      return true;
    });
    // (the active room deleted: Outside, not the one before it; an undo brings the room back, not as the active one)
    if (this.activeRooms.get(k) === n) { this.activeRooms.delete(k); this.activeWas.delete(k); this.emit("rooms:active", { key: k, n: null }); }
    else if (this.activeWas.get(k) === n) this.activeWas.delete(k);
    return out;
  }
  // the room of an added object ("@id") or a character ({character: id}): a number, or null (Outside); undefined: not yours
  roomOfObject(ref) {
    const x = ref && typeof ref === "object" ? (this.d.characters || []).find((c) => c.id === ref.character) : this._addOf(normHash(ref));
    if (!x) return undefined;
    return roomNoOk(x.roomNo) ? x.roomNo : null;
  }
  // move objects to room n (null: Outside): refs are "@id" or {character: id}. One undo step; game objects are skipped (they never take a room here).
  // A merged piece's parts go with their anchor. Returns how many changed
  moveToRoom(refs, n, opts = {}) {
    const set = this._set(opts);
    if (n !== null && !this._roomExists(set, n)) throw new Error(`there is no room ${n} here`);
    const list = [];
    for (const ref of refs || []) {
      if (ref && typeof ref === "object") { const c = (this.d.characters || []).find((x) => x.id === ref.character); if (c) list.push(c); continue; }
      const h = typeof ref === "string" && ref.startsWith("@") ? ref : null;
      const a = h && this._addOf(h);
      if (!a) continue;
      list.push(a);
      for (const c of this.d.changes) if (c !== a && c.op === "add" && c.editor && c.editor.group === "@" + a.id) list.push(c);      // (its parts)
    }
    const todo = [...new Set(list)].filter((x) => (roomNoOk(x.roomNo) ? x.roomNo : null) !== n);
    if (!todo.length) return 0;
    this._mutate(opts.label || (n === null ? "Move to Outside" : `Move to ${this.roomName(n, set)}`), () => {
      for (const x of todo) { if (n === null) delete x.roomNo; else x.roomNo = n; }
      return true;
    });
    return todo.length;
  }

  // ---- DOOR SIDES (tasks/ROOMS_PLAN.md Step C; a design decision, 2026-11-27). A door you placed (a type in ChangeStore.doorTypes: GET /api/roomdoors, edit/roomdoors.js) or a Room Change box (`roomChange`) keeps
  // `roomSides: [front, back]`, each a room's number or 0 for Outside; FRONT is the door's own +z side. The build writes the game's doorway boxes from them
  // (oot/roomdoors.py). Left out while it sets nothing. An older level's door with only `roomNo` n reads as [n, n] (both sides its room) until a side is
  // picked; nothing is written for it until then. Undo, copy (a copy keeps its sides: index.js add), delete room (its sides go Outside: deleteRoom).
  _isDoorAdd(c) { return !!c && c.op === "add" && (c.roomChange === true || !!(ChangeStore.doorTypes && ChangeStore.doorTypes.has(String(c.type)))); }
  _sidesClean(set, s) {
    if (!Array.isArray(s) || s.length !== 2) return null;
    return s.map((v) => (v === null || v === undefined || v === 0 ? 0 : roomNoOk(v) && this._roomExists(set, v) ? v : 0));
  }
  // a door's two sides [front, back] (0: Outside); undefined when it is not a door of yours
  roomSidesOf(ref) {
    const c = this._addOf(normHash(ref));
    if (!this._isDoorAdd(c)) return undefined;
    const s = Array.isArray(c.roomSides) && c.roomSides.length === 2 ? c.roomSides : null;
    if (s) return s.map((v) => (roomNoOk(v) ? v : 0));
    return roomNoOk(c.roomNo) && c.roomChange !== true ? [c.roomNo, c.roomNo] : [0, 0];
  }
  // whether a door's sides are an older level's one room (no side picked yet)
  roomSidesOld(ref) { const c = this._addOf(normHash(ref)); return !!(this._isDoorAdd(c) && !Array.isArray(c.roomSides) && roomNoOk(c.roomNo) && c.roomChange !== true); }
  // set a door's two sides (numbers, 0 or null for Outside). One undo step. Returns true when it changed
  setRoomSides(ref, sides, opts = {}) {
    const c = this._addOf(normHash(ref));
    if (!this._isDoorAdd(c)) throw new Error("only a door or a Room Change box you placed has two sides");
    const s = Array.isArray(sides) && sides.length === 2 ? sides.map((v) => (v === null || v === undefined ? 0 : v)) : null;
    if (!s || !s.every((v) => v === 0 || this._roomExists(c.set, v))) throw new Error("each side is Outside or one of this map's rooms");
    // (both Outside: left out, unless an older level's roomNo would read as both sides: then kept, so it says Outside)
    const next = s[0] === 0 && s[1] === 0 && !roomNoOk(c.roomNo) ? null : s.slice();
    if (JSON.stringify(next) === JSON.stringify(Array.isArray(c.roomSides) ? c.roomSides : null)) return false;
    const name = (v) => (v ? this.roomName(v, c.set) : "Outside");
    return this._mutate(opts.label || `Sides: ${name(s[0])} | ${name(s[1])}`, () => {
      if (next) c.roomSides = next; else delete c.roomSides;
      return true;
    });
  }
  swapRoomSides(ref) { const s = this.roomSidesOf(ref); if (!s) return false; return this.setRoomSides(ref, [s[1], s[0]], { label: "Swap sides" }); }
  // (inside a _mutate) a new add's sides: spec.roomSides, else the defaults ChangeStore.doorSides(c, set, store) gives (edit/roomdoors.js: the side nearer the
  // camera is the active room, the other the room of your objects behind it, else Outside). Nothing written for Outside on both
  _giveSides(c, set, spec) {
    if (!this._isDoorAdd(c)) return;
    let s = spec && Array.isArray(spec.roomSides) ? this._sidesClean(set, spec.roomSides) : null;
    if (!s && typeof ChangeStore.doorSides === "function") { try { s = this._sidesClean(set, ChangeStore.doorSides(c, set, this)); } catch (e) { s = null; } }
    if (s && (s[0] || s[1])) c.roomSides = s; else delete c.roomSides;
  }
  // (inside a _mutate) every door side in room n of this map goes Outside
  _sidesOff(set, n) {
    const sets = this._roomSets(this.roomKey(set));
    for (const c of this.d.changes) {
      if (c.op !== "add" || !sets.has(c.set) || !Array.isArray(c.roomSides)) continue;
      c.roomSides = c.roomSides.map((v) => (v === n ? 0 : v));
      if (!c.roomSides[0] && !c.roomSides[1] && !roomNoOk(c.roomNo)) delete c.roomSides;
    }
  }

  // ---- characters (doc.characters; the characters code, oot/npc.py, owns the schema) -----------------------------------------------------
  upsertCharacter(spec) {
    if (!spec || !spec.id) throw new Error("a character needs an id");
    checkValue(spec, "character");
    return this._mutate("Character " + (spec.name || spec.id), () => {
      this.d.characters = this.d.characters || [];
      const i = this.d.characters.findIndex((c) => c.id === spec.id);
      const n = clone(spec);
      // (your room: a new person takes the active room, as anything placed; an edit that does not name roomNo keeps the room they have. roomNo null: Outside)
      if (!("roomNo" in spec)) { if (i >= 0) { if (roomNoOk(this.d.characters[i].roomNo)) n.roomNo = this.d.characters[i].roomNo; } else if (typeof spec.set === "string") this._giveRoom(n, spec.set); }
      else if (!roomNoOk(spec.roomNo) || !this._roomExists(spec.set || this.scope, spec.roomNo)) delete n.roomNo;
      if (i >= 0) this.d.characters[i] = n; else this.d.characters.push(n);
      if (this.d.version < 2) this.d.version = 2;
      return true;
    });
  }
  removeCharacter(id) {
    return this._mutate("Remove character", () => {
      const before = (this.d.characters || []).length;
      this.d.characters = (this.d.characters || []).filter((c) => c.id !== id);
      if (!this.d.characters.length) delete this.d.characters;
      return before !== (this.d.characters || []).length;
    });
  }
  newCharacterId() {
    const used = new Set((this.d.characters || []).map((c) => c.id));
    let n = 1;
    while (used.has("ch" + n)) n++;
    return "ch" + n;
  }

  // ---- reading ---------------------------------------------------------------------------------------------------

  // The object as it is now: the original with this mod's changes, a new object for "@<id>", null when deleted.
  // base: the original (default: original(set, hash)); for an added object, the placement it copies, if known.
  current(set, hash, base) {
    const h = normHash(hash);
    if (this.isDeleted(set, h)) return null;
    let o;
    if (h.startsWith("@")) {
      const a = this._addOf(h);
      if (!a || !this._in(a, set)) return null;
      const tpl = base || (a.from ? this.current(set, a.from) : null);
      const raw = tpl ? clone(tpl.raw || {}) : { Gyaml: a.type };
      for (const k of ["Hash", "SRTHash", "Name", "Links", "Translate", "Rotate", "Scale"]) delete raw[k];
      raw.Gyaml = a.type;
      if (a.dynamic) {
        const dyn = a.replace_dynamic ? {} : (raw.Dynamic || {});
        for (const [k, v] of Object.entries(a.dynamic)) { if (v === null) delete dyn[k]; else dyn[k] = plain(v); }
        if (Object.keys(dyn).length) raw.Dynamic = dyn; else delete raw.Dynamic;
      }
      if (a.name !== undefined) raw.Name = a.name;
      raw.Translate = a.translate;
      if (a.rotate) raw.Rotate = a.rotate;
      if (a.scale) raw.Scale = a.scale;
      o = {
        hash: h, added: true, type: a.type, file: a.file || (tpl && tpl.file) || "Dynamic",
        p: a.translate.slice(), r: (a.rotate || [0, 0, 0]).slice(), s: (a.scale || [1, 1, 1]).slice(),
        hasScale: !!a.scale, hasRotate: !!a.rotate, raw,
        links: (a.links || []).map((l) => ({ to: l.to, name: l.name || l.type || "Reference" })),
        cond: tpl ? clone(tpl.cond) : null, template: tpl ? tpl.hash : null,
        ...(a.camera ? { camera: clone(a.camera) } : {}),   // (a Camera piece: what it films)
        ...(a.spot === SPOT ? { spot: SPOT } : {}),   // (a Link Spot: where Teleport Link puts Link)
        ...(a.floorBox === true ? { floorBox: true } : {}),   // (a placed Trigger Box or wall: the build's floor marker; logicbox.js tells a Trigger Box by it)
        ...(a.cutBox === true ? { cutBox: true } : {}),   // (a placed Cut Box)
        ...(a.cutBox === true && cutShapeOf(a.cutShape) ? { cutShape: cutShapeOf(a.cutShape) } : {}),   // (its Wall Eraser shape)
        ...(a.cutBox === true && Array.isArray(a.cutSkip) && a.cutSkip.length ? { cutSkip: a.cutSkip.slice() } : {}),   // (its Cutting list's unticked pieces)
        ...(a.cutBox === true && a.cutGround === false ? { cutGround: false } : {}),
        ...(a.walkBox === true ? { walkBox: true } : {}),   // (a placed Walk Map Box)
        ...(a.roomChange === true ? { roomChange: true } : {}),   // (a placed Room Change box: DOOR SIDES)
        ...(a.oob === "safe" || a.oob === "kill" ? { oob: a.oob } : {}),   // (a placed Safe Box or Kill Box)
        ...(a.loadZone && typeof a.loadZone === "object" ? { loadZone: zoneOf(a.loadZone) } : {}),   // (a placed Load Zone: where it leads)
        ...(a.lightZone && typeof a.lightZone === "object" ? { lightZone: lookZoneOf(a.lightZone) } : {}),   // (a placed Light Zone: its look)
        ...(typeof a.solid === "boolean" ? { solid: a.solid } : {}),   // (Solid or not as set: the build bakes it or makes a solid copy; the Load meter counts by it)
        ...(a.editor && typeof a.editor.room === "string" ? { room: a.editor.room } : {}),   // (a Full Room's kit id, on its parts: the Load meter's rooms)
        ...(roomNoOk(a.roomNo) ? { roomNo: a.roomNo } : {}),   // (your room's number, newRoom: none is Outside)
      };
    } else {
      const b = base || this.original(set, h);
      if (!b) return b;
      o = clone(b);
      if (o.hasRotate === undefined) o.hasRotate = !!(o.raw && "Rotate" in o.raw);
    }
    for (const c of this.d.changes) {
      if (!this._in(c, set) || c.hash !== h) continue;
      if (c.op === "move") {
        if (c.translate) { o.p = c.translate.slice(); if (o.raw) o.raw.Translate = c.translate.slice(); }
        if (c.rotate) { o.r = c.rotate.slice(); o.hasRotate = true; if (o.raw) o.raw.Rotate = c.rotate.slice(); }
        if (c.scale) {
          const sv = typeof c.scale === "number" ? [c.scale, c.scale, c.scale] : c.scale.slice();
          o.s = sv; o.hasScale = true; if (o.raw) o.raw.Scale = sv;
        }
      } else if (c.op === "set") {
        o.raw = o.raw || {};
        const tgt = c.in === "" ? o.raw : (o.raw.Dynamic = o.raw.Dynamic || {});
        if (c.value === null) delete tgt[c.key]; else tgt[c.key] = plain(clone(c.value));
        if (c.in !== "" && !Object.keys(o.raw.Dynamic).length) delete o.raw.Dynamic;
        if (c.in === "" && c.key === "Presence") {
          const pr = c.value;
          o.cond = pr && typeof pr === "object" ? { flag: pr.FlagName || "", not: !!pr.IsNegation } : null;
        }
      } else if (c.op === "link") {
        o.links = (o.links || []).concat([{ to: c.to, name: c.name || c.type || "Reference" }]);
      } else if (c.op === "unlink") {
        o.links = (o.links || []).filter((l) => !(l.to === c.to && (c.name === undefined || l.name === c.name)));
      }
    }
    o.changed = this.d.changes.some((c) => this._in(c, set) && (c.hash === h || "@" + c.id === h));
    return o;
  }

  // The objects this mod adds to a set, as current() shows them.
  added(set) {
    return this.d.changes.filter((c) => c.op === "add" && this._in(c, set)).map((c) => this.current(set, "@" + c.id))
      .filter(Boolean);
  }
  // Hashes this mod deletes in a set.
  deleted(set) {
    return this.d.changes.filter((c) => c.op === "delete" && this._in(c, set)).map((c) => c.hash);
  }

  // The changes that touch one object, field by field, for the inspector's amber marks:
  // [{id, op, key, was, now, text}] (key: "translate" / "rotate" / "scale" for moves, the key for sets)
  of(hash, opts = {}) {
    const set = this._set(opts), h = normHash(hash);
    const o = this._orig(set, h);
    const out = [];
    for (const c of this.d.changes) {
      if (!this._in(c, set)) continue;
      if (c.op === "add" && "@" + c.id === h) { out.push({ id: c.id, op: "add", key: null, was: null, now: c.type, text: this.text(c) }); continue; }
      if (c.hash !== h) continue;
      if (c.op === "move") {
        for (const [k, ok] of [["translate", "p"], ["rotate", "r"], ["scale", "s"]]) {
          if (c[k] !== undefined) out.push({ id: c.id, op: "move", key: k, was: o ? o[ok] : undefined, now: c[k], text: this.text(c) });
        }
      } else if (c.op === "set") {
        const was = o ? (c.in === "" ? (o.raw || {})[c.key] : ((o.raw || {}).Dynamic || {})[c.key]) : undefined;
        out.push({ id: c.id, op: "set", key: c.key, in: c.in === "" ? "" : "Dynamic", was, now: c.value, text: this.text(c) });
      } else if (c.op === "text") {
        out.push({ id: c.id, op: "text", key: "text", was: null, now: c.text, text: this.text(c) });
      } else {
        out.push({ id: c.id, op: c.op, key: null, was: null, now: c.to || null, text: this.text(c) });
      }
    }
    return out;
  }

  // A change in plain words, for the ledger.
  text(c) {
    const o = c.hash && !c.hash.startsWith("@") ? this.original(c.set, c.hash) : null;
    const what = o ? o.label || o.type : c.hash && c.hash.startsWith("@") ? (this._addOf(c.hash) || {}).type || "new object" : "";
    switch (c.op) {
      case "move": {
        const parts = [];
        if (c.translate) parts.push(o ? `Moved ${fmt(Math.hypot(...c.translate.map((x, i) => x - o.p[i])))} m` : "Moved");
        if (c.rotate) parts.push(o ? `rotated ${fmt(rotationAngle(c.rotate, o.r), 0)}°` : "rotated");
        if (c.scale) {
          const sv = typeof c.scale === "number" ? [c.scale, c.scale, c.scale] : c.scale;
          parts.push(sv.every((x) => near(x, sv[0])) ? `scaled ×${fmt(sv[0], 2)}` : `scaled ${sv.map((x) => fmt(x, 2)).join(" × ")}`);
        }
        const t = parts.join(", ");
        return t.charAt(0).toUpperCase() + t.slice(1);
      }
      case "set": {
        const name = this.keyWords[c.key] || c.key;
        const was = o ? (c.in === "" ? (o.raw || {})[c.key] : ((o.raw || {}).Dynamic || {})[c.key]) : undefined;
        if (c.value === null) return `${name}: removed (was ${show(was)})`;
        return o ? `${name}: ${show(was)} → ${show(c.value)}` : `${name} = ${show(c.value)}`;
      }
      case "add": {
        let t = `Added ${(this.addLabel && this.addLabel(c)) || c.type}`;   // (index.js: the plain name and what it gives)
        const parts = this.partsOf(c);
        if (parts.length) t += ` (${parts.length + 1} parts)`;
        if (c.from) {
          const src = c.from.startsWith("@") ? this.current(c.set, c.from) : this.original(c.set, c.from);
          t += ` (copy of ${src ? src.label || src.type : c.from})`;
          if (src && src.cond && src.cond.flag) t += `, keeps its condition ${src.cond.not ? "not " : ""}${src.cond.flag}`;
        }
        return t;
      }
      case "delete": return `Deleted ${what}` + (c.editor && c.editor.dropped ? ` (and ${c.editor.dropped.length} earlier edits to it)` : "");
      case "text": {
        const first = String(c.text || "").split("\n").find((l) => l.trim()) || "";
        const pages = String(c.text || "").split(/\n[ \t]*\n+/).filter((p) => p.trim()).length;
        return `Sign text: “${first.length > 40 ? first.slice(0, 39) + "…" : first}”` + (pages > 1 ? ` (${pages} pages)` : "");
      }
      case "link": return `Linked ${what} → ${c.to}` + (c.name ? ` (${c.name})` : "");
      case "unlink": return `Unlinked ${what} → ${c.to}` + (c.name ? ` (${c.name})` : "");
      case "trigger": {
        const nameOf = (x) => {
          if (typeof x !== "string") return "?";
          if (x.startsWith("@")) { const a = this._addOf(x); return a ? (this.addLabel && this.addLabel(a)) || a.type : "new object"; }
          const t = this.original(c.set, x);
          return t ? t.label || t.type : x;
        };
        const on = c.when.on || [], n = on.length;
        const who = countNames(on.map(nameOf), { last: " and ", many: c.when.kind === "enemies" ? "enemies" : "objects" });
        // (a When with no object, in words: a talk, a flag, Link's state)
        const free = c.when.kind === "talk" ? `${this._whoLabel(c.when.who)}'s talk ends` : c.when.kind === "flag" ? `the flag ${c.when.flag} is ${c.when.not ? "not set" : "set"}`
          : c.when.kind === "check" ? checkSay(c.when.flag, c.when.not).replace(/^It /, "it ") : null;
        if (c.then.kind === "cutscene" && c.then.studio) {      // (a studio cutscene: its name and its start)
          const nm = String(c.then.studio.name || "Cutscene"), sh = (c.then.studio.shots || []).length;
          const start = c.when.kind === "load" ? "as Link enters the area" : free ? `when ${free}` : `when ${who} ${n > 1 ? "are" : "is"} ${{ switch: "pressed", torch: "lit", enemies: "defeated", chest: "opened", near: "entered" }[c.when.kind] || "done"}`;
          return `Cutscene "${nm}" (${sh} shot${sh === 1 ? "" : "s"}) ${start}`;
        }
        if (c.then.kind === "cutscene") {
          const st = c.then.steps || [], shots = st.filter((x) => "look" in x).length;
          if (c.when.kind === "load" || free) return `A cutscene (${shots} shot${shots === 1 ? "" : "s"}, ${st.length} step${st.length === 1 ? "" : "s"}) ${free ? `when ${free}` : "as Link enters the area"}`;
          return `A cutscene (${shots} shot${shots === 1 ? "" : "s"}, ${st.length} step${st.length === 1 ? "" : "s"}) when ${who} ${n > 1 ? "are" : "is"} ${{ switch: "pressed", torch: "lit", enemies: "defeated", chest: "opened", near: "entered" }[c.when.kind] || "done"}`;
        }
        const verb = { switch: n > 1 ? "are pressed" : "is pressed", torch: n > 1 ? "are lit" : "is lit", enemies: n > 1 ? "are defeated" : "is defeated", chest: n > 1 ? "are opened" : "is opened" }[c.when.kind]
          || (/^foe_/.test(c.when.kind) ? foeDid(c.when.kind, c.when.flag) : "is done");
        if (ORDER_SET.has(c.then.kind)) {      // (an enemy is told: "The Stalfos takes 3 damage when the switch is pressed")
          const tgt = nameOf(c.then.target), told = `${tgt} ${c.then.kind === CHANNEL_THEN ? channelSay(c.then.amount) : orderSay(c.then.kind, c.then.amount)}`;
          return c.when.kind === "load" ? `${told} as Link enters the area` : free ? `${told} when ${free}` : `${told} when ${who} ${verb}`;
        }
        const what = { chest_appear: c.then.how === "magic" ? "Appears by magic" : c.then.how === "drop" ? "Drops in" : "Appears", gate_open: "Opens", platform_start: "Starts moving", door_unlock: "Unlocks", enemy_appear: "Appears" }[c.then.kind] || "Starts";
        const any = n > 1 && c.when.needs === "any", undo = c.then.stays === "resets" || c.then.latch === "resets" ? " (resets if turned off)" : "";
        if (c.when.kind === "load") return `${TRIGGER_LABEL[c.then.kind] || what} when Link enters the area`;
        if (free) return `${TRIGGER_LABEL[c.then.kind] || what} when ${free}`;
        return n ? `${what} when ${any ? `any one of ${who}` : who} ${any ? verb.replace(/^are /, "is ") : verb}${undo}` : `${what}: waiting for nothing`;
      }
      case "condition": {
        const nameOf = (x) => {
          if (typeof x !== "string") return "?";
          if (x.startsWith("@")) { const a = this._addOf(x); return a ? (this.addLabel && this.addLabel(a)) || a.type : "new object"; }
          const t = this.original(c.set, x);
          return t ? t.label || t.type : x;
        };
        if (c.gate !== undefined) return (c.on || []).length ? `Opens when ${c.on.map(nameOf).join(" and ")} is done` : "A gate that stays shut";
        return (c.on || []).length ? `Appears${c.style === "materialize" ? " by magic" : ""} when ${c.on.map(nameOf).join(" and ")} is done` : "An ordinary chest";
      }
      case "lock": return "Locked: opens with a small key";
      case "tune": {
        const v = c.values || {}, out = [];
        if (v.behaviour) out.push(v.behaviour === "patrol" ? "Patrols" : "Guards");
        if (v.range !== undefined) out.push(`range ${v.range} m`);
        for (const [k, w] of [["hp", "HP"], ["size", "size"], ["speed", "speed"], ["damage", "damage"]]) if (v[k] !== undefined) out.push(`${w} ${v[k]}`);
        for (const [k, x] of Object.entries(v.options || {})) out.push(`${k}: ${x}`);
        if (v.appear) out.push(v.appear === "plain" ? "just appears" : "own entry animation");
        if (c.remember) out.push(c.remember === "back" ? "comes back every visit" : "stays gone");
        if (c.light) out.push(`${c.light} light`);
        return `Settings: ${out.join(", ") || "game defaults"}`;
      }
      case "rail": {
        // (plain words, MAKER 13: no metres or seconds; the exact numbers stay in the document)
        const sp = typeof c.speed === "number" ? "custom speed" : c.speed || "normal";
        const w = Array.isArray(c.wait) ? Math.max(...c.wait) : c.wait || 0;
        const pause = !w ? "" : w <= 60 ? ", short pause" : w <= 180 ? ", long pause" : ", very long pause";
        return `Moves along a path (${c.closed ? "loop" : "back and forth"}, ${sp}${pause})`;
      }
      case "orbit": return `Circles round a point (${c.reverse ? "anticlockwise" : "clockwise"}${typeof c.speed === "number" ? ", own speed" : ""})`;
      default: return c.op;
    }
  }

  // merged pieces: the parts of an anchor add (adds of its group, not itself); is this add a part (not the anchor)?
  partsOf(add) {
    if (!add || add.op !== "add" || !add.editor || add.editor.group !== "@" + add.id) return [];
    return this.d.changes.filter((x) => x !== add && x.op === "add" && x.set === add.set && x.editor && x.editor.group === "@" + add.id);
  }
  isPart(c) { return !!(c && c.op === "add" && c.editor && c.editor.group && c.editor.group !== "@" + c.id); }
  // Break apart (MAKER 17): an anchor ("@id") and its parts become plain adds (no `editor.group`), one undo step;
  // how many pieces were set free (0: not a piece of several)
  ungroup(hash) {
    const a = this._addOf(normHash(hash)), parts = this.partsOf(a);
    if (!a || !parts.length) return 0;
    return this._mutate("Break apart", () => {
      // (a Full Room's model: a plain piece after, turned about its own origin; its kept middle goes, editor.pivot)
      for (const c of [a, ...parts]) { delete c.editor.group; delete c.editor.pivot; delete c.editor.room; if (!Object.keys(c.editor).length) delete c.editor; }
      return parts.length + 1;
    });
  }

  // The ledger: changes grouped by set, in order of first appearance.
  // [{set, area, layout, changes: [{id, op, hash, sign: "~" | "+" | "-", text}]}]
  list() {
    const groups = new Map();
    for (const c of this.d.changes) {
      if (this.isPart(c)) continue;   // (a merged piece's part: its anchor's row says "(3 parts)")
      if (!groups.has(c.set)) {
        const [area, layout] = String(c.set).includes("/") ? String(c.set).split("/") : ["", String(c.set)];
        groups.set(c.set, { set: c.set, area, layout, changes: [] });
      }
      groups.get(c.set).changes.push({
        id: c.id, op: c.op, hash: c.op === "add" ? "@" + c.id : c.op === "condition" ? c.chest || c.gate : c.op === "trigger" ? c.then.target || c.when.on[0] || null : c.hash,
        sign: c.op === "add" ? "+" : c.op === "delete" ? "-" : "~", text: this.text(c),
      });
    }
    return [...groups.values()];
  }
}

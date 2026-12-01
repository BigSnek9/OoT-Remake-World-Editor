// THE LOAD METER (tasks/ROOMS_PLAN.md Step A): one small readout in the top bar, "Load 446 / 780", saying how heavy the open map is against what the
// game itself ever has, so nobody builds into the freeze once hit in testing (891 full objects near one spot) and each knows what to thin out.
//
// THE NUMBER (its rule and the proof against the game: oot/actorcount.py, tests/test_loadmeter.py): the most FULL objects near one spot of the map as
// the build makes it. A full object is a placement the game makes an actor of (ActorInfo: neither IsNotTurnToActor nor UsePreActorRenderer; scenery drawn
// by a stand-in, a room's shell, a Solid piece baked into the collision are not); "near" is within its own type's LoadRadius (across the ground, in 3D for
// the 63 EuclideanXYZ types). In a dungeon that is the whole map (the Fire Temple 780 of 780); Hyrule Field holds 942 but at most 488 near one spot. The
// ceiling is 780, the most the game itself has (the Fire Temple): NOT a known limit (the cap is not read; the freeze at 891 is one sighting), and the card
// says so. Amber from 80 %, red past it.
//
// WHERE IT COMES FROM: POST /api/load (oot/routes_load.py) ONCE when a map opens or a level loads: the build's own answer (the same build the checks make,
// shared). After that this keeps it up to date ITSELF, one row per change (on one change, only the row that changed is updated): the scene's
// "objects:changed" names each object added, removed, moved or changed (undo, redo and a level reloaded come the same way, edit/index.js sync); its row is
// worked out again (`classify`) and put in or taken out of a LoadIndex, which keeps, for every full object, how many others reach its spot: an add or a
// removal is one pass over the full objects' typed arrays (about 1,000 in the game's biggest map), never a scan of the map's objects. Logic groups come with
// the checks (POST /api/validate, edit/check.js), which build the level after each edit anyway.
//   installLoadMeter(editor, changes, store, {host}) → {index, state(), note(), refresh(), dispose()}
//   LoadIndex, classifyAdd, rotOf: pure, for the tests (edit/tests/loadmeter.test.js)
import { h } from "./dom.js";
import { helpMark } from "../tips.js";
import { openMenu, closeMenu } from "../ui.js";

export const AMBER = 0.8;      // (the share of the ceiling where the meter turns amber)
const MARGIN = 1.0;            // (metres past a placed room's box that count as in it: oot/actorcount.py ROOM_MARGIN)
const WIRE_OPS = new Set(["trigger", "condition", "link", "rail", "orbit", "lock"]);      // (changes that name an object a wire or a group then holds: oot/stillbake.py _referenced)
const OUTSIDE = "Outside rooms";
const SOLID_KIND = 6;          // (KINDS' "solid": oot/actorcount.py)
const PEOPLE_KIND = 7;
const fmt = (n) => Number(n).toLocaleString("en-US");

// ---- the rotation the game and the editor turn a piece by: X first, then Y, then Z (oot/cut.py rot; the viewer's Euler "ZYX") -------------------------
export function rotOf(r = [0, 0, 0]) {
  const [cx, cy, cz] = r.map(Math.cos), [sx, sy, sz] = r.map(Math.sin);
  // Rz Ry Rx, row by row
  return [[cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
    [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
    [-sy, cy * sx, cy * cx]];
}
const mul = (A, B) => A.map((row) => [0, 1, 2].map((c) => row[0] * B[0][c] + row[1] * B[1][c] + row[2] * B[2][c]));
const tr = (A) => [0, 1, 2].map((c) => [A[0][c], A[1][c], A[2][c]]);
const app = (A, v) => [0, 1, 2].map((r) => A[r][0] * v[0] + A[r][1] * v[1] + A[r][2] * v[2]);

// ---- the index: full objects and how many reach each one's spot ---------------------------------------------------------------------------------------
// row: {x, y, z, r (LoadRadius, Infinity: near everywhere), d3, cr (CalcRadius, Infinity), c3, kind}
export class LoadIndex {
  constructor(cap = 256) { this.slot = new Map(); this.free = []; this.hi = 0; this.rooms = []; this._peak = null; this._grow(cap); }
  _grow(cap) {
    const old = this.X ? this : null;
    const f64 = (k) => { const a = new Float64Array(cap); if (old) a.set(old[k].subarray(0, this.hi)); return a; };
    const u8 = (k) => { const a = new Uint8Array(cap); if (old) a.set(old[k].subarray(0, this.hi)); return a; };
    this.X = f64("X"); this.Y = f64("Y"); this.Z = f64("Z"); this.R2 = f64("R2"); this.C2 = f64("C2");
    this.D3 = u8("D3"); this.C3 = u8("C3"); this.K = u8("K"); this.L = u8("L");
    const rm = new Int16Array(cap); rm.fill(-1); if (old) rm.set(old.RM.subarray(0, this.hi)); this.RM = rm;
    const n = new Int32Array(cap); if (old) n.set(old.N.subarray(0, this.hi)); this.N = n;
    const keys = new Array(cap); if (old) for (let i = 0; i < this.hi; i++) keys[i] = old.KEY[i]; this.KEY = keys;
    this.cap = cap;
  }
  get size() { return this.slot.size; }
  has(key) { return this.slot.has(key); }
  // does row j's radius reach row i's spot
  _reach(j, i) {
    const dx = this.X[j] - this.X[i], dz = this.Z[j] - this.Z[i];
    let d2 = dx * dx + dz * dz;
    if (this.D3[j]) { const dy = this.Y[j] - this.Y[i]; d2 += dy * dy; }
    return d2 <= this.R2[j];
  }
  _same(k, row) {
    return this.X[k] === row.x && this.Y[k] === row.y && this.Z[k] === row.z && this.R2[k] === row.r * row.r && this.D3[k] === (row.d3 ? 1 : 0) &&
      this.C2[k] === row.cr * row.cr && this.C3[k] === (row.c3 ? 1 : 0) && this.K[k] === row.kind;
  }
  // put a row in (or move it): false when it was there as it is
  put(key, row) {
    const was = this.slot.get(key);
    if (was !== undefined) { if (this._same(was, row)) return false; this._out(was); this.slot.delete(key); this.free.push(was); }
    let k = this.free.length ? this.free.pop() : this.hi++;
    if (k >= this.cap) this._grow(this.cap * 2);
    this.X[k] = row.x; this.Y[k] = row.y; this.Z[k] = row.z; this.R2[k] = row.r * row.r; this.D3[k] = row.d3 ? 1 : 0;
    this.C2[k] = row.cr * row.cr; this.C3[k] = row.c3 ? 1 : 0; this.K[k] = row.kind; this.KEY[k] = key; this.L[k] = 1;
    this.RM[k] = this.roomAt(row.x, row.y, row.z);
    let n = 1;      // (itself)
    const L = this.L;
    for (let i = 0; i < this.hi; i++) {
      if (!L[i] || i === k) continue;
      if (this._reach(k, i)) this.N[i]++;
      if (this._reach(i, k)) n++;
    }
    this.N[k] = n;
    this.slot.set(key, k);
    this._peak = null;
    return true;
  }
  remove(key) {
    const k = this.slot.get(key);
    if (k === undefined) return false;
    this._out(k);
    this.slot.delete(key);
    this.free.push(k);
    this._peak = null;
    return true;
  }
  _out(k) {
    const L = this.L;
    L[k] = 0;
    for (let i = 0; i < this.hi; i++) if (L[i] && this._reach(k, i)) this.N[i]--;
    this.KEY[k] = undefined;
  }
  clear() { this.slot.clear(); this.free = []; this.hi = 0; this.L.fill(0); this._peak = null; }
  // the most near one spot, and that spot's row (-1 for none)
  peak() {
    if (this._peak) return this._peak;
    let best = 0, at = -1;
    for (let i = 0; i < this.hi; i++) if (this.L[i] && this.N[i] > best) { best = this.N[i]; at = i; }
    return (this._peak = { near: best, at });
  }
  // what is near the busiest spot: {kinds: count per kind index, rooms: count per room index (-1: outside)}
  breakdown(at = this.peak().at) {
    const kinds = new Map(), rooms = new Map();
    if (at < 0) return { kinds, rooms };
    for (let j = 0; j < this.hi; j++) {
      if (!this.L[j] || !this._reach(j, at)) continue;
      kinds.set(this.K[j], (kinds.get(this.K[j]) || 0) + 1);
      rooms.set(this.RM[j], (rooms.get(this.RM[j]) || 0) + 1);
    }
    return { kinds, rooms };
  }
  // full objects within their own CalcRadius of a point: "thinking at once" there
  thinkingAt(x, y, z) {
    let n = 0;
    for (let j = 0; j < this.hi; j++) {
      if (!this.L[j]) continue;
      const dx = this.X[j] - x, dz = this.Z[j] - z;
      let d2 = dx * dx + dz * dz;
      if (this.C3[j]) { const dy = this.Y[j] - y; d2 += dy * dy; }
      if (d2 <= this.C2[j]) n++;
    }
    return n;
  }
  spotOf(at = this.peak().at) { return at < 0 ? null : [this.X[at], this.Y[at], this.Z[at]]; }
  // ---- rooms: [{label, area, M (3 x 3), T, box: [lo, hi]}]; a row is in the smallest room whose box (MARGIN more) holds it
  setRooms(rooms) {
    this.rooms = rooms.map((r) => ({ ...r, vol: (r.box[1][0] - r.box[0][0]) * (r.box[1][1] - r.box[0][1]) * (r.box[1][2] - r.box[0][2]) }));
    for (let i = 0; i < this.hi; i++) if (this.L[i]) this.RM[i] = this.roomAt(this.X[i], this.Y[i], this.Z[i]);
  }
  roomAt(x, y, z) {
    let best = -1, vol = Infinity;
    for (let i = 0; i < this.rooms.length; i++) {
      const r = this.rooms[i];
      if (!r || r.off) continue;
      const d0 = x - r.T[0], d1 = y - r.T[1], d2 = z - r.T[2], M = r.M;
      let inside = true;
      for (let c = 0; c < 3 && inside; c++) {      // (M^T (p - T))
        const L = M[0][c] * d0 + M[1][c] * d1 + M[2][c] * d2;
        if (L < r.box[0][c] - MARGIN || L > r.box[1][c] + MARGIN) inside = false;
      }
      if (inside && r.vol < vol) { best = i; vol = r.vol; }
    }
    return best;
  }
}

// ---- an object the level adds, as the build places it (oot/build.py add, oot/solid.py wanted / finish, oot/stillbake.py place, oot/water.py) ------------
//   info: the type's [full, LoadRadius|-1, 3D, CalcRadius|-1, 3D, kind, flags] (flags 1 solid by default, 2 made a solid copy at the end, 4 a solid one
//   is baked into the collision, 8 a Water piece). named: a wire or a group holds it. → {type, info, kind} of what the game will run, or null: no actor
export function classifyAdd(o, info, named) {
  if (!o || !info) return null;
  if (o.cutBox || o.walkBox || o.oob === "safe" || o.roomChange) return null;      // (never placed: a Cut Box, a Walk Map Box, a Safe Box, a Room Change box (its two doorway boxes stand in for it))
  const f = info[6] | 0;
  const wanted = o.solid === true || (o.solid !== false && (f & 1));
  if (wanted || (f & 2)) {
    const raw = o.raw || {};
    const group = raw.Phive && raw.Phive.Placement && raw.Phive.Placement.GroupGUID !== undefined;
    const held = named || (o.links && o.links.length) || raw.Presence || group;
    if ((f & 4) && !held) return null;      // (baked as the game's own still scenery: its stand-in, never an actor)
    return { type: o.type + "_MkS", info, kind: SOLID_KIND };      // (its solid copy: an actor, with its base's ranges)
  }
  if ((f & 8) && !o.template) return { type: o.type + "_MkW", info, kind: info[5] };      // (a Water piece: a copy of the game's plane, an actor)
  return info[0] ? { type: o.type, info, kind: info[5] } : null;
}

const rowOf = (p, info, kind) => ({ x: +p[0], y: +p[1], z: +p[2], r: info[1] < 0 ? Infinity : info[1], d3: !!info[2], cr: info[3] < 0 ? Infinity : info[3], c3: !!info[4], kind });
const PERSON = [1, -1, 0, -1, 0, PEOPLE_KIND, 0];      // (a person of the level: a type the build makes, not in the table: full and near everywhere)
const sameV = (a, b, tol = 1e-5) => !!a && !!b && a.length === b.length && a.every((v, i) => Math.abs(v - b[i]) <= tol);

// ---- the meter ----------------------------------------------------------------------------------------------------------------------------------------
export function installLoadMeter(editor, changes, store, opts = {}) {
  const index = new LoadIndex();
  const api = editor.api;
  let data = null, seq = 0, state = "none", logic = null, err = null;
  const types = new Map();       // type -> info (the server's)
  const flagged = new Set();     // types whose solid flags are known
  const asking = new Set();      // types asked for now
  const movedAsk = new Map();    // game hash -> {own, copy} (null while it is asked)
  const rowsOf = new Map();      // scene hash -> the server's row for an object the editor shows {ti, p}
  const owned = new Map();       // owner hash -> [extra key]
  const extras = new Map();      // extra key -> {owner, type, p}
  const goneAtOpen = new Set();  // game hashes the level had taken out when the map opened (a delete): brought back, as the game has them
  const openSig = new Map();    // added hash -> its type and held state when the map opened: the build's word holds while they hold
  const candidates = new Set();  // added hashes whose row hangs on whether a wire holds them
  let named = null;              // Set of scene hashes a wire or group holds (null: work it out again)
  const roomsAt = [];            // [{label, area, anchor, M, T, box, p0, r0, M0, T0, off}]
  const newRooms = new Map();    // room id -> Promise of the kit room
  const setKey = () => (editor.state && editor.state.area && editor.state.set ? `${editor.state.area}/${editor.state.set}` : null);

  // ---- who a wire holds (one pass over the level's changes; only while an added Solid piece's row hangs on it)
  function heldSet() {
    if (named) return named;
    const ids = new Map();
    for (const c of store.changes) if (c.op === "add") ids.set("@" + c.id, c.hash || (changes.sceneHash ? changes.sceneHash("@" + c.id) : null));
    const out = new Set();
    const take = (v) => { if (typeof v !== "string") return; if (v.startsWith("@")) { const s = ids.get(v.split(/[:#]/)[0]); if (s) out.add(s); } else if (/^0x[0-9a-f]+$/i.test(v)) out.add(v.toLowerCase()); };
    const walk = (v) => { if (typeof v === "string") take(v); else if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === "object") for (const x of Object.values(v)) walk(x); };
    for (const c of store.changes) {
      if (WIRE_OPS.has(c.op)) { for (const [k, v] of Object.entries(c)) if (k !== "id" && k !== "set" && k !== "op") walk(v); }
      else if (c.op === "add") { if (c.links) for (const l of c.links) take(l.to); if (c.camera) take(c.camera.for); }
    }
    return (named = out);
  }
  const isHeld = (hash) => heldSet().has(hash);

  // ---- type info, asked for once per type (a batch per turn of the page's loop)
  let batch = null;
  function needType(t) {
    if (asking.has(t)) return;
    asking.add(t);
    if (!batch) batch = Promise.resolve().then(() => {
      const list = [...asking].filter((x) => !flagged.has(x));
      batch = null;
      if (!list.length) return;
      api.post("/api/load/types", { types: list }).then((r) => {
        for (const [t2, info] of Object.entries(r || {})) { types.set(t2, info); flagged.add(t2); asking.delete(t2); }
        const mine = new Set(list);
        for (const o of editor.objects.all()) if (mine.has(o.type)) update(o.hash);
        render();
      }, (e) => { for (const t2 of list) asking.delete(t2); console.warn("load meter: types", e); });
    });
  }

  // ---- one object's row: [key, row] pairs it gives (an object, and a moved game piece's own solid copy)
  function classify(hash, o) {
    if (!o) return null;
    if (o.character) return rowOf(o.p, PERSON, PEOPLE_KIND);
    if (o.added || o.storeHash) {
      const sig = openSig.get(hash);
      const held = (f) => { candidates.add(hash); return isHeld(hash) || f; };
      if (sig && sig.type === o.type && (!sig.cand || sig.held === isHeld(hash))) {      // (as the build placed it when the map opened)
        const r = rowsOf.get(hash);
        return r ? rowOf(o.p, data.types[r.ti], data.types[r.ti][5]) : null;
      }
      const info = types.get(o.type);
      if (!info || !flagged.has(o.type)) { needType(o.type); return null; }
      const c = classifyAdd(o, info, (info[6] & 5) ? held(false) : false);
      return c ? rowOf(o.p, c.info, c.kind) : null;
    }
    // a game piece: as built while its move is as it was when the map opened; else as the game has it, or moved, as the build will make it
    const orig = editor.objects.original(hash);
    const moved = !!orig && !(sameV(o.p, orig.p) && sameV(o.r, orig.r) && sameV(o.s, orig.s));
    const atOpen = !!(data.moved && data.moved[hash]);
    let ti = null;
    if (moved === atOpen && !goneAtOpen.has(hash)) { const r = rowsOf.get(hash); ti = r ? r.ti : null; }
    else if (!moved) ti = data.vanilla[hash] !== undefined ? data.vanilla[hash] : null;
    else {
      const v = movedAsk.get(hash);
      if (v === undefined) { askMoved(hash, o.p); ti = data.vanilla[hash] !== undefined ? data.vanilla[hash] : null; }
      else if (v && v.own) return rowOf(o.p, types.get(v.own), types.get(v.own)[5]);
      else return null;
    }
    return ti === null ? null : rowOf(o.p, data.types[ti], data.types[ti][5]);
  }
  function askMoved(hash, p) {
    movedAsk.set(hash, null);
    const [area, set] = (setKey() || "/").split("/");
    const my = seq;
    api.post("/api/load/moved", { area, set, hash, at: p }).then((r) => {
      if (my !== seq) return;
      for (const [t, info] of Object.entries(r.types || {})) types.set(t, info);
      movedAsk.set(hash, { own: r.own, copy: r.copy });
      update(hash);
      render();
    }, (e) => { movedAsk.delete(hash); console.warn("load meter: moved", e); });
  }
  // a moved game piece's copy of its own (oot/build.py: the piece stays, shrunk, its solid copy stands where it is now): kept as an extra of the piece
  function copyOf(hash, o) {
    if (!o || o.added || o.character) return null;
    const orig = editor.objects.original(hash);
    const moved = !!orig && !(sameV(o.p, orig.p) && sameV(o.r, orig.r) && sameV(o.s, orig.s));
    if (!moved) return null;
    if (data.moved && data.moved[hash]) { const ti = data.moved[hash][1]; return ti === null || ti === undefined ? null : rowOf(o.p, data.types[ti], data.types[ti][5]); }
    const v = movedAsk.get(hash);
    return v && v.copy ? rowOf(o.p, types.get(v.copy), types.get(v.copy)[5]) : null;
  }

  // ---- one object again: its row, its copy's, and the helpers the build gave it
  function update(hash) {
    if (!data) return;
    const o = editor.objects.get(hash);
    const row = classify(hash, o);
    if (row) index.put(hash, row); else index.remove(hash);
    const cp = data.moved && (data.moved[hash] || movedAsk.has(hash)) ? copyOf(hash, o) : null;
    if (cp) index.put("copy:" + hash, cp); else index.remove("copy:" + hash);
    const ex = owned.get(hash);
    if (ex) for (const k of ex) {
      const e = extras.get(k);
      const on = !!o && !(data.moved && data.moved[hash]);      // (a moved game piece's copy is "copy:" above; these are an object's helpers: a door's bars)
      if (on) index.put(k, rowOf(e.p, data.types[e.ti], data.types[e.ti][5])); else index.remove(k);
    }
    roomMoved(hash, o);
  }

  // ---- rooms: the placed Full Rooms the build found (data.roomBoxes); one placed since (its kit id, editor.room) from its kit room
  function roomMoved(hash, o) {
    let hit = false;
    for (const r of roomsAt) {
      if (r.anchor !== hash) continue;
      hit = true;
      if (!o) { r.off = true; continue; }
      const D = mul(rotOf(o.r), tr(rotOf(r.r0)));
      r.off = false;
      r.M = mul(D, r.M0);
      const t = app(D, [r.T0[0] - r.p0[0], r.T0[1] - r.p0[1], r.T0[2] - r.p0[2]]);
      r.T = [o.p[0] + t[0], o.p[1] + t[1], o.p[2] + t[2]];
    }
    if (!hit && o && o.room && o.added) placeNewRoom(hash, o);
    else if (!hit) return;
    index.setRooms(roomsAt);
  }
  function placeNewRoom(hash, o) {
    let p = newRooms.get(o.room);
    if (!p) { p = api.get(`/api/load/room?id=${encodeURIComponent(o.room)}`); newRooms.set(o.room, p); p.catch(() => newRooms.delete(o.room)); }
    const my = seq;
    p.then((k) => {
      if (my !== seq || roomsAt.some((r) => r.anchor === hash)) return;
      const cur = editor.objects.get(hash);
      if (!cur) return;
      const M0 = mul(rotOf(cur.r), tr(rotOf(k.anchor.rotate)));
      const ap = app(M0, k.anchor.p);
      const T0 = [cur.p[0] - ap[0], cur.p[1] - ap[1], cur.p[2] - ap[2]];
      roomsAt.push({ label: k.label, area: k.area, anchor: hash, M: M0, T: T0, box: k.box, M0, T0, p0: cur.p.slice(), r0: cur.r.slice(), off: false });
      nameCopies();
      index.setRooms(roomsAt);
      render();
    }, () => {});
  }
  function nameCopies() {
    const n = new Map();
    for (const r of roomsAt) { const k = r.base + "|" + r.area; n.set(k, (n.get(k) || 0) + 1); r.label = n.get(k) === 1 ? r.base : `${r.base} (${n.get(k)})`; }
  }

  // ---- the server's answer: the whole index once
  function rebuild() {
    index.clear();
    rowsOf.clear(); owned.clear(); extras.clear(); openSig.clear(); candidates.clear(); roomsAt.length = 0; named = null;
    if (!data) { index.setRooms([]); return; }
    const own = new Set(data.addTypes || []);
    data.typeNames.forEach((t, i) => { if (own.has(t) || !flagged.has(t)) types.set(t, data.types[i]); });
    for (const t of own) flagged.add(t);
    goneAtOpen.clear();
    for (const hh of Object.keys(data.vanilla || {})) if (!editor.objects.get(hh)) goneAtOpen.add(hh);
    for (const [hh, ti, x, y, z, owner] of data.rows) {
      if (typeof hh === "string" && hh.startsWith("char:")) continue;
      if (owner === null) rowsOf.set(hh, { ti, p: [x, y, z] });
      else {
        const key = "x:" + hh;
        extras.set(key, { owner, ti, p: [x, y, z] });
        if (owner && !(data.moved && data.moved[owner])) { if (!owned.has(owner)) owned.set(owner, []); owned.get(owner).push(key); }
      }
    }
    for (const r of data.roomBoxes || []) {
      const a = r.anchor ? editor.objects.get(r.anchor) : null;
      roomsAt.push({ base: r.label.replace(/ \(\d+\)$/, ""), label: r.label, area: r.area, anchor: r.anchor, M: r.M, T: r.T, box: r.box, M0: r.M, T0: r.T,
        p0: a ? a.p.slice() : [0, 0, 0], r0: a ? a.r.slice() : [0, 0, 0], off: false });
    }
    index.setRooms(roomsAt);
    const added = new Set(data.added || []);
    for (const o of editor.objects.all()) {
      if (added.has(o.hash)) {
        const info = types.get(o.type);
        const cand = !!info && !!(info[6] & 5);
        openSig.set(o.hash, { type: o.type, cand, held: cand ? isHeld(o.hash) : false });
        if (cand) candidates.add(o.hash);
      }
      const row = classify(o.hash, o);
      if (row) index.put(o.hash, row);
      if (data.moved && data.moved[o.hash]) { const cp = copyOf(o.hash, o); if (cp) index.put("copy:" + o.hash, cp); }
      if (o.room && o.added && !roomsAt.some((r) => r.anchor === o.hash)) placeNewRoom(o.hash, o);
    }
    for (const [key, e] of extras) {
      if (e.owner === "") index.put(key, rowOf(e.p, data.types[e.ti], data.types[e.ti][5]));
      else if (e.owner && !(data.moved && data.moved[e.owner]) && editor.objects.get(e.owner)) index.put(key, rowOf(e.p, data.types[e.ti], data.types[e.ti][5]));
    }
  }

  let asked = null, inFlight = null;      // (the last question: a map opening and its level loading come as two events; one question for both)
  async function refresh(force = false) {
    const set = setKey();
    const doc = set && (store.changes.length || (store.doc.characters || []).length) ? store.toJSON() : undefined;
    const key = set ? set + "|" + (changes.mod || "") + "|" + (doc ? JSON.stringify(doc) : "") : "";
    if (!force && key === asked && inFlight) return inFlight;
    if (!force && key === asked && state === "ready") { rebuild(); render(); return data; }      // (the same answer: the scene's objects taken again)
    asked = key;
    const my = ++seq;
    data = null; err = null; logic = null; movedAsk.clear();
    if (!set) { state = "none"; rebuild(); render(); return null; }
    state = "busy"; render();
    const [area, s] = set.split("/");
    const run = (async () => {
      const r = await api.post("/api/load", { area, set: s, ...(doc ? { doc, name: changes.mod || undefined } : {}) });
      if (my !== seq) return null;
      data = r; logic = r.logic; state = "ready";
      rebuild();
      render();
      return data;
    })();
    inFlight = run;
    try { return await run; }
    catch (e) {
      if (my !== seq) return null;
      err = e.message || String(e); state = "error"; asked = null; rebuild(); render();
      return null;
    } finally { if (inFlight === run) inFlight = null; }
  }

  // ---- what the editor tells us
  const offs = [];
  let pend = null;      // (hashes changed this turn: one render for a batch, a Full Room's hundreds of parts)
  const changed = (e) => {
    if (!data || !e || !Array.isArray(e.hashes)) return;
    for (const hh of e.hashes) update(hh);
    if (!pend) pend = Promise.resolve().then(() => { pend = null; render(); });
  };
  if (editor.on) {
    offs.push(editor.on("objects:changed", changed));
    offs.push(editor.on("layout:loaded", () => { refresh(); }));
  }
  if (changes && changes.on) {
    offs.push(changes.on("mod:opened", () => { refresh(); }));
    // (a wire made or taken away: an added Solid piece it holds is a solid copy, one it lets go is baked again)
    offs.push(changes.on("changes:updated", (e) => {
      if (!data || (e && (e.reason === "meta" || e.reason === "saved"))) return;
      named = null;
      if (!candidates.size) return;
      let any = false;
      for (const hh of candidates) { if (!editor.objects.get(hh)) continue; const before = index.has(hh); update(hh); if (index.has(hh) !== before) any = true; }
      if (any) render();
    }));
  }
  if (changes && changes.checks && changes.checks.onLoad) {
    offs.push(changes.checks.onLoad((load) => { const s = setKey(); if (data && load && s && load[s] && Number.isFinite(load[s].logic)) { logic = load[s].logic; render(); } }));
  }

  // ---- the numbers now
  function numbers() {
    const pk = index.peak();
    const ceiling = data ? data.ceiling : 780;
    return { state, err, near: pk.near, at: pk.at, total: index.size, ceiling, share: data ? pk.near / ceiling : 0, logic, logicMost: data ? data.logicMost : 268,
      thinkMost: data ? data.thinkMost : 630, froze: data ? data.froze : 891 };
  }
  function rooms() {
    const n = numbers();
    const b = index.breakdown(n.at);
    const kinds = (data ? data.kinds : []).map(([key, label], i) => ({ key, label, count: b.kinds.get(i) || 0 })).filter((k) => k.count).sort((a, c) => c.count - a.count);
    const rs = roomsAt.some((r) => !r.off) ? [...b.rooms].map(([i, count]) => ({ index: i, count, label: i >= 0 ? roomsAt[i].label : OUTSIDE, area: i >= 0 ? roomsAt[i].area : null,
      anchor: i >= 0 ? roomsAt[i].anchor : null })).sort((a, c) => c.count - a.count || a.index - c.index) : [];
    return { kinds, rooms: rs };
  }
  // the Play check's line past the game's own most (play.js): it never stops Play
  function note() {
    const n = numbers();
    if (state !== "ready" || n.near <= n.ceiling) return null;
    const heavy = rooms().rooms.filter((r) => r.index >= 0).slice(0, 3);
    const msg = `This map has ${fmt(n.near)} full objects near one spot; the game's own most is ${fmt(n.ceiling)} (the Fire Temple): it may freeze (the game has frozen with ${fmt(n.froze)}).` +
      (heavy.length ? ` The heaviest rooms: ${heavy.map((r) => `${r.label} ${r.count}`).join("; ")}.` : "");
    return { message: msg, hash: heavy.length && heavy[0].anchor && editor.objects.get(heavy[0].anchor) ? heavy[0].anchor : null, goLabel: "Go to it", load: true };
  }

  // ---- the top bar's readout and its card
  const host = opts.host !== undefined ? opts.host : (typeof document !== "undefined" ? document.getElementById("loadmeter") : null);
  let btn = null, cardBox = null, byKeys = false;
  if (host) {
    btn = h("button.loadm", { type: "button", "aria-haspopup": "dialog", "aria-expanded": "false" });
    btn.innerHTML = '<svg class="loadm-ic" viewBox="0 0 16 16" aria-hidden="true"><path d="M2.2 11.6a6 6 0 1 1 11.6 0"/><path d="M8 10.2l3.2-4.2"/><circle cx="8" cy="10.4" r="1.1"/></svg>' +
      '<span class="lbl">Load</span><span class="loadm-v"></span><span class="loadm-c"></span><span class="loadm-bar" aria-hidden="true"><i></i></span>';
    btn.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") byKeys = true; });
    btn.addEventListener("click", () => { const k = byKeys; byKeys = false; openCard(k); });
    host.replaceChildren(btn);
    host.hidden = false;
  }
  function render() {
    if (btn) paintBtn();
    if (cardBox && cardBox.isConnected) paintCard(cardBox);
  }
  function level(share) { return share > 1 ? "over" : share >= AMBER ? "near" : "ok"; }
  function paintBtn() {
    const n = numbers();
    const v = btn.querySelector(".loadm-v"), c = btn.querySelector(".loadm-c"), bar = btn.querySelector(".loadm-bar > i");
    btn.dataset.level = state === "ready" ? level(n.share) : state;
    if (state === "ready") {
      v.textContent = fmt(n.near); c.textContent = "/ " + fmt(n.ceiling);
      bar.style.transform = `scaleX(${Math.min(1, n.share)})`;
      btn.setAttribute("aria-label", `Load: ${fmt(n.near)} of ${fmt(n.ceiling)} full objects near one spot`);
      btn.dataset.tip = `Load: ${fmt(n.near)} full objects near one spot. The game's own most is ${fmt(n.ceiling)}.`;
    } else {
      v.textContent = state === "busy" ? "…" : "–"; c.textContent = "";
      bar.style.transform = "scaleX(0)";
      const say = state === "busy" ? "Counting this map's objects" : state === "error" ? "The load could not be counted" : "No map open";
      btn.setAttribute("aria-label", "Load: " + say);
      btn.dataset.tip = "Load: " + say;
    }
  }
  function openCard(keys) {
    if (!btn) return null;
    const box = openMenu(btn, (b) => paintCard(b), { cls: "loadcard", role: "dialog", alignRight: true, focus: false,
      onClose: () => { cardBox = null; if (keys && btn.isConnected) btn.focus(); } });
    cardBox = box;
    if (box && keys) { const f = box.querySelector("button"); (f || box).focus && (f || box).focus(); }
    return box;
  }
  function row(label, value, cls = "") { return h("div.lc-row" + cls, h("span.lc-l", { title: label }, label), h("span.lc-n", value)); }
  function paintCard(b) {
    const n = numbers();
    b.replaceChildren();
    b.setAttribute("aria-label", "Load");
    b.append(h("div.lc-head", h("span.lc-t", "Load"), helpMark(
      "Full objects are the ones the game keeps running: enemies, doors, switches, torches, hidden boxes and so on. Scenery the game only draws, and " +
      `solid objects built into the ground, are not counted.\nThe number is the most near any one spot, because the game runs the things near Link. ` +
      `${fmt(n.ceiling)} is the most the game itself has in one map (the Fire Temple). That is not a hard limit: the game has frozen with ${fmt(n.froze)}, ` +
      "and the real limit is not known. If you go past the game's own most, thin out the heaviest room.")));
    if (state !== "ready") {
      b.append(h("p.lc-empty", state === "busy" ? "Counting…" : state === "error" ? `Not counted: ${err || "the server did not answer"}.` : "Open a map to see its load."));
      return;
    }
    const lv = level(n.share);
    const main = h("div.lc-main", { dataset: { level: lv } }, h("span.lc-big", fmt(n.near)), h("span.lc-of", "/ " + fmt(n.ceiling)), h("span.lc-say", "near one spot"));
    b.append(main, h("div.lc-bar", { dataset: { level: lv } }, h("i", { style: { transform: `scaleX(${Math.min(1, n.share)})` } })));
    if (lv !== "ok") b.append(h("p.lc-warn", lv === "over" ? "More than the game itself ever has: it may freeze." : "Close to the game's own most."));
    b.append(row("Whole map", fmt(n.total)));
    const rs = rooms();
    if (rs.kinds.length) {
      b.append(h("div.lc-h", "Kinds"));
      for (const k of rs.kinds) b.append(row(k.label, fmt(k.count)));
    }
    b.append(h("div.lc-h", "Also"));
    b.append(row("Logic groups", n.logic === null ? "–" : `${fmt(n.logic)} / ${fmt(n.logicMost)}`));
    const at = thinkPoint();
    const th = at ? index.thinkingAt(at[0], at[1], at[2]) : null;
    const tr_ = row("Thinking here", th === null ? "–" : `${fmt(th)} / ${fmt(n.thinkMost)}`);
    tr_.title = "Objects within their own thinking distance of the ground in front of the camera. The game's busiest spot has " + fmt(n.thinkMost) + " (the Fire Temple).";
    b.append(tr_);
    if (rs.rooms.length) {
      b.append(h("div.lc-h", "Rooms"));
      const list = h("div.lc-rooms");
      for (const r of rs.rooms) {
        const name = r.area ? `${r.label} · ${r.area}` : r.label;
        const go = r.anchor && editor.objects.get(r.anchor);
        const k3 = r.area ? ".lc-3" : "";
        const el = go
          ? h("button.lc-row.lc-go" + k3, { type: "button", title: `${name}: go to it`, onclick: () => { closeMenu(); editor.select([r.anchor]); editor.frame(r.anchor); } },
            h("span.lc-l", { title: r.label }, r.label), r.area ? h("span.lc-a", { title: r.area }, r.area) : null, h("span.lc-n", fmt(r.count)))
          : h("div.lc-row" + k3, { title: name }, h("span.lc-l", { title: r.label }, r.label), r.area ? h("span.lc-a", { title: r.area }, r.area) : null, h("span.lc-n", fmt(r.count)));
        list.append(el);
      }
      b.append(list);
    }
  }
  // the ground in front of the camera (the middle of the view), else under it
  function thinkPoint() {
    try {
      const cv = editor.scene && editor.scene.three && editor.scene.three.canvas;
      if (cv && editor.scene.groundAt) {
        const rc = cv.getBoundingClientRect();
        const g = editor.scene.groundAt(rc.left + rc.width / 2, rc.top + rc.height / 2);
        if (g && g.point) return g.point;
      }
      const cam = editor.scene && editor.scene.three && editor.scene.three.camera;
      if (cam) { const p = cam.position; const y = editor.scene.heightAt ? editor.scene.heightAt(p.x, p.z, p.y) : null; return [p.x, y === null || y === undefined ? p.y : y, p.z]; }
    } catch (e) { /* (no view: no point) */ }
    return null;
  }

  if (setKey()) refresh(); else render();
  return {
    index, refresh, note, rooms, render,
    state: () => numbers(),
    get data() { return data; },
    open: () => openCard(false),
    dispose() { for (const o of offs) if (typeof o === "function") o(); seq++; if (cardBox) closeMenu(); if (host) { host.replaceChildren(); host.hidden = true; } },
  };
}

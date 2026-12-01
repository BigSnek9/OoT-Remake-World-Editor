// THE GAME'S VOXEL CUBES MOVED WITH YOUR GROUND, IN THE EDITOR (a design decision, 2026-11-18, after the build's fix let Link live at the bottom of a
// dug pit: they update live, as they will build, so how they behave can be seen). The build's own rule, oot/voxels.py `plan`
// and `_moved`: a 4 m cube that lies on the game's ground goes up or down a whole number of 4 m, the ground's change at its column's middle
// rounded up with GIVE of give; one that stays where a moved one lands gives way. What never changes comes from the server once per area
// (GET /api/voxels/ground: which cubes lie on the game's ground, the game's ground under each column's middle); the change itself is worked
// out here from the level's stamps, as oot/ground.py `delta` does it, stamp by stamp in order, so it is the build's to the last bit
// (tests/test_voxels.py: the build's cells; web/js/edit/tests/voxels.test.js: this against the server's answer, POST /api/voxels/moved).
// What it cannot work out here (seen in testing, 2026-11-19, a level in testing: cubes left over removed cliffs, none past the old edge): cubes on removed
// pieces come down, columns that sit too high are laid anew, and new ground gets copied cubes. The build's whole answer for that comes from the
// server (readMoved) once the brushing stops, and `exact` puts every cube where it says.
// Each cube also says whether it is inside the map's play area (the game's mark in its record, oot/voxels.py `PlayArea`; tasks/GROUND.md 10:
// Link died on flat ground in a level in testing because his ground there was marked outside). A cube outside far enough that Link voids out is
// drawn OUT, whatever happened to it: the game's marks while you brush, the build's once its answer is in.
//
// Cost: a brush step reworks only the squares of 64 x 64 columns its new stamps reach, and adds only those stamps to what each
// column already has (a stamp adds exactly nothing where its circle does not reach, as in the build). Nothing is allocated per cube. No three.js
// here: the tests page runs it.

export const ST = { GAME: 0, MOVED: 1, GONE: 2, STAYS: 3, HIGH: 4, FELL: 5, LAID: 6, PAINT: 7, OUT: 8 };      // (what the view draws of each cube: voxels.js colours; PAINT: laid by hand, the Ground panel's Cubes; OUT: outside the play area, drawn only)
export const DEADLY = 16 + 5;      // (a play-area mark, out * 16 + field, from this up to 31: outside far enough that Link voids out; 255: not known)
const deadly = (m) => m >= DEADLY && m < 32;
// the state each cube is drawn in: its state, or OUT where its mark is deadly (a cube that gave way stays undrawn). Into `ds` from `at`
export function drawnStates(st, marks, ds, at = 0, cnt = st.length) {
  for (let j = at, e = at + cnt; j < e; j++) ds[j] = marks && st[j] !== ST.GONE && deadly(marks[j]) ? ST.OUT : st[j];
  return ds;
}
export const HIGH = 5;      // (m: your ground more than this under the lowest cube over it: in testing Link walked unharmed under about 5, died under 6)
const COLS = 16;            // (columns of 4 m cubes along a square's side: 64 / 4)
// Where a cube is (oot/voxels.py, found 2026-11-26): the sheet counts cubes as the game's blocks do, `span` a block, each block's tree starting
// `margin` cubes before its own part, which is `block` cubes a side. So a cube's number does not grow by one with its place at a block's side:
// the next block's first cube of its own is 6 numbers on and 1 m on. An older answer without them: numbers and places the same
const NOGRID = { span: 1 << 30, block: 1 << 30, margin: 0 };
// metres (in cubes) from the base of the low corner of cube n along an axis (oot/voxels.py `_flat`)
export const toM = (g, n) => n + (g.block - g.span) * Math.floor(n / g.span) - g.margin;
// the cube that holds the point u (in cubes from the base) along an axis, in the block whose own part holds it (oot/voxels.py `_c`)
export const toC = (g, u) => { const f = Math.floor(u); return f + (g.span - g.block) * Math.floor(f / g.block) + g.margin; };
// (low, high) in cubes from the base of the own part of 4 m cube B along an axis (oot/voxels.py `_own4`): a block's first and last hold one
const own4lo = (g, B) => { const c = B * 4, b = Math.floor(c / g.span) * g.span; return toM(g, Math.max(c, b + g.margin)); };
const own4hi = (g, B) => { const c = B * 4, b = Math.floor(c / g.span) * g.span; return toM(g, Math.min(c + 4, b + g.span - g.margin) - 1) + 1; };
export const mid4 = (g, B) => (own4lo(g, B) + own4hi(g, B)) / 2;
// (low, high) in cubes from the base of the own part of square s (`chunk` cubes a side) along an axis
export const sqLo = (g, s) => { const c = s * g.chunk, b = Math.floor(c / g.span) * g.span; return toM(g, Math.max(c, b + g.margin)); };
export const sqHi = (g, s) => { const c = s * g.chunk + g.chunk - 1, b = Math.floor(c / g.span) * g.span; return toM(g, Math.min(c, b + g.span - g.margin - 1)) + 1; };

// the squares of cubes listed square by square (chunk x chunk columns): (first cube, cubes, x, z) per square
function squaresOf(n, count, chunk) {
  const sq = [], sh = Math.log2(chunk);
  for (let i = 0, kx = NaN, kz = NaN; i < count; i++) {
    const x = n[i * 3] >> sh, z = n[i * 3 + 2] >> sh;
    if (x !== kx || z !== kz) { sq.push(i, 0, x, z); kx = x; kz = z; }
    sq[sq.length - 3]++;
  }
  return Int32Array.from(sq);
}
// the answer of GET /api/voxels: {n: x y z per cube (int16, counted from base as the game's blocks count them: toM), squares: (first cube, cubes,
// x, z) per square, count, cube, chunk, span, block, margin, base, box, mk: each cube's play-area mark (uint8, out * 16 + field; 255 not known) or null}
export function readSheet(buf) {
  const len = new DataView(buf).getUint32(0, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, len)));
  const n = new Int16Array(buf, 4 + len, head.count * 3);
  const mk = head.marks ? new Uint8Array(buf, 4 + len + head.count * 6, head.count) : null;
  const g = head.span ? { span: head.span, block: head.block, margin: head.margin } : NOGRID;
  return { n, squares: squaresOf(n, head.count, head.chunk), count: head.count, cube: head.cube, chunk: head.chunk, ...g, base: head.base, box: head.box || null, mk };
}
// the answer of POST /api/voxels/moved for that sheet: {stamps (as the build takes them), y (int16 per cube: its height after, -32768 gone),
// how (uint8 per cube: 0 as it was, 1 followed the ground, 2 came down), laid (x y z per cube laid, int16 from base), count (of laid), squares
// (of laid, as readSheet's), lst (ST per laid cube: LAID or PAINT), sm and lm (the play-area mark of each cube of the sheet after, of each laid
// cube; null in an older answer), lds (the state each laid cube is drawn in: lst, or OUT)}
export function readMoved(buf, sheet) {
  const len = new DataView(buf).getUint32(0, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, len)));
  if (head.count !== sheet.count) throw new Error("voxels: the build's answer is of another sheet");
  const at = 4 + len, y = new Int16Array(buf, at, head.count), laid = new Int16Array(buf, at + head.count * 2, head.laid * 3);
  const how = new Uint8Array(buf, at + head.count * 2 + head.laid * 6, head.count);
  // (then, when the answer says so, a byte per laid cube: 1 where it was painted by hand; `lst` the state each laid cube is drawn in)
  const lst = new Uint8Array(head.laid).fill(ST.LAID);
  if (head.painted) { const pf = new Uint8Array(buf, at + head.count * 3 + head.laid * 6, head.laid); for (let j = 0; j < head.laid; j++) if (pf[j]) lst[j] = ST.PAINT; }
  // (then, when it says so, the play-area mark of each cube of the sheet after and of each laid cube)
  const mo = at + head.count * 3 + head.laid * 6 + (head.painted ? head.laid : 0);
  const sm = head.marks ? new Uint8Array(buf, mo, head.count) : null, lm = head.marks ? new Uint8Array(buf, mo + head.count, head.laid) : null;
  return { stamps: head.stamps, y, how, laid, lst, sm, lm, lds: drawnStates(lst, lm, new Uint8Array(head.laid)), count: head.laid,
    squares: squaresOf(laid, head.laid, sheet.chunk) };
}
// the answer of GET /api/voxels/ground for that sheet: {flags (1: on the game's ground), mids (per square 16 x 16, x major), pos, scene, side, give}
export function readFacts(buf, sheet) {
  const len = new DataView(buf).getUint32(0, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, len)));
  if (head.count !== sheet.count || head.squares !== sheet.squares.length / 4) throw new Error("voxels: the ground facts are of another sheet");
  const at = 4 + len, flags = new Uint8Array(buf, at, head.count);
  const mids = new Float64Array(buf, at + head.count + ((8 - (head.count % 8)) % 8), head.squares * COLS * COLS);
  return { flags, mids, pos: head.pos, scene: head.scene, side: head.side, give: head.give, step: head.step };
}

// a stamp of the level's forms (oot/ground.py parts) as {x, z, r, hard, mode, a, to, gx, gz}, or null (a Cut Box's level stamp: not drawn here)
export function parts(s) {
  if (s.length === 4) return { x: s[0], z: s[1], r: s[2], hard: 0, mode: 0, a: s[3], to: 0, gx: 0, gz: 0 };
  if (s.length === 5) return { x: s[0], z: s[1], r: s[2], hard: 0, mode: 1, a: s[3], to: s[4], gx: 0, gz: 0 };
  if (s.length === 7) return { x: s[0], z: s[1], r: s[2], hard: 0, mode: 1, a: s[3], to: s[4], gx: s[5], gz: s[6] };
  if (s.length === 9) return { x: s[0], z: s[1], r: s[2], hard: s[7], mode: s[8] | 0, a: s[3], to: s[4], gx: s[5], gz: s[6] };
  return null;
}
// one stamp's change added to d at one point (the scene's metres), oot/ground.py `delta` and `weight` in the same steps; old: the game's ground there
function addStamp(p, X, Z, old, d) {
  const dx = X - p.x, dz = Z - p.z, inner = p.hard * p.r;
  let t = (Math.hypot(dx, dz) - inner) / Math.max(p.r - inner, 1e-9);
  t = t < 0 ? 0 : t > 1 ? 1 : t;
  t = 1 - t * t;
  const w = t * t;
  if (p.mode === 0) return d + p.a * w;
  const cur = old + d;
  if (!Number.isFinite(cur)) return d + 0;
  return d + p.a * w * ((p.to + p.gx * dx + p.gz * dz) - cur);
}
const sameStamp = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);

// the cubes of one area, moved with the level's stamps: m (x y z per cube, as the view draws them), st (ST per cube), ds (the state each is
// drawn in: st, or OUT where outside the play area: `drawnStates`). update(stamps) takes the level's stamps as the view draws them (the scene's
// metres, a hard stamp's hardness capped: edit/ground.js) and returns how many squares changed; `dirty` then lists them (square numbers,
// `ndirty` of them)
export function mover(sheet, facts) {
  const { n, squares, count, cube, base } = sheet, { flags, mids, pos, side, give } = facts;
  const g = sheet.span ? sheet : { ...NOGRID, chunk: sheet.chunk }, step = side / cube;      // (step: a 4 m cube's side, in cubes)
  const nsq = squares.length / 4;
  const m = n.slice(), st = new Uint8Array(count), ds = drawnStates(st, sheet.mk, new Uint8Array(count));
  const D = new Float64Array(nsq * COLS * COLS);         // (each column's change from the stamps applied so far, the scene's metres)
  const used = new Uint8Array(nsq);                      // (squares a stamp has reached since the last full redo)
  const dirty = new Int32Array(nsq), mark = new Uint8Array(nsq);
  const K = new Int32Array(COLS * COLS), low = new Int32Array(COLS * COLS), land = new Set();
  let laidLow = null, sqAt = null;      // (exact: the lowest laid cube per column of the sheet's squares; each square's number by its x, z)
  let applied = [], ndirty = 0;
  const box = new Float64Array(nsq * 4);      // (each square's own part, x0 x1 z0 z1 in the view's metres)
  for (let i = 0; i < nsq; i++) {
    box[i * 4] = base[0] + sqLo(g, squares[i * 4 + 2]) * cube; box[i * 4 + 1] = base[0] + sqHi(g, squares[i * 4 + 2]) * cube;
    box[i * 4 + 2] = base[2] + sqLo(g, squares[i * 4 + 3]) * cube; box[i * 4 + 3] = base[2] + sqHi(g, squares[i * 4 + 3]) * cube;
  }
  const meets = (p, i) => {      // (its circle's box against the square's, in the view's metres)
    const x = p.x + pos[0], z = p.z + pos[2];
    return x + p.r > box[i * 4] && x - p.r < box[i * 4 + 1] && z + p.r > box[i * 4 + 2] && z - p.r < box[i * 4 + 3];
  };
  const touch = (i) => { if (!mark[i]) { mark[i] = 1; dirty[ndirty++] = i; } };
  function add(i, p) {      // (one stamp into a square's columns)
    const bx0 = squares[i * 4 + 2] * COLS, bz0 = squares[i * 4 + 3] * COLS, o = i * COLS * COLS;
    for (let a = 0; a < COLS; a++) {      // (at each column's middle: of its own part, oot/voxels.py `_mid4`, where the server asked the ground)
      const X = base[0] + mid4(g, bx0 + a) * cube - pos[0];
      for (let b = 0; b < COLS; b++) {
        const k = o + a * COLS + b;
        D[k] = addStamp(p, X, base[2] + mid4(g, bz0 + b) * cube - pos[2], mids[k], D[k]);
      }
    }
  }
  function kOf(o) {      // (a square's columns: how many 4 m cubes each moves; whether any does)
    let any = false;
    for (let c = 0; c < COLS * COLS; c++) { K[c] = Math.ceil((D[o + c] - give) / side) | 0; if (K[c]) any = true; low[c] = 0x7fffffff; }
    return any;
  }
  function place(i) {      // (a square's cubes from its columns' change: the build's rule, then what the view marks)
    const start = squares[i * 4], cnt = squares[i * 4 + 1], o = i * COLS * COLS;
    const any = kOf(o);
    land.clear();
    // (where the moved cubes land, per column: by their metres, oot/voxels.py `_land`. Across a block's side the blocks' 4 m cubes are 2 m
    // apart, so a 4 m cube lands half in each of two, and what is in each gives way: `_after`)
    if (any) for (let j = start; j < start + cnt; j++) {
      const c = ((n[j * 3] >> 2) & 15) * COLS + ((n[j * 3 + 2] >> 2) & 15), k = K[c];
      if (k && flags[j]) land.add(c * 65536 + (toC(g, toM(g, n[j * 3 + 1]) + step * k) >> 2) + 32768);
    }
    for (let j = start; j < start + cnt; j++) {
      const c = ((n[j * 3] >> 2) & 15) * COLS + ((n[j * 3 + 2] >> 2) & 15), k = K[c], y = n[j * 3 + 1];
      let s = ST.GAME, to = y;
      if (k) {
        if (flags[j]) { s = ST.MOVED; to = toC(g, toM(g, y) + step * k); }
        else s = land.has(c * 65536 + (y >> 2) + 32768) ? ST.GONE : ST.STAYS;
      }
      m[j * 3 + 1] = to; st[j] = s;
      if (s !== ST.GONE && D[o + c] !== 0 && to < low[c]) low[c] = to;
    }
    high(start, cnt, o);
    drawnStates(st, sheet.mk, ds, start, cnt);      // (the game's marks: the build's come with its answer)
  }
  // the build's answer (readMoved) for the stamps this mover has now and the pieces the level removed: every cube where the build puts it.
  // Kept until a brush step reworks a square (its cubes then follow the ground alone until the next answer). A column with cubes laid on its
  // ground is not too high, whatever hangs over it
  function exact(ans) {
    const { y, how } = ans;
    if (!laidLow) {
      laidLow = new Int32Array(nsq * COLS * COLS);
      sqAt = new Map();
      for (let i = 0; i < nsq; i++) sqAt.set(squares[i * 4 + 2] * 65536 + squares[i * 4 + 3], i);
    }
    laidLow.fill(0x7fffffff);
    const L = ans.laid, LS = ans.squares || [];
    for (let q = 0; q < LS.length; q += 4) {
      const i = sqAt.get(LS[q + 2] * 65536 + LS[q + 3]);
      if (i === undefined) continue;      // (laid where the game has no cubes: no column of the sheet to mark)
      for (let j = LS[q], e = LS[q] + LS[q + 1]; j < e; j++) {
        const k = i * COLS * COLS + ((L[j * 3] >> 2) & 15) * COLS + ((L[j * 3 + 2] >> 2) & 15);
        if (L[j * 3 + 1] < laidLow[k]) laidLow[k] = L[j * 3 + 1];
      }
    }
    for (let i = 0; i < nsq; i++) {
      const start = squares[i * 4], cnt = squares[i * 4 + 1], o = i * COLS * COLS;
      kOf(o);
      for (let c = 0; c < COLS * COLS; c++) if (D[o + c] !== 0 && laidLow[o + c] < low[c]) low[c] = laidLow[o + c];
      for (let j = start; j < start + cnt; j++) {
        const c = ((n[j * 3] >> 2) & 15) * COLS + ((n[j * 3 + 2] >> 2) & 15), to = y[j];
        let s;
        if (to === -32768) { s = ST.GONE; m[j * 3 + 1] = n[j * 3 + 1]; }
        else {
          m[j * 3 + 1] = to;
          s = how[j] === 2 ? ST.FELL : how[j] === 1 ? ST.MOVED : K[c] ? ST.STAYS : ST.GAME;
          if (D[o + c] !== 0 && to < low[c]) low[c] = to;
        }
        st[j] = s;
      }
      high(start, cnt, o);
      drawnStates(st, ans.sm || sheet.mk, ds, start, cnt);
    }
  }
  // every square again by the rule here alone (the build's answer no longer holds: the removed pieces changed)
  function live() { for (let i = 0; i < nsq; i++) place(i); }
  function high(start, cnt, o) {
    for (let j = start; j < start + cnt; j++) {      // (where your ground lies more than HIGH under the lowest cube over it)
      if (st[j] === ST.GONE) continue;
      const c = ((n[j * 3] >> 2) & 15) * COLS + ((n[j * 3 + 2] >> 2) & 15), d = D[o + c];
      if (d === 0) continue;
      const gr = mids[o + c] + d + pos[1];
      if (base[1] + (toM(g, low[c]) + 0.5) * cube - gr > HIGH) st[j] = ST.HIGH;
    }
  }
  function update(stamps) {
    const list = stamps || [];
    for (let k = 0; k < ndirty; k++) mark[dirty[k]] = 0;
    ndirty = 0;
    const grows = list.length >= applied.length && applied.every((s, k) => sameStamp(s, list[k]));
    if (!grows) for (let i = 0; i < nsq; i++) if (used[i]) { D.fill(0, i * COLS * COLS, (i + 1) * COLS * COLS); used[i] = 0; touch(i); }
    for (let k = grows ? applied.length : 0; k < list.length; k++) {
      const p = parts(list[k]);
      if (!p || !(p.r > 0)) continue;
      for (let i = 0; i < nsq; i++) if (meets(p, i)) { add(i, p); used[i] = 1; touch(i); }
    }
    for (let k = 0; k < ndirty; k++) place(dirty[k]);
    if (grows) for (let k = applied.length; k < list.length; k++) applied.push(list[k].slice());      // (a brush step copies its new stamps only)
    else applied = list.map((s) => s.slice());
    return ndirty;
  }
  return { m, st, ds, update, exact, live, get dirty() { return dirty; }, get ndirty() { return ndirty; } };
}

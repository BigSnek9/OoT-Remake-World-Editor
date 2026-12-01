// Magnets (tasks\MAKER.md 2 and 5), edge to edge (a design decision: edges meet edges, not a piece's middle the nearest
// magnet; on a square tile they sit at each corner and between them).
//
// Every piece's box (the kit's `bounds` in its own space, else `size` at `pivot`) gives each of its six faces nine snap
// points: the four corners, the four edge midpoints and the centre. They are always derived. The kit's own magnets add
// to them, never replace them:
//   - an explicit `base` sets the box's bottom (a model that sinks a little below its origin stands on its origin);
//   - an explicit `top` sets the box's top (the walking surface: a carpet's top is its pile, not its rim);
//   - `plug` / `socket` are special joins (a door into a doorway).
// (The kit's explicit side `face` magnets are not used: the box's faces are.)
//
// solve() finds, for a piece being placed at `at`, the best join with the pieces around it, within `pull`:
//   - face to face: a face of the dragged piece meets an opposing face of a nearby piece, flush and touching, with one
//     point of each made to coincide, so edges line up exactly: walls end to end, an L corner (an end against a side, at
//     its end), a T, tiles in a grid, a crate on a crate corner on corner, a low wall on a wall. The pair whose move is
//     the shortest wins (ties: the point nearest the cursor), with hysteresis. The dragged piece turns about the
//     vertical so the faces oppose; a turn of more than half its turn step is taken only after one that needs none (R
//     chooses), except that a piece continuing a piece of its own type takes that piece's facing. Faces are taken in
//     the pieces' real 3D orientation, so a tilted piece joins by its tilted faces.
//   - plug into socket: the points exactly together, turned to face out of it; only a door's plug goes into a socket.
//   - standing free on a top: when no point pair is near, a piece over a top stands where the mouse ray meets it,
//     square with it, on the grid step from its edge (to be meticulous).
// Nothing stands on enemies, treasure or plants; plants take no magnets (the kit may say otherwise: `surface`,
// `magnetic`). Nothing hangs under a piece.
const PAIRS = { plug: ["socket"], socket: ["plug"] };
const TAU = Math.PI * 2;

// ---- rotation maths: 3 x 3 matrices as 9 numbers, row by row. The game's order: R = Rz · Ry · Rx (three.js "ZYX") ----
export const rotX = (a) => { const c = Math.cos(a), s = Math.sin(a); return [1, 0, 0, 0, c, -s, 0, s, c]; };
export const rotY = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c, 0, s, 0, 1, 0, -s, 0, c]; };
export const rotZ = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c, -s, 0, s, c, 0, 0, 0, 1]; };
export function mul(A, B) {
  const o = new Array(9);
  for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) o[i * 3 + j] = A[i * 3] * B[j] + A[i * 3 + 1] * B[3 + j] + A[i * 3 + 2] * B[6 + j];
  return o;
}
export const apply = (M, v) => [M[0] * v[0] + M[1] * v[1] + M[2] * v[2], M[3] * v[0] + M[4] * v[1] + M[5] * v[2], M[6] * v[0] + M[7] * v[1] + M[8] * v[2]];
export const fromEuler = (r) => mul(rotZ(r[2] || 0), mul(rotY(r[1] || 0), rotX(r[0] || 0)));
const level = (M) => Math.abs(M[4] - 1) < 1e-9;   // (turned about the vertical only)
// back to the game's Euler angles; a piece turned about the vertical only stays [0, yaw, 0]
export function toEuler(M) {
  if (level(M)) return [0, Math.atan2(M[2], M[0]), 0];
  const m31 = Math.max(-1, Math.min(1, M[6]));
  const y = Math.asin(-m31);
  return Math.abs(m31) < 0.9999999 ? [Math.atan2(M[7], M[8]), y, Math.atan2(M[3], M[0])] : [0, y, Math.atan2(-M[1], M[4])];
}
const rotOf = (at) => (Array.isArray(at.r) ? fromEuler(at.r) : rotY(at.yaw || 0));

// the game's rotation about Y (three.js Euler with only y): x' = x cos + z sin, z' = -x sin + z cos
export const turnY = (v, yaw) => apply(rotY(yaw), v);
const heading = (v) => Math.atan2(v[0], v[2]);
const wrap = (a) => { a %= TAU; if (a > Math.PI) a -= TAU; if (a < -Math.PI) a += TAU; return a; };
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const times = (a, s) => [a[0] * s[0], a[1] * s[1], a[2] * s[2]];
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const flat = (a, b) => Math.hypot(a[0] - b[0], a[2] - b[2]);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const unit = (i) => { const v = [0, 0, 0]; v[i] = 1; return v; };
// a face point's kind by its place in the 3 x 3: 0 corner, 1 edge midpoint, 2 centre
const pointKind = (i) => { const a = Math.floor(i / 3) === 1, b = i % 3 === 1; return a && b ? 2 : a || b ? 1 : 0; };
const span = (a, b) => (a < b ? [a, b] : [b, a]);
// does this piece's plug go into a socket? (doors do; a wall torch or a hookshot target does not)
const doorish = (plug) => !!plug && (!plug.category || plug.category === "Doors");
// opening to opening: two rooms' doorways (socket to socket, normals opposite: the rooms meet there)
const roomish = (p) => !!p && p.category === "Rooms";
// how my special magnet dm joins o's special tm: "plug" (a door into a doorway), "opening" (a room's doorway to
// another room's), or null
function joinKind(dm, mine, tm, theirs) {
  if (dm.kind === "socket" && tm.kind === "socket") return roomish(mine) && roomish(theirs) ? "opening" : null;
  if (!(PAIRS[dm.kind] || []).includes(tm.kind)) return null;
  return doorish(dm.kind === "plug" ? mine : theirs) ? "plug" : null;   // (a door goes into a doorway; a torch or a target does not)
}
// a face's area at scale s (its two own directions b and c)
const areaOf = (f, s) => Math.abs((f.pts[8][f.b] - f.pts[0][f.b]) * s[f.b] * (f.pts[8][f.c] - f.pts[0][f.c]) * s[f.c]);

// ---- the piece's box and its faces --------------------------------------------------------------------------------
const finite3 = (v) => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite);
// the piece's box in its own space: {lo, hi} (the kit's bounds, else size at pivot)
export function boxOf(piece) {
  const b = piece && piece.bounds;
  if (Array.isArray(b) && b.length === 2 && b.every(finite3)) return { lo: b[0].slice(), hi: b[1].slice() };
  const [sx, sy, sz] = (piece && Array.isArray(piece.size) ? piece.size.map(Number) : [1, 1, 1]);
  const y0 = piece && piece.pivot === "center" ? -sy / 2 : 0;
  return { lo: [-sx / 2, y0, -sz / 2], hi: [sx / 2, y0 + sy, sz / 2] };
}
const explicit = (piece) => (piece && Array.isArray(piece.magnets) ? piece.magnets.filter((m) => m && finite3(m.p) && finite3(m.n)) : []);
// the box the magnets use: the kit's snapBox when given (a room: its floor, not the slab under it), else its bounds;
// its bottom at an explicit base and its top at an explicit top
export function shapeOf(piece) {
  const sb = piece && piece.snapBox;
  const { lo, hi } = Array.isArray(sb) && sb.length === 2 && sb.every(finite3) ? { lo: sb[0].slice(), hi: sb[1].slice() } : boxOf(piece), ex = explicit(piece);
  const base = ex.find((m) => m.kind === "base" && m.n[1] < -0.7), top = ex.find((m) => m.kind === "top" && m.n[1] > 0.7);
  if (base && base.p[1] < hi[1]) lo[1] = base.p[1];
  if (top && top.p[1] > lo[1]) hi[1] = top.p[1];
  return { lo, hi };
}
// the six faces, each with its outward direction and nine points (corners, edge midpoints, centre), in its own space
const faceCache = new WeakMap();
export function facesOf(piece) {
  if (piece && typeof piece === "object" && faceCache.has(piece)) return faceCache.get(piece);
  const { lo, hi } = shapeOf(piece), mid = [0, 1, 2].map((i) => (lo[i] + hi[i]) / 2);
  const faces = [];
  for (const a of [0, 1, 2]) for (const sg of [-1, 1]) {
    const n = [0, 0, 0];
    n[a] = sg;
    const b = (a + 1) % 3, c = (a + 2) % 3, pts = [];
    for (const vb of [lo[b], mid[b], hi[b]]) for (const vc of [lo[c], mid[c], hi[c]]) {
      const p = [0, 0, 0];
      p[a] = sg < 0 ? lo[a] : hi[a]; p[b] = vb; p[c] = vc;
      pts.push(p);
    }
    faces.push({ i: faces.length, n, pts, b, c, kind: a === 1 ? (sg > 0 ? "top" : "base") : "face" });
  }
  if (piece && typeof piece === "object") faceCache.set(piece, faces);
  return faces;
}
// the kit's special magnets (plug, socket)
export const specialsOf = (piece) => explicit(piece).filter((m) => PAIRS[m.kind]);
// a summary for the inspector and older callers: each face's centre (base, top, four faces) and the special magnets
export function magnetsOf(piece) {
  return [...facesOf(piece).map((f) => ({ p: f.pts[4].slice(), n: f.n.slice(), kind: f.kind })), ...specialsOf(piece)];
}
// every snap point of a piece placed at {p, r | yaw, s}, in the world, each once (to show them while dragging)
export function pointsOf(piece, at) {
  const R = rotOf(at), s = at.s || [1, 1, 1], seen = new Set(), out = [];
  for (const f of facesOf(piece)) for (const q of f.pts) {
    const w = add(at.p, apply(R, times(q, s)));
    const k = w.map((v) => v.toFixed(3)).join(",");
    if (!seen.has(k)) { seen.add(k); out.push(w); }
  }
  return out;
}

// does the piece take part in magnets at all? (the kit may say so with `magnetic`; plants do not: a pot dropped in the
// grass stays where it was dropped)
const PLANT = /Grass|Plant|Flower/i;
export function magnetic(piece) {
  if (!piece) return false;
  if (typeof piece.magnetic === "boolean") return piece.magnetic;
  return !PLANT.test(piece.type || "");
}
// can something stand on this piece's top? (the kit may say so with `surface`; else not on enemies or treasure)
export function standable(piece) {
  if (!magnetic(piece)) return false;
  if (typeof piece.surface === "boolean") return piece.surface;
  if (piece.water) return false;   // (nothing stands on water: MAKER 19)
  return piece.category !== "Enemies" && piece.category !== "Treasure";
}

export function worldMagnet(m, at) {
  const R = rotOf(at), s = at.s || [1, 1, 1];
  return { kind: m.kind, p: add(at.p, apply(R, times(m.p, s))), n: apply(R, m.n) };
}
// the lowest point of a placed piece's box (the floor it stands on)
// a box {lo, hi} turned by R, scaled by s, at p, in the world: {c: its middle, ax: its three directions, e: half sizes}
function obb({ lo, hi }, R, s, p) {
  const m = [0, 1, 2].map((i) => (lo[i] + hi[i]) / 2 * s[i]);
  return { c: add(p, apply(R, m)), ax: [0, 1, 2].map((j) => [R[j], R[3 + j], R[6 + j]]), e: [0, 1, 2].map((i) => Math.abs(hi[i] - lo[i]) / 2 * Math.abs(s[i])) };
}
// do two such boxes go into each other more than `by` metres on every axis that could part them? (separating axes)
function sunk(A, B, by) {
  const d = sub(B.c, A.c);
  const axes = [...A.ax, ...B.ax];
  for (const a of A.ax) for (const b of B.ax) {
    const x = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], l = Math.hypot(...x);
    if (l > 1e-6) axes.push(x.map((v) => v / l));
  }
  for (const L of axes) {
    const ra = A.e.reduce((t, e, i) => t + e * Math.abs(dot(A.ax[i], L)), 0), rb = B.e.reduce((t, e, i) => t + e * Math.abs(dot(B.ax[i], L)), 0);
    if (ra + rb - Math.abs(dot(d, L)) <= by) return false;
  }
  return true;
}
function bottomOf(o) {
  const { lo, hi } = shapeOf(o.piece), R = rotOf(o.at), s = o.at.s || [1, 1, 1];
  let y = Infinity;
  for (const x of [lo[0], hi[0]]) for (const yy of [lo[1], hi[1]]) for (const z of [lo[2], hi[2]]) y = Math.min(y, add(o.at.p, apply(R, times([x, yy, z], s)))[1]);
  return y;
}

// piece: the kit piece being placed; at: {p, r (Euler) | yaw, s} where it would be without magnets;
// others: [{key, piece, at: {p, r | yaw, s}}].
// returns null or {p, r (Euler), yaw, key, d, kind, target: the world point joined, from: where the dragged piece's point
// would be without magnets}.
// opts: pull (m); turn (the piece's step, degrees); prev (the last answer: kept unless a new one is clearly nearer);
//   prefer (the key of a piece to favour: the one just placed, so a row grows from its last tile; its joins count as half
//   as far); onSide (the key of the piece whose side the mouse is on: the piece stands on that piece's floor, not where
//   the ray met the side); ray ({origin, dir (unit), ground: distance to the ground point, offset: [dx, dz]}: where the
//   mouse points on a top); step (the grid step for standing free on a top, 0: none); over (the key of the piece whose top
//   the mouse is on: its top wins a tie with its sides, so a wall dragged onto a tile's edge stands on the tile).
export function solve(piece, at, others, { pull = 1.5, turn = 90, prev = null, prefer = null, onSide = null, ray = null, step = 0, over = null } = {}) {
  if (!magnetic(piece)) return null;
  const R0 = rotOf(at), s0 = at.s || [1, 1, 1];
  const half = (turn * Math.PI / 180) / 2 + 1e-6;
  const P0 = at.p.slice();
  if (onSide) { const o = others.find((x) => x.key === onSide); if (o && magnetic(o.piece)) P0[1] = bottomOf(o); }
  const myFaces = facesOf(piece), mySpecials = specialsOf(piece);
  const fwd0 = heading(apply(R0, [0, 0, 1]));
  const cands = [];
  const push = (o, c, extra = 0) => {
    if (!(c.d <= pull * 1.25)) return;
    c.w = (prefer && o.key === prefer ? c.d * 0.5 : c.d) + extra + 0.01 * dist(c.target, P0);   // (ties: the point nearest the cursor)
    // Joins whose faces really touch, and pairs of the same kind (corner to corner, middle to middle), come first: two
    // walls end to end in line, not offset by their thickness with only an edge touching; a T centred; an L flush.
    // Aiming at another pair still takes it (they are a fraction of the pull further).
    // (standing on a top: all of it on the top counts twice as much; a crate pointed near a crate's corner stacks on it)
    if (c.overlap !== undefined) c.w += (c.kind === "base" ? 1 : 0.5) * pull * (1 - c.overlap) + (c.sameKind ? 0 : 0.15 * pull);
    cands.push(c);
  };
  const same = (A, B) => A.every((v, i) => Math.abs(v - B[i]) < 1e-6);
  for (const o of others) {
    if (!magnetic(o.piece)) continue;
    const RT = rotOf(o.at), sT = o.at.s || [1, 1, 1];
    const kin = o.piece === piece || (o.piece.type && o.piece.type === piece.type);
    // a turn of the dragged piece about the vertical: its penalty (none within half a step, none to its kin's facing)
    const turnCost = (dyaw, R) => (kin && same(R, RT) ? 0 : Math.abs(dyaw) > half ? 0.6 * pull : 0);
    // (a door and a doorway: the plug goes into the socket, never face to face; two rooms: doorway to doorway only)
    const plugged = mySpecials.some((dm) => specialsOf(o.piece).some((tm) => joinKind(dm, piece, tm, o.piece)));
    for (const tf of plugged ? [] : facesOf(o.piece)) {
      const N = apply(RT, tf.n);
      if (N[1] < -0.7) continue;   // (nothing hangs under a piece)
      const onTop = N[1] > 0.7;
      if (onTop && !standable(o.piece)) continue;
      const TP = tf.pts.map((q) => add(o.at.p, apply(RT, times(q, sT))));
      const U = apply(RT, unit(tf.b)), V = apply(RT, unit(tf.c));   // (the face's own two directions)
      const tu = span(dot(TP[0], U), dot(TP[8], U)), tv = span(dot(TP[0], V), dot(TP[8], V));
      for (const df of myFaces) {
        const m = apply(R0, df.n);
        if (Math.abs(m[1] + N[1]) > 0.02) continue;   // (no turn about the vertical makes these two faces oppose)
        // (a piece stands only on a top that can hold it: a wall on a wall or a tile, a pot on a crate; not a floor tile
        // on a pot)
        if (onTop && areaOf(df, s0) > 2.5 * areaOf(tf, sT) + 1e-6) continue;
        let dyaw;
        if (Math.hypot(m[0], m[2]) < 1e-6) {   // (lying faces, a base on a top: square with the piece under it when near)
          const diff = wrap(heading(apply(RT, [0, 0, 1])) - fwd0), a = diff - Math.round(diff / (Math.PI / 2)) * (Math.PI / 2);
          dyaw = Math.abs(a) <= half ? a : 0;
        } else dyaw = wrap(heading([-N[0], 0, -N[2]]) - heading(m));
        const R = Math.abs(dyaw) > 1e-12 ? mul(rotY(dyaw), R0) : R0;
        // (a join to a piece's side wins a tie with its top, unless the mouse is on that top)
        const extra = turnCost(dyaw, R) + ((o.key === over) === onTop ? 0 : 0.15 * pull);
        const DQ = df.pts.map((q) => apply(R, times(q, s0)));
        for (let ti = 0; ti < 9; ti++) for (let di = 0; di < 9; di++) {
          const from = add(P0, DQ[di]), d = dist(TP[ti], from);
          if (d > pull * 1.25) continue;
          const p = sub(TP[ti], DQ[di]);
          // how much of the smaller face touches the other (0 to 1)
          const du = span(dot(add(p, DQ[0]), U), dot(add(p, DQ[8]), U)), dv = span(dot(add(p, DQ[0]), V), dot(add(p, DQ[8]), V));
          const ou = Math.max(0, Math.min(tu[1], du[1]) - Math.max(tu[0], du[0])), ov = Math.max(0, Math.min(tv[1], dv[1]) - Math.max(tv[0], dv[0]));
          const small = Math.min((tu[1] - tu[0]) * (tv[1] - tv[0]), (du[1] - du[0]) * (dv[1] - dv[0]));
          const overlap = small > 1e-9 ? Math.min(1, ou * ov / small) : 1;
          push(o, { p, R, key: `${o.key}/${tf.i}.${ti}/${df.i}.${di}`, d, kind: onTop ? "base" : "face", target: TP[ti], from, overlap, sameKind: pointKind(ti) === pointKind(di) }, extra);
        }
      }
      if (onTop) { const c = standFree(o, RT, sT, tf); if (c) push(o, c, pull); }   // (only when no point is near)
    }
    // plug into socket (a door into a doorway); socket to socket (a room's doorway to another room's: the points
    // together, the normals opposite, so the rooms meet flush there; a doorway of another width costs a little)
    for (const tm of specialsOf(o.piece)) {
      const T = { p: add(o.at.p, apply(RT, times(tm.p, sT))), n: apply(RT, tm.n) };
      for (const dm of mySpecials) {
        const kind = joinKind(dm, piece, tm, o.piece);
        if (!kind) continue;
        const m = apply(R0, dm.n);
        if (Math.abs(m[1] + T.n[1]) > 0.02) continue;
        const dyaw = Math.hypot(m[0], m[2]) < 1e-6 ? 0 : wrap(heading([-T.n[0], 0, -T.n[2]]) - heading(m));
        const R = Math.abs(dyaw) > 1e-12 ? mul(rotY(dyaw), R0) : R0;
        const q = apply(R, times(dm.p, s0)), p = sub(T.p, q);
        // (how far: the piece's move, or how far its plug is from the socket now, if nearer: turning it round is free)
        const d = Math.min(dist(p, P0), dist(T.p, add(P0, apply(R0, times(dm.p, s0)))));
        const misfit = kind === "opening" && dm.width && tm.width && Math.abs(dm.width - tm.width) > 0.5 ? 0.3 * pull : 0;
        push(o, { p, R, key: `${o.key}/s${tm.kind}${specialsOf(o.piece).indexOf(tm)}/${dm.kind}${mySpecials.indexOf(dm)}`, d, kind, target: T.p, from: add(P0, q) },
          (Math.abs(dyaw) > half ? 0.6 * pull : 0) + misfit);
      }
    }
  }
  if (!cands.length) return null;
  cands.sort((a, b) => a.w - b.w);
  // A join that would put the piece into another piece (more than 2 cm every way, by their boxes) loses to one that does
  // not: a wall pointed at a tile's top edge stands on that tile, not against the next tile's side and sunk into this
  // one. (A plug in its socket is meant to sit inside the doorway.) Only the best few are looked at.
  const near = others.filter((o) => magnetic(o.piece)).map((o) => obb(shapeOf(o.piece), rotOf(o.at), o.at.s || [1, 1, 1], o.at.p));
  const me = shapeOf(piece);
  const into = (c) => {
    if (c.kind === "plug") return false;
    const b = obb(me, c.R, s0, c.p);
    return near.some((B) => sunk(b, B, 0.02));
  };
  const look = Math.min(cands.length, 48);
  for (let i = 0; i < look; i++) if (into(cands[i])) cands[i].w += pull;
  cands.sort((a, b) => a.w - b.w);
  const best = cands[0], kept = prev && cands.find((c) => c.key === prev.key);
  const pick = kept && kept !== best && best.w > kept.w * 0.6 ? kept : best;   // (hysteresis: the old join holds within 1.25 × pull)
  if (pick === best && !(best.d <= pull)) return null;
  const r = toEuler(pick.R);
  return { p: pick.p, r, yaw: r[1], key: pick.key, d: pick.d, kind: pick.kind, target: pick.target, from: pick.from };

  // standing free on a top (o's top face tf, level pieces only): where the mouse points on it, square with it, on the grid
  // step from its edge; null when the mouse is not over the top
  function standFree(o, RT, sT, tf) {
    if (!level(RT) || !level(R0)) return null;
    const myBase = myFaces.find((f) => f.kind === "base");
    if (myBase && areaOf(myBase, s0) > 2.5 * areaOf(tf, sT) + 1e-6) return null;   // (not a floor tile on a pot)
    const { lo, hi } = shapeOf(o.piece), h = add(o.at.p, apply(RT, times(tf.pts[4], sT)))[1];
    const tlo = times(lo, sT), thi = times(hi, sT), oy = Math.atan2(RT[2], RT[0]);
    let P = null, viaRay = false;
    if (ray && ray.dir[1] < -1e-6 && ray.origin[1] > h) {   // (the mouse ray meets the top's plane, nothing in front of it)
      const t = (h - ray.origin[1]) / ray.dir[1];
      if (t > 0 && !(ray.ground < t - 0.05)) {
        const off = ray.offset || [0, 0];
        P = [ray.origin[0] + ray.dir[0] * t + off[0], h, ray.origin[2] + ray.dir[2] * t + off[1]];
        viaRay = true;
      }
    }
    if (!P) { if (Math.abs(P0[1] - h) > Math.max(0.25, pull)) return null; P = P0.slice(); }
    const L = turnY(sub(P, o.at.p), -oy);
    if (L[0] < tlo[0] - 0.02 || L[0] > thi[0] + 0.02 || L[2] < tlo[2] - 0.02 || L[2] > thi[2] + 0.02) return null;
    const yaw0 = Math.atan2(R0[2], R0[0]);
    const k = Math.round(wrap(yaw0 - oy) / (Math.PI / 2)), ys = wrap(oy + k * Math.PI / 2);
    const yaw = Math.abs(wrap(ys - yaw0)) <= half ? ys : yaw0;
    const me = shapeOf(piece), bp = [(me.lo[0] + me.hi[0]) / 2, me.lo[1], (me.lo[2] + me.hi[2]) / 2];
    if (step > 0) {   // (on the grid step from the top's low edge, the piece's own low edge)
      const rel = yaw - oy, dlo = [Infinity, 0, Infinity];
      for (const x of [me.lo[0], me.hi[0]]) for (const z of [me.lo[2], me.hi[2]]) { const v = turnY([x - bp[0], 0, z - bp[2]], rel); dlo[0] = Math.min(dlo[0], v[0]); dlo[2] = Math.min(dlo[2], v[2]); }
      for (const i of [0, 2]) { const e = tlo[i] - dlo[i]; L[i] = e + Math.round((L[i] - e) / step) * step; }
    }
    const B = add(o.at.p, turnY([L[0], 0, L[2]], oy));
    B[1] = h;
    const R = rotY(yaw);
    const d = flat(B, P) + (viaRay ? 0 : 0.3 * Math.abs(P[1] - h));
    return { p: sub(B, apply(R, bp)), R, key: `${o.key}/top`, d, kind: "base", target: B, from: P };
  }
}

// the pull distance: further away, a bigger pull (metres), so it feels the same on screen (about 5% of the view's
// height: 40 px of 800); a big piece pulls from a quarter of its length (a 7 m floor tile from 1.8 m)
export const pullFor = (camDist, piece = null) => {
  const cam = Math.min(6, Math.max(0.5, camDist * 0.06));
  if (!piece) return cam;
  const b = boxOf(piece);
  return Math.max(cam, Math.min(3, 0.25 * Math.max(b.hi[0] - b.lo[0], b.hi[2] - b.lo[2])));
};

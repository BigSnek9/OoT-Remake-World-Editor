// At most one call per animation frame, however many events arrive: perFrame(fn) gives schedule(...args), which keeps
// only the latest arguments and runs fn once at the next frame; flush() runs it now (on release); cancel() drops it.
// (A hidden page gets no animation frames: a timer runs it then, so tests and background tabs still work.)
export function perFrame(fn) {
  let args = null, raf = 0, timer = 0;
  const run = () => {
    if (raf) cancelAnimationFrame(raf);
    if (timer) clearTimeout(timer);
    raf = timer = 0;
    if (!args) return;
    const a = args;
    args = null;
    fn(...a);
  };
  const schedule = (...a) => {
    args = a;
    if (!raf) raf = requestAnimationFrame(run);
    if (!timer) timer = setTimeout(run, 50);
  };
  schedule.flush = run;
  schedule.cancel = () => { args = null; run(); };
  schedule.pending = () => !!args;
  return schedule;
}

// A spatial hash of points in the X/Z plane: near(p, r) visits only the cells within r.
export class SpatialHash {
  constructor(cell = 8) { this.cell = cell; this.map = new Map(); this.size = 0; }
  key(x, z) { return `${Math.floor(x / this.cell)},${Math.floor(z / this.cell)}`; }
  clear() { this.map.clear(); this.size = 0; }
  add(p, item) {
    const k = this.key(p[0], p[2]);
    let list = this.map.get(k);
    if (!list) this.map.set(k, (list = []));
    list.push(item);
    this.size++;
  }
  near(p, r) {
    const out = [], c = this.cell;
    const x0 = Math.floor((p[0] - r) / c), x1 = Math.floor((p[0] + r) / c), z0 = Math.floor((p[2] - r) / c), z1 = Math.floor((p[2] + r) / c);
    for (let x = x0; x <= x1; x++) for (let z = z0; z <= z1; z++) { const l = this.map.get(`${x},${z}`); if (l) out.push(...l); }
    return out;
  }
}

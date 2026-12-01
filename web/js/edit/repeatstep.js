// A fence's own step (2026-11-16: iron fences lined up only when overlapped by hand until the bars were even):
// a kit piece whose bars repeat evenly has `repeat` {axis "x" | "z", step} from its model (oot/repeat.py). Duplicate puts the copy that far along
// the piece's own side, turned and sized as the piece is, so the bars carry on at the same spacing across the join.
//   repeatAt(kitPiece, at {p, r, s}) → the copy's place [x, y, z], or null when the piece has no step
import { fromEuler, apply } from "./snap/magnets.js";

export function repeatAt(kp, at) {
  const rp = kp && kp.repeat;
  const step = rp && Number(rp.step);
  if (!(step > 0) || !at || !Array.isArray(at.p)) return null;
  const i = rp.axis === "z" ? 2 : 0;
  const s = Array.isArray(at.s) ? Number(at.s[i]) || 1 : 1;
  const v = [0, 0, 0];
  v[i] = step * s;
  const d = apply(fromEuler(at.r || [0, 0, 0]), v);
  return at.p.map((x, k) => Math.round((x + d[k]) * 1e6) / 1e6);
}

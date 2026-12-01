// The server's Trigger Box (kit piece `trigger_area`, type Area; its `areaBox` block and `floorAnchored`, NOW_A 19): an
// invisible box `unit` m at scale 1 (2 m since the server's 47cda31: an Area's scale is its half size), its origin at its
// centre. Sizes and limits are in metres; scale = size / unit. The kit says what it should be: placed at `area.default`
// (width x height x length; Link-sized, 1.5 x 2 x 1.5 m, since 2026-11-15) with its bottom on the floor, stretched within `area.limits`, its bottom
// staying on the floor. The build lifts nothing: the box is where the editor puts it.
//   defaultScale(piece) → [w, h, l] or null; floorAnchored(piece); bottomOf(piece) (its box's bottom in its own space, m
//   at scale 1); clampScale(piece, s) → s within the limits; keepBottom(piece, p, s0, s1) → p with the bottom where it was
import { boxOf } from "./snap/magnets.js";

const isObj = (x) => !!x && typeof x === "object" && !Array.isArray(x);
const num = (x) => (Number.isFinite(Number(x)) && Number(x) > 0 ? Number(x) : null);
// (the block: `areaBox`, or `area` while it is the block: the server's where-it-comes-from fields (oot/where.py) put the
// place's name in `area` too, and that name is not the box)
export const areaOf = (piece) => (!piece ? null : isObj(piece.areaBox) ? piece.areaBox : isObj(piece.area) ? piece.area : null);
export const floorAnchored = (piece) => !!(piece && (piece.floorAnchored === true || (areaOf(piece) && areaOf(piece).floorAnchored === true)));
export function defaultScale(piece) {
  const a = areaOf(piece), d = a && isObj(a.default) ? a.default : null, u = (a && num(a.unit)) || 1;
  if (!d) return null;
  const s = [num(d.width), num(d.height), num(d.length)];
  return s.every(Boolean) ? s.map((v) => v / u) : null;
}
export const bottomOf = (piece) => boxOf(piece).lo[1];
export function clampScale(piece, s) {
  const a = areaOf(piece), L = a && isObj(a.limits) ? a.limits : null, u = (a && num(a.unit)) || 1;
  if (!L) return s.slice();
  return ["width", "height", "length"].map((k, i) => {
    const lim = Array.isArray(L[k]) ? L[k] : null;
    return lim ? Math.min(Math.max(s[i], lim[0] / u), lim[1] / u) : s[i];
  });
}
// (it turns on Y only, so its bottom is straight under its origin)
export function keepBottom(piece, p, s0, s1) {
  const lo = bottomOf(piece);
  return [p[0], Math.round((p[1] + lo * (s0[1] || 1) - lo * (s1[1] || 1)) * 1e6) / 1e6, p[2]];
}

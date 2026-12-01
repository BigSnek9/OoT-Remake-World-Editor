// Full Rooms (oot/fullrooms.py, the Toolbox's Full Rooms tab): a room of the game with everything the game puts in it. The kit lists each room
// without its parts (a few hundred each, 14,000 in all: too much for every kit load); they are asked for once when the room is first picked,
// GET /api/fullroom?id=. The kit's pieces are frozen (maker/api.js), so the room is not filled in: filled(piece) is a copy of it with its
// `anchor` and `parts` (as a captured piece has them: edit/index.js partSpecs, anchorOf), one copy per kit piece. One request per room,
// shared by everyone who asks while it is on its way and kept for a kit loaded again (new piece objects); a failed one is asked again next time.
import { api } from "../api.js";

const asked = new Map();       // room id -> Promise of {anchor, parts}
const came = new Map();        // room id -> {anchor, parts}, once they have come
const copies = new WeakMap();  // kit piece -> its filled copy

// a Full Room listed without its parts
export const needsParts = (piece) => !!(piece && piece.fullRoom && !Array.isArray(piece.parts));

// the piece as it is placed: a Full Room with its parts (a frozen copy), null while they have not come; any other piece itself
export function filled(piece) {
  if (!needsParts(piece)) return piece;
  let c = copies.get(piece);
  if (c) return c;
  const r = came.get(piece.id);
  if (!r) return null;
  c = Object.freeze({ ...piece, anchor: r.anchor, parts: r.parts });
  copies.set(piece, c);
  return c;
}

// a promise of filled(piece): its parts asked for if they have not come yet
export function withParts(piece) {
  const now = filled(piece);
  if (now) return Promise.resolve(now);
  let p = asked.get(piece.id);
  if (!p) {
    p = api.get(`/api/fullroom?id=${encodeURIComponent(piece.id)}`).then((r) => {
      if (!r || !r.anchor || !Array.isArray(r.parts)) throw new Error("the room came back empty");
      came.set(piece.id, { anchor: r.anchor, parts: r.parts });
      return r;
    });
    p.catch(() => asked.delete(piece.id));   // (asked again the next time it is picked)
    asked.set(piece.id, p);
  }
  return p.then(() => filled(piece));
}

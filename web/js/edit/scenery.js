// Scenery: the pieces whose collision the game bakes per area (build.py's no-collision rule), so a moved or new one
// has none in game. No three.js here: the ledger uses it too.
export const isScenery = (a) => !!a && (a.role === "Scenery" || /^(Land_|Tree_)/.test(a.type || "") || !!(a.raw && a.raw.Bakeable === true));
export const noCollisionText = (a) => `${a.label || a.type} is scenery: once moved, Link can walk through it.`;
// A StartPos: the game reads arrival points from a game-wide table (Banc\BancBasedResource\StartPos.byml.zs), not from
// the layout (finding D1). The build writes that table for a moved one; a new or deleted one is not in it. What
// the ledger marks at once, before validate answers (then the server's start-pos-* problem replaces it).
export const isStartPos = (a) => !!a && a.type === "StartPos";
export function startPosNote(op) {
  if (op === "move") return { level: "untested", chip: "arrival moves too", text: "Where Link arrives moves too. Only tried in Kokiri Forest so far." };
  if (op === "add") return { level: "likely", chip: "nothing arrives here", text: "Link won't arrive at a new point." };
  if (op === "delete") return { level: "likely", chip: "arrival stays", text: "Link still arrives at the old place." };
  return null;
}
export const startPosText = startPosNote("move").text;

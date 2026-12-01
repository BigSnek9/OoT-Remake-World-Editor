// Show invisible walls (Graphics ▸ Wires; a design decision, 2026-11-16). The game's air walls are Logic pieces of the "walls" family (families.js); a family in S.logicShow is always drawn
// (logic.js logicDrawn), each wall a see-through violet box at its own shape's size (oot/markers.py "airwall", scene.js MARKER_COLOR). With the game's
// lighting on, helpers are hidden, but these stay, over the lit frame (scene.js draw). The choice is kept per browser.
import { S, local, emit } from "./state.js";
import { requestDraw } from "./scene.js";

// WHO A WALL STOPS (a design decision, 2026-11-16: walls drawn as Link's let Link walk through them): most of the game's air walls stop a horse, an enemy, the
// camera or a sight line, not Link. The server reads that from each wall's body (oot/markers.py stops; S.data.wallWho, "link" when Link is among them). The
// switch draws the walls that stop Link; "otherwalls" adds the rest, grey, each named for what it stops (Horse wall, Enemy wall ...).
// Since 2026-11-23 every wall is read so, and none is taken for a Link wall unread (so each is named right, never mistaken): "" when
// the server has not read it. "link" stops Link only, "all" everyone (oot/markers.py STOPS_LINK: the two drawn with the main switch).
export const wallWho = (a) => (S.data && S.data.wallWho && S.data.wallWho[String(a.type).replace(/_MkS$/, "")]) || "";
const STOPS_LINK = new Set(["link", "all"]);
export const stopsLink = (a) => STOPS_LINK.has(wallWho(a));
// (your own walls, whatever they stop, show with the main switch: Horse Walls placed to keep Epona in, a design decision, 2026-11-16)
export const wallShown = (a) => stopsLink(a) || S.logicShow.has("otherwalls") || String(a.hash).startsWith("@");
export const wallsShown = () => S.logicShow.has("walls");
export const otherWallsShown = () => S.logicShow.has("otherwalls");
function setFamily(id, on) {
  if (on) S.logicShow.add(id); else S.logicShow.delete(id);
  local.set("logicShow", [...S.logicShow]);
  requestDraw();
  emit("walls:changed", { on });
}
export const setWallsShown = (on) => setFamily("walls", on);
export const setOtherWallsShown = (on) => setFamily("otherwalls", on);
// THE GAME'S TRIGGERS (a design decision, 2026-11-17). The game's trigger boxes are Logic pieces of the "triggers" family; they were drawn only while
// selected or touched by the selection. The switch draws every one, with the game's lighting on too (scene.js draw).
export const triggersShown = () => S.logicShow.has("triggers");
export const setTriggersShown = (on) => setFamily("triggers", on);

// LOGIC BOXES (a design decision, 2026-11-16: horse wall, invisible wall, trigger box and Link spot as one family called Logic Box, rather than
// one tile with a drop-down; a different colour for each box, and the node system unbroken): the four invisible helpers, each its own Toolbox tile in the Logic Boxes tab (oot/toolbox.py LOGIC_BOXES), each drawn in its own
// colour in the 3D view (scene.js colorOf, the Link Spot's own shape) and on its tile (maker/index.js), and a placed one changed into another from its
// right-click menu (edit/logicbox.js). The one place their colours are written.
//   LOGIC_BOXES                [{id, type, name, color, word}]  in the Toolbox's order
//   logicBoxOf(object | piece) → the entry, or null           (a placed object: by its mark or its type; a kit piece: by its id)
export const LOGIC_BOXES = Object.freeze([
  // (amber: the Logic graph's own Trigger colour; it sets things off when Link walks in)
  Object.freeze({ id: "trigger_area", type: "Area", name: "Trigger Box", color: "#f2c94c", word: "runs when Link walks in" }),
  // (pink, the Hit Boxes' When colour (edit/wireicons.js): it sets things off when an attack hits inside it. The game's own box, oot/hitbox.py)
  Object.freeze({ id: "hit_box", type: "AtHitPerceiveAreaActor", name: "Hit Box", color: "#ff7ad9", word: "runs when an attack hits it" }),
  // (green: where Teleport Link puts him)
  Object.freeze({ id: "link_spot", type: "DestinationAnchor", name: "Teleport Spot", color: "#5fd3a0", word: "where Teleport Link puts Link" }),
  // (the pale violet the game's walls that stop Link already had: scene.js MARKER_COLOR airwall)
  Object.freeze({ id: "sw_invisible_wall", type: "FldObj_AirWall_Player", name: "Invisible Wall", color: "#b59cff", word: "stops Link" }),
  // (chestnut, Epona's: the game's walls that stop only the horse)
  Object.freeze({ id: "sw_horse_wall", type: "FldObj_AirWall_Horse_GenerateNavMesh", name: "Horse Wall", color: "#e0904f", word: "stops only Epona" }),
  // (red, the overlap shade's: what reaches into it is cut away by the build, oot/cut.py. Not a thing in the game: never changed into another box)
  Object.freeze({ id: "cut_box", type: "Area", name: "Cut Box", color: "#ff5a4e", word: "cuts what reaches in" }),
  // (the Cut Box shaped as the game's dungeon doors, kit cut_door_*: the Cut Box's own colour, one part of the tool. A placed one is a Cut Box, logicBoxOf)
  Object.freeze({ id: "cut_door_small", type: "Area", name: "Small Door Cut", color: "#ff5a4e", word: "cuts a door's opening through the wall" , door: "Obj_ForestTemple_SwitchShutter_A_03" }),
  Object.freeze({ id: "cut_door_large", type: "Area", name: "Large Door Cut", color: "#ff5a4e", word: "cuts a door's opening through the wall" , door: "Obj_SpiritTemple_SwitchShutter_A_01" }),
  Object.freeze({ id: "cut_door_wood", type: "Area", name: "Wooden Door Cut", color: "#ff5a4e", word: "cuts a door's opening through the wall" , door: "Obj_ForestTemple_Door_A_01" }),
  Object.freeze({ id: "cut_door_fire", type: "Area", name: "Fire Door Cut", color: "#ff5a4e", word: "cuts a door's opening through the wall" , door: "Obj_FireTemple_Door_A_01" }),
  Object.freeze({ id: "cut_door_dodongo", type: "Area", name: "Dodongo Door Cut", color: "#ff5a4e", word: "cuts a door's opening through the wall" , door: "Obj_DodongoCave_SwitchShutter_A_01" }),
  Object.freeze({ id: "cut_door_jabu", type: "Area", name: "Jabu Door Cut", color: "#ff5a4e", word: "cuts a door's opening through the wall" , door: "Obj_InsideJabu_Jabu_SwitchShutter_A_01" }),
  // (sky blue, a way out: Link walks in and arrives at the place picked for it. The game's own exit set, oot/loadzone.py; edit/loadzone.js picks where)
  Object.freeze({ id: "load_zone", type: "Area", name: "Load Zone", color: "#4fb6ff", word: "sends Link elsewhere" }),
  // (lime, safe ground: never out of bounds over its outline. The build's tool, never placed: oot/bounds.py. Placed big, an area and not a spot: `m`)
  Object.freeze({ id: "safe_box", type: "Area", name: "Safe Box", color: "#b4e04a", word: "never out of bounds", m: [30, 8, 30] }),
  // (purple: Link touching it falls out as into a pit. The game's own void-out box, oot/bounds.py. Crimson until 2026-11-24, too near the Cut Box's red:
  // each has a colour of its own)
  Object.freeze({ id: "kill_box", type: "Area", name: "Kill Box", color: "#a93bff", word: "Link falls out" }),
  // (cyan: the enemies' walk map made again inside it. The build's tool, never placed: oot/navbake.py box_meshes. Placed big, a room and not a spot: `m`)
  Object.freeze({ id: "walk_box", type: "Area", name: "Walk Map Box", color: "#33e0d6", word: "enemies walk inside", m: [20, 8, 20] }),
  // (strong blue (periwinkle until 2026-11-24, too near the Invisible Wall's violet and the Load Zone's sky): inside it the game takes the look picked for it. The game's own look zone, oot/lightzone.py; edit/lightzone.js picks the look.
  // A ball, its Scale its radius: placed 16 m across, `m`, a room's size and not a spot)
  Object.freeze({ id: "light_zone", type: "EnvPaletteTimeTableChangeArea", name: "Light Zone", color: "#5468ff", word: "changes the look inside", m: [16, 16, 16] }),
  // (rose: a passage with no door that sets Link's room, a room on each side as a door's (edit/roomdoors.js). Never placed: its two halves are the game's
  // doorway boxes, oot/roomdoors.py. Placed a doorway's size, thin across: `m`)
  Object.freeze({ id: "room_change", type: "Area", name: "Room Change", color: "#ff8fb1", word: "sets Link's room", m: [4, 3, 1] }),
  // (pale silver, the ocarina's notes; no other box is near white. The Song Spots' When colour too (edit/wireicons.js). The game's own song listener, oot/ocarina.py.
  // Placed the size of the game's Triforce-mark box (5 x 3 x 5 m), `m`)
  Object.freeze({ id: "song_spot", type: "OcarinaPoint_Base", name: "Song Spot", color: "#e3e9f5", word: "runs when Link plays its song in it", m: [5, 3, 5] }),
  // (deep teal, a way between two doors (edit/warp.js; a design decision, 2026-12-01): the Warp Corridor is a small sealed room out of the way, its anchor a Safe Box
  // the size of its floor (placed at `m`), so Link never voids out in it; its two ends and every Warp Door are Trigger Boxes in this colour: one tool, one colour,
  // as the door cuts share the Cut Box's. Nothing new for the build: Trigger Boxes, Teleport Spots, a Safe Box and Teleport Link wires)
  Object.freeze({ id: "warp_corridor", type: "Area", name: "Warp Corridor", color: "#0fa89c", word: "joins two doors", m: [8, 4, 18] }),
  Object.freeze({ id: "warp_door", type: "Area", name: "Warp Door", color: "#0fa89c", word: "leads into a Warp Corridor", m: [3, 2.5, 1] }),
]);
const BY_ID = new Map(LOGIC_BOXES.map((b) => [b.id, b]));
const BY_DOOR = new Map(LOGIC_BOXES.filter((b) => b.door).map((b) => [b.door, b]));      // (the Cut Boxes shaped as the game's doors, kit cut_door_*)
// ONE SIZE FOR ALL (a design decision, 2026-11-17): every Logic Box is placed as a cube this many metres a side (adult Link's height), drawn so in the 3D view and on its tile.
// The kit's `size` is the piece at scale 1, so the scale is BOX_M / size. (A Link Spot is a point in the game: only its drawing is the cube, scene.js.)
// A Safe Box is placed at its own `m` (metres: an area to stand in, stretched from there), its tile a cube as the others'. A Light Zone too (a ball 16 m across).
export const BOX_M = 1.7;
export function cubeScaleOf(piece) {
  const b = logicBoxOf(piece);
  if (!b || b.id === "link_spot") return null;
  const sz = piece && Array.isArray(piece.size) && piece.size.length === 3 && piece.size.every((v) => v > 0) ? piece.size : null;
  const m = piece && Array.isArray(piece.m) && piece.m.length === 3 ? piece.m : b.m;      // (a door's Cut Box: its door's own size, kit cut_door_*)
  return sz ? sz.map((v, i) => Math.round(((m ? m[i] : BOX_M) / v) * 1e4) / 1e4) : null;
}
const BY_TYPE = new Map(LOGIC_BOXES.filter((b) => b.id.startsWith("sw_") || b.id === "hit_box" || b.id === "song_spot" || b.id === "light_zone").map((b) => [b.type, b]));      // (a Light Zone: the game's own look-zone actor)      // (a wall or a Hit Box is one by its type: the game's own too)
export function logicBoxOf(a) {
  if (!a) return null;
  if (a.id && BY_ID.has(a.id)) return BY_ID.get(a.id);      // (a kit piece)
  const t = String(a.type || "").replace(/_MkS$/, "");
  const w = warpMarkOf(a);      // (a Warp Corridor's anchor and the warp boxes: their own colour, their own tile)
  if (w && t === "Area" && w.side === "corridor" && !w.part) return BY_ID.get("warp_corridor");
  if (w && t === "Area" && w.part === "box") return BY_ID.get("warp_door");
  if (a.spot === "link") return BY_ID.get("link_spot");      // (a placed Link Spot: its add's mark, edit/changes.js SPOT)
  if (t === "Area" && a.loadZone && typeof a.loadZone === "object") return BY_ID.get("load_zone");      // (a placed Load Zone: its add's loadZone mark, where it leads)
  if (t === "Area" && (a.oob === "safe" || a.oob === "kill")) return BY_ID.get(a.oob + "_box");      // (a placed Safe Box or Kill Box: its add's oob mark)
  if (t === "Area" && a.cutBox === true) return (a.cutShape && BY_DOOR.get(a.cutShape.door)) || BY_ID.get("cut_box");      // (a door's Cut Box: its door's tile, by the door it fits)
  if (t === "Area" && a.roomChange === true) return BY_ID.get("room_change");      // (a placed Room Change box: its add's roomChange mark)
  if (t === "Area" && a.walkBox === true) return BY_ID.get("walk_box");      // (a placed Walk Map Box: its add's walkBox mark)      // (a placed Cut Box: its add's cutBox mark)
  if (t === "Area" && a.floorBox === true) return BY_ID.get("trigger_area");      // (a placed Trigger Box: its add's floorBox mark; never the game's own Areas)
  return BY_TYPE.get(t) || null;
}
// the Toolbox tile a placed object is: a Logic Box told by its add's mark (the Link Spot, the Cut Box and the Load Zone share their type with other things of the
// game: the tile's id), anything else by its type. For the kit lookups (changes.kitPieceOf takes either): a Load Zone's name and hint are its own, not the Trigger Box's
export const tileKeyOf = (a) => { const b = a && (a.spot || a.cutBox || a.walkBox || a.loadZone || a.oob || a.lightZone || a.roomChange || warpMarkOf(a)) ? logicBoxOf(a) : null; return b ? b.id : String((a && a.type) || ""); };
// THE WARP MARK (edit/warp.js): {id?, side: "corridor" | "door", part?, end?} on a placed member of a Warp Corridor or a Warp Door, or null
export function warpMarkOf(a) {
  const w = a && a.warp;
  return w && typeof w === "object" && (w.side === "corridor" || w.side === "door") ? w : null;
}
// a member's player name, or null for a member that keeps its own (the corridor's walls, floor and sky)
export function warpNameOf(a) {
  const w = warpMarkOf(a);
  if (!w) return null;
  if (w.side === "door") return w.part === "spot" ? "Door Spot" : w.part === "box" ? "Warp Door" : null;
  const end = w.end === 2 ? "B" : w.end === 1 ? "A" : null;
  if (!w.part) return "Warp Corridor";
  if (w.part === "box" && end) return `End ${end}`;
  if (w.part === "spot" && end) return `End ${end} Spot`;
  return null;
}

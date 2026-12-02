// THE GAME'S OWN ROOMS of the map open now, for the Room picker (edit/roompick.js; a design decision, 2026-12-02): a dungeon's rooms are listed there
// by themselves, beside the rooms you make. The list comes with the layout (GET /api/layout `gameRooms`, oot/gamerooms.py: the dungeon's room table, only
// the rooms something in it carries, "Room <the game's number>" or "Boss Room", the map screen's floors); none on a field, a town or a boss stage.
// A game room PICKED is the Rooms panel's "this room alone" (lens.js pickRoom: S.rooms; rooms.js roomForNew gives what is placed its
// DefaultDungeonRoomIndex) and the camera goes to it as a click in that panel does. Nothing here is saved or changes the mod.
//   gameRooms.list() -> [{id, name, boss, floors, n}] (n: the game's objects in it, counted when asked); shown() -> {one: id | null, many: count};
//   name(id); show(id); clear(); objects(id) -> hashes
import { S } from "./state.js";
import { roomOf, pickRoom } from "./lens.js";
import { lookAtRoom } from "./rooms.js";

const rows = () => (S.data && Array.isArray(S.data.gameRooms) ? S.data.gameRooms : []);
export const gameRooms = {
  list() {
    const l = rows();
    if (!l.length) return [];
    const n = new Map();
    for (const a of S.list) { const r = roomOf(a); if (r !== null) n.set(r, (n.get(r) || 0) + 1); }
    return l.map((x) => ({ id: x.id, name: x.name, boss: !!x.boss, floors: Array.isArray(x.floors) ? x.floors : [], n: n.get(x.id) || 0 }));
  },
  name(id) { const x = rows().find((r) => r.id === id); return x ? x.name : `Room ${id}`; },
  // the game rooms the view shows alone: one (its number), or how many when the Rooms panel shows several ("none", the objects with no room, not counted)
  shown() {
    const ids = [...S.rooms].filter((r) => typeof r === "number");
    return { one: ids.length === 1 && S.rooms.size === 1 ? ids[0] : null, many: ids.length };
  },
  show(id) { pickRoom(id, false); lookAtRoom(id); },
  clear() { if (S.rooms.size) pickRoom("all", false); },
  objects(id) { const out = []; for (const a of S.list) if (roomOf(a) === id) out.push(a.hash); return out; },
};

// Link's age for a piece (a design decision, 2026-11-15). One rule for every piece, read by the panel, the 3D view and the Logic graph:
//   ageOf(a)   → "Child" | "Adult" | "Both": when it spawns. A piece shown by the game's own age flag (Sequence_IsChildhood) is that age; a piece of a
//                child or adult map (the game keeps one layout file per age for the overworld: <Area>_Child / <Area>_Adult) is that map's age; a
//                one-map area (dungeons, scenes) is both
//   ageMark(a) → the age the 3D view and the graph mark on it: only when the map does not already say it (every piece of the Child map is Child: a
//                green dot on each would say nothing), so a piece shown by the age flag, or one that is in both ages' maps
//   AGE        → {Child, Adult, Both}: the words for each
import { kindOfSet, changesApi } from "../state.js";

export const AGE_FLAG = "Sequence_IsChildhood";
export const AGE = {
  Child: { word: "Child Only", say: "Spawns for young Link" },
  Adult: { word: "Adult Only", say: "Spawns for adult Link" },
  Both: { word: "Both Ages", say: "Spawns at both ages" },
};
const mapAge = () => { const k = kindOfSet(); return k === "Child" || k === "Adult" ? k : null; };

export function ageOf(a) {
  if (!a) return null;
  if (a.cond && a.cond.flag === AGE_FLAG) return a.cond.not ? "Adult" : "Child";
  const ch = changesApi(), own = ch && ch.agesOf ? ch.agesOf(a.hash) : null;      // (an added piece: its own setting, the panel's toggle)
  if (own === "both") return "Both";
  if (own === "Child" || own === "Adult") return own;
  return mapAge() || "Both";
}
export function ageMark(a) {
  const age = ageOf(a), m = mapAge();
  if (!age || age === m) return null;
  if (age === "Both" && !m) return null;      // (a one-map area: both is what everything there is)
  return age;
}
// the age of several pieces: theirs when they all share it, else "Mixed"
export function agesOf(list) {
  const s = new Set(list.filter(Boolean).map(ageOf));
  return s.size === 1 ? [...s][0] : s.size ? "Mixed" : null;
}

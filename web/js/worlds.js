// An area's game maps per age: the copies of one place the game keeps per age (romfs/Banc/<Area>/<Area>_Child, _Adult). Fourteen overworld areas have a
// Child and an Adult map; KakarikoVillage and ZoraDomain also have a later Adult map (<Area>_Adult_Alternative, the game's version once a story step is
// done: oot/flags.py); GerudoFortress has an Adult map only; dungeons and the castle have one map for both ages.
// Each map is its own row in the Area menu (a design decision, 2026-11-16), so there is no age switch in the top bar: the old Adult | Child
// switch read as "which age my pieces spawn for", which each piece sets itself. No imports, so the tests can read it alone.
//   gameWorlds(area)      → [{name, age: "Child" | "Adult", later}], Child first, the later map last
//   mapRows(area, title)  → the Area menu's rows for an area (below)
//   isLaterWorld(name)    → true for a later map (<Area>_<Age>_Alternative): an age's map, never "both ages"

const LATER = /_(Child|Adult)_Alternative$/;
export const isLaterWorld = (name) => LATER.test(String(name || ""));

const ORDER = { Child: 0, Adult: 1 };

export function gameWorlds(area) {
  const out = [];
  for (const s of (area && area.sets) || []) {
    const m = LATER.exec(s.name);
    const age = s.kind === "Child" || s.kind === "Adult" ? s.kind : m ? m[1] : null;
    if (age) out.push({ name: s.name, age, later: !!m });
  }
  return out.sort((a, b) => ORDER[a.age] - ORDER[b.age] || a.later - b.later);
}

// THE AREA MENU'S ROWS (a design decision, 2026-11-16). An area with two or more game maps is one row per map, next to each other, Child first:
// [{set, label, age, later}]; an area with one map is one row with set null (the Area menu picks it). `title` is the area's name as a player knows it.
export function mapRows(area, title) {
  const w = gameWorlds(area);
  if (w.length < 2) return [{ set: null, label: title, age: null, later: false }];
  return w.map((x) => ({ set: x.name, label: `${title} – ${x.age}${x.later ? ", later" : ""}`, age: x.age, later: x.later }));
}

// Logic families a modder would recognise (EDITOR_UI_BRIEF.md "Logic, in families"; design section 5 Layers).
// Matched on the type name; anything unmatched is "Other logic".
export const FAMILIES = [
  { id: "triggers", name: "Triggers and events", glyph: "◆",
    re: /^(Area|TemporarySaveArea|AreaCanCallPierre|LocationArea|AtHitPerceiveAreaActor|OcarinaPoint_Base)$|Event|Entrance|^StartPos|ChangeBancBeforehand|MapIcon|Area(Box)?$/ },
  { id: "walk", name: "Walk points and paths", glyph: "●", re: /Anchor|Rail|Navi(?!Mesh)|Crawl|Route|Path/ },
  { id: "walls", name: "Invisible walls", glyph: "▮", re: /airwall/i },      // (the game's wall types, every case: oot/markers.py WALL_RE)
  { id: "camera", name: "Camera", glyph: "▣", re: /Camera|IndoorArea|ShowTo|LookAttention/ },
  { id: "spawn", name: "Spawning and navigation", glyph: "✚", re: /Forbid|Forbidden|DropKeepAway|AutoPlacement|Spawn|NavMesh|HorseSpeed|NoEscape|DungeonRoom|Generator/ },
  { id: "env", name: "Light, fog, sound, effects", glyph: "✳", re: /Fog|EnvPalette|EnvParam|LocationalLight|Dust|^EftLoc|Sound|^BGM|Bgm|Light/ },
];
export const OTHER = { id: "other", name: "Other logic", glyph: "■" };
const cache = new Map();
// the family of a Logic type (order matters: walls and camera before the general "...Area" trigger rule)
export function familyOf(type) {
  if (cache.has(type)) return cache.get(type);
  const order = ["walls", "camera", "spawn", "env", "walk", "triggers"];
  let f = OTHER;
  for (const id of order) { const x = FAMILIES.find((y) => y.id === id); if (x.re.test(type)) { f = x; break; } }
  cache.set(type, f);
  return f;
}

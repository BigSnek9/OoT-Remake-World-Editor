// The item picker's grid (MAKER.md 26): a chest's contents and an enemy's Drops as groups of tiles with each
// item's icon, searchable. From the server's item table (GET /api/items: each {value, name, group?, icon?, note?,
// proven?}, or {items: [...], groups: [names in order]}); an item with no group is sorted by its name until the table
// says (GUESS); `note`: an odd one's plain line ("Gives the next sword size, not a chosen one."), shown under the
// grid while the tile is under the mouse or focused, and in its title; `proven` other than "game": marked untested.
// The picture: the viewer's GET /api/icon?name=<stem> (oot/routes_b.py) for the table's `icon` (a texture stem), or the
// item's own value when the viewer's GET /api/icons lists it; an address (data:, http, /…) as it is; else the first letter.
//   GROUPS, groupOf(item), groupItems(items, query, order?) → [{group, items}], tile(h, item, {on, untested, run, names,
//     look: "menu" (default) | "big" (the shell's z-item: the Properties tab, MAKER 27 C5) | "pic" (the picture alone)}),
//   iconOf(item, names?) → URL | null, loadIconNames(api) → Set (the viewer's stems; empty when it can't be read)
export const GROUPS = ["Rupees & hearts", "Ammo", "Equipment", "Items", "Upgrades", "Bottles", "Masks & trade", "Quest", "Dungeon"];
const GUESS = [
  ["Dungeon", /SmallKey|BossKey|Dungeon_?Map|Compass/i],
  ["Bottles", /Bottle|Potion|Milk|BlueFire|Fairy_?Bottle/i],
  ["Masks & trade", /Mask|Pocket_?Egg|Cucco|Chicken|Cojiro|Mushroom|Potion_?Odd|Saw|Prescription|Frog|Eye_?Drops|Claim|Letter|Weird_?Egg/i],
  ["Quest", /Medallion|Kokiri_?Emerald|Goron_?Ruby|Zora_?Sapphire|Spiritual|Song|Token|Skulltula|Gerudo_?Card|Agony|Shard/i],
  ["Upgrades", /Bag|Quiver|Wallet|Scale|Gauntlet|Bracelet|Glove|Strength/i],
  ["Equipment", /Sword|Shield|Tunic|Boots/i],
  ["Rupees & hearts", /Rupee|Heart/i],
  ["Ammo", /Arrow|Seed|Bomb|Nut|Stick|Magic_?(Jar|Pot)|Bombchu/i],
];
const STEM = /^[A-Za-z0-9_]{1,80}$/;
export const iconUrl = (stem, size = 64) => `/api/icon?name=${encodeURIComponent(stem)}&size=${size}`;
export function iconOf(i, names = null) {
  const v = i && i.icon;
  if (typeof v === "string" && v) return /^(data:|https?:|\/|\.\/)/.test(v) ? v : STEM.test(v) ? iconUrl(v) : null;
  const s = i && i.value;
  return typeof s === "string" && names && names.has(s) ? iconUrl(s) : null;
}
let names = null, asking = null;
export function loadIconNames(api) {
  if (names) return Promise.resolve(names);
  if (!asking) asking = new Promise((ok) => ok(api && api.get ? api.get("/api/icons") : null))
    .then((r) => (names = new Set(r && Array.isArray(r.names) ? r.names : [])), () => { asking = null; return new Set(); });
  return asking;
}
export function groupOf(i) {
  if (i && typeof i.group === "string" && i.group) return i.group;
  const s = `${(i && i.value) || ""} ${(i && i.name) || ""}`.replace(/\s+/g, "_");
  for (const [g, re] of GUESS) if (re.test(s)) return g;
  return "Items";
}
// the items matching the query, by group in order (empty groups left out); within a group, the server's order
export function groupItems(items, query = "", order = GROUPS) {
  const s = String(query || "").trim().toLowerCase();
  const hit = (i) => !s || [i.name, i.value, i.note].some((x) => String(x || "").toLowerCase().includes(s));
  const by = new Map();
  for (const i of items) { if (!hit(i)) continue; const g = groupOf(i); if (!by.has(g)) by.set(g, []); by.get(g).push(i); }
  const names = [...order, ...[...by.keys()].filter((g) => !order.includes(g))];
  return names.filter((g) => by.has(g)).map((g) => ({ group: g, items: by.get(g) }));
}
// one tile: the icon (or its first letter), the name, a ✓ on the current one, "untested", an "i" for a note
export function tile(h, i, { on = false, untested = false, disabled = false, data = {}, run, onNote = null, names: known = null, look = "menu" } = {}) {
  const name = i.name || i.value, src = iconOf(i, known);
  const pic = src ? h("img.oe-it-icon", { src, alt: "", loading: "lazy", draggable: "false", onerror: (e) => { e.target.replaceWith(h("span.oe-it-icon.oe-it-letter", { "data-src": src }, name.slice(0, 1))); } })   // (the letter keeps the address it tried)
    : h("span.oe-it-icon.oe-it-letter", { "aria-hidden": "true" }, i.nothing ? "∅" : name.slice(0, 1));
  if (look === "pic") return h("span.oe-it-pic", { "aria-hidden": "true" }, pic);
  if (look === "big") {   // (the shell's z-item: the picture, the name under it; ✓ and the amber ring are its own)
    return h("button.z-item.oe-it-tile" + (on ? ".on" : ""), { type: "button", disabled, "aria-pressed": String(on), title: i.note ? `${name}` : name,
      "aria-label": name + (i.note ? `. ${String(i.note).replace(/\.$/, "")}.` : ""), ...data,
      onclick: () => { if (!disabled) run(); },
      onmouseenter: () => onNote && onNote(i), onfocus: () => onNote && onNote(i), onmouseleave: () => onNote && onNote(null) },
      pic, h("span.oe-it-name", name),
      untested ? h("span.z-mark.oe-it-untested", { title: "Untested" }) : null,
      i.note ? h("span.oe-it-info", { "aria-hidden": "true" }, "i") : null);
  }
  const b = h("button.oe-pm-item.oe-it-tile" + (on ? ".oe-on" : ""), { type: "button", role: "menuitem", disabled, title: i.note ? `${name}` : name,
    "aria-label": name + (i.note ? `. ${String(i.note).replace(/\.$/, "")}.` : ""), ...data,
    onclick: () => { if (!disabled) run(); },
    onmouseenter: () => onNote && onNote(i), onfocus: () => onNote && onNote(i), onmouseleave: () => onNote && onNote(null) },
    pic, h("span.oe-it-name.oe-pm-label", name),
    on ? h("span.oe-it-tick", { "aria-hidden": "true" }, "✓") : null,
    untested ? h("span.oe-it-untested", { title: "Untested" }, "untested") : null,
    i.note ? h("span.oe-it-info", { "aria-hidden": "true" }, "i") : null);
  return b;
}

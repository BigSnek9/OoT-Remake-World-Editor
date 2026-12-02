// Wires in icons and one or two words (v1.0; a design decision, 2026-11-14). One table for every place a wire shows: the piece panel's diagrams, the card on a wire,
// the tip while dragging one, the wires drawn in the view (wires.js draws these same paths on its canvas).
// Every icon is path data only (16 x 16, stroked), so it is an SVG here and a Path2D there.
const circle = (cx, cy, r) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`;
export const PATH = {
  // what sets it off
  switch: "M3.5 10h9a1 1 0 0 1 1 1v1.5a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1V11a1 1 0 0 1 1-1zM5 10V8.2a3 3 0 0 1 6 0V10",
  torch: "M8 2.2c1.8 2 2.9 3.4 2.9 5a2.9 2.9 0 0 1-5.8 0c0-1 .5-1.8 1.2-2.5.2 1 .7 1.5 1.3 1.5 0-1.4-.2-2.6.4-4ZM6.2 11.5h3.6l-.8 3h-2Z",
  broken: circle(7, 9.5, 4.3) + "M10.1 6.4l1.7-1.7M12.6 1.9v1.4M14.1 3.6h-1.4M13.6 2.4l-.8.8",      // (a bomb: a piece that breaks, oot/breaks.py)
  struck: circle(8, 8, 5.5) + circle(8, 8, 2.2),      // (a target: a Hit Box, oot/hitbox.py)
  song: circle(4.5, 12, 2) + circle(11.5, 10.5, 2) + "M6.5 12V3.8l7-1.6v8.3",      // (two notes: a Song Spot, oot/ocarina.py)
  door: "M3 14V4.5a5 5 0 0 1 10 0V14M2 14h12M6 14V8M8 14V6.5M10 14V8",      // (a door Link goes through, oot/trigger.py DOOR: the Toolbox's Doors icon, maker/pieces.js)
  // (the enemy Triggers, oot/enemywhen.py: the enemy's own colour, an icon each)
  foe_hit: "M8 1.8v3M8 11.2v3M1.8 8h3M11.2 8h3M3.6 3.6l2.1 2.1M10.3 10.3l2.1 2.1M3.6 12.4l2.1-2.1M10.3 5.7l2.1-2.1",      // (a burst)
  foe_hurt: "M8 13.6S2.4 10.3 2.4 6.3A2.9 2.9 0 0 1 8 5a2.9 2.9 0 0 1 5.6 1.3c0 4-5.6 7.3-5.6 7.3ZM8 5 6.9 7.6 9 9.1 7.9 11.5",      // (a cracked heart)
  foe_stun: "M9.2 1.5 4.3 9h3.6l-1.1 5.5L11.7 7H8.1z",      // (a bolt)
  foe_low: "M8 13.6S2.4 10.3 2.4 6.3A2.9 2.9 0 0 1 8 5a2.9 2.9 0 0 1 5.6 1.3c0 4-5.6 7.3-5.6 7.3ZM3.2 9h9.6",      // (a heart, half)
  foe_by: "M2.5 13.5 11 5M7.8 4.6H11.4V8.2M2.5 11v2.5H5",      // (an arrow in flight)
  foe_aware: `M1.5 9.5s2.4-3.8 6.5-3.8 6.5 3.8 6.5 3.8-2.4 3.8-6.5 3.8-6.5-3.8-6.5-3.8z${circle(8, 9.5, 1.6)}M8 1.3v2.2M4.6 2.3l1 1.7M11.4 2.3l-1 1.7`,      // (an eye that opens: it notices Link)
  foe_calm: "M3.5 4.5h4.2l-4.2 4.3h4.2M9.3 8.5h3.2l-3.2 3.3h3.2",      // (z z: it gives up and settles)
  foe_guard: "M8 1.8 13 3.8v4c0 3.2-2.2 5.3-5 6.4-2.8-1.1-5-3.2-5-6.4v-4zM8 4.5v6.3",      // (a shield: it blocks)
  foe_react: "M8 1.5l1.5 4.5L14 8l-4.5 1.5L8 14l-1.5-4.5L2 8l4.5-1.5z",      // (a flash: it plays a reaction)
  enemies: `M8 2.5a4.5 4.5 0 0 0-4.5 4.5c0 1.6.8 2.6 1.7 3.3v2.2h5.6v-2.2c.9-.7 1.7-1.7 1.7-3.3A4.5 4.5 0 0 0 8 2.5Z${circle(6.2, 7.3, 0.8)}${circle(9.8, 7.3, 0.8)}`,
  chest: "M3.5 7h9a1 1 0 0 1 1 1v4.5a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1zM2.6 7.4 4 3.5h8l1.4 3.9M8 7v2.5",
  near: "M6 2.5h6.5a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H6M2 8h7M6.5 5.5 9 8l-2.5 2.5",
  load: "M3 13.5h10M4.5 13.5v-10h7v10M9.5 8.5h.01M1.5 8H7M5 6l2 2-2 2",      // (Link enters the area: a doorway, an arrow in)
  talk: "M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z",      // (Talked to: the Dialogue tab's speech box, dialogue.js "say")
  flag: "M4 14V2.5M4 3h8l-1.8 2.7L12 8.5H4",      // (a Flag: the Dialogue tab's Set a flag, dialogue.js "flag")
  check: `${circle(8, 4.8, 2.4)}M3 14c0-3 2.2-5.2 5-5.2s5 2.2 5 5.2`,      // (Link's state, oot/checks.py: Link himself, a figure)
  // what it does
  flame: "M8 1.8c2.3 2.4 3.7 4.2 3.7 6.4a3.7 3.7 0 0 1-7.4 0c0-1.4.7-2.4 1.6-3.3.2 1.3.8 2 1.6 2 0-1.8-.3-3.3.5-5.1Z",
  flameoff: null,   // (the flame, struck through: below)
  gateopen: "M3 13.5v-10h10v10M8 11.2V6.3M6 8.2l2-2 2 2",
  gateclose: "M3 13.5v-10h10v10M8 6.3v4.9M6 9.2l2 2 2-2",
  unlock: "M4.5 7.5h7a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1zM5.5 7.5V5.3a2.5 2.5 0 0 1 4.9-.7",
  lock: "M4.5 7.5h7a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1zM5.5 7.5v-2a2.5 2.5 0 0 1 5 0v2",
  appear: `M1.8 8s2.3-4 6.2-4 6.2 4 6.2 4-2.3 4-6.2 4-6.2-4-6.2-4z${circle(8, 8, 1.7)}`,
  vanish: null,
  move: "M2.5 8h11M10.5 5l3 3-3 3M5.5 5l-3 3 3 3",
  fall: "M8 2v8M4.8 6.8 8 10l3.2-3.2M3 13.5h10",      // (a ladder or a log that falls)
  rise: "M8 14V6M4.8 9.2 8 6l3.2 3.2M3 2.5h10",      // (a ladder that goes back up: the fall turned over)
  warp: `${circle(8, 3.6, 1.6)}M8 5.2v4.3M5.6 7h4.8M6.2 14l1.8-4.5 1.8 4.5M2 12.5c1.6 1.4 10.4 1.4 12 0`,      // (Teleport Link: a figure standing on a spot)
  // a wire's own switches
  sound: "M2.5 6h2.4L8.5 3v10L4.9 10H2.5zM10.6 5.6a3.4 3.4 0 0 1 0 4.8M12.4 3.8a6 6 0 0 1 0 8.4",      // (Play Sound: a speaker)
  clock: `${circle(8, 8, 5.8)}M8 4.6V8l2.3 1.7`,      // (Wait)
  // (the things a cutscene step does at once, oot/cutscene.py ACT_KEYS: a flag's step is the flag above, the time's the clock)
  rupee: "M8 1.8 11.6 5v6L8 14.2 4.4 11V5zM8 4.6l1.7 1.5v3.8L8 11.4 6.3 9.9V6.1z",
  // (what an enemy is told, oot/enemywhen.py ORDERS: a heart for its health, the shield for hurt or not, the eye for its sight; heal is the heal above)
  foe_dmg: "M8 13.6S2.4 10.3 2.4 6.3A2.9 2.9 0 0 1 8 5a2.9 2.9 0 0 1 5.6 1.3c0 4-5.6 7.3-5.6 7.3ZM6.3 9h3.4",      // (a heart, a minus)
  foe_life: "M8 13.6S2.4 10.3 2.4 6.3A2.9 2.9 0 0 1 8 5a2.9 2.9 0 0 1 5.6 1.3c0 4-5.6 7.3-5.6 7.3ZM6.3 8.2h3.4M6.3 9.9h3.4",      // (a heart, an equals)
  foe_full: "M8 13.6S2.4 10.3 2.4 6.3A2.9 2.9 0 0 1 8 5a2.9 2.9 0 0 1 5.6 1.3c0 4-5.6 7.3-5.6 7.3ZM5.4 8.9 7.3 10.8 10.8 7.3",      // (a heart, a tick)
  foe_kill: `M8 2.5a4.5 4.5 0 0 0-4.5 4.5c0 1.6.8 2.6 1.7 3.3v2.2h5.6v-2.2c.9-.7 1.7-1.7 1.7-3.3A4.5 4.5 0 0 0 8 2.5ZM5.6 6.6l1.4 1.4M7 6.6 5.6 8M9 6.6l1.4 1.4M10.4 6.6 9 8`,      // (a skull, its eyes crossed)
  foe_shield: "M8 1.8 13 3.8v4c0 3.2-2.2 5.3-5 6.4-2.8-1.1-5-3.2-5-6.4v-4zM5.5 8.1 7.3 9.9l3.2-3.2",      // (a shield, a tick)
  foe_unshield: null,      // (the shield, struck through: below)
  foe_blind: null,      // (the eye, struck through: below)
  foe_home: "M2.5 8 8 3l5.5 5M4 7v6.5h8V7M6.8 13.5v-3.3h2.4v3.3",      // (a house: it goes home)
  foe_angry: `${circle(8, 8, 6)}M8 4.6v4.2M8 11.2v.4`,      // (a "!": it attacks)
  heal: "M8 13.6S2.4 10.3 2.4 6.3A2.9 2.9 0 0 1 8 5a2.9 2.9 0 0 1 5.6 1.3c0 4-5.6 7.3-5.6 7.3ZM8 7.3v3.4M6.3 9h3.4",      // (a heart, a plus)
  magic: "M6.5 2.5h3M7 2.5v2.4C5 5.6 3.6 7.3 3.6 9.4a4.4 4.4 0 0 0 8.8 0c0-2.1-1.4-3.8-3.4-4.5V2.5M4 10h8",      // (a jar of green magic)
  save: "M3 2.5h8.2l1.8 1.8v9.2H3zM5.5 2.5V6h5V2.5M5 13.5v-4h6v4",
  shake: "M5.5 3.5h5v9h-5zM3 5v6M13 5v6M1 6.5v3M15 6.5v3",      // (a box, shaking)
  rumble: "M5 5h6a3 3 0 0 1 2.9 3.8l-.8 2.9a1.4 1.4 0 0 1-2.4.6L9.4 10.5H6.6l-1.3 1.8a1.4 1.4 0 0 1-2.4-.6l-.8-2.9A3 3 0 0 1 5 5zM5.2 7v2M4.2 8h2M10.6 7.4h.01M11.6 8.6h.01",      // (a pad)
  weather: "M4.6 10.5a2.8 2.8 0 0 1-.2-5.6 3.8 3.8 0 0 1 7.3.9 2.4 2.4 0 0 1 .3 4.7M8.6 8.2 7 11h2.2L7.6 14",      // (a cloud, lightning)
  camera: "M3.1 4.5h6.3a1.6 1.6 0 0 1 1.6 1.6v4.3a1.6 1.6 0 0 1-1.6 1.6H3.1a1.6 1.6 0 0 1-1.6-1.6V6.1a1.6 1.6 0 0 1 1.6-1.6zM11 7.2l3.5-2v6.1L11 9.3",
  pin: "M8 10v4.3M5.3 2.5h5.4l-.8 3.7 2 3.8H4.1l2-3.8z",
  pencil: "M10.6 2.9l2.5 2.5-7.6 7.6-3.1.6.6-3.1zM9.2 4.3l2.5 2.5",      // (naming a piece or a node)
  loop: "M12.5 6.5A4.7 4.7 0 0 0 4 5.3L3 6.5M3 3.3v3.2h3.2M3.5 9.5A4.7 4.7 0 0 0 12 10.7l1-1.2M13 12.7V9.5H9.8",
  x: "M4.5 4.5l7 7M11.5 4.5l-7 7",
  // (Tidy and Fit: NPC Dialogue's chart tools' own, dialogue.js; one icon for one job across the tool)
  tidy: "M3 3.5h4v4H3zM9 8.5h4v4H9zM5 7.5v3h4",
  fit: "M3 6V3h3M10 3h3v3M13 10v3h-3M6 13H3v-3",
  bin: "M2.8 4.5h10.4M6.3 4.5V2.8h3.4v1.7M4.3 4.5l.7 8.9h6l.7-8.9M6.9 7v4.2M9.1 7v4.2",      // (Delete: a bin with its lid)
  plus: "M8 3.5v9M3.5 8h9",
  copy: "M6 6h7.5v7.5H6zM3.5 10V3.5H10",      // (Same for others: a step copied onto more objects, story.js)
  chevron: "M6 3.5 10.5 8 6 12.5",
  bars: "M3 2.5v11M6.3 2.5v11M9.7 2.5v11M13 2.5v11M2 13.5h12",   // (Seal Bars: upright bars on a sill)
  arrow: "M2.5 8h10M9 4.5 12.5 8 9 11.5",
  wire: `M3 13c3-1 3.5-4 5-5.5S11 5 13 3${circle(13, 3, 1.3)}${circle(3, 13, 1.3)}`,
  // the Logic graph's own: Go to (a target), Pick in 3D (a pointer), Undo / Redo, Follows the switches (a toggle), Pop out / Anchor back
  model: "M8 2.2l4.6 2.6v5.1L8 12.5 3.4 9.9V4.8zM3.4 4.8 8 7.4l4.6-2.6M8 7.4v5.1M1.8 10.9c.9 1.7 3.3 2.9 6.2 2.9s5.3-1.2 6.2-2.9M12.9 12.6l1.3-1.7-2-.5",      // (a model, turning: the model viewer; a design decision, 2026-11-17)
  find: `${circle(8, 8, 4.3)}M8 1.5v3M8 11.5v3M1.5 8h3M11.5 8h3`,
  pick: "M3.5 2.5l9 4.2-3.8 1.3 2.6 4.4-1.7 1-2.6-4.4L4.4 12.2Z",
  eye: `M1.5 8s2.4-4.3 6.5-4.3S14.5 8 14.5 8s-2.4 4.3-6.5 4.3S1.5 8 1.5 8z${circle(8, 8, 1.9)}`,      // (Look through it: a Camera object's shot, story.js)
  undo: "M5.5 3.5 2.5 6.5l3 3M2.5 6.5h7a3.5 3.5 0 0 1 0 7H7",
  redo: "M10.5 3.5l3 3-3 3M13.5 6.5h-7a3.5 3.5 0 0 0 0 7H9",
  follow: `M5 5h6a3 3 0 0 1 0 6H5a3 3 0 0 1 0-6z${circle(11, 8, 1.6)}`,
  popout: "M9 2.5h4.5V7M13.5 2.5 8 8M11.5 9.5v3a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1h3",
  dockin: "M2.5 3.5h11v9h-11zM6.5 3.5v9M12 8H9M10.3 6.3 8.6 8l1.7 1.7",
};
const SLASH = "M2.5 2.5l11 11";
PATH.flameoff = PATH.flame + SLASH;
PATH.vanish = PATH.appear + SLASH;
PATH.barsoff = PATH.bars + SLASH;
PATH.moveoff = PATH.move + SLASH;      // (a lift that stops: its Start, struck through)
PATH.foe_unshield = PATH.foe_guard + SLASH;
PATH.foe_blind = PATH.eye + SLASH;
// what a Then does: a verb and an icon; `off`: it is the slot that takes a thing away (drawn in the "off" colour)
export const FX = {
  firewall_on: { label: "Turn on", icon: "flame" }, firewall_off: { label: "Turn off", icon: "flameoff", off: true },
  gate_open: { label: "Open", icon: "gateopen" }, gate_close: { label: "Close", icon: "gateclose", off: true },
  door_unlock: { label: "Unlock", icon: "unlock" }, door_lock: { label: "Lock", icon: "lock", off: true },
  enemy_appear: { label: "Appear", icon: "appear" }, enemy_disappear: { label: "Disappear", icon: "vanish", off: true },
  chest_appear: { label: "Appear", icon: "appear" }, platform_start: { label: "Start moving", icon: "move" }, platform_stop: { label: "Stop", icon: "moveoff", off: true },
  chest_disappear: { label: "Disappear", icon: "vanish", off: true },      // (a chest taken away: its prefab's PrefabAllDelete, oot/multi.py OFF_THENS)
  seal_on: { label: "Appear", icon: "bars" }, seal_off: { label: "Open", icon: "barsoff", off: true },      // (was "Go away" until 2026-11-17: it takes Seal Bars away only, the way a gate opens; the graph's "Open" verb joins it with gate_open)
  box_on: { label: "Appear", icon: "appear" }, box_off: { label: "Disappear", icon: "vanish", off: true },      // (a Trigger Box that goes away: its Off, as an enemy's)
  rupeegate_on: { label: "Appear", icon: "appear" }, rupeegate_off: { label: "Disappear", icon: "vanish", off: true },      // (a Silver Rupee Gate: the graph's Do "Appear" node takes it with the rest)
  ladder_fall: { label: "Fall", icon: "fall" }, log_fall: { label: "Fall", icon: "fall" },      // (a ladder and the Deku Tree's Falling Log: oot/falls.py)
  ladder_up: { label: "Go back up", icon: "rise", off: true },      // (a fallen ladder sent back up: its group's flag cleared, oot/multi.py)
  torch_light: { label: "Light", icon: "flame" }, torch_out: { label: "Put out", icon: "flameoff", off: true },      // (a torch put out from a wire: forced out, as the game forces its fires out)      // (a torch lit from a wire, as the Deku Tree lights its own)
  teleport: { label: "Teleport Link", icon: "warp" },      // (a Link Spot: the screen goes black, Link is put on it, it comes back. oot/trigger.py TELEPORT)
  door_channel: { label: "TP Channel", icon: "door" },      // (a door's TP Channel changes: it leads to that channel's other door from then on. oot/trigger.py DOOR_CHANNEL)
  // (an enemy is told to do something, oot/enemywhen.py ORDERS: its own AI does it once each time the wire turns on)
  foe_dmg: { label: "Hurt", icon: "foe_dmg", off: true }, foe_heal: { label: "Heal", icon: "heal" }, foe_life: { label: "Set health", icon: "foe_life" },
  foe_full: { label: "Fill health", icon: "foe_full" }, foe_kill: { label: "Defeat", icon: "foe_kill", off: true },
  foe_shield: { label: "Can't be hurt", icon: "foe_shield" }, foe_unshield: { label: "Can be hurt", icon: "foe_unshield", off: true },
  foe_blind: { label: "Can't see Link", icon: "foe_blind", off: true }, foe_see: { label: "Sees again", icon: "eye" },
  foe_home: { label: "Go home", icon: "foe_home" }, foe_angry: { label: "Attack Link", icon: "foe_angry" },
};
export const fxOf = (then) => FX[then] || { label: "Change", icon: "arrow" };
// what a source did, as one word (a switch that is shot or struck is "hit")
export const DID = { switch: (type) => (/SwitchHit|EyeSwitch/.test(type || "") ? "hit" : "pressed"), torch: () => "lit", enemies: () => "defeated", chest: () => "opened", near: () => "entered", broken: () => "broken", struck: () => "hit", song: () => "played", door: () => "opened", foe_hit: () => "hit", foe_hurt: () => "hurt", foe_stun: () => "stunned", foe_low: () => "low on health", foe_by: () => "hit by its attack", foe_aware: () => "aware of Link", foe_calm: () => "calm again", foe_guard: () => "blocking", foe_react: () => "reacting", load: () => "entered the area" };
export const didOf = (when, type) => (DID[when] || (() => "set off"))(type);
export const COLOR = { on: "#46c2d3", off: "#ef8f5f" };
// what can set a thing off, by kind: its heading and its colour (the When lists, the Encounter tab's causes, the Logic page, the wires in 3D). ONE COLOUR PER KIND
// EVERYWHERE (a design decision, 2026-12-02): the Toolbox's own (style.css --k-*: a switch and a torch the switches', a chest treasure's, a Trigger Box, a Hit Box and a
// Song Spot the logic boxes', a breakable the props'); the kinds with no object: Link and his state violet, a talk Dialogue's yellow, a flag Logic's teal
export const K = { enemies: "#ef7672", switches: "#f0b452", logic: "#a898ff", doors: "#56cfe0", platforms: "#5fc9a0", climbing: "#74a7ff", hazards: "#ff8f55", treasure: "#e2b750",
  props: "#9aa3b2", plants: "#7fcf6c", buildings: "#cfa57f", structures: "#b9ae9d", cliffs: "#a3968a", people: "#f47c9b", link: "#a98bf0", talk: "#e8c84a", flags: "#3fc1b0" };
export const WHEN_KINDS = { load: ["Link", K.link], talk: ["People", K.talk], flag: ["Flags", K.flags], check: ["Link's state", K.link], near: ["Trigger boxes", K.logic], switch: ["Switches", K.switches], torch: ["Torches", K.switches], chest: ["Chests", K.treasure], enemies: ["Enemies", K.enemies], broken: ["Breakables", K.props], struck: ["Hit Boxes", K.logic], song: ["Song Spots", K.logic], door: ["Doors", K.doors],
  foe_hit: ["Enemy hit", K.enemies], foe_hurt: ["Enemy hurt", K.enemies], foe_stun: ["Enemy stunned", K.enemies], foe_low: ["Enemy low health", K.enemies], foe_by: ["Enemy hit by", K.enemies],
  foe_aware: ["Enemy notices", K.enemies], foe_calm: ["Enemy gives up", K.enemies], foe_guard: ["Enemy blocks", K.enemies], foe_react: ["Enemy reacts", K.enemies] };
// the enemy Triggers (oot/enemywhen.py KINDS, the same order): a Stalfos's own When stays "defeated", these are picked in the Logic graph
export const ENEMY_WHENS = ["foe_hit", "foe_hurt", "foe_stun", "foe_low", "foe_by", "foe_aware", "foe_calm", "foe_guard", "foe_react"];
// what an enemy can be told (oot/enemywhen.py ORDERS, the same order); NUM: the ones with an amount of its own life
export const ENEMY_ORDERS = ["foe_dmg", "foe_heal", "foe_life", "foe_full", "foe_kill", "foe_shield", "foe_unshield", "foe_blind", "foe_see", "foe_home", "foe_angry"];
export const ORDER_NUM = new Set(["foe_dmg", "foe_heal", "foe_life"]);
// A DOOR'S TP CHANNEL (oot/trigger.py DOOR_CHANNEL, oot/tpdoor.py; a design decision, 2026-12-02): a Then with a number, as an order with an amount: its slot is the door,
// the Then and the channel (then.amount, CHANNEL[0]..CHANNEL[1]); the words after the door's name
export const CHANNEL_THEN = "door_channel";
export const CHANNEL = [1, 99];
export const channelOk = (v) => Number.isInteger(v) && v >= CHANNEL[0] && v <= CHANNEL[1];
export const channelSay = (n = null, many = false) => (n === null || n === undefined ? (many ? "change their TP Channel" : "changes its TP Channel") : `${many ? "lead" : "leads"} to TP Channel ${n}`);
// an enemy When's detail (oot/enemywhen.py DETAIL, in the When's flag): low health's percent, the attack, the reaction
export const FOE_DETAIL = new Set(["foe_low", "foe_by", "foe_react"]);

export const wi = (name, cls = "wi") => `<svg viewBox="0 0 16 16" class="${cls}" aria-hidden="true"><path d="${PATH[name] || PATH.arrow}"/></svg>`;
export function wiEl(name, cls = "wi") {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 16 16");
  s.setAttribute("class", cls);
  s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", PATH[name] || PATH.arrow);
  s.append(p);
  return s;
}

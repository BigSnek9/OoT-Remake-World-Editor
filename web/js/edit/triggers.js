// "When … then …" (the editing tools; MAKER.md 15 C, MAKER 27 step C4): what sets a piece off. Wired in the Logic panel (story.js) and with the wire handle
// (wirehandle.js); this is their backend. The When tiles that once stood in the Properties window (a chest's Appears, a gate's Opens, a platform's
// Starts, an enemy's Appears, a door's Lock) are gone, so wiring is not shown in Properties (a design decision, 2026-11-15, confirmed
// 2026-11-24). One trigger per piece, one undo step each.
//
// The backend (documented in web\js\README.md, "When … then …"): what can be built comes from the server's
// GET /api/triggers ({when, then, combos: [{when, then, buildable, via, pieces, byHow, proven, several, gates, reason}]});
// only `buildable` combos are offered, so a kind the server or the characters code switches on (a logic provider for enemies, a platform
// start) appears in the card with no change here. Kept in the document as the server's trigger change through
// editor.changes.trigger(piece, {when, on, then}) / triggerOf(piece). Untested in the game beyond the proven presets.
//   installTriggerCard(editor, changes, {links, properties, data})
//     → {open(piece) (the piece in the Logic graph; with no graph, the Properties window on its tab), backend, untestedOf(a), tabOf(a), pending, dispose}
//   triggerBackend(editor, changes, {data}) → {ready, data, use(d), thenOf(a), options(a), comboFor(a, when), fits(piece, when, x),
//     get(piece), set(piece, when, on), setRule(piece, {needs?, latch?}), rulesOf(piece), howOf(piece), unproven(piece),
//     canWire(a), wireCheck(from, to), wire(from, to)}   (MAKER 30 C1: the wire handle, wirehandle.js)
// MAKER 30 C2: on a piece waiting for 2 or more, "Needs: All of them / Any one" and "Stays solved / Resets if turned off"
// (hidden with one; a chest that appeared stays, so it has no Resets). Kept as the server's `when.needs: "any"` and
// `then.latch: "resets"` (defaults left out). What the build can do comes from the combo's `needs` / `latch` lists in
// GET /api/triggers (the server's A2; left out: only All, only Stays); a choice it can't build is greyed with why.
import { pieceName, shownName } from "./labels.js";
import { countNames, normHash } from "./changes.js";
import { typeOf, isChest, isEnemy, isTorch, isPlatform, isSwitchy } from "./chestlinks.js";
import { ENEMY_WHENS, ENEMY_ORDERS, FX, CHANNEL_THEN, channelSay } from "./wireicons.js";
import { orderSay as foeOrderSay, foeDid } from "./foewords.js";
// (and a door's TP Channel, wireicons.js CHANNEL_THEN: a numbered Then of a door, a slot of its own as an order is)
const orderSay = (k, n = null, many = false) => (k === CHANNEL_THEN ? channelSay(n, many) : foeOrderSay(k, n, many));
const ORDER_SET = new Set([...ENEMY_ORDERS, CHANNEL_THEN]);      // (what an enemy can be told: oot/enemywhen.py ORDERS, each a slot of its own, changes.js slotOfThen)

// What GET /api/triggers answered on 2026-11-12 (only the buildable combos): used until the server answers, or when it
// has no such route. The server's answer always wins.
export const DEFAULT_TRIGGERS = Object.freeze({
  when: [{ kind: "switch", label: "A switch is pressed or hit" }, { kind: "torch", label: "A torch is lit" }, { kind: "enemies", label: "Enemies are defeated" }],
  then: [{ kind: "chest_appear", label: "A chest appears" }, { kind: "gate_open", label: "A gate opens" }, { kind: "platform_start", label: "A platform starts moving" }],
  combos: [
    { when: "switch", then: "chest_appear", buildable: true, via: "preset", pieces: ["Obj_StepSwitch_A_01", "Obj_SwitchHit_A_05"],
      byHow: { drop: ["Obj_SwitchHit_A_05"], magic: ["Obj_StepSwitch_A_01"] }, several: false, proven: { Obj_SwitchHit_A_05: "game", Obj_StepSwitch_A_01: "game" } },
    { when: "switch", then: "gate_open", buildable: true, via: "preset", pieces: ["Obj_EyeSwitch_A_02", "Obj_StepSwitch_A_01"], byHow: {}, several: false,
      proven: { Obj_EyeSwitch_A_02: "no", Obj_StepSwitch_A_01: "game" },
      gates: { Obj_StepSwitch_A_01: "Obj_ForestTemple_SwitchShutter_A_02", Obj_EyeSwitch_A_02: "Obj_SwitchShutter_A_05" } },
    { when: "torch", then: "chest_appear", buildable: true, via: "preset", pieces: ["Obj_CandleStick_A_02"], byHow: { magic: ["Obj_CandleStick_A_02"] },
      several: false, proven: { Obj_CandleStick_A_02: "no" } },
  ],
});

// the words a player sees (MAKER.md 13: short, plain, no internal names)
const WHEN_WORDS = {
  switch: { tile: "Switch pressed", one: "a switch", pick: "Pick a switch!", many: "Pick switches!", none: "Place a switch first!", used: "All switches here are used!", not: "Not a switch", soon: "Switches can't do this yet" },
  torch: { tile: "Torch lit", one: "a torch", pick: "Pick a torch!", many: "Pick torches!", none: "Place a torch first!", used: "All torches here are used!", not: "Not a torch", soon: "Torches can't do this yet" },
  enemies: { tile: "Enemies defeated", one: "an enemy", pick: "Pick an enemy!", many: "Pick the enemies!", none: "Place an enemy first!", used: "All enemies here are used!", not: "Not an enemy", soon: "Enemies can't do this yet" },
  chest: { tile: "Chest opened", one: "a chest", pick: "Pick a chest!", many: "Pick chests!", none: "Place a chest first!", used: "All chests here are used!", not: "Not a chest", soon: "Chests can't do this yet" },
  // (the server: Link walking into a Trigger Box, kit piece `trigger_area`, type Area; named as the
  // Toolbox names the piece)
  near: { tile: "Trigger Box entered", one: "a Trigger Box", pick: "Pick a Trigger Box!", many: "Pick Trigger Boxes!", none: "Place a Trigger Box first!", used: "All Trigger Boxes here are used!", not: "Not a Trigger Box", soon: "Trigger Boxes can't do this yet" },
  // (Link enters the area, oot/trigger.py LOAD: no piece to pick; its tile turns it on and off)
  load: { tile: "Link enters the area", one: "nothing", pick: "", many: "", none: "", used: "", not: "", soon: "Link entering the area can't do this yet" },
};
// (a When the game doesn't do yet (in-game tests): its tile is greyed with this line in place of the flask, a When already
// set keeps it, with the line; a wire made from it says so. Take a kind out once it works. "near" came out on
// 2026-11-13: an in-game test saw a Trigger Box make an enemy appear (the server's 0b4eea6, floorBox; the combo is proven "game").)
export const WHEN_NOT_YET = "Not working yet";
export const WHEN_BROKEN = new Set();
// (a refused pick says why, MAKER 16: what each kind is called, and what the target does)
const KIND_PLURAL = { switch: "Switches", torch: "Torches", enemies: "Enemies", chest: "Chests", near: "Trigger Boxes", broken: "Breakables", struck: "Hit Boxes", door: "Doors", song: "Song Spots", ...Object.fromEntries(ENEMY_WHENS.map((k) => [k, "Enemies"])) };
const THEN_VERB = { chest_appear: "make a chest appear", gate_open: "open a gate", platform_start: "start a platform", door_unlock: "unlock a door", enemy_appear: "make an enemy appear",
  firewall_on: "turn on a fire wall", firewall_off: "turn off a fire wall", gate_close: "close a gate", door_lock: "lock a door", enemy_disappear: "make an enemy go",
  seal_on: "bring up seal bars", seal_off: "open seal bars", box_on: "make a Trigger Box appear", rupeegate_on: "make a Silver Rupee Gate appear",
  ladder_fall: "make a ladder fall", ladder_up: "send a ladder back up", log_fall: "make a log fall", torch_light: "light a torch", torch_out: "put a torch out", box_off: "make a Trigger Box go away", rupeegate_off: "make a Silver Rupee Gate go away", platform_stop: "stop a lift", chest_disappear: "make a chest disappear", teleport: "teleport Link",
  foe_dmg: "hurt an enemy", foe_heal: "heal an enemy", foe_life: "set an enemy's health", foe_full: "fill an enemy's health", foe_kill: "defeat an enemy",
  foe_shield: "stop an enemy being hurt", foe_unshield: "let an enemy be hurt again", foe_blind: "stop an enemy seeing Link", foe_see: "let an enemy see Link again",
  foe_home: "send an enemy home", foe_angry: "make an enemy attack Link", door_channel: "change a door's TP Channel" };
const orderBare = (k) => orderSay(k);      // (an order without its amount: "takes damage", foewords.js)
const art = (n) => `${/^[aeiou]/i.test(n) ? "an" : "a"} ${n}`;
const either = (names) => (names.length <= 1 ? names.join("") : `${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}`);
const THEN_WORDS = {
  // (an enemy is told: oot/enemywhen.py ORDERS, words of foewords.js)
  ...Object.fromEntries(ENEMY_ORDERS.map((k) => [k, { item: `${FX[k].label} when…`, noun: "enemy", plain: `The enemy ${orderBare(k)}.` }])),
  chest_appear: { item: "Appears when…", noun: "chest", plain: "The chest appears.", drop: "The chest drops in.", magic: "The chest appears by magic." },
  gate_open: { item: "Opens when…", noun: "gate", plain: "The gate opens." },   // (whether it stays open: resetsSay, the slot's Stays done)
  platform_start: { item: "Starts when…", noun: "platform", plain: "The platform starts moving.", once: "The platform moves once." },
  door_unlock: { item: "Unlocks when…", noun: "door", plain: "The door unlocks." },   // (a locked door, MAKER 21; locks.js "Lock it…")
  enemy_appear: { item: "Appears when…", noun: "enemy", plain: "The enemy appears." },   // (MAKER 24: the enemy card's Appears)
  // (MAKER 36: the second slots, and the fire wall)
  firewall_on: { item: "Turns on when…", noun: "fire wall", plain: "The fire wall turns on." },
  firewall_off: { item: "Turns off when…", noun: "fire wall", plain: "The fire wall turns off." },
  gate_close: { item: "Closes while…", noun: "gate", plain: "The gate closes." },
  door_lock: { item: "Locks when…", noun: "door", plain: "The door locks." },
  enemy_disappear: { item: "Goes when…", noun: "enemy", plain: "The enemy goes." },
  // (Seal Bars: the game's enemy counter, the purple bars across a way)
  seal_on: { item: "Appear when…", noun: "seal bars", plain: "The bars come up." },
  seal_off: { item: "Open when…", noun: "seal bars", plain: "The bars open." },
  box_on: { item: "Appear when…", noun: "Trigger Box", plain: "The Trigger Box appears." },      // (a Trigger Box that appears later: until then stepping into it does nothing. A design decision, 2026-11-15)
  // (a Silver Rupee Gate that appears later, its rupees with it; until then it is not there, e.g. after a Deku Baba is defeated (a design decision, 2026-11-15). oot/signals.py rupee_gates)
  rupeegate_on: { item: "Appear when…", noun: "Silver Rupee Gate", plain: "The gate and rupees appear." },
  // (the Deku Tree's Falling Ladder and Falling Log, and a torch lit from a wire: a design decision, 2026-11-20. oot/falls.py, oot/multi.py TORCH_THENS)
  ladder_fall: { item: "Fall when…", noun: "ladder", plain: "The ladder falls." },
  ladder_up: { item: "Go back up when…", noun: "ladder", plain: "The ladder glides back up to where it stood." },      // (its group's flag cleared: oot/multi.py "ladder_up")
  log_fall: { item: "Fall when…", noun: "log", plain: "The log falls and breaks." },
  torch_light: { item: "Light when…", noun: "torch", plain: "The torch lights." },
  // (the Off of each, so any When can set each one off, as for everything else (a design decision, 2026-11-25). oot/multi.py TORCH_THENS, BOX_THENS, RUPEE_THENS)
  torch_out: { item: "Go out when…", noun: "torch", plain: "The torch goes out." },
  box_off: { item: "Go away when…", noun: "Trigger Box", plain: "The Trigger Box goes away." },
  rupeegate_off: { item: "Go away when…", noun: "Silver Rupee Gate", plain: "The gate goes away." },
  platform_stop: { item: "Stop when…", noun: "lift", plain: "The lift goes back to its start and stays." },
  chest_disappear: { item: "Disappear when…", noun: "chest", plain: "The chest disappears." },
  // (Teleport Link: the screen goes black, Link is put on the Link Spot facing its way, the screen comes back. Each time. oot/trigger.py TELEPORT)
  teleport: { item: "Teleport here when…", noun: "Teleport Spot", plain: "Link teleports here." },
  // (a door's TP Channel: from then on it leads to that channel's other door. oot/trigger.py DOOR_CHANNEL)
  door_channel: { item: "Change TP Channel when…", noun: "door", plain: "The door leads to another TP Channel." },
};
// a Link Spot (changes.js SPOT: an added DestinationAnchor whose add says spot "link"): where Teleport Link puts Link
export const isLinkSpot = (a) => !!a && a.spot === "link";
// a Trigger Box (the server's `trigger_area`, type Area; any Area, the game's too, is a "near" piece)
export const isZone = (a) => !!a && typeOf(a) === "Area" && !a.loadZone && !a.oob;      // (a Load Zone is the same box, but it sets nothing off: it is an exit, loadzone.js. Nor a Safe Box or a Kill Box: oot/bounds.py)
// the game's doors (locks.js too): Obj_ForestTemple_Door_A_01, Obj_HrlCity_Shop_Door_A_01, …
export const DOOR = /^Obj_\w*_Door_[A-Z]_\d+$/;
// Wires seen working in the game in testing (tasks/TODO.md "Proven in your game": FirstEncounter_ForestTemple and
// PlayNext_ForestTemple_B, 2026-11-13) that the server's answer still marks "no": raised to "game" on the server's answer
// (and the defaults) until it says so itself; never lowered. `on`: the source types seen; `target`: the gate seen (a
// gatePairs pair), else the combo's own per-source mark.
export const SEEN_WIRES = Object.freeze([
  { when: "enemies", then: "firewall_off", on: ["Enemy_Wolfos", "Enemy_Stalfos"] },
  { when: "enemies", then: "chest_appear", on: ["Enemy_Wolfos", "Enemy_Stalfos"] },
  { when: "switch", then: "gate_open", on: ["Obj_StepSwitch_A_01", "Obj_EyeSwitch_A_02"], target: "Obj_ForestTemple_SwitchShutter_A_02" },
]);
export function withSeen(d) {
  if (!d || !Array.isArray(d.combos)) return d;
  const combos = d.combos.map((c) => {
    const seen = SEEN_WIRES.filter((s) => s.when === c.when && s.then === c.then);
    if (!seen.length) return c;
    const proven = { ...(c.proven || {}) };
    let gatePairs = Array.isArray(c.gatePairs) ? c.gatePairs.map((g) => ({ ...g })) : c.gatePairs;
    for (const s of seen) for (const ty of s.on) {
      if (!s.target) { proven[ty] = "game"; continue; }
      const e = Array.isArray(gatePairs) ? gatePairs.find((g) => g.switch === ty && g.gate === s.target) : null;
      if (e) e.proven = "game";
    }
    return { ...c, proven, ...(gatePairs ? { gatePairs } : {}) };
  });
  return { ...d, combos };
}

// ---- the backend: what can be built (the server's GET /api/triggers) and the document (the server's trigger change) ----------
export function triggerBackend(editor, changes, { data = null } = {}) {
  let rules = data || withSeen(DEFAULT_TRIGGERS);
  const ok = (d) => d && Array.isArray(d.combos) && Array.isArray(d.when);
  let ready = Promise.resolve(rules);
  if (!data && editor.api && editor.api.get) {
    try {
      const p = editor.api.get("/api/triggers");
      if (p && p.then) ready = p.then((d) => { if (ok(d)) rules = withSeen(d); return rules; }).catch(() => rules);
    } catch (e) { /* (the defaults) */ }
  }
  const obj = (h) => editor.objects.get(h);
  const kitName = (type) => { const p = changes.kitPieceOf ? changes.kitPieceOf(type) : null; return p && p.name; };
  // (a gate or door: a type a combo pairs with a switch (`gates`), or lists among its `targets` (a general module))
  const gateTypes = () => { const s = new Set(); for (const c of rules.combos) { if (c.then !== "gate_open") continue; for (const g of Object.values(c.gates || {})) s.add(g); for (const g of c.targets || []) s.add(g); } return s; };
  const isMover = (a) => !!a && ((changes.rails && changes.rails.isMover && changes.rails.isMover(a)) || isPlatform(a));
  const order = (k) => { const i = rules.when.findIndex((w) => w.kind === k); return i < 0 ? 99 : i; };
  // can some buildable combo do `then` to this piece? (a combo that names its `targets` takes only those types)
  const takes = (then, a) => rules.combos.some((c) => c.then === then && c.buildable && (!(c.targets || []).length || c.targets.includes(typeOf(a))));
  // ... and names this piece's type outright among its `targets` (the server's list of the lifts that can be started, oot/trigger.py _targets)
  const named = (then, a) => rules.combos.some((c) => c.then === then && c.buildable && (c.targets || []).includes(typeOf(a)));

  // a door the server can lock with a trigger (a combo whose then is "door_unlock"; `targets`, when given, names the doors)
  const isDoor = (a) => DOOR.test(typeOf(a)) || !!(((changes.kitPieceOf && changes.kitPieceOf(typeOf(a))) || {}).offers || {}).lock;
  // (a type the server names among a door_unlock combo's targets is a door, whatever its name: the sliding doors that come with their bars, oot/doorset.py)
  const lockable = (a) => !!a && rules.combos.some((c) => c.then === "door_unlock" && ((c.targets || []).includes(typeOf(a)) || (isDoor(a) && !(c.targets || []).length)));
  // an enemy the server can make appear (a combo whose then is "enemy_appear"; `targets`, when given, names the types)
  const appearing = (a) => !!a && isEnemy(a) && rules.combos.some((c) => c.then === "enemy_appear" && (!(c.targets || []).length || c.targets.includes(typeOf(a))));
  // what this piece does when its trigger fires: "chest_appear" | "gate_open" | "platform_start" | "door_unlock" |
  // "enemy_appear" | null
  function thenOf(a) {
    if (!a) return null;
    if (isLinkSpot(a)) return takes("teleport", a) ? "teleport" : null;      // (a Link Spot: Link is put on it. Only the Toolbox's, never the game's own anchors or a Camera piece)
    if (isChest(a)) return "chest_appear";
    if (appearing(a)) return "enemy_appear";
    if (lockable(a)) return "door_unlock";
    if (gateTypes().has(typeOf(a))) return "gate_open";
    // (a moving piece only where a buildable combo takes its type: the server names the Cave Platform alone (oot/trigger.py _targets), and a Rolling Rock
    // on a rail was offered "Start moving" that the build then refused, "not a platform" (seen in the Logic graph, 2026-11-15))
    // (and a lift the server names, whatever its name: the Forest Temple's elevator was not a "mover" by name and could not be linked to set it
    // going, a reported bug, 2026-11-24. oot/lift.py)
    if ((isMover(a) && takes("platform_start", a)) || named("platform_start", a)) return "platform_start";
    const ks = kitSlots(a);   // (MAKER 36: a fire wall or pillar, or any piece the server gives slots, once some buildable combo fills one)
    const s = ks && ks.find((x) => rules.combos.some((c) => c.then === x.then && c.buildable));
    return s ? s.then : null;
  }
  // ---- slots (MAKER 36, the server's d487392): a target's one or two slots, from its kit piece (`slots`), else from
  // /api/triggers `slots` by what it does; a slot: {slot: "on" | "off", then, label ("Turn off when"), sentence ("Turns
  // off when"), joins (a second wire joins it), staysDone (Stays done can be set), needs: {default}, beats?}
  function kitSlots(a) {
    const k = a && changes.kitPieceOf ? changes.kitPieceOf(typeOf(a)) : null;
    return k && Array.isArray(k.slots) && k.slots.length ? k.slots : null;
  }
  // (an enemy's orders, oot/enemywhen.py ORDERS: the ones some buildable combo can give its kind, enemyreport.can read on the server. Kept per kind, as
  // slotsOf runs on every pointer move of a wire drag: one pass over the combos when the rules change, not 11 per call)
  let ordRules = null, ordKinds = new Map();
  const orderSlots = (a) => {
    if (!a) return [];
    if (ordRules !== rules) { ordRules = rules; ordKinds = new Map(); }
    const ty = typeOf(a);
    let got = ordKinds.get(ty);
    if (!got) {
      got = !isEnemy(a) ? (takes(CHANNEL_THEN, a) ? [{ slot: CHANNEL_THEN, then: CHANNEL_THEN, label: "Change TP Channel", sentence: "Change TP Channel when", joins: true, staysDone: false, order: true }] : [])      // (a door: its TP Channel; kept per type as an enemy's orders)
        : ENEMY_ORDERS.filter((k) => takes(k, a)).map((k) => ({ slot: k, then: k, label: String((THEN_WORDS[k] || {}).item || k).replace(/…$/, ""),
        sentence: `${FX[k].label} when`, joins: true, staysDone: false, order: true }));
      ordKinds.set(ty, got);
    }
    return got;
  };
  function slotsOf(a) {
    if (!a) return [];
    const t = thenOf(a);
    if (!t) return orderSlots(a);
    const ks = kitSlots(a);
    const list = ks && ks.some((s) => s.then === t) ? ks : Object.values(rules.slots || {}).find((ss) => Array.isArray(ss) && ss.some((s) => s.then === t)) || null;
    const one = { slot: "on", then: t, label: String((THEN_WORDS[t] || {}).item || "When…").replace(/…$/, ""), sentence: String((THEN_WORDS[t] || {}).item || "When…").replace(/…$/, ""), joins: false, staysDone: false };
    // (only the slots some buildable combo can fill)
    // (and, where the combo names its targets, only for those)
    const ty = typeOf(a);
    return (list || [one]).filter((s) => s.then === t || rules.combos.some((c) => c.then === s.then && c.buildable && (!(c.targets || []).length || c.targets.includes(ty)))).concat(orderSlots(a));
  }
  const slotFor = (a, then) => slotsOf(a).find((s) => s.then === then) || null;
  // the combos that can be built for this piece today, in the server's "when" order
  // (a combo that pairs switch types with the pieces they work on, `gates` or `platforms`: only those pieces)
  // (the server's 3349c1e: a combo with `gatePairs` builds every switch with either gate, `gates` being only the game's
  // ready-made presets: no pairing then; each pair says whether it was seen in the game)
  // (a combo built through logic too, via "preset+logic": its `gates` / `platforms` are only the presets, and every
  // listed switch works with every listed target: a Crystal Switch starts the Jabu lift, Proving Ground t4)
  const pairsOf = (c) => { if (c && Array.isArray(c.gatePairs) && c.gatePairs.length) return null; if (c && /logic/.test(String(c.via || ""))) return null; const p = (c && (c.gates || c.platforms)) || null; return p && Object.keys(p).length ? p : null; };
  // was this switch type opening this gate type seen in the game? (a gatePairs entry; a ready-made preset pair whose
  // switch is proven counts too); null: the combo has no gatePairs
  function pairProven(c, sw, gate) {
    if (!c || !Array.isArray(c.gatePairs) || !c.gatePairs.length) return null;
    const e = c.gatePairs.find((p) => p.switch === sw && p.gate === gate);
    return (e && e.proven === "game") || (!!c.gates && c.gates[sw] === gate && (c.proven || {})[sw] === "game");
  }
  const options = (a, then = null) => {
    const t = then || thenOf(a);
    if (!t) return [];
    return rules.combos.filter((c) => c.then === t && c.buildable && (!pairsOf(c) || Object.values(pairsOf(c)).includes(typeOf(a))))
      .sort((x, y) => order(x.when) - order(y.when));
  };
  const comboFor = (a, when, then = null) => options(a, then).find((c) => c.when === when) || null;
  // (a piece that breaks: the types the server names for the "broken" When, oot/breaks.py)
  // (the types that can be broken, one Set per rules: a scan of every combo for each piece cost 5 ms over the Forest Temple's 3,213 pieces once there were 195)
  let brkRules = null, brkTypes = new Set();
  const isBreakable = (a) => {
    if (brkRules !== rules) { brkRules = rules; brkTypes = new Set(rules.combos.filter((c) => c.when === "broken").flatMap((c) => c.pieces || [])); }
    return !!a && brkTypes.has(typeOf(a));
  };
  // (a Hit Box: the game's box that notices an attack inside it, oot/hitbox.py)
  const isHitBox = (a) => !!a && typeOf(a) === "AtHitPerceiveAreaActor";
  // (a Song Spot: the game's song listener, oot/ocarina.py; its song is its card's option)
  const isSongSpot = (a) => !!a && typeOf(a) === "OcarinaPoint_Base";
  // (a door Link goes through: the Door opened Trigger, oot/trigger.py DOOR; the combos' `pieces`, one Set per rules)
  let doorRules = null, doorTypes = new Set();
  const isDoorWhen = (a) => {
    if (doorRules !== rules) { doorRules = rules; doorTypes = new Set(rules.combos.filter((c) => c.when === "door").flatMap((c) => c.pieces || [])); }
    return !!a && doorTypes.has(typeOf(a));
  };
  // (an enemy Trigger, oot/enemywhen.py: only an enemy whose copy can tell the Logic what happens to it, the combos' `pieces`. One Set per rules, not a scan per piece)
  const REPORT = new Set(ENEMY_WHENS);
  let repRules = null, repTypes = new Set(), repBy = new Map();      // (every kind that tells anything; each When's own kinds: since 2026-11-25 they differ, oot/trigger.py foe_pieces)
  const repOf = () => {
    if (repRules === rules) return;
    repRules = rules; repBy = new Map();
    for (const c of rules.combos) if (REPORT.has(c.when) && !repBy.has(c.when)) repBy.set(c.when, new Set(c.pieces || []));
    repTypes = new Set([...repBy.values()].flatMap((x) => [...x]));
  };
  const reports = (a, when = null) => {
    repOf();
    return !!a && isEnemy(a) && (when ? !!repBy.get(when) && repBy.get(when).has(typeOf(a)) : repTypes.has(typeOf(a)));
  };
  // why piece `a` can't be a When of this kind, in the server's words (an enemy that can't tell this one: /api/triggers `enemies`), or null
  const kindWhy = (when, a) => {
    if (!a) return null;
    const t = typeOf(a), e = rules.enemies && rules.enemies.whens && rules.enemies.whens[when];
    if (e && e.refused && e.refused[t]) return e.refused[t];
    const c = rules.combos.find((x) => x.when === when && x.refused && x.refused[t]);
    return c ? c.refused[t] : null;
  };
  // the reactions an enemy kind has (the When "An enemy reacts"), its full life (an order's amount is of it): /api/triggers `enemies`
  const reactsOf = (a) => { const e = rules.enemies && rules.enemies.whens && rules.enemies.whens.foe_react; return (a && e && e.reacts && e.reacts[typeOf(a)]) || []; };
  const lifeOf = (a) => (a && rules.enemies && rules.enemies.life && rules.enemies.life[typeOf(a)]) || null;
  const kindFits = (when, a) => (REPORT.has(when) ? reports(a, when) : when === "enemies" ? isEnemy(a) : when === "torch" ? isTorch(a) : when === "chest" ? isChest(a) : when === "near" ? isZone(a) : when === "broken" ? isBreakable(a) : when === "struck" ? isHitBox(a) : when === "song" ? isSongSpot(a) : when === "door" ? isDoorWhen(a) : isSwitchy(a) && !isTorch(a));

  // another piece of this kind in this area already waits for a piece of this type (a preset keeps one saved flag)
  function usedBy(piece, then, a) {
    const st = changes.store, sc = (x) => (changes.sceneHash ? changes.sceneHash(x) : x);
    if (!st || !Array.isArray(st.changes)) return null;
    for (const c of st.changes) {
      let target, on;
      if (c.op === "trigger" && c.then && c.then.kind === then) { target = c.then.target; on = c.when.on; }
      else if (c.op === "condition" && (then === "gate_open" ? c.gate : c.chest) !== undefined) { target = then === "gate_open" ? c.gate : c.chest; on = c.on; }
      else continue;
      if (!target || sc(target) === piece || !obj(sc(target))) continue;
      if ((on || []).map((x) => obj(sc(x))).some((s) => s && typeOf(s) === typeOf(a))) return obj(sc(target));
    }
    return null;
  }
  // can piece x count for this piece's trigger of this kind? true, or why not in plain words (the tooltip), or null.
  // (MAKER 16: never just "Not this one": the server's reason when it gives one, else what would work.)
  const nameOf = (type) => kitName(type) || null;
  const plainWhy = (s) => String(s).replace(/^./, (c) => c.toUpperCase()).replace(/\.$/, "");
  function notYet(kind, then) {   // (this kind cannot do that for this piece today: the server's reason)
    const c = rules.combos.find((x) => x.when === kind && x.then === then);
    const why = c && !c.buildable && c.reason;
    return `${KIND_PLURAL[kind]} can't ${THEN_VERB[then] || "do that"} yet${why ? `: ${String(why).replace(/\.$/, "")}` : ""}`;
  }
  function fits(piece, when, x, slotThen = null) {
    const a = obj(x), target = obj(piece);
    if (!a || !target || (x === piece && !(when === "door" && (slotThen === "door_lock" || slotThen === CHANNEL_THEN)) && !(ORDER_SET.has(slotThen) && REPORT.has(when)))) return null;
    const combo = comboFor(target, when, slotThen);
    if (!combo) return null;
    const t = typeOf(a), then = combo.then, noun = (THEN_WORDS[then] || {}).noun || "object";
    if (!kindFits(when, a)) {
      const kw = REPORT.has(when) && kindWhy(when, a);
      if (kw) return plainWhy(kw);
      for (const k of ["enemies", "torch", "chest", "near", "switch"]) if (k !== when && kindFits(k, a)) return comboFor(target, k, slotThen) ? `That's ${WHEN_WORDS[k].one}: use "${WHEN_WORDS[k].tile}"` : notYet(k, then);
      return isPlatform(a) ? "A platform can't set off a trigger yet" : null;
    }
    if ((combo.pieces || []).length && !combo.pieces.includes(t)) {
      const why = combo.refused && combo.refused[t];   // (the server's own words for this piece, when it gives them)
      if (why) return plainWhy(why);
      const names = [...new Set(combo.pieces.map(nameOf).filter(Boolean))].map(art);
      return names.length ? `Use ${either(names)}` : `This one can't ${THEN_VERB[then] || "do this"} yet`;
    }
    const pairs = pairsOf(combo);
    if (pairs) {
      if (pairs[t] !== typeOf(target)) {
        const need = Object.keys(pairs).find((s) => pairs[s] === typeOf(target));
        const n = need && kitName(need);
        return n ? `This ${noun} needs ${art(n)}` : `This one can't ${THEN_VERB[then] || "do this"} yet`;
      }
    }
    const other = combo.via === "preset" ? usedBy(piece, combo.then, a) : null;
    if (other) return `Already used by another ${(THEN_WORDS[thenOf(other)] || {}).noun || noun} here`;
    return true;
  }
  // the piece's trigger, as the card shows it: {when, on, then} or null
  // (a piece with two slots, a gate or a fire wall: its first slot's wire only, so its Opens tab never reads a Close
  // wire as opening it; the slots themselves are wiresInto's)
  const get = (piece) => {
    if (!changes.triggerOf) return null;
    const a = obj(piece), ss = a ? slotsOf(a) : [];
    const s = ss.length > 1 ? slotFor(a, thenOf(a)) : null;
    return changes.triggerOf(piece, s ? { slot: s.slot } : {});
  };
  // write it: one undo step; an empty list removes it (the same kind keeps its Needs and Resets)
  function set(piece, when, on, extra = {}) {
    const then = thenOf(obj(piece));
    if (!then) return false;
    const was = get(piece), keep = was && was.when === when ? { needs: was.needs, latch: was.latch } : {};
    return !!changes.trigger(piece, on && on.length ? { when, on: on.slice(), then, ...keep, ...(extra.flag ? { flag: extra.flag } : {}) } : null);
  }
  // Needs (all / any) and Latch (stays / resets) for a piece waiting for 2 or more: what the build offers (`choices`),
  // what is set (`now`), and why a choice can't be picked
  const CANT_BUILD = "Can't build yet.";
  function rulesOf(piece) {
    const a = obj(piece), t = get(piece);
    if (!a || !t || t.on.length < 2) return null;
    const c = comboFor(a, t.when) || {};
    const list = (v, dflt) => (Array.isArray(v) && v.length ? v : dflt);
    const needs = list(c.needs, ["all"]), latch = t.then === "chest_appear" ? ["stays"] : list(c.latch, ["stays"]);
    const l = latchOf(piece, slotFor(a, t.then)), dl = l && l.now === "resets" ? "resets" : "stays";
    return { needs: { now: t.needs || "all", choices: needs, proven: (c.rulesProven || {}).needs || "no" },
      latch: t.then === "chest_appear" ? null : { now: t.latch || dl, choices: latch, proven: (c.rulesProven || {}).latch || "no" },
      why: CANT_BUILD, words: c.words || {} };
  }
  function setRule(piece, rule) {
    const t = get(piece);
    if (!t || t.on.length < 2) return false;
    return !!changes.trigger(piece, { when: t.when, on: t.on, then: t.then, ...(t.how ? { how: t.how } : {}), needs: t.needs, latch: t.latch, ...rule });
  }
  // MAKER 30 C1, a wire dragged from piece `from` onto piece `to` (wirehandle.js): the same link a tile pick makes.
  //   wireCheck → {ok: true, when, on, then, replaces (the trigger it replaces, or null), say} | {ok: false, why, already?}
  // A kind that takes several adds `from` to the list; otherwise (or another kind) it replaces what `to` waited for.
  const KINDS = ["switch", "torch", "enemies", "chest", "near", "broken", "struck", "song", "door"];
  // (the enemy Triggers last: a dragged wire takes the first kind that fits, so an enemy's stays "defeated". One look for all five)
  const kindsOf = (a) => { const ks = KINDS.filter((k) => kindFits(k, a)); if (reports(a)) ks.push(...ENEMY_WHENS.filter((k) => reports(a, k))); return ks; };
  // a piece that can set something off: the handle shows on it (some buildable combo takes its kind)
  const canWire = (a) => !!a && !a.ghost && kindsOf(a).some((k) => rules.combos.some((c) => c.when === k && c.buildable));
  // MAKER 36: a target with two slots (a fire wall's Turn on / Turn off) takes the wire in either: `slots` lists the
  // ones it fits (the drop asks which); `then` picks one. A slot that joins takes a second wire as its own (joins: true).
  // `kind` (the Logic panel, story.js: a When picked by its kind, a Stalfos "hit" rather than "defeated"): only that kind is tried; null: the first that fits
  function wireCheck(from, to, want = null, kind = null, flag = null) {
    const a = obj(from), b = obj(to);
    if (!a || !b) return { ok: false, why: null };
    if (from === to && !(want && ORDER_SET.has(want) && reports(a)) && (!isDoorWhen(a) || (want && want !== "door_lock" && want !== CHANNEL_THEN))) return { ok: false, why: null };      // (only a door locks itself, once Link has gone through, and an enemy tells itself: changes.js selfOk)
    const every = kindsOf(a), kinds = kind ? every.filter((k) => k === kind) : every;
    if (kind && every.length && !kinds.length) return { ok: false, why: plainWhy(kindWhy(kind, a) || `This object is never ${(DID[kind] || (() => "set off"))(a)}`) };
    if (!kinds.length) return { ok: false, why: "This object can't set anything off" };
    if (!thenOf(b) && !orderSlots(b).length) return { ok: false, why: `Nothing happens to ${art(pieceName(editor, changes, b))}` };
    if (!want) {
      const ss = slotsOf(b);
      if (ss.length > 1) {
        const fit = ss.map((s) => ({ s, c: wireCheck(from, to, s.then, kind, flag) }));
        const oks = fit.filter((x) => x.c.ok);
        if (!oks.length) return fit[0].c.already || fit.some((x) => x.c.already) ? { ok: false, why: "Already connected", already: true } : fit[0].c;
        // (a slot that refuses it, with the server's why ("This gate needs a Floor Switch"): the drop asks, that one greyed
        // with its reason, never quietly wiring the other one: a hit switch on a Forest gate made it CLOSE)
        const refused = fit.filter((x) => !x.c.ok && !x.c.already && x.c.why).map((x) => ({ slot: x.s, why: x.c.why }));
        return { ...oks[0].c, slots: oks.map((x) => x.s), refused };
      }
    }
    const then = want || thenOf(b) || slotsOf(b)[0].then, slot = slotFor(b, then);
    // (an order only into an enemy that has it: a gate is never told to heal, nor a Keese to block; the server's why, oot/signals.py)
    if (then === CHANNEL_THEN && !slot) return { ok: false, why: `Only a dungeon door can have a TP Channel, not ${art(pieceName(editor, changes, b))}` };
    if (ORDER_SET.has(then) && !slot) return { ok: false, why: isEnemy(b) ? "This enemy can't be told this: its files have no way to do it" : `Only an enemy can be told this, not ${art(pieceName(editor, changes, b))}` };
    // (a review check: one piece into both slots of one target would turn it on and off at once: refused, in words)
    if (slot && !ORDER_SET.has(then)) {      // (an order is no on / off pair: one enemy may hurt it and heal it)
      const other = wiresInto(to).find((w) => w.then !== then && !ORDER_SET.has(w.then) && (w.on || []).includes(from) && slotFor(b, w.then));
      if (other) return { ok: false, why: ALREADY[other.then] || "Already connected to this object's other action", both: true };
    }
    let why = null;
    for (const k of kinds) {
      const combo = comboFor(b, k, then);
      if (!combo) continue;
      const f = fits(to, k, from, then);
      if (f !== true) { why = why || (f ? plainWhy(f) : null); continue; }
      if (slot && slot.joins) {   // (a second wire into this slot joins it, never replaces it)
        // (an order: the same source on another When, or the same When with another detail, is an order of its own: changes.js wireInto)
        if (wiresInto(to).some((w) => w.then === then && w.on.includes(from) && (!ORDER_SET.has(then) || (w.when === k && (w.flag || null) === (flag || null)))))
          return { ok: false, why: "Already connected", already: true };
        return { ok: true, when: k, on: [from], then, joins: true, replaces: null, slot, say: (THEN_WORDS[then] || {}).plain || "" };
      }
      const t = get(to), same = !!t && t.when === k;
      if (same && t.on.includes(from)) return { ok: false, why: "Already connected", already: true };
      const on = same && combo.several ? [...t.on, from] : [from];
      const replaces = t && t.on.length && !(same && combo.several) ? t : null;
      return { ok: true, when: k, on, then, replaces, say: (THEN_WORDS[then] || {}).plain || "" };
    }
    return { ok: false, why: why || notYet(kinds[0], then) };
  }
  // write it: one undo step (the same trigger change the tab writes; into a slot that joins, a wire of its own)
  // (MAKER 36 polish, from a walk-through of a test level's ambush) with the wire, in the same undo step:
  //   - a fire wall that starts burning ignores "turns on" (the server only warns at Play): its Turn on wire sets it to start
  //     off (its `starts` option), c.startsOff;
  //   - an Off slot fed only by beaten enemies stays done by itself (the ambush stays cleared), c.staysDone;
  //   - a second enemy joining a slot that only enemies feed means "beat them all" (the milestone's chest: the server's
  //     default for an On slot is ANY, so two enemies made the chest appear after the first one): ALL, unless ANY or ALL
  //     was picked already, c.allNeeds. The slot card still flips it to ANY.
  function wire(from, to, then = null, kind = null, more = {}) {
    const c = wireCheck(from, to, then, kind, more.flag || null);
    if (!c.ok) return c;
    const extra = { ...(more.flag ? { flag: more.flag } : {}), ...(more.amount ? { amount: more.amount } : {}) };      // (an enemy When's detail, an order's amount: changes.js)
    const run = () => {
      const ok = c.joins && changes.wireInto ? changes.wireInto(to, { when: c.when, from, then: c.then, ...extra }) : set(to, c.when, c.on, extra);
      if (!ok) return false;
      if (c.then === "firewall_on" && startsOn(to) && changes.tune) { changes.tune(to, { options: { starts: "off" } }, { label: "Starts: Off" }); c.startsOff = true; }
      // a Door (a design decision, 2026-11-13: one door, Starts Locked / Unlocked, wires lock / unlock): an "Unlock when" wire into a door that is
      // unlocked with nothing to lock it means the door starts Locked; a "Lock when" wire into a door that starts Locked means it
      // starts Unlocked. Either way the wire then does something (the build says "changes nothing" otherwise)
      const dv = startsVal(to);
      if (changes.tune && c.then === "door_unlock" && dv === "unlocked" && !fed(to, "door_lock")) { changes.tune(to, { options: { starts: "locked" } }, { label: "Starts: Locked" }); c.startsSay = "It starts locked now."; }
      if (changes.tune && c.then === "door_lock" && dv === "locked") { changes.tune(to, { options: { starts: "unlocked" } }, { label: "Starts: Unlocked" }); c.startsSay = "It starts unlocked now."; }
      const s = slotFor(obj(to), c.then);
      // (an Off slot fed by beaten enemies stays done by itself: the server's load rule remembers a wire that stays solved,
      // so nothing is written; the toast says so)
      if (s && s.slot === "off" && s.staysDone) {
        const now = slotNow(to, s);
        if (now.wires.length === 1 && now.wires[0].when === "enemies" && now.stays) c.staysDone = true;
      }
      if (s && c.joins && changes.slotNeeds) {
        const now = slotNow(to, s);
        if (now.n > 1 && now.needs === "any" && now.wires.every((w) => w.when === "enemies" && !w.needs)) { changes.slotNeeds(to, c.then, "all"); c.allNeeds = true; }
      }
      return true;
    };
    const ok = changes.gesture ? changes.gesture(TRIGGER_LABEL_OF(c.then), run) : run();
    return ok ? c : { ok: false, why: null };
  }
  const TRIGGER_LABEL_OF = (then) => `Connect: ${(THEN_WORDS[then] || {}).plain || then}`;
  // an enemy that appears later (Within X m, or from a wire): in the game it doesn't report being defeated (in-game test o8;
  // one there from the start does, o2). A "…is defeated" wire from one is marked until the in-game test ambush_gone passes.
  const LATE = "Not yet tried in the game with enemies that appear later.";
  // (reworded 2026-11-15: it said "Not working yet: use an Always-there enemy", which read as a rule.
  // What is known: in the OLD wiring a late enemy's defeat was never counted (in-game test o8). The current wiring copies the game's own room that does exactly
  // this (Gerudo Training Ground room 7: enemies created later, counted when defeated), and Seal Bars are also linked to their enemies and count them
  // themselves. Nobody has seen the result. So it is "not seen", not "not working")
  const LATE_WHY = "";
  function appearsLater(x) {
    const near = changes.tuneOf ? (changes.tuneOf(x) || {}).near : undefined;
    if (near !== undefined && near !== null) return true;
    return wiresInto(x).some((w) => w.then === "enemy_appear" && (w.on || []).some((o) => obj(o)));
  }
  // the enemies feeding a target (one slot: then) with "…is defeated" that appear later
  // (SEEN IN THE GAME, 2026-11-15: an Iron Knuckle that four Trigger Boxes bring, wired to Wide Seal Bars' Go away: after it was killed the bars vanished.
  // So Seal Bars carry no such mark. Other things that wait for a late enemy's defeat (a fire wall, a gate, a chest) keep it until one is seen)
  // (SEEN IN THE GAME, 2026-11-15, in the Logic graph's first test: Crystal Switch Hit → Club Moblin appears; Club Moblin defeated → Like Like appears;
  // Like Like defeated → Dark Link appears: the whole sequence worked in order. So an enemy that appears is no longer marked)
  const lateSeen = (then) => then === "seal_off" || then === "seal_on" || then === "enemy_appear";
  const lateFrom = (target, then = null) => [...new Set(wiresInto(target).filter((w) => w.when === "enemies" && !lateSeen(w.then) && (!then || w.then === then))
    .flatMap((w) => w.on || []).filter((o) => obj(o) && appearsLater(o)))];
  // the server's build info `wire-other-room` (b0242f9; from the files, not seen in the game): an enemy wired from a piece in
  // another dungeon room only wakes while Link is in its own room. The game wires across rooms itself, so it is a warning
  // on the wire, never a block. Read from the last /api/validate (check.js; it repaints the piece panel when these change).
  function lineOf(code, x) {
    const src = changes.checks || changes.ledger, ps = src && src.problems ? src.problems() : [];
    if (!ps.length) return null;
    const a = obj(x), key = (y) => { try { return normHash(String(y)); } catch (e) { return String(y).toLowerCase(); } };
    const mine = [x, a && a.storeHash].filter(Boolean).map(key);
    return ps.find((p) => p && p.code === code && p.hash && mine.includes(key(p.hash))) || null;
  }
  const otherRoom = (target) => lineOf("wire-other-room", target);
  // its words: the server's; "may" when the line says `estimated` (the server's 39f8894: a source with no room key of its own, a
  // Trigger Box, gets the room its five nearest game pieces vote for); a server without the flag: when a Trigger Box
  // starts the enemy (728215d)
  const MAY_ROOM = "Enemy may be in another room.";
  function otherRoomSay(target) {
    const l = otherRoom(target);
    if (!l) return null;
    const box = wiresInto(target).some((w) => w.when === "near" && (w.on || []).some((o) => obj(o)));
    const may = typeof l.estimated === "boolean" ? l.estimated : box;
    return { text: may && box ? MAY_ROOM : l.why || l.message, title: [l.detail, l.fix].filter(Boolean).join(" "), may };
  }
  // the server's 3349c1e, a build ERROR `piece-in-two-groups`: a piece two of the level's setups use (the game runs a piece
  // from one AI group only). On a slot: the target's own line, else one of the slot's sources'
  function twoGroups(target, then = null) {
    const own = lineOf("piece-in-two-groups", target);
    if (own) return own;
    for (const w of wiresInto(target)) if (!then || w.then === then) for (const o of w.on || []) { const l = obj(o) && lineOf("piece-in-two-groups", o); if (l) return l; }
    return null;
  }
  const fed = (x, then) => wiresInto(x).some((w) => w.then === then && (w.on || []).some((o) => obj(o)));
  // (Not marked, as limits the game does not have (a design decision, 2026-11-25: any wire may open anything): Seal Bars with no enemy, which the build holds up with a hidden actor
  // of their own until a wire opens them (oot/multi.py seal_holder); a fire wall with both a Turn on and a Turn off wire,
  // which an in-game test (153af17) saw stay lit when enemies a trigger made later were to put it out (that is the enemy's: the
  // "appears later" mark), and which experiments/logic_ingame.py saw lit and put out by Trigger Boxes, 2026-11-24 and
  // 2026-11-25 wall_on_then_off)
  const ALREADY = { firewall_on: "Already turns this object on", firewall_off: "Already turns this object off",
    gate_open: "Already opens this gate", gate_close: "Already closes this gate", door_unlock: "Already unlocks this door",
    door_lock: "Already locks this door", enemy_appear: "Already makes this enemy appear", enemy_disappear: "Already makes this enemy go",
    seal_on: "Already brings these bars up", seal_off: "Already opens these bars", box_on: "Already makes this Trigger Box appear", rupeegate_on: "Already makes this gate appear",
    ladder_fall: "Already makes this ladder fall", ladder_up: "Already sends this ladder back up", log_fall: "Already makes this log fall", torch_light: "Already lights this torch", torch_out: "Already puts this torch out",
    box_off: "Already makes this Trigger Box go away", rupeegate_off: "Already makes this gate go away", platform_stop: "Already stops this lift", chest_disappear: "Already makes this chest disappear", teleport: "Already teleports Link here", door_channel: "Already changes this door's TP Channel" };
  // does this piece start "on" (the server's `starts` option, a fire wall: burning from the start)?
  // a piece's `starts` option as it is now ("on" / "off" of a fire wall, "locked" / "unlocked" of a Door); null: it has none
  function startsVal(x) {
    const a = obj(x), k = a && changes.kitPieceOf ? changes.kitPieceOf(typeOf(a)) : null;
    const o = k && Array.isArray(k.options) ? k.options.find((y) => y && y.id === "starts") : null;
    if (!o) return null;
    const v = (((changes.tuneOf ? changes.tuneOf(x) : {}) || {}).options || {}).starts;
    return v === undefined || v === null ? o.default : v;
  }
  const startsOn = (x) => startsVal(x) === "on";
  // which of a target's two slots a wire most likely means, so the drop needn't ask (MAKER 36 polish): a Trigger Box
  // into a fire wall: Turn on (the trap); beaten enemies, a switch, a torch or a chest: the slot that clears the way
  // (Turn off, Open, Unlock). A Trigger Box into a gate or a door still asks. null: ask.
  const CLEARS = new Set(["firewall_off", "gate_open", "door_unlock", "seal_off"]);
  function likelySlot(from, to, slots) {
    if (!Array.isArray(slots) || slots.length < 2) return null;
    const ks = kindsOf(obj(from));
    // (a Trigger Box is a trap: it lights a wall, or drops a door's bars behind Link)
    if (ks.includes("near")) return slots.find((s) => s.then === "firewall_on" || s.then === "door_lock") || null;
    // a fire wall that is OFF with nothing to light it yet: this wire lights it (the next one puts it out). Seen 2026-11-13:
    // two crystals into a wall set to Starts: Off both became "Turns off", and there was no way to make one "Turns on"
    const lights = slots.find((s) => s.then === "firewall_on");
    if (lights && !startsOn(to) && !fed(to, "firewall_on")) return lights;
    return slots.find((s) => CLEARS.has(s.then)) || null;
  }
  // every wire into a piece: [{when, on, then, slot, needs, whenNeeds, remember}] (the store's triggersOf; else get's one)
  function wiresInto(target) {
    if (changes.triggersOf) { try { return changes.triggersOf(target); } catch (e) { return []; } }
    const t = get(target);
    return t ? [{ ...t, slot: "on", whenNeeds: t.needs || "all", needs: null }] : [];
  }
  // A wire in plain words (a design decision, 2026-11-13): the whole trigger as
  // one sentence ("When the Skulltula is defeated, the Stalfos appears."), its When half for one piece ("the Skulltula
  // is defeated"), its Then half ("the Stalfos appears"); what a piece sets off; one wire taken away (one undo step).
  const the = (x) => `the ${pieceName(editor, changes, obj(x))}`;
  // a placed piece's name, numbered when this level placed two or more of that kind ("Lizalfos 2", in the order placed),
  // so a toast and a slot's sentence agree on which is which; null when it needs no number
  // (the number is labels.js shownName's: one count per shown name over the map, the same in every panel)
  function numbered(x) {
    const a = obj(x);
    if (!a) return null;
    if (changes.labelOf && changes.labelOf(x)) return changes.labelOf(x);      // (a piece the user named: its name, never a number)
    const n = shownName(editor, changes, a);
    return n === pieceName(editor, changes, a) ? null : n;
  }
  const theN = (x) => numbered(x) || the(x);
  const joinWords = (xs, w) => (xs.length <= 1 ? xs.join("") : `${xs.slice(0, -1).join(", ")} ${w} ${xs[xs.length - 1]}`);
  const DID = { switch: (a) => (/SwitchHit|EyeSwitch/.test(typeOf(a)) ? "hit" : "pressed"), torch: () => "lit", enemies: () => "defeated", chest: () => "opened", near: () => "entered",
    foe_hit: () => "hit", foe_hurt: () => "hurt", foe_stun: () => "stunned", foe_low: () => "low on health", foe_by: () => "hit by the attack set on it",
    foe_aware: () => "aware of Link", foe_calm: () => "calm again", foe_guard: () => "blocking a hit", foe_react: () => "reacting" };
  const THEN_SAY = { chest_appear: "appears", enemy_appear: "appears", gate_open: "opens", platform_start: "starts moving", door_unlock: "unlocks",
    firewall_on: "turns on", firewall_off: "turns off", gate_close: "closes", door_lock: "locks", enemy_disappear: "goes", seal_on: "appear", seal_off: "open", box_on: "appears", rupeegate_on: "appears", ladder_fall: "falls", ladder_up: "goes back up", log_fall: "falls", torch_light: "lights", torch_out: "goes out", box_off: "goes away", rupeegate_off: "goes away", platform_stop: "stops", chest_disappear: "disappears", teleport: "is where Link is put",
    ...Object.fromEntries(ENEMY_ORDERS.map((k) => [k, orderBare(k)])), door_channel: channelSay() };
  // what a wire does in words, with an order's amount ("takes 3 damage")
  const sayThen = (then, w) => (ORDER_SET.has(then) && w && w.amount ? orderSay(then, w.amount) : THEN_SAY[then] || "changes");
  function whenWords(target, only = null) {
    const t = get(target);
    if (!t) return "";
    const on = (only ? [only] : t.on).filter((x) => obj(x));
    if (!on.length) return "";
    const names = joinWords(on.map(the), t.needs === "any" ? "or" : "and");
    if (t.when === "near") return `Link enters ${names}`;   // (a Trigger Box: "Trigger Box entered", as its tile says)
    const did = (DID[t.when] || (() => "set off"))(obj(on[0]));
    return `${names} ${on.length > 1 && t.needs !== "any" ? "are" : "is"} ${did}`;
  }
  function thenWords(target) {
    const t = get(target);
    if (!t) return "";
    return `${the(target)} ${t.then === "chest_appear" && howOf(target) === "drop" ? "drops in" : THEN_SAY[t.then] || "changes"}`;
  }
  // ---- a slot in plain words (MAKER 36): "Turns off when ALL of Lizalfos 1, Lizalfos 2 defeated" ---------------------------
  // slotNow(target, slot) → {wires, n (sources), needs ("all" | "any": the slot's then.needs, else one wire's own, else
  // the server's default: an Off slot fed only by enemies is ALL, else ANY), stays (Stays done set), scene (a chest's own scene: off only when every wire says so)}
  function slotNow(target, s) {
    const ws = wiresInto(target).filter((w) => w.then === s.then).map((w) => ({ ...w, on: w.on.filter((x) => obj(x)) })).filter((w) => w.on.length);
    const n = ws.reduce((k, w) => k + w.on.length, 0), set_ = ws.find((w) => w.needs);
    const needs = set_ ? set_.needs : ws.length === 1 ? ws[0].whenNeeds || "all" : s.slot === "off" && ws.length && ws.every((w) => w.when === "enemies") ? "all" : "any";
    // stays: what the build does (the server's load rule): remember "done" yes, "back" no; said by none, a wire that stays
    // solved remembers and one that resets doesn't (the slot's then.stays, else its sources' default; a Then always kept,
    // a fire wall, a chest: solved). remember: what is written ("done" | "back" | null)
    const said = (ws.find((w) => w.remember) || {}).remember || null;
    const latch = FORCED.has(s.then) ? "solved" : (ws.find((w) => w.stays) || {}).stays || (!KEPT.has(s.then) && ws.some((w) => w.on.some(srcResets)) ? "resets" : "solved");
    return { wires: ws, n, needs, stays: said ? said === "done" : !!ws.length && latch === "solved", remember: said, camera: ws.some((w) => w.camera), scene: !(ws.length && ws.every((w) => w.scene === false)), cameraLead: (ws.find((w) => w.camera && w.cameraLead !== null && w.cameraLead !== undefined) || {}).cameraLead ?? null };
  }
  function slotSentence(target, s) {
    const now = slotNow(target, s);
    if (!now.n) return "";
    const name = (x) => pieceName(editor, changes, obj(x));
    const all = now.wires.flatMap((w) => w.on.map((x) => ({ x, did: (DID[w.when] || (() => "set off"))(obj(x)) })));
    const count = {};
    for (const p of all) count[name(p.x)] = (count[name(p.x)] || 0) + 1;
    const seen = {};
    const label = (x) => { const g = numbered(x); if (g) return g; const nm = name(x); if (count[nm] < 2) return nm; seen[nm] = (seen[nm] || 0) + 1; return `${nm} ${seen[nm]}`; };
    for (const p of all) p.nm = label(p.x);
    if (all.length === 1) return `${s.sentence} ${numbered(all[0].x) ? "" : "the "}${all[0].nm} is ${all[0].did}`;
    const groups = [];
    for (const p of all) { const g = groups.find((y) => y.did === p.did); if (g) g.names.push(p.nm); else groups.push({ did: p.did, names: [p.nm] }); }
    const any = now.needs === "any", word = any ? "ANY" : "ALL";
    // ("ALL of Lizalfos 1 and Lizalfos 2 are defeated" / "ANY of Lizalfos 1 or Lizalfos 2 is defeated")
    const part = (g) => `${joinWords(g.names, any ? "or" : "and")} ${g.names.length > 1 && !any ? "are" : "is"} ${g.did}`;
    return groups.length === 1 ? `${s.sentence} ${word} of ${part(groups[0])}` : `${s.sentence} ${word} of: ${groups.map(part).join("; ")}`;
  }
  // does this slot go back when its sources let go (a floor plate, a timed torch: the server's latch default "resets", the
  // kit's staysDefault), Stays done being off? Never for a Then the server always keeps (a chest).
  const FORCED = new Set(["chest_appear", "enemy_disappear", "teleport", CHANNEL_THEN]);      // (a TP Channel stays changed: kept in the save)   // (a teleport cannot go back, so "Follows the switches" means nothing on Teleport Link; 2026-11-17)
  // a fire wall stays by default, whatever its sources, and can be set to reset (oot/trigger.py STAYS_KEPT: the Fire Temple's own
  // plate clears its flag as Link steps off, and its segments come back and its plane relights; a design decision, 2026-11-25)
  const KEPT = new Set(["firewall_on", "firewall_off"]);
  const BACK = { gate_open: "closes again", door_unlock: "locks again", enemy_appear: "goes again", gate_close: "opens again", door_lock: "unlocks again", platform_start: "stops",
    firewall_on: "goes out again", firewall_off: "comes back" };
  const KEEP = { gate_open: "Keep it open", door_unlock: "Keep it unlocked", enemy_appear: "Keep it there", gate_close: "Keep it closed", door_lock: "Keep it locked",
    firewall_on: "Keep it lit", firewall_off: "Keep it out" };
  // "Stays solved" / "Resets" (the server's then.stays; Proving Ground s2, s3, s5): {now, dflt, set, offered} or
  // null for a Then that always stays. The default is the build's (trigger.stays_default): resets when ANY source does
  // (the kit's staysDefault: plates, the timed torch), else solved. Offered where a source can let go: one of those, or
  // a Trigger Box that sets off every time (it is off again when Link leaves it); or where it is set already.
  const srcResets = (x) => { const k = changes.kitPieceOf ? changes.kitPieceOf(typeOf(obj(x))) : null; return !!k && k.staysDefault === "resets"; };
  const letsGo = (x) => srcResets(x) || (isZone(obj(x)) && ((((changes.tuneOf ? changes.tuneOf(x) : {}) || {}).options || {}).fires === "every"));
  function latchOf(target, s) {
    if (!s || FORCED.has(s.then)) return null;
    const now = slotNow(target, s);
    if (!now.n) return null;
    const srcs = now.wires.flatMap((w) => w.on), set_ = (now.wires.find((w) => w.stays) || {}).stays || null;
    const dflt = !KEPT.has(s.then) && srcs.some(srcResets) ? "resets" : "solved";
    return { now: set_ || dflt, dflt, set: set_, offered: !!set_ || srcs.some(letsGo) };
  }
  // (Stays done, the saved flag, is read back by the build: it keeps the slot on too)
  function slotResets(target, s) {
    const l = latchOf(target, s);
    return !!l && l.now === "resets" && !slotNow(target, s).stays;
  }
  // "It closes again when the Floor Switch is let go." (or null)
  function resetsSay(target, s) {
    if (!slotResets(target, s)) return null;
    const srcs = slotNow(target, s).wires.flatMap((w) => w.on);
    // (a Trigger Box that sets off every time is not let go: Link leaves it)
    if (srcs.every((x) => isZone(obj(x)))) return `It ${BACK[s.then] || "goes back"} when Link leaves.`;
    return `It ${BACK[s.then] || "goes back"} when let go.`;
  }
  // what a new wire made, in one sentence (the toast): "When Link enters the Trigger Box, Lizalfos 2 appears."; a wire
  // that joined a slot says the slot: "The Fire Wall turns off when ALL of Lizalfos 1 and Lizalfos 2 are defeated."
  function wireSay(from, to, then) {
    const b = obj(to), s = b ? slotFor(b, then) : null, now = s ? slotNow(to, s) : null;
    // (an enemy that also appears when Link comes near, the wire joined to it: the whole sentence says both)
    const near = changes.tuneOf ? (changes.tuneOf(to) || {}).near : undefined;
    if (near !== undefined && near !== null) return sentence(to);
    const tgt = theN(to), cap = (x) => x.replace(/^./, (c) => c.toUpperCase());
    if (now && now.n > 1) return `${cap(tgt)} ${slotSentence(to, s).replace(/^./, (c) => c.toLowerCase())}.`;
    const w = wiresInto(to).find((y) => y.then === then && y.on.includes(from));
    const when = w ? w.when : kindsOf(obj(from))[0];
    const src = theN(from);
    const what = when === "near" ? `Link enters ${src}` : REPORT.has(when) ? `${src} ${foeDid(when, w && w.flag)}` : `${src} is ${(DID[when] || (() => "set off"))(obj(from))}`;
    return `When ${what}, ${from === to && ORDER_SET.has(then) ? "it" : tgt} ${then === "chest_appear" && howOf(to) === "drop" ? "drops in" : sayThen(then, w)}.`;
  }
  // what a piece sets off, wire by wire: [{target, then}]
  // (an enemy's orders to itself count: hit, then it heals)
  const setsOffWires = (from) => editor.objects.all().flatMap((o) => wiresInto(o.hash).filter((w) => w.on.includes(from) && (o.hash !== from || ORDER_SET.has(w.then))).map((w) => ({ target: o.hash, then: w.then })));
  function sentence(target) {
    // (MAKER 36: several wires, or another slot than the first: the slots' sentences, "The fire wall turns on when …")
    const ws = wiresInto(target);
    if (ws.length > 1 || (ws.length === 1 && ws[0].slot === "off")) {
      const b = obj(target);
      const parts = slotsOf(b).map((s) => slotSentence(target, s)).filter(Boolean);
      if (parts.length) return parts.map((p) => `${the(target).replace(/^./, (c) => c.toUpperCase())} ${p.replace(/^./, (c) => c.toLowerCase())}.`).join(" ");
    }
    // (an enemy's own "comes near" joined with its wire (the clash card's Both / Either): said too)
    const t = get(target), near = t && changes.tuneOf ? changes.tuneOf(target).near : undefined;
    const w0 = whenWords(target), w = w0 && near !== undefined && near !== null ? `Link comes near ${t.needs === "any" ? "or" : "and"} ${w0}` : w0;
    const d = w && thenWords(target);
    return w && d ? `When ${w}, ${d}.` : "";
  }
  const setsOff = (from) => editor.objects.all().filter((o) => o.hash !== from && wiresInto(o.hash).some((w) => w.on.includes(from))).map((o) => o.hash);
  function unwire(target, from) {
    if (changes.unwire) return !!changes.unwire(target, from);
    const t = get(target);
    if (!t || !t.on.includes(from)) return false;
    return set(target, t.when, t.on.filter((x) => x !== from));
  }
  // how a chest appears with what it waits for: "drop" | "magic" | null (the switch's preset decides)
  function howOf(piece) {
    const t = get(piece);
    if (!t || t.then !== "chest_appear" || !t.on.length) return null;
    if (t.how) return t.how;
    const c = comboFor(obj(piece), t.when), ty = typeOf(obj(t.on[0]));
    for (const [k, list] of Object.entries((c && c.byHow) || {})) if (list.includes(ty)) return k;
    return null;
  }
  // not proven in the game: the trigger's pieces the server marks "no", or a kind no preset proves
  function unproven(piece) {
    const t = get(piece);
    if (!t || !t.on.length) return false;
    const c = comboFor(obj(piece), t.when);
    if (!c) return true;
    return t.on.some((x) => { const p = pairProven(c, typeOf(obj(x)), typeOf(obj(piece))); return p === null ? ((c.proven || {})[typeOf(obj(x))] || "no") !== "game" : !p; });
  }
  // an enemy's own "When Link comes near" joins its wired When (the server, /api/triggers `near.joinsOtherWhens`): {needs}
  // (the needs the build takes for the two together), or null when the build can't join them
  const nearJoins = () => (rules.near && rules.near.joinsOtherWhens ? { needs: Array.isArray(rules.near.needs) && rules.near.needs.length ? rules.near.needs : ["all"] } : null);
  const verbOf = (x) => THEN_SAY[thenOf(obj(x))] || "changes";
  return {
    get ready() { return ready; }, get data() { return rules; }, nearJoins, verbOf,
    // other rules (a test; a newer answer): the same shape as GET /api/triggers; false when it is not that shape
    use(d) { if (!ok(d)) return false; rules = d; return true; },
    thenOf, appearing, options, comboFor, fits, get, set, setRule, rulesOf, howOf, unproven, usedBy, kindFits, pairsOf, lockable,
    kindsOf, kindWhy, reactsOf, lifeOf, canWire, wireCheck, wire, sentence, whenWords, thenWords, setsOff, unwire, the,
    slotsOf, slotFor, slotNow, slotSentence, wiresInto, setsOffWires, thenSay: (then) => THEN_SAY[then] || "changes",
    likelySlot, wireSay, startsOn, numbered, slotResets, latchOf, resetsSay, keepWords: (then) => KEEP[then] || "Stays done",
    // the server's label for a slot's memory: "Stays gone" on an Off slot, else "Stays done"; and whether it is seen in the
    // game (saved.provenThens; no list: not said)
    staysLabel: (s) => (s && s.staysLabel) || "Stays done",
    otherRoom, otherRoomSay, twoGroups, pairProven, appearsLater, lateFrom, lateSay: () => LATE, lateWhy: (xs = []) => `${LATE_WHY}${xs.length ? ` Appears later: ${xs.map((x) => numbered(x) || pieceName(editor, changes, obj(x))).join(", ")}.` : ""}`,
    staysUntested: (s) => { const p = rules && rules.saved && rules.saved.provenThens; return !!s && Array.isArray(p) && !p.includes(s.then); },
    // the server's ceiling for saved outcomes, in words (saved.ceiling, saved.fits), or ""
    savedLimits: () => {
      const s = rules && rules.saved;
      if (!s || !Number(s.ceiling)) return "";
      return `Up to ${Number(s.ceiling).toLocaleString("en")} saved per level.`;
    },
    // the server's "Show it with the camera" ({label, explain, thens, proven}), or null
    camera: () => (rules && rules.camera && Array.isArray(rules.camera.thens) ? rules.camera : null),
  };
}

// ---- the trigger card: the backend, what is untested for Details, and open(piece) (MAKER 27 step C4; its tiles are gone, see the top) ---------
export function installTriggerCard(editor, changes, { links, properties = changes.properties || null, data = null } = {}) {
  const backend = triggerBackend(editor, changes, { data });
  const obj = (x) => editor.objects.get(x);
  const nameOf = (x) => pieceName(editor, changes, obj(x));
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : undefined);
  if (links && links.linksOf) links.linksOf((x) => { const t = backend.get(x); return t ? t.on : []; });
  const pending = new Set();   // (pieces whose "When something happens" is chosen, nothing picked yet: an enemy's Appears, enemycard.js)

  // the tab a piece's trigger lives on
  const TAB = { chest_appear: "appears", enemy_appear: "appears", gate_open: "opens", platform_start: "starts", door_unlock: "lock" };
  const tabOf = (a) => TAB[backend.thenOf(a)] || null;
  // (a gate or a platform has the tab when something can open or start it today, or it already waits for something)
  const hasTrigger = (a) => backend.options(a).length > 0 || !!(backend.get(a.hash) || { on: [] }).on.length;

  // what is untested about a piece's trigger, for Details
  function untestedOf(a) {
    const t = backend.get(a.hash);
    if (!t || !t.on.length) return [];
    const out = [];
    const T = THEN_WORDS[backend.thenOf(a)] || { item: "When…" };
    if (backend.unproven(a.hash)) out.push({ what: `${T.item.replace("…", ":")} ${countNames(t.on.map(nameOf), { many: "enemies" })}`, why: "untested" });
    const r = backend.rulesOf(a.hash);
    if (r && r.needs.now === "any" && r.needs.proven !== "game") out.push({ what: "Needs: Any one", why: "untested" });
    if (r && r.latch && r.latch.now === "resets" && r.latch.proven !== "game") out.push({ what: "Resets", why: "untested" });
    return out;
  }

  const offs = [];
  // (the When tiles of a chest, a gate, a platform, a lift and an enemy are gone, so Properties shows no wiring (a design decision, 2026-11-15,
  // confirmed 2026-11-24); what sets a piece off is wired in the Logic panel, story.js, and the panel's Logic button goes there)

  // open(piece): the piece's stories in the Logic panel; with no panel, the Properties window on its trigger tab
  function open(x) {
    if (obj(x) && changes.graph && changes.graph.focusPiece) return changes.graph.focusPiece(x);      // (what sets it off is wired in the Logic panel now)
    const a = obj(x), tab = a && tabOf(a);
    if (!a || !tab || ((tab === "opens" || tab === "starts") && !hasTrigger(a))) return false;
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    if (changes.grab && changes.grab.grabbed) changes.grab.release(true);   // (one thing at a time)
    if (changes.rails && changes.rails.editing) changes.rails.cancel(true);
    if (links && links.linking) links.stop(true);
    if (tab === "appears") pending.add(x);
    if (!properties) return false;
    properties.open(x, { tab });
    return true;
  }
  if (changes.on) offs.push(changes.on("changes:updated", () => { for (const x of [...pending]) if (!obj(x)) pending.delete(x); }));
  offs.push(editor.on("layout:loaded", () => { pending.clear(); }));

  return {
    open, backend, untestedOf, tabOf, pending,
    dispose() { for (const o of offs) { try { o(); } catch (e) { /* */ } } },
  };
}

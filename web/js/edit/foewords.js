// ENEMY WORDS (a design decision, 2026-11-25): the enemy Whens' details and the orders an enemy
// can be told, in the Logic panel's words. The build's own: oot/enemywhen.py (DETAIL, PCT, BY, REACTS, ORDERS, AMOUNT); tests/test_enemyorders.py runs this file
// with node and checks it against that. The enemy side (what each kind can tell and be told, read from its files) is oot/enemyreport.py, served in
// GET /api/triggers `enemies`.

export const PCT = [1, 99, 50];      // (low health's percent: least, most, the first offered)
export const AMOUNT = [1, 9999];      // (an order's amount, of the enemy's own life units)
// the attacks of "An enemy is hit by an attack" (enemywhen.BY: the key and its label)
export const BY = { sword: "Sword", bigsword: "Biggoron Sword", hammer: "Megaton Hammer", arrow: "Any arrow", fire: "Fire", ice: "Ice Arrow", light: "Light Arrow",
  bomb: "Bomb", slingshot: "Slingshot", boomerang: "Boomerang", hookshot: "Hookshot", dekunut: "Deku Nut" };
// the reactions of "An enemy reacts" (enemywhen.REACTS): the words after its name
export const REACTS = { frozen: "is frozen", burning: "catches fire", shocked: "is shocked", down: "is knocked down", smash: "is knocked flying",
  weakpoint: "is hit on its weak point", repelled: "makes a hit bounce off", guardbreak: "has its guard broken" };
// the orders (enemywhen.ORDERS, the same order): the words after its name; `n`: it takes an amount (said with it); `bare`: said without the amount;
// `menu`: the item in the Then menu
export const ORDERS = {
  foe_dmg: { say: "takes {n} damage", bare: "takes damage", menu: "Hurt it…", n: true },
  foe_heal: { say: "heals {n}", bare: "heals", menu: "Heal it…", n: true },
  foe_life: { say: "has its health set to {n}", bare: "has its health set", menu: "Set its health…", n: true },
  foe_full: { say: "gets its full health back", menu: "Fill its health" },
  foe_kill: { say: "is defeated at once", menu: "Defeat it" },
  foe_shield: { say: "can't be hurt", menu: "It can't be hurt" },
  foe_unshield: { say: "can be hurt again", menu: "It can be hurt again" },
  foe_blind: { say: "can't see Link", menu: "It can't see Link" },
  foe_see: { say: "can see Link again", menu: "It can see Link again" },
  foe_home: { say: "goes home", menu: "Send it home" },
  foe_angry: { say: "attacks Link", menu: "Make it attack Link" },
};
// the enemy Whens in words after the enemy's name ("the Stalfos is hit"), with the detail when it has one
const DID = { foe_hit: "is hit", foe_hurt: "takes damage", foe_stun: "is stunned", foe_low: "is low on health", foe_by: "is hit by the attack set on it",
  foe_aware: "notices Link", foe_calm: "gives up the fight", foe_guard: "blocks a hit", foe_react: "reacts" };

// the same words for several ("the Stalfos is hit" -> "the Stalfos and the Keese are hit"): the first word, and "its"
export function plural(say) {
  const s = String(say || ""), i = s.indexOf(" "), w = i < 0 ? s : s.slice(0, i), rest = i < 0 ? "" : s.slice(i);
  const w2 = w === "is" ? "are" : w === "has" ? "have" : /(ch|sh|o)es$/.test(w) ? w.slice(0, -2) : /[^s]s$/.test(w) ? w.slice(0, -1) : w;
  return w2 + rest.replace(/\bits\b/g, "their");
}
// "hp%:30" -> 30, else null
export function pctOf(flag) {
  const m = /^hp%:(\d+)$/.exec(String(flag || ""));
  const v = m ? +m[1] : NaN;
  return v >= PCT[0] && v <= PCT[1] ? v : null;
}
export const pctFlag = (v) => `hp%:${Math.min(PCT[1], Math.max(PCT[0], Math.round(+v) || PCT[2]))}`;
// is `flag` a detail the When `kind` takes? (enemywhen.detail_ok: low health's and the attack's may be left out, a reaction may not)
export function detailOk(kind, flag) {
  if (kind === "foe_low") return flag == null || pctOf(flag) !== null;
  if (kind === "foe_by") return flag == null || Object.hasOwn(BY, flag);
  if (kind === "foe_react") return Object.hasOwn(REACTS, flag || "");
  return flag == null;
}
// the words after the enemy's name (`many`: after several names)
export function foeDid(kind, flag = null, many = false) {
  const one = kind === "foe_low" && pctOf(flag) !== null ? `falls below ${pctOf(flag)}% health`
    : kind === "foe_by" && Object.hasOwn(BY, flag || "") ? `is hit by ${flag === "arrow" ? "an arrow" : `the ${BY[flag]}`}`
    : kind === "foe_react" && Object.hasOwn(REACTS, flag || "") ? REACTS[flag] : DID[kind] || "is set off";
  return many ? plural(one) : one;
}
// an order in words after the enemy's name ("takes 3 damage"; no amount given: "takes damage"; `many`: after several names)
export function orderSay(kind, amount = null, many = false) {
  const o = ORDERS[kind];
  if (!o) return many ? "change" : "changes";
  const one = o.n ? (amount === null || amount === undefined ? o.bare : o.say.replace("{n}", String(amount))) : o.say;
  return many ? plural(one) : one;
}
// an amount kept within its range (a whole number)
export const amountOk = (v) => Number.isInteger(v) && v >= AMOUNT[0] && v <= AMOUNT[1];
export const clampAmount = (v) => Math.min(AMOUNT[1], Math.max(AMOUNT[0], Math.round(+v) || AMOUNT[0]));

// LINK'S STATE: Whens with no object, on while something about Link or the world is so (oot/checks.py; a design decision, 2026-11-25). The store keeps one as {kind: "check", on: [], flag: <check>, not?: true}: the check rides in
// `flag` as a flag When's name does, so every path that carries a flag When carries it. Pure: no DOM (the store, the Logic panel and web/tests.html use it;
// tests/test_checks.py reads this file and checks it against oot/checks.py).
export const AMMO = { bombs: "bombs", bombchus: "bombchus", arrows: "arrows", seeds: "Deku Seeds", sticks: "Deku Sticks" };
export const COUNTS = { hearts: [1, 20, 3], rupees: [1, 999, 100], tokens: [1, 100, 10] };      // (least, most, the default)
export const STATES = ["child", "adult", "day", "night", "iron"];
const SPEC = /^(?:(hearts|rupees|tokens):(\d{1,3})|has:(bombs|bombchus|arrows|seeds|sticks)|(child|adult|day|night|iron))$/;

// {k, v} of a check ("hearts", 3), ("has", "bombs"), ("child", null); null when it is not one
export function parseCheck(spec) {
  const m = typeof spec === "string" ? SPEC.exec(spec) : null;
  if (!m) return null;
  if (m[1]) { const n = Number(m[2]), [lo, hi] = COUNTS[m[1]]; return n >= lo && n <= hi ? { k: m[1], v: n } : null; }
  if (m[3]) return { k: "has", v: m[3] };
  return { k: m[4], v: null };
}
export const isCheck = (spec) => !!parseCheck(spec);
const many = (n, one, more) => `${n} ${n === 1 ? one : more}`;
// the check in the player's words (oot/checks.py label)
export function checkSay(spec, not = false) {
  const c = parseCheck(spec);
  if (!c) return `Link's state ${spec}`;
  const { k, v } = c;
  if (k === "hearts") return not ? `Link has ${many(v, "heart", "hearts")} or more` : `Link has fewer than ${many(v, "heart", "hearts")}`;
  if (k === "rupees") return not ? `Link has fewer than ${many(v, "rupee", "rupees")}` : `Link has ${many(v, "rupee", "rupees")} or more`;
  if (k === "tokens") return not ? `Link has fewer than ${many(v, "Gold Skulltula token", "Gold Skulltula tokens")}` : `Link has ${many(v, "Gold Skulltula token", "Gold Skulltula tokens")} or more`;
  if (k === "has") return not ? `Link has no ${AMMO[v]}` : `Link has ${AMMO[v]}`;
  return {
    child: ["Link is a child", "Link is not a child"], adult: ["Link is an adult", "Link is not an adult"], day: ["It is day", "It is not day"],
    night: ["It is night", "It is not night"], iron: ["Link wears the Iron Boots", "Link doesn't wear the Iron Boots"],
  }[k][not ? 1 : 0];
}
// the same check with another number, kept in range
export function withCount(spec, n) {
  const c = parseCheck(spec);
  if (!c || !(c.k in COUNTS)) return spec;
  const [lo, hi] = COUNTS[c.k];
  return `${c.k}:${Math.round(Math.min(hi, Math.max(lo, Number(n) || lo)))}`;
}
// the editor's list, in its order: [{spec, say, count?}]
export function checkMenu() {
  return [
    ...Object.entries(COUNTS).map(([k, [, , d]]) => ({ spec: `${k}:${d}`, say: checkSay(`${k}:${d}`).replace(String(d), "…"), count: k })),
    ...Object.keys(AMMO).map((a) => ({ spec: `has:${a}`, say: checkSay(`has:${a}`) })),
    ...STATES.map((s) => ({ spec: s, say: checkSay(s) })),
  ];
}

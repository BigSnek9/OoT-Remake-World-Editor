// YOUR OWN CUTSCENE's steps (oot/cutscene.py; a design decision, 2026-11-16). Pure: no DOM, so the store and web/tests.html use it.
// The lists are the build's own (tests/test_cutscene.py reads this file and checks them against oot/cutscene.py).
//   {look: <piece>, move: s, hold: s}   the camera goes to the piece and stays on it
//   {wait: s}   {sound: SOUNDS key}   {music: MUSIC key}
export const SOUNDS = { riddle: "Puzzle jingle", riddle2: "Jingle 2", appear: "Something appears", item: "Item get", item_big: "Big item get" };
export const MUSIC = { miniboss: "Miniboss music", stop: "Stop the music", area: "The area's music again" };
export const LIMITS = { move: [0, 10, 1], hold: [0, 30, 1.5], wait: [0.1, 30, 1] };      // (seconds: least, most, the default)
export const MAX_STEPS = 24;
export const MAX_ACTS = 32;      // (a shot's `acts`: the pieces that act when it arrives, a Focus node's Actions. oot/cutscene.py MAX_ACTS)
// THINGS DONE FOR LINK (oot/cutscene.py ACT_KEYS: each one of the game's own event steps; a design decision, 2026-11-25). Steps that take no time:
//   {rupees: N} (N < 0: Link pays)  {heal: hearts | "full"}  {magic: "full"}  {save: true}  {flag: name, on: bool}  {time: "HH:MM"}
//   {shake: SHAKES key}  {rumble: RUMBLES key, length?: s (a long one only)}  {weather: WEATHERS key}
// (the shakes and rumbles are the Cut Studio's, oot/cutstudio.py SHAKES / RUMBLES: one vocabulary in both tools)
export const ACT_KEYS = ["rupees", "heal", "magic", "save", "flag", "time", "shake", "rumble", "weather"];
export const RUPEES = [-999, 999];
export const HEAL = [0.25, 20];      // (hearts, in quarters: the game's unit, oot/cutscene.py)
export const SHAKES = { small: "Small", medium: "Medium", big: "Big", huge: "Huge" };
export const RUMBLES = { light: "Light", tap: "Tap", thud: "Thud", boom: "Boom", big: "Big thud", big_boom: "Big boom", rattle: "Rattle", quake: "Quake" };
export const LONG_RUMBLES = ["rattle", "quake"];      // (these run `length` seconds; a bump is over at once)
export const RUMBLE_LEN = [0.1, 10, 2];      // (oot/cutstudio.py LIMITS "rumble")
export const WEATHERS = { Thunderstorm: "A thunderstorm", GanonCloudy: "Ganon's dark clouds", reset: "The weather as it was" };
const FLAG_NAME = /^[A-Za-z][A-Za-z0-9_.]{0,79}$/;      // (oot/trigger.py FLAG_NAME)
export const isAct = (st) => !!st && typeof st === "object" && ACT_KEYS.some((k) => k in st);
// a step done for Link checked → the step as kept (oot/cutscene.py act_step); throws Error with the build's words
export function cleanAct(st, where = "step") {
  const keys = ACT_KEYS.filter((k) => k in st);
  if (keys.length !== 1) throw new Error(`cutscene: ${where}: one thing to do a step`);
  const k = keys[0], v = st[k];
  if (k === "rupees") { if (!Number.isInteger(v) || !v || v < RUPEES[0] || v > RUPEES[1]) throw new Error(`cutscene: ${where}: rupees is a whole number, ${RUPEES[0]} to ${RUPEES[1]}, not 0`); return { rupees: v }; }
  if (k === "heal") {
    if (v === "full") return { heal: "full" };
    if (typeof v !== "number" || !Number.isFinite(v) || v < HEAL[0] || v > HEAL[1] || Math.round(v * 4) !== v * 4) throw new Error(`cutscene: ${where}: heal is hearts, ${HEAL[0]} to ${HEAL[1]} in quarters, or full`);
    return { heal: v };
  }
  if (k === "magic") { if (v !== "full") throw new Error(`cutscene: ${where}: magic is full`); return { magic: "full" }; }
  if (k === "save") { if (v !== true) throw new Error(`cutscene: ${where}: save is true`); return { save: true }; }
  if (k === "flag") {
    if (typeof v !== "string" || !FLAG_NAME.test(v)) throw new Error(`cutscene: ${where}: a flag's name (a letter, then letters, digits, _ or .)`);
    const on = st.on === undefined ? true : st.on;
    if (on !== true && on !== false) throw new Error(`cutscene: ${where}: a flag step's on is true or false`);
    return { flag: v, on };
  }
  if (k === "time") {
    const m = typeof v === "string" ? /^(\d{1,2}):(\d{2})$/.exec(v) : null;
    if (!m || Number(m[1]) > 23 || Number(m[2]) > 59) throw new Error(`cutscene: ${where}: time is HH:MM, 00:00 to 23:59`);
    return { time: `${m[1].padStart(2, "0")}:${m[2]}` };
  }
  const table = { shake: SHAKES, rumble: RUMBLES, weather: WEATHERS }[k];
  if (!(v in table)) throw new Error(`cutscene: ${where}: ${k} is one of ${Object.keys(table).join(", ")}`);
  if (k === "rumble" && LONG_RUMBLES.includes(v)) {
    const n = st.length === undefined ? RUMBLE_LEN[2] : st.length;
    if (typeof n !== "number" || !Number.isFinite(n) || n < RUMBLE_LEN[0] || n > RUMBLE_LEN[1]) throw new Error(`cutscene: ${where}: a rumble's length is seconds, ${RUMBLE_LEN[0]} to ${RUMBLE_LEN[1]}`);
    return { rumble: v, length: n };
  }
  if (k === "rumble" && st.length !== undefined) throw new Error(`cutscene: ${where}: a ${RUMBLES[v]} rumble is over at once: it takes no length`);
  return { [k]: v };
}
// a step done for Link in the player's words (oot/cutscene.py act_label)
export function actSay(st) {
  if ("rupees" in st) return st.rupees > 0 ? `Link gets ${st.rupees} ${st.rupees === 1 ? "rupee" : "rupees"}` : `Link pays ${-st.rupees} ${st.rupees === -1 ? "rupee" : "rupees"}`;
  if ("heal" in st) return st.heal === "full" ? "Link's hearts fill up" : `Link heals ${st.heal} ${st.heal === 1 ? "heart" : "hearts"}`;
  if ("magic" in st) return "Link's magic fills up";
  if ("save" in st) return "The game saves";
  if ("flag" in st) return `Flag ${st.flag} is ${st.on === false ? "cleared" : "set"}`;
  if ("time" in st) return `The time becomes ${st.time}`;
  if ("shake" in st) return `${SHAKES[st.shake] || "A"} screen shake`;
  if ("rumble" in st) return `Pad rumble: ${RUMBLES[st.rumble] || st.rumble}${st.length ? ` for ${st.length} s` : ""}`;
  if ("weather" in st) return WEATHERS[st.weather] || "Weather";
  return "";
}

const num = (st, k, where) => {
  const [lo, hi, d] = LIMITS[k], v = st[k] === undefined ? d : st[k];
  if (typeof v !== "number" || !Number.isFinite(v) || v < lo || v > hi) throw new Error(`cutscene: ${where}: ${k} is seconds, ${lo} to ${hi}`);
  return Math.round(v * 100) / 100;
};
// the steps checked and filled in (look: hashOf(look)); throws Error with the build's words
export function cleanSteps(steps, hashOf = (x) => x) {
  if (!Array.isArray(steps) || !steps.length) throw new Error("cutscene: needs steps (a list)");
  if (steps.length > MAX_STEPS) throw new Error(`cutscene: at most ${MAX_STEPS} steps`);
  return steps.map((st, i) => {
    const where = `step ${i + 1}`;
    if (!st || typeof st !== "object" || Array.isArray(st)) throw new Error(`cutscene: ${where} is not a step`);
    if ("look" in st) {
      const one = { look: hashOf(st.look), move: num(st, "move", where), hold: num(st, "hold", where) };
      if ("acts" in st) {      // (a FOCUS node's shot: the pieces its Actions are done to act when it arrives)
        if (!Array.isArray(st.acts) || st.acts.length > MAX_ACTS || st.acts.some((x) => typeof x !== "string" && typeof x !== "number")) throw new Error(`cutscene: ${where}: acts is a list of objects (at most ${MAX_ACTS})`);
        const acts = [...new Set(st.acts.map(hashOf))];
        if (acts.length) one.acts = acts;
      }
      return one;
    }
    if ("wait" in st) return { wait: num(st, "wait", where) };
    if ("sound" in st) { if (!(st.sound in SOUNDS)) throw new Error(`cutscene: ${where}: sound is one of ${Object.keys(SOUNDS).join(", ")}`); return { sound: st.sound }; }
    if ("music" in st) { if (!(st.music in MUSIC)) throw new Error(`cutscene: ${where}: music is one of ${Object.keys(MUSIC).join(", ")}`); return { music: st.music }; }
    if (isAct(st)) return cleanAct(st, where);
    throw new Error(`cutscene: ${where}: a step is look, wait, sound, music, or one of ${ACT_KEYS.join(", ")}`);
  });
}
// a new shot of a piece, with the default times
export const shot = (look) => ({ look, move: LIMITS.move[2], hold: LIMITS.hold[2] });
// how long it plays, in seconds (a shot's move and hold, a wait; sounds and music take no time)
export const length = (steps) => (steps || []).reduce((t, s) => t + ("look" in s ? s.move + s.hold : "wait" in s ? s.wait : 0), 0);

// A piece's settings as tabs of the Properties window (MAKER.md 24 and 25, MAKER 27 step C3, UI_DESIGN.md 2.4).
// MAKER 36 (the design adopted): an enemy's card is 3 sections (props.js pages): Appears (Always there / Within
// X m, with the round ring / From a wire, which a wire sets by itself), Combat & memory (Health, When Link comes back,
// Drops), and Path (only on an enemy the server says walks rails: `behaviour.patrol` available). No Entry choice; Speed,
// Size and Colour show only once the server makes them work, or on an enemy that already has one set (to take it off).
// Every enemy looks the same (a design decision, 2026-11-12): the
// same tabs, rows and order, Appears, Behaviour, Stats, Drops (piecemenu.js), Size; a row the enemy can't do yet is
// shown greyed with its plain reason, never hidden. Only Options differs per enemy (its kind, look and own few
// switches), and shows only where it has some. Any other piece with settings gets just the tabs it has.
//   Appears: Always; When something happens (the When tiles inline, triggers.js renderWhens, the server's Then
//     "enemy_appear"); When Link comes near (the server's `near`: "Appear range", stored as tune `near: <metres>`;
//     one wait per enemy, so each choice clears the others).
//   Behaviour: two big choices. Guard (stays put until Link comes close: "Notice range"), Patrol (walks the
//     path drawn with Draw path: rails.js path mode; then Moves, Speed, Pause at each point, Remove path: rails.js's
//     rows, `section: "behaviour"`).
//   Stats: Health, Speed, Damage: sliders from the game's values; each shows its default and resets to it.
//   Size: the size slider (the server's `stats.size`).
//   Options (MAKER 25): each option's name, a segmented choice, one line explaining the current choice; a value that
//     only goes with another sets both and says so once (a toast with Undo); a value that can't be picked is greyed
//     with why.
// The server (0387268, MAKER 29) serves every enemy the same settings list: one it can't have stays in the list with
// `available: false` and a plain `why`, so each control tests `available` (never mere presence) and shows that `why`.
// A setting the server has not proven in the game (`proven` other than "game") is marked with the amber ring, its tab too,
// and listed on Details with why; nothing is folded away.
// Every change is one undo step: the server's {"op": "tune", "set", "hash", "values": {...}} (changes.tune), the rail
// (changes.rail) for the path, the trigger (changes.trigger) for When.
//
// What a piece supports (the server; the kit piece's own `settings` / `options`, overridden by /api/pieceinfo's entry for
// the piece, else its `types` entry for the actor type):
//   settings: {
//     behaviour?: {default?: "guard" | "patrol", guard?: {proven, range?: SLIDER}, patrol?: {proven}},
//     appears?: {proven, choices?: ["always", "when", "near"], near?: SLIDER},
//     stats?: {hp?: SLIDER, size?: SLIDER, speed?: SLIDER, damage?: SLIDER},
//   }
//   SLIDER: {min, max, step?, default, unit?, label?, proven}
//   options: [{id, label, explain, default, proven, values: [{value, label, explain?, requires?: {<option id>: value},
//     why?, blocked?: "<why it can't be picked>"}]}]
//   installEnemyCard(editor, changes, {properties}) → {open(hash, tab?), close(), render(), specOf(a), piece, card, dispose}
import { h, titled } from "./dom.js";
import { tabIcon } from "../tabs.js";
import { isEnemy } from "./chestlinks.js";
import { clashOf, askClash } from "./clash.js";

export const STATS = [["hp", "Health"], ["speed", "Speed"], ["damage", "Damage"]];   // (the Stats tab; Size has its own)
export const SIZE = ["size", "Size"];
export const MODES = {
  guard: { label: "Guard", explain: "Stays put, then attacks." },
  patrol: { label: "Patrol", explain: "Walks a drawn path." },
};
export const UNTESTED = "Untested";
export const TABS = ["appears", "behaviour", "stats", "size", "options", "remember", "colour"];
// the plain reason a row is greyed on an enemy that can't do it yet (the server's one controller, MAKER 29, fills them in)
export const CANT = {
  guard: "Can't guard yet.",
  patrol: "Can't walk a path yet.",
  behaviour: "Can't be changed yet.",
  range: "Can't be changed yet.",
  when: "The build can't make this enemy appear yet.",
  near: "Can't wait for Link yet.",
  hp: "Can't be changed yet.",
  speed: "Can't be changed yet.",
  damage: "Can't be changed yet.",
  size: "Can't be changed yet.",
};
const proven = (x) => !!x && x.proven === "game";
const isObj = (x) => !!x && typeof x === "object" && !Array.isArray(x);
// (the server's flag: a setting it serves but this piece can't have; its plain `why`, else ours)
export const ok = (x) => isObj(x) && x.available !== false;
// (MAKER 34 / 35, play tests: these did nothing in the game (Speed and Size changed nothing). Each is shown greyed
// with this line in place of the flask, whatever the server says; an enemy already set keeps its setting, with the line under
// it (and Reset). The server's own why, where it gives one, is on hover. Take a key out once it works. "near" came out on
// 2026-11-13: When Link comes near was seen working in the game (Forest Temple room 01).)
export const NOT_YET = "Not working yet";
export const BROKEN = new Set(["speed", "size"]);
// (a developers' note in brackets in the server's `why`, the kind the pattern below matches, is left out)
const plain = (s) => String(s).replace(/\s*\(lane [A-E]\b[^)]*\)/gi, "").trim();
const whyOf = (x, fallback) => (isObj(x) && typeof x.why === "string" && x.why ? plain(x.why) : fallback);
const WHY = "untested";
const mark = (why = UNTESTED) => h("span.z-mark", { title: why, "aria-label": why });

// a door's Barred ("starts": locked) or Small Key ("key": on) option (oot/options.py)
export const isDoorLock = (o) => !!o && ((o.id === "starts" && o.values.some((v) => v && v.value === "locked")) || (o.id === "key" && o.values.some((v) => v && v.value === "on")));
// what a piece supports: {settings, options} (empty when the server says nothing)
export function specOf(editor, changes, a) {
  if (!a) return { settings: {}, options: [] };
  const type = String(a.type || "").replace(/_MkS$/, "");
  let kit = null;
  try { kit = changes.kitPieceOf ? changes.kitPieceOf(type) : null; } catch (e) { kit = null; }
  const info = changes.pieceInfo || null;
  let byPiece = null, byType = null;
  try { byPiece = info && info.of ? info.of(a) : null; } catch (e) { byPiece = null; }
  try { byType = info && info.ofType ? info.ofType(type) : null; } catch (e) { byType = null; }
  const src = [kit, byType, byPiece].filter(Boolean);
  const settings = {}, options = [];
  let remember = null;   // (the server's "On return": the kit piece's own `remember`)
  let looks = [];        // (which game actor each mix of answers makes: oot/options.py looks_for)
  for (const s of src) {
    if (isObj(s.remember)) remember = s.remember;
    if (Array.isArray(s.looks) && s.looks.length) looks = s.looks;
    if (isObj(s.settings)) for (const [k, v] of Object.entries(s.settings)) if (isObj(v)) settings[k] = { ...(settings[k] || {}), ...v };
    if (Array.isArray(s.options)) for (const o of s.options) {
      if (!o || !o.id || !Array.isArray(o.values) || !o.values.length) continue;
      const i = options.findIndex((x) => x.id === o.id);
      if (i >= 0) options[i] = o; else options.push(o);
    }
  }
  // (no lock or bar options on a door the scene already had, a design decision, 2026-11-18: a door the map already had keeps
  // its own bars and lock; only a door you placed (`added`, or an "@" piece) is Barred or Needs Small Key. A fire's own "Starts" stays)
  if (!a.added && !String(a.hash || "").startsWith("@")) for (let i = options.length - 1; i >= 0; i--) if (isDoorLock(options[i])) options.splice(i, 1);
  if (settings.behaviour && !settings.behaviour.guard && !settings.behaviour.patrol) delete settings.behaviour;
  if (settings.stats) for (const k of Object.keys(settings.stats)) { const s = settings.stats[k]; if (!isObj(s) || !(Number(s.max) > Number(s.min))) delete settings.stats[k]; }
  if (settings.stats && !Object.keys(settings.stats).length) delete settings.stats;
  return { settings, options, remember, looks };
}
// THE MODEL A PIECE'S ANSWERS LEAD TO (a design decision, 2026-11-15: switching the model here swaps it in the view too): the actor type whose `when`
// matches the answers picked (the options' defaults under the piece's own tune), or null when the answers leave it the actor it is. The view draws that model
// (scene.js shapeType); the piece keeps its own type, which is what the build starts from.
export function lookOf(editor, changes, a) {
  const s = specOf(editor, changes, a);
  if (!s.looks.length || !s.options.length) return null;
  let picked = {};
  try { picked = (changes.tuneOf ? changes.tuneOf(a.hash) : {}).options || {}; } catch (e) { picked = {}; }
  const c = { ...Object.fromEntries(s.options.map((o) => [o.id, o.default])), ...picked };
  for (const o of s.options) { const now = isObj(o.legacy) ? o.legacy[c[o.id]] : null; if (isObj(now)) Object.assign(c, now); }
  const hit = s.looks.find((l) => isObj(l.when) && Object.entries(l.when).every(([k, v]) => c[k] === v));
  const base = String(a.type || "").replace(/_MkS$/, "");
  return hit && hit.actor && hit.actor !== base ? hit.actor : null;
}
// whether a piece has anything to set (an enemy always does: its tabs show even when greyed)
export function hasSettings(editor, changes, a) {
  if (isEnemy(a)) return true;
  const s = specOf(editor, changes, a);
  return s.options.length > 0 || Object.keys(s.settings).length > 0;
}

export function installEnemyCard(editor, changes, { properties = changes.properties || null } = {}) {
  const obj = (x) => editor.objects.get(x);
  const toast = (m, k = "info", o = {}) => { try { editor.ui.toast(m, k, { ms: 4000, ...o }); } catch (e) { /* (no toasts) */ } };
  const tuneOf = (x) => (changes.tuneOf ? changes.tuneOf(x) : {});
  const spec = (a) => specOf(editor, changes, a);
  const ro = () => !!changes.readOnly;
  const defaultMode = (b) => (b.default && ok(b[b.default]) ? b.default : ok(b.guard) ? "guard" : ok(b.patrol) ? "patrol" : null);
  const mode = (x, s) => {
    const b = s.settings.behaviour, v = tuneOf(x).behaviour;
    if (!b) return null;
    if (v && ok(b[v])) return v;
    return defaultMode(b);
  };
  // (rails.js asks: may this piece have a path? an enemy set to Patrol)
  changes.patrols = (a) => { const s = spec(a); return !!(s.settings.behaviour && ok(s.settings.behaviour.patrol)) && mode(a.hash, s) === "patrol"; };

  function tune(x, patch, label) {
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    try { return changes.tune(x, patch, { label }); } catch (e) { toast(e.message, "warn"); return false; }
  }

  // ---- the parts --------------------------------------------------------------------------------------------------
  function seg(items, on, pick) {
    return h("div.z-seg.oe-ec-seg", { role: "group" }, items.map((it) => h("button", { type: "button", class: it.value === on ? "on" : null,
      "data-value": String(it.value), "aria-pressed": String(it.value === on), title: it.blocked || it.explain || null, disabled: ro() || !!it.blocked,
      onclick: () => { if (it.value !== on) pick(it); } }, titled(it.label))));
  }
  const choice = (on, value, title, text, run, { untested = false, blocked = null } = {}) =>
    h("button.z-choice", { type: "button", class: on ? "on" : null, "data-value": value, "aria-pressed": String(on), disabled: ro() || !!blocked, title: blocked || null, onclick: (e) => { if (!on) run(e); } },
      h("span.z-radio"), h("span", h("b", title, untested ? mark() : null), h("small", blocked || text)));
  // (keep: the value is written even at the default (near: its presence is the choice); Reset goes to the default)
  function slider(x, key, s, label, { keep = false } = {}) {
    const v = tuneOf(x), cur = v[key] !== undefined ? Number(v[key]) : Number(s.default), unit = s.unit ? ` ${s.unit}` : "";
    const name = s.label && key !== "range" ? s.label : label;
    const val = h("span.z-field-val", `${cur}${unit}`);
    const r = h("input.z-slider", { type: "range", min: String(s.min), max: String(s.max), step: String(s.step || ((s.max - s.min) / 100)), value: String(cur), "aria-label": name, disabled: ro(), "data-k": `slider-${key}` });
    const fill = () => r.style.setProperty("--p", `${((Number(r.value) - s.min) / (s.max - s.min)) * 100}%`);
    fill();
    r.oninput = () => { val.textContent = `${r.value}${unit}`; fill(); };
    r.onchange = () => {   // (one undo step when let go; the default itself is no change)
      const n = Number(r.value);
      tune(x, { [key]: !keep && Math.abs(n - Number(s.default)) < 1e-9 ? null : n }, `${name} ${n}${unit}`);
    };
    const atDefault = keep ? Math.abs(cur - Number(s.default)) < 1e-9 : v[key] === undefined;
    return h("div.z-field", { "data-setting": key },
      h("div.z-field-top", h("span.z-field-name", name, proven(s) ? null : mark()), val,
        h("button.z-btn.sm.quiet.oe-ec-reset", { type: "button", "data-act": "reset", disabled: ro() || atDefault, title: `Back to ${s.default}${unit}`,
          onclick: () => tune(x, { [key]: keep ? Number(s.default) : null }, `Reset ${name.toLowerCase()}`) }, "Reset")),
      r, h("div.z-field-sub", keep ? `Starts at ${s.default}${unit}` : `Game default: ${s.default}${unit}`));
  }
  const head = (title, lead) => [h("h3.oe-props-h", titled(title)), lead ? h("p.oe-props-lead", lead) : null];
  // a row the enemy can't do yet: the same shape as a slider, greyed, with its plain reason
  const offRow = (key, name, why) => h("div.z-field.oe-ec-off", { "data-setting": key, "aria-disabled": "true", title: why },
    h("div.z-field-top", h("span.z-field-name", name), h("span.z-field-val", "—"), h("button.z-btn.sm.quiet.oe-ec-reset", { type: "button", disabled: true }, "Reset")),
    h("input.z-slider", { type: "range", disabled: true, "aria-label": name, value: "0", style: "--p:0%" }), h("div.z-field-sub", why));
  // a setting that does nothing in the game yet (BROKEN): greyed with NOT_YET; one already set shows its value and keeps a Reset
  const notYetRow = (hx, key, name, x) => {
    const v = tuneOf(hx)[key], set = v !== undefined, unit = isObj(x) && x.unit ? ` ${x.unit}` : "";
    const lo = isObj(x) ? Number(x.min) : NaN, hi = isObj(x) ? Number(x.max) : NaN, p = set && hi > lo ? ((Number(v) - lo) / (hi - lo)) * 100 : 0;
    return h("div.z-field.oe-ec-off.oe-ec-notyet", { "data-setting": key, "aria-disabled": "true", title: whyOf(x, NOT_YET) },
      h("div.z-field-top", h("span.z-field-name", name), h("span.z-field-val", set ? `${v}${unit}` : "—"),
        h("button.z-btn.sm.quiet.oe-ec-reset", { type: "button", "data-act": "reset", disabled: ro() || !set, title: set ? "" : null,
          onclick: () => tune(hx, { [key]: null }, `Reset ${name.toLowerCase()}`) }, "Reset")),
      h("input.z-slider", { type: "range", disabled: true, "aria-label": name, min: "0", max: "100", value: String(p), style: `--p:${p}%` }),
      h("div.z-field-sub", { "data-k": "notyet" }, set ? `${NOT_YET}. Setting kept.` : NOT_YET));
  };
  const statRow = (a, s, key, label) => {
    const x = s.settings.stats && s.settings.stats[key];
    if (BROKEN.has(key)) return notYetRow(a.hash, key, (x && x.label) || label, x);
    return ok(x) ? slider(a.hash, key, x, label) : offRow(key, (x && x.label) || label, whyOf(x, CANT[key]));
  };

  // ---- Options ------------------------------------------------------------------------------------------------------
  // (an answer a level was saved with before an option was split in two, the Torch's "Goes out again" look: `legacy` says what it is now)
  function chosenOf(x, s) {
    const c = { ...Object.fromEntries(s.options.map((o) => [o.id, o.default])), ...(tuneOf(x).options || {}) };
    for (const o of s.options) { const now = isObj(o.legacy) ? o.legacy[c[o.id]] : null; if (isObj(now)) Object.assign(c, now); }
    return c;
  }
  function setOption(x, o, s, val) {
    const chosen = chosenOf(x, s);
    const v = o.values.find((y) => y.value === val);
    const need = v && isObj(v.requires) ? v.requires : {};
    const patch = { [o.id]: v.value === o.default ? null : v.value };
    const also = Object.entries(need).filter(([id, want]) => chosen[id] !== want);
    for (const [id, want] of also) { const other = s.options.find((y) => y.id === id); patch[id] = other && other.default === want ? null : want; }
    tune(x, { options: patch }, `${o.label || o.id}: ${v.label || v.value}`);
    // (options that only go together change together, and say so once: no standing warning text)
    if (also.length) {
      const words = also.map(([id, want]) => { const other = s.options.find((y) => y.id === id), w = other && other.values.find((y) => y.value === want); return `${(other && other.label) || id}: ${(w && w.label) || want}`; }).join(", ");
      toast(`${v.why || "That one goes with another"}, so ${words} too.`, "info", { ms: 6000, actions: changes.undo ? [{ label: "Undo", fn: () => changes.undo() }] : [] });
    }
  }
  // How one option is asked (a design decision, 2026-11-14, from the Torch: a drop-down for its model, a tick box for whether it goes out
  // after a while or stays lit): `as: "tick"` an off / on pair as one tick box, `as: "list"` a drop-down of its answers; any other, the row of buttons.
  function control(a, o, s, cur) {
    if (o.as === "tick" && o.values.length === 2) {
      const [off, on] = o.values;
      const box = h("input", { type: "checkbox", checked: cur === on.value, disabled: ro() || !!on.blocked, "data-k": "opt-tick",
        onchange: () => setOption(a.hash, o, s, box.checked ? on.value : off.value) });
      return h("label.z-tick", { title: on.blocked || on.explain || null }, box, h("span", titled(on.label || o.label || o.id)));
    }
    if (o.as === "list") {
      const sel = h("select", { "data-k": "opt-list", "aria-label": o.label || o.id, disabled: ro(), onchange: () => setOption(a.hash, o, s, sel.value) },
        o.values.map((y) => h("option", { value: String(y.value), selected: y.value === cur || null, disabled: !!y.blocked, title: y.blocked || y.explain || null }, titled(y.label || String(y.value)))));
      return sel;
    }
    return seg(o.values.map((y) => ({ value: y.value, label: y.label || String(y.value), explain: y.explain, blocked: y.blocked || null })), cur, (it) => setOption(a.hash, o, s, it.value));
  }
  function renderOptions(host, a) {
    const s = spec(a), chosen = chosenOf(a.hash, s);
    host.append(...head("Options"));
    for (const o of s.options) {
      const cur = chosen[o.id], v = o.values.find((y) => y.value === cur);
      host.append(h("div.z-field", { "data-option": o.id },
        h("div.z-field-top", h("span.z-field-name", titled(o.label || o.id), proven(o) ? null : mark())),
        control(a, o, s, cur),
        (v && v.explain) || o.explain ? h("div.z-field-say", (v && v.explain) || o.explain) : null));
    }
  }

  // ---- Behaviour ----------------------------------------------------------------------------------------------------
  function setMode(x, m, s) {
    const label = MODES[m].label;
    const b = s.settings.behaviour;
    const v = m === defaultMode(b) ? null : m;
    const hadPath = m !== "patrol" && changes.railOf && changes.railOf(x);
    if (hadPath) return changes.gesture(label, () => { tune(x, { behaviour: v }, label); changes.rail(x, null); });   // (a guard has no path: one step)
    return tune(x, { behaviour: v }, label);
  }
  function renderBehaviour(host, a, ctx) {
    const s = spec(a), b = s.settings.behaviour || {}, m = mode(a.hash, s), all = isEnemy(a);
    host.append(...head("Path", "Stay put or walk a path."));
    const box = h("div.z-choices", { "data-setting": "behaviour" });
    if (all && !ok(b.guard) && !ok(b.patrol)) box.append(h("div.z-field-say.oe-ec-why", CANT.behaviour));
    if (ok(b.guard)) {
      box.append(choice(m === "guard", "guard", MODES.guard.label, MODES.guard.explain, () => setMode(a.hash, "guard", s), { untested: !proven(b.guard) }));
      if (m === "guard") box.append(h("div.oe-ec-sub", ok(b.guard.range) ? slider(a.hash, "range", { unit: "m", ...b.guard.range }, "Notice range")
        : all || isObj(b.guard.range) ? offRow("range", "Notice range", whyOf(b.guard.range, CANT.range)) : null));
    } else if (all || b.guard) box.append(choice(false, "guard", MODES.guard.label, MODES.guard.explain, () => {}, { blocked: whyOf(b.guard, CANT.guard) }));
    if (!ok(b.patrol) && (all || b.patrol)) box.append(choice(false, "patrol", MODES.patrol.label, MODES.patrol.explain, () => {}, { blocked: whyOf(b.patrol, CANT.patrol) }));
    if (ok(b.patrol)) {
      box.append(choice(m === "patrol", "patrol", MODES.patrol.label, MODES.patrol.explain, () => setMode(a.hash, "patrol", s), { untested: !proven(b.patrol) }));
      if (m === "patrol") {
        const r = changes.railOf ? changes.railOf(a.hash) : null;
        const draw = h("button.z-btn" + (r ? "" : ".primary"), { type: "button", "data-act": "path", "data-k": "path", disabled: ro(), title: r ? "" : "",
          onclick: () => ctx.run(() => { if (!changes.rails || !changes.rails.start(a.hash)) toast("Can't draw a path for this one.", "warn"); }) }, r ? "Edit path" : "Draw path");
        const sub = h("div.oe-ec-sub", h("div.z-field", { "data-setting": "path" },
          h("div.z-field-top", h("span.z-field-name", r ? `Path: ${r.points.length} points` : "No path yet"), h("span.z-grow"), draw),
          r ? (changes.rails && changes.rails.pointsList ? changes.rails.pointsList(a.hash, ctx, { head: false }) : null)
            : h("div.z-field-say", "Draw path, add points, then Done.")));
        const rows = (ctx.rows || []).filter((x) => x.section === "behaviour" && x.id !== "path");
        if (r && rows.length && ctx.renderRows) { const more = h("div.oe-props-rows"); ctx.renderRows(more, rows); sub.append(more); }
        box.append(sub);
      }
    }
    host.append(box);
  }

  // ---- Appears: Always / When something happens (the tiles inline) / When Link comes near (a distance) -------------------
  const nearSpec = (s) => {
    const ap = s.settings.appears || {};
    if (!isObj(ap.near) && !(Array.isArray(ap.choices) && ap.choices.includes("near"))) return null;
    const n = isObj(ap.near) ? ap.near : {};
    return { min: 2, max: 100, step: 1, default: 15, unit: "m", proven: "no", ...n };
  };
  // how it appears now: "near" (tune near), "when" (a trigger, or the choice made and nothing picked yet), "always"
  function appearsOf(a) {
    const tc = changes.triggerCard, t = tc && tc.backend ? tc.backend.get(a.hash) : null;
    if (tuneOf(a.hash).near !== undefined) return "near";
    if ((t && t.on && t.on.length) || (tc && tc.pending && tc.pending.has(a.hash))) return "when";
    return "always";
  }
  // (at: the button picked; "Within X m" on an enemy that is wired asks there what to do: clash.js)
  function setAppears(a, m, s, at = null) {
    const x = a.hash, tc = changes.triggerCard, t = tc && tc.backend ? tc.backend.get(x) : null, near = nearSpec(s);
    const cl = m === "near" && near && t && t.on && t.on.length ? clashOf(editor, changes, tc.backend, x, { near: Number(near.default) }) : null;
    if (cl) { askClash(editor, changes, cl, { at, done: (k) => { if (k && tc.pending) tc.pending.delete(x); if (properties) properties.rerender(); } }); return; }
    if (tc && tc.pending) { if (m === "when") tc.pending.add(x); else tc.pending.delete(x); }
    const label = m === "near" ? "Appears when near" : m === "when" ? "Appears by Logic" : "Appears always";
    changes.gesture(label, () => {   // (one wait per enemy: the other choices go, one undo step)
      if (m !== "when" && t && t.on && t.on.length && changes.trigger) changes.trigger(x, null);
      if (m !== "near" && tuneOf(x).near !== undefined) tune(x, { near: null, floor: null }, label);
      if (m === "near" && near) tune(x, { near: Number(near.default), ...(changes.nearFloorPatch ? changes.nearFloorPatch(x) : {}) }, label);   // (a raised enemy: the floor its ring lies on, nearring.js)
    });
    if (properties) properties.rerender();
  }
  function renderAppears(host, a, ctx) {
    const s = spec(a), tc = changes.triggerCard, backend = tc && tc.backend;
    const can = !!(backend && backend.thenOf(a) === "enemy_appear"), m = appearsOf(a), near = nearSpec(s);
    host.append(...head("Appears", "When the enemy shows up."));
    const box = h("div.z-choices", { "data-setting": "appears" },
      choice(m === "always", "always", "Always there", "There from the start.", () => setAppears(a, "always", s)));
    // (Within X m: the distance now, else the game's default; the ring on the floor shows it)
    const d = tuneOf(a.hash).near !== undefined ? Number(tuneOf(a.hash).near) : near ? Number(near.default) : null;
    // (a button named "Within 15 m" read wrongly, as it means by distance with a slider that starts at 15 m; a design decision,
    // 2026-11-16: the answer is By Distance; how far is the slider under it, and the section's one line says "Within 15 m")
    const within = "By distance", far = d !== null && Number.isFinite(d) ? `Within ${d} m` : "";
    if (BROKEN.has("near") && (near || isEnemy(a) || m === "near")) {
      // (greyed with NOT_YET; an enemy already set to it stays so, its distance still shown and changeable)
      const b = choice(m === "near", "near", within, NOT_YET, () => {}, { blocked: NOT_YET });
      b.classList.add("oe-ec-notyet");
      if (isObj(near) && near.why) b.title = near.why;
      box.append(b);
      if (m === "near" && isObj(near)) box.append(h("div.oe-ec-sub", slider(a.hash, "near", near, near.label || "Appear range", { keep: true })));
    } else if (near && ok(near)) {
      box.append(choice(m === "near", "near", within, "Appears when Link nears.", (e) => setAppears(a, "near", s, e && e.currentTarget), { untested: !proven(near) }));
      // (near and a wire together (the clash card's Both / Either): say so, the wire is in the General tab's Reacts to)
      const also = m === "near" && backend ? backend.get(a.hash) : null;
      if (m === "near") box.append(h("div.oe-ec-sub", slider(a.hash, "near", near, near.label || "Appear range", { keep: true }),
        near.hint ? h("div.z-field-say", near.hint) : null,
        changes.nearFloor && (changes.nearFloor(a.hash) || {}).raised ? h("div.z-field-say", { "data-k": "near-floor" }, "Ring lies on the floor below.") : null,
        also && also.on.length ? h("div.z-field-say", { "data-k": "near-also" }, `And when ${backend.whenWords(a.hash)}: ${also.needs === "any" ? "either one is enough" : "it needs both"}.`) : null));
    } else if (near || isEnemy(a)) box.append(choice(false, "near", within, "Appears when Link nears.", () => {}, { blocked: whyOf(near, CANT.near) }));
    // (NO "From a wire" answer, a design decision, 2026-11-16: wires are made in the Logic screen, through the Add to Logic
    // button. A wire into it still sets it by itself (MAKER 36): then neither answer is picked and a line says so, with the way to Logic.
    // No Entry choice: the game plays its own entry anyway, seen in test batches 37-41)
    void far;
    host.append(box);
    if (m === "when") host.append(h("div.z-field.oe-ec-wired", { "data-k": "appears-wired" },
      h("div.z-field-say", can && backend && backend.whenWords && (backend.get(a.hash) || { on: [] }).on.length ? `Appears when ${backend.whenWords(a.hash)}.` : "No Logic rule makes it appear yet."),
      // (one name and look for the way to Logic: "Logic", its tab's icon and teal, as the panel's top button; a design decision, 2026-11-18)
      can ? h("button.z-btn.sm.tabc-logic", { type: "button", "data-k": "appears-logic", title: "Open the Logic page at the rules this enemy is in",
        onclick: () => { if (changes.graph && changes.graph.focusPiece) changes.graph.focusPiece(a.hash); } }, tabIcon("graphbtn"), "Logic") : null));
    else if (can) host.append(h("div.z-field-say.oe-ec-wirehint", { "data-k": "appears-hint" }, "Make a rule for it with the Logic button."));
    void ctx;
  }

  // ---- Stats ----------------------------------------------------------------------------------------------------------
  function renderStats(host, a) {
    const s = spec(a), v = tuneOf(a.hash), all = isEnemy(a);
    host.append(...head("Stats", "Make it tougher or weaker."));
    for (const [k, label] of STATS) if ((all || (s.settings.stats && s.settings.stats[k])) && offered(a, k)) host.append(statRow(a, s, k, label));
    const keys = STATS.map(([k]) => k).filter((k) => v[k] !== undefined);
    host.append(h("button.z-btn.sm.oe-ec-resetstats", { type: "button", "data-act": "reset-stats", disabled: ro() || !keys.length, style: { justifySelf: "start" },
      onclick: () => tune(a.hash, Object.fromEntries(keys.map((k) => [k, null])), "Reset stats") }, "Reset all stats"));
  }
  function renderSize(host, a) {
    const s = spec(a);
    host.append(...head("Size", "Bigger or smaller."));
    host.append(statRow(a, s, SIZE[0], SIZE[1]));
  }

  // ---- Colour (MAKER 35 item 6; the server's settings.colour {available, parts [{part, label, colour}], proven}): a colour
  // picker per named part, each with Reset; kept as tune colour {part: [r, g, b]} (0 to 1), one undo step a pick --------
  const hex = (c) => "#" + (Array.isArray(c) ? c : [1, 1, 1]).slice(0, 3).map((x) => Math.round(Math.max(0, Math.min(1, Number(x) || 0)) * 255).toString(16).padStart(2, "0")).join("");
  const rgbOf = (s) => [1, 3, 5].map((i) => Math.round((parseInt(s.slice(i, i + 2), 16) / 255) * 1000) / 1000);
  function setColour(x, part, rgb, label) {
    const now = { ...(tuneOf(x).colour || {}) };
    if (rgb) now[part] = rgb; else delete now[part];
    tune(x, { colour: Object.keys(now).length ? now : null }, rgb ? `${label} colour` : `Reset ${label.toLowerCase()} colour`);
  }
  function renderColour(host, a) {
    const c = spec(a).settings.colour, v = tuneOf(a.hash).colour || {};
    host.append(...head((c && c.label) || "Colour", (c && c.hint) || "Change the colour of its parts."));
    // (can't: greyed with the server's why. An enemy already recoloured still shows its colours, greyed, with Reset: a
    // recolour was found to crash the game, so the user must be able to take one off)
    const can = ok(c), parts = c && Array.isArray(c.parts) ? c.parts : [], any = Object.keys(v).length > 0;
    if (!can || !parts.length) {
      host.append(h("div.z-field-say", { "data-setting": "colour" }, whyOf(c, "Colours can't be changed yet.")));
      if (!any) return;
      host.append(h("div.z-field-say", { "data-k": "colour-stuck" }, "Reset puts the game's colours back."));
    } else host.append(h("div.z-field-say", { "data-k": "colour-where" }, "New colours show only in game."));
    for (const p of can ? parts : parts.filter((q) => Array.isArray(v[q.part]))) {
      const set = Array.isArray(v[p.part]), cur = set ? v[p.part] : p.colour;
      const inp = h("input.oe-ec-colour", { type: "color", value: hex(cur), disabled: ro() || !can, "aria-label": `${p.label || p.part} colour`, "data-k": `colour-${p.part}` });
      inp.onchange = () => setColour(a.hash, p.part, rgbOf(inp.value), p.label || p.part);
      host.append(h("div.z-field.oe-ec-colourrow", { "data-setting": `colour-${p.part}` },
        h("div.z-field-top", h("span.z-field-name", p.label || p.part, proven(c) ? null : mark()), inp,
          h("button.z-btn.sm.quiet.oe-ec-reset", { type: "button", "data-act": "reset", disabled: ro() || !set, title: `Back to ${hex(p.colour)}`,
            onclick: () => setColour(a.hash, p.part, null, p.label || p.part) }, "Reset")),
        h("div.z-field-sub", set ? ["Game colour ", h("span.oe-ec-chip", { style: { background: hex(p.colour) }, "aria-label": `the game's colour ${hex(p.colour)}` })] : "The game's own colour")));
    }
    host.append(h("button.z-btn.sm.oe-ec-resetcolour", { type: "button", "data-act": "reset-colour", disabled: ro() || !any, style: { justifySelf: "start" },
      onclick: () => tune(a.hash, { colour: null }, "Reset colours") }, "Reset all colours"));
  }

  // ---- When Link comes back (server commit 93cf70c: the kit piece's `remember` {available, default, values: [{value "back" |
  // "done", label, explain, available, why}], gameActor}); kept as the tune change's `remember` (changes.remember).
  // Comes back: an enemy you add does anyway (no change written); a game one is swapped for the game's own come-back
  // version (gameActor). Stays gone: greyed with the server's why until saving between visits is proven. A game enemy not
  // set keeps the game's own rule: neither is picked then. -----------------------------------------------------------------
  const STAYS = { back: "Comes back", done: "Stays gone" };
  const rememberSpec = (a) => { const r = spec(a).remember; return isObj(r) ? r : null; };
  const added = (a) => String(changes.storeHash ? changes.storeHash(a.hash) : a.hash).startsWith("@");
  const rememberOf = (a) => (changes.rememberOf ? changes.rememberOf(a.hash) : null);
  const rememberOn = (a) => rememberOf(a) || (added(a) ? (rememberSpec(a) && rememberSpec(a).default) || "back" : null);
  function setRemember(a, value, label) {
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    const v = value && added(a) && value === "back" ? null : value;   // (an added enemy comes back anyway)
    try { return changes.remember(a.hash, v, { label: value ? `${label}` : "Game's own rule" }); } catch (e) { toast(e.message, "warn"); return false; }
  }
  function renderRemember(host, a) {
    const r = rememberSpec(a), cur = rememberOf(a), on = rememberOn(a);
    host.append(...head((r && r.label) || "On return", "After Link leaves and comes back."));
    if (!ok(r) || !Array.isArray(r.values) || !r.values.length) { host.append(h("div.z-field-say", { "data-setting": "remember" }, whyOf(r, "This one can't be changed yet."))); return; }
    const box = h("div.z-choices", { "data-setting": "remember" });
    for (const v of r.values) {
      const label = STAYS[v.value] || v.label || String(v.value), can = v.available !== false;
      // (on an enemy you added, the words for a game one, in brackets at the end, are left out)
      const say = plain(v.explain || "").replace(added(a) ? /\s*\([^)]*\)\s*$/ : /$^/, "");
      box.append(choice(on === v.value, v.value, label, say, () => setRemember(a, v.value, label),
        { untested: can && !proven(v), blocked: can ? null : whyOf(v, "Not built yet.") }));
    }
    if (!on) box.append(h("div.z-field-say", { "data-k": "remember-game" }, "Now: the game's own rule."));
    host.append(box);
    host.append(h("button.z-btn.sm.oe-ec-resetremember", { type: "button", "data-act": "reset-remember", disabled: ro() || !cur, style: { justifySelf: "start" },
      title: "Game's own rule", onclick: () => setRemember(a, null) }, "Reset"));
  }

  // ---- the tabs ---------------------------------------------------------------------------------------------------------
  const KEYS = { options: ["options"], behaviour: ["behaviour", "range"], appears: ["near", "appear"], stats: STATS.map(([k]) => k), size: [SIZE[0]], colour: ["colour"] };
  const changedIn = (a, id) => { if (id === "remember") return !!rememberOf(a); const v = tuneOf(a.hash); return KEYS[id].some((k) => v[k] !== undefined && !(k === "options" && !Object.keys(v[k] || {}).length)); };
  const resetIn = (a, id) => {
    if (id === "appears") { const tc = changes.triggerCard, t = tc && tc.backend ? tc.backend.get(a.hash) : null; if (tc && tc.pending) tc.pending.delete(a.hash); if (t && t.on && t.on.length && changes.trigger) changes.trigger(a.hash, null); }
    if (id === "remember") { if (rememberOf(a)) setRemember(a, null); return; }
    const v = tuneOf(a.hash), keys = KEYS[id].filter((k) => v[k] !== undefined);
    if (keys.length) tune(a.hash, Object.fromEntries(keys.map((k) => [k, null])), "Reset settings");
    if (id === "behaviour" && changes.railOf && changes.railOf(a.hash) && changes.rail) changes.rail(a.hash, null);
  };
  // used: only the settings this piece has set (Play's count of what the level uses), not every one offered
  function untestedIn(a, id, { used = false } = {}) {
    const s = spec(a), out = [], tv = tuneOf(a.hash) || {};
    const set = (k) => !used || tv[k] !== undefined, optSet = (o) => !used || (!!tv.options && tv.options[o.id] !== undefined);
    if (used && id === "behaviour" && !changedIn(a, "behaviour")) return out;
    if (id === "options") for (const o of s.options) if (!proven(o) && optSet(o)) out.push({ what: `Option: ${o.label || o.id}`, why: o.note || WHY });
    const bh = s.settings.behaviour || {}, st = s.settings.stats || {};
    if (id === "behaviour") for (const k of ["guard", "patrol"]) { const b = bh[k]; if (ok(b) && !proven(b)) out.push({ what: `Behaviour: ${MODES[k].label}`, why: b.note || WHY }); }
    if (id === "behaviour" && ok(bh.guard) && ok(bh.guard.range) && !proven(bh.guard.range)) out.push({ what: "Notice range", why: WHY });
    if (id === "appears") {
      const m = appearsOf(a), near = nearSpec(s), tc = changes.triggerCard;
      if (m === "when" && tc && tc.untestedOf) out.push(...tc.untestedOf(a));
      else if (m === "when" && !proven(s.settings.appears)) out.push({ what: "Appears by Logic", why: (s.settings.appears && s.settings.appears.note) || WHY });
      if (m === "near" && ok(near) && !proven(near) && !BROKEN.has("near")) out.push({ what: `Within ${tuneOf(a.hash).near} m`, why: near.how || "untested" });
    }
    for (const [k, label] of id === "stats" ? STATS : id === "size" ? [SIZE] : []) { const x = st[k]; if (ok(x) && !proven(x) && !BROKEN.has(k) && set(k)) out.push({ what: `${x.label || label}`, why: x.note || WHY }); }
    // (a colour is experimental once one is picked: a recoloured enemy is a copy of it with a copied model)
    const col = s.settings.colour;
    // (Comes back on a game enemy: the game's own come-back version of it, not seen in the game yet)
    if (id === "remember" && rememberOf(a) === "back" && !added(a)) { const r = rememberSpec(a), v = r && Array.isArray(r.values) ? r.values.find((x) => x.value === "back") : null; if (!proven(v)) out.push({ what: "Comes back", why: (r && r.gameActor) ? `untested` : "the game's own rule" }); }
    // (Stays gone: a saved flag, built, not seen in the game yet: to be tried in an encounter test)
    if (id === "remember" && rememberOf(a) === "done") { const r = rememberSpec(a), v = r && Array.isArray(r.values) ? r.values.find((x) => x.value === "done") : null; if (!proven(v)) out.push({ what: "Stays gone", why: (v && v.how) || "untested" }); }
    if (id === "colour" && ok(col) && !proven(col) && tuneOf(a.hash).colour) out.push({ what: "Colour", why: col.how || "untested" });
    return out;
  }
  // (an enemy: Appears, Stats, When Link comes back; Path where it walks rails; another piece: the tabs it has. What
  // doesn't work in the game yet (BROKEN: Speed, Size) or can't be had (Colour) shows only where one is set already,
  // with its Reset: not worth offering otherwise, in the adopted design)
  const statsOf = (a) => spec(a).settings.stats || {};
  const offered = (a, k) => !BROKEN.has(k) || tuneOf(a.hash)[k] !== undefined;
  const rails = (a) => { const b = spec(a).settings.behaviour; return !!(b && ok(b.patrol)); };
  const has = {
    options: (a) => spec(a).options.length > 0,
    behaviour: (a) => rails(a) || (!isEnemy(a) && !!spec(a).settings.behaviour) || tuneOf(a.hash).behaviour !== undefined || tuneOf(a.hash).range !== undefined || !!(changes.railOf && changes.railOf(a.hash)),
    appears: (a) => isEnemy(a) || !!spec(a).settings.appears || !!(changes.triggerCard && changes.triggerCard.backend && changes.triggerCard.backend.thenOf(a) === "enemy_appear"),
    stats: (a) => isEnemy(a) || STATS.some(([k]) => statsOf(a)[k]),
    size: (a) => (isEnemy(a) || !!statsOf(a)[SIZE[0]]) && offered(a, SIZE[0]),
    colour: (a) => ok(spec(a).settings.colour) || !!tuneOf(a.hash).colour,
    remember: (a) => isEnemy(a) && !!rememberSpec(a),
  };
  const RENDER = { options: renderOptions, behaviour: renderBehaviour, appears: renderAppears, stats: renderStats, size: renderSize, remember: renderRemember, colour: renderColour };
  const LABEL = { options: "Options", behaviour: "Path", appears: "Appears", stats: "Stats", size: "Size", remember: "On return", colour: "Colour" };
  // (the same order on every enemy: Appears; Stats, When Link comes back, Drops (piecemenu.js, 40), Size; Path; then
  // Options and Colour on Basics)
  const ORDER = { appears: 10, stats: 30, remember: 32, size: 50, options: 60, colour: 65, behaviour: 70 };
  const offs = [];
  if (properties) for (const id of TABS) offs.push(properties.addSection({ id, label: LABEL[id], order: ORDER[id], when: has[id],
    render: (host, a, ctx) => RENDER[id](host, a, ctx), untested: (a, o) => untestedIn(a, id, o),
    // (the folded section's one line, props.js: Appears says how; the others are read from what they draw)
    summary: id === "appears" ? (a) => { const m = appearsOf(a); return m === "near" ? `Within ${Number(tuneOf(a.hash).near)} m` : m === "when" ? "From Logic" : "Always there"; }
      : id === "remember" ? (a) => { const r = rememberSpec(a), on = rememberOn(a); if (!ok(r) || !Array.isArray(r.values) || !r.values.length) return ""; if (!on) return "The game's own rule";
        const v = r.values.find((x) => x.value === on); return STAYS[on] || (v && v.label) || String(on); } : null,
    changed: id === "appears" ? (a) => appearsOf(a) !== "always" : (a) => changedIn(a, id), reset: (a) => resetIn(a, id) }));

  // open(hash, tab?): the Properties window on that piece, on its first settings tab (or the one asked)
  function open(x, tab = null) {
    const a = obj(x);
    if (!a || !hasSettings(editor, changes, a) || !properties) return false;
    const first = tab || TABS.find((id) => has[id](a));
    properties.open(x, { tab: first });
    return true;
  }
  // (the card's section on the page shown: Appears, or one on Combat & memory or Path; Basics stays General's; props.js pages)
  const shownTab = () => {
    const w = properties && properties.isOpen && properties.window, p = w && w.body.querySelector(".oe-props-pane");
    if (!p) return null;
    if (p.dataset.tab === "basics") return "general";
    const part = [...p.querySelectorAll("[data-part]")].map((x) => x.dataset.part).find((id) => TABS.includes(id));
    return part || p.dataset.tab;
  };
  return {
    open, specOf: (a) => specOf(editor, changes, a),
    close: () => { if (properties && properties.isOpen && TABS.includes(shownTab())) { properties.close(); return true; } return false; },
    render: () => { if (properties) properties.rerender(); },
    get piece() { return properties && TABS.includes(shownTab()) ? properties.piece : null; },
    get card() { return properties && TABS.includes(shownTab()) ? properties.window.el : null; },
    dispose() { for (const o of offs) { try { o(); } catch (e) { /* */ } } if (changes.patrols) delete changes.patrols; },
  };
}

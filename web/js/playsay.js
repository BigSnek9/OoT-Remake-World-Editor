// What Play says when it can't build the level yet (a design decision, 2026-11-13, after "Can't play yet: Skulltula:
// Can't do that: it already waits for something else. Undo this change, or take it off the list of changes. (1 more to
// fix)": the words made no sense, nor did the bare undo).
//   - never "list of changes", "this change" or "waits for": the server's words with those faults are said again here;
//   - a piece set up two ways (the server's `trigger-clash` with both sides in `clash`, or an older "already waits" with only
//     the change it refused) names the piece and both settings in plain words, and gives a button per side that
//     says what it keeps: "The Stalfos has two 'appears when' settings: Link comes near, and the Skulltula is defeated."
//     [Keep comes near] [Keep the wire];
//   - the bare "Undo" is a named action: "Remove the wire to the Stalfos", "Remove the Keese you added", "Put the Pot back".
// No imports: tests.html loads it as it is. play.js adds Show me and the toast.
//   blockedSay(problem, {ch, editor, more}) → {text, actions: [{label, run() → what to say after}], show?: the piece to
//     show (a clash: the piece set up two ways)}
//   reword(text) → text;  undoLabel(change, nameOf) → label
const cap = (s) => String(s).replace(/^./, (c) => c.toUpperCase());

// the server's lines with the same faults (oot/friendly.py; asked to reword them there too)
const REWORD = [
  [/\s*Undo this change, or take it off the list of changes\.?/gi, ""],
  [/\s*Fix it or Undo it before you play\.?/gi, " Fix it before you play."],
  [/\bit already waits for something else\b/gi, "something else already sets it off"],
  [/\balready waits for\b/gi, "is already set off by"],
  [/\bwaits for\b/gi, "reacts to"],
  [/\btwo changes got the same number\b/gi, "two objects got the same number"],
  [/\bthe change doesn't change anything\b/gi, "that does nothing"],
  [/\bSomething about this change doesn't fit\b/gi, "Something here doesn't fit"],
  [/\b(the|this) change needs\b/gi, "this needs"],
  [/\bthis change\b/gi, "that edit"],
  [/\b(on|from|off) the list of changes\b/gi, "from your edits"],
  [/\bthe list of changes\b/gi, "your edits"],
  [/(^|: )Can't do that: (\w)/g, (m, a, c) => a + c.toUpperCase()],   // ("Skulltula: Can't do that: it …" → "Skulltula: It …")
];
export function reword(text) {
  let s = String(text || "");
  for (const [re, to] of REWORD) s = s.replace(re, to);
  return s.replace(/\s{2,}/g, " ").trim();
}

// the change's piece, as a store hash
const pieceOf = (c) => (c.op === "add" ? "@" + c.id : c.hash || (c.then && c.then.target) || c.chest || c.gate || null);
// a named action for taking back one change (nameOf(store hash) → "the Stalfos" or null)
export function undoLabel(c, nameOf = () => null) {
  if (!c) return null;
  const n = nameOf(pieceOf(c)) || "the object", s = `${n}'s`;
  switch (c.op) {
    case "trigger": return `Remove the Logic link to ${n}`;
    case "condition": return `Remove the switch link to ${n}`;
    case "add": return `Remove ${n} you added`;
    case "delete": return `Bring back ${n}`;
    case "move": return `Put ${n} back`;
    case "set": return `Put ${s} setting back`;
    case "tune": return `Reset ${s} settings`;
    case "text": return `Put ${s} words back`;
    case "rail": return `Remove ${s} path`;
    case "lock": return `Unlock ${n}`;
    case "link": return `Remove ${s} link`;
    case "unlink": return `Link ${n} again`;
    default: return "Take back that edit";
  }
}

export function blockedSay(p, { ch = null, editor = null, more = 0 } = {}) {
  const tail = more > 0 ? ` (${more} more to fix)` : "";
  const list = (ch && ch.store && Array.isArray(ch.store.changes)) ? ch.store.changes : [];
  const byId = (id) => (id === undefined || id === null ? null : list.find((x) => String(x.id) === String(id)) || null);
  const scene = (x) => (x && ch && ch.sceneHash ? ch.sceneHash(x) : x);
  const backend = ch && ch.triggerCard && ch.triggerCard.backend;
  const has = (x) => !!(x && editor && editor.objects && editor.objects.get(x));
  const nameOf = (x) => { const sh = scene(x); return has(sh) && backend && backend.the ? backend.the(sh) : null; };
  const named = (p && p.piece && p.piece.name) ? `the ${p.piece.name}` : null;
  const revert = (c, label) => () => { ch.revert(c.id, label); return `Done: ${label.replace(/^./, (x) => x.toLowerCase())}.`; };

  // ---- a piece set up two ways ----------------------------------------------------------------------------------------
  const cl = clashOf(p, { byId, scene, ch, backend });
  if (cl) {
    const t = cl.target, The = cap(nameOf(t) || named || "This object"), verb = (backend && has(scene(t)) && backend.verbOf) ? backend.verbOf(scene(t)) : "reacts";
    const words = cl.sides.map((s) => sideWords(s, { scene, backend, has, t }));
    const text = `${The} has two '${verb} when' settings: ${words.join(", and ")}. Keep one.`;
    const actions = [];
    cl.sides.forEach((keep, i) => {
      const others = cl.sides.filter((_, j) => j !== i);
      const label = `Keep ${short(keep, cl.sides)}`;
      actions.push({ label, run: () => {
        ch.gesture ? ch.gesture(label, () => others.forEach((o) => drop(o, ch, t))) : others.forEach((o) => drop(o, ch, t));
        return `Kept ${words[i]}.`;
      } });
    });
    return { text: `Can't play yet: ${text}${tail}`, actions, show: has(scene(t)) ? scene(t) : null };
  }

  // ---- anything else: the server's words, reworded, and the named action -------------------------------------------------
  const text = `Can't play yet: ${reword(p && p.message ? p.message : "")}${tail}`;
  const c = p ? byId(p.undo) : null, actions = [];
  if (c && ch && typeof ch.revert === "function") { const label = undoLabel(c, nameOf); actions.push({ label, run: revert(c, label) }); }
  return { text, actions };
}

// both sides of a clash: the server's `clash` [{change, when, on, sentence}], or the one refused change and what else the
// same piece reacts to (an older build: "already waits")
function clashOf(p, { byId, scene, ch, backend }) {
  if (!p || !ch) return null;
  const target = (c) => (!c ? null : c.op === "trigger" ? c.then && c.then.target : c.op === "condition" ? (c.chest !== undefined ? c.chest : c.gate) : c.hash || null);
  if (Array.isArray(p.clash) && p.clash.length >= 2) {
    const sides = p.clash.map((s) => ({ ...s, c: byId(s.change) }));
    const t = sides.map((s) => target(s.c)).find(Boolean) || null;
    if (t && sides.every((s) => s.c)) return { target: t, sides };
  }
  const why = `${p.detail || ""} ${p.why || ""} ${p.message || ""}`;
  if (p.code !== "trigger-clash" && !/already (waits|set up)/i.test(why)) return null;
  const c = byId(p.undo), t = target(c);
  if (!c || !t) return null;
  const all = ch.store.changes.filter((x) => x !== c && x.set === c.set && target(x) === t &&
    (x.op === "trigger" || x.op === "condition" || x.op === "lock" || (x.op === "tune" && x.values && x.values.near !== undefined && x.values.near !== null)));
  if (!all.length) return null;
  const side = (x) => ({ change: x.id, when: x.op === "tune" ? "near" : x.when ? x.when.kind : null, c: x });
  return { target: t, sides: [...all.map(side), side(c)] };
}
function sideWords(s, { scene, backend, has, t }) {
  const c = s.c;
  if (c.op === "tune" || s.when === "near") return "Link comes near";
  if (c.op === "lock") return "it is locked";
  if (c.op === "trigger" && backend && has(scene(t))) {
    const now = backend.get(scene(t));
    if (now && now.on.length && JSON.stringify(now.on) === JSON.stringify(c.when.on.map(scene))) return backend.whenWords(scene(t));
  }
  const sen = String(s.sentence || "").replace(/^When /, "").replace(/,.*$/, "").replace(/\.$/, "");
  return sen || "a Logic link";
}
function short(s, all) {
  const c = s.c;
  if (c.op === "tune" || s.when === "near") return "comes near";
  if (c.op === "lock") return "the lock";
  const kind = c.op === "condition" ? "the switch link" : "the Logic link";
  return all.filter((x) => x.c.op === c.op).length > 1 ? `${kind} (${all.indexOf(s) + 1})` : kind;
}
// take one side away: an enemy's "comes near" only (its other settings stay), else the whole change
function drop(s, ch, t) {
  const c = s.c;
  if (c.op === "tune") { ch.tune(ch.sceneHash ? ch.sceneHash(t) : t, { near: null }, { label: "Appears when something happens" }); return; }
  ch.revert(c.id);
}

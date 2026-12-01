// The trigger checks at Play (MAKER 36), run in the browser before
// the level goes to the game:
//   - refuse a slot that can never happen: ALL of its pieces are needed and one was deleted, or is an enemy that never
//     appears (its own Appear can never happen: a deleted piece, or two enemies each appearing when the other is
//     defeated); ANY of them with none that can. The editor hides a deleted piece's wire, so nothing else would say it.
//   - gently note an empty chest (Contents: Nothing) or a sign with no words; the level still goes to the game.
//   - gently note a fire wall set to start off that nothing turns on (it never burns: the milestone's rework, its Trigger
//     Box deleted, left the Starts: Off its wire had set), with "Start it lit".
// Only the area open now (editor.objects); the server's own checks at /api/play still run after these.
//   playCheck({editor, changes, backend, signInfo?}) → Promise {blocks: [Problem], notes: [Problem]}
//   Problem: {message, hash (the piece Show me picks), fix?: {label, run() → what to say after}}
const ACTOR = "Drop__DropActor";
const APPEAR = new Set(["enemy_appear", "chest_appear"]);
const cap = (s) => String(s).replace(/^./, (c) => c.toUpperCase());
// (the scene's pieces: state.js `objects` has all(); a plain Map in a test)
const allOf = (editor) => (typeof editor.objects.all === "function" ? editor.objects.all() : [...editor.objects.values()]);

export async function playCheck({ editor, changes, backend, signInfo = null }) {
  const out = { blocks: [], notes: [] };
  if (!editor || !editor.objects || !backend || !backend.slotsOf || !backend.wiresInto) return out;
  const obj = (x) => editor.objects.get(x) || null;
  const gone = (x) => !obj(x) || !!(changes && changes.isDeleted && (() => { try { return changes.isDeleted(x); } catch (e) { return false; } })());
  const name = (x) => (backend.numbered && backend.numbered(x)) || (backend.the ? backend.the(x) : `the ${x}`);
  // every slot with wires: its raw wires (a deleted piece's included) and its join, as slotNow reads it
  const slots = [];
  for (const a of allOf(editor)) { const hash = a.hash;
    if (!backend.thenOf || !backend.thenOf(a)) continue;
    for (const s of backend.slotsOf(a)) {
      const ws = backend.wiresInto(hash).filter((w) => w.then === s.then && w.on && w.on.length);
      if (!ws.length) continue;
      const set_ = ws.find((w) => w.needs);
      const needs = set_ ? set_.needs : ws.length === 1 ? ws[0].whenNeeds || "all" : s.slot === "off" && ws.every((w) => w.when === "enemies") ? "all" : "any";
      const near = APPEAR.has(s.then) && changes.tuneOf ? (changes.tuneOf(hash) || {}).near : undefined;
      slots.push({ hash, s, ws, needs, near: near !== undefined && near !== null });
    }
  }
  // which pieces can appear: the least fixed point (a piece behind an Appear slot appears once that slot can happen)
  const gated = new Map(slots.filter((x) => APPEAR.has(x.s.then)).map((x) => [x.hash, x]));
  const appears = new Map([...gated.keys()].map((h) => [h, false]));
  const can = (x) => !gone(x) && (!gated.has(x) || appears.get(x));
  const wireOk = (w) => (w.whenNeeds === "any" ? w.on.some(can) : w.on.every(can));
  const slotOk = (x) => (x.near && x.needs !== "all") || (x.needs === "all" ? x.ws.every(wireOk) : x.ws.some(wireOk));
  for (let more = true; more;) {
    more = false;
    for (const [h, x] of gated) if (!appears.get(h) && slotOk(x)) { appears.set(h, true); more = true; }
  }
  for (const x of slots) {
    if (slotOk(x)) continue;
    const srcs = [...new Set(x.ws.flatMap((w) => w.on))];
    const dead = srcs.filter(gone), never = srcs.filter((h) => !gone(h) && !can(h));
    const say = backend.thenSay ? backend.thenSay(x.s.then) : "changes", base = say.replace(/^\w+/, (w) => (w === "goes" ? "go" : w.replace(/s$/, "")));
    const sent = backend.slotSentence ? backend.slotSentence(x.hash, x.s) : "", S = sent ? `${cap(name(x.hash))} ${sent.replace(/^./, (c) => c.toLowerCase())}` : "";
    const lost = dead.length > 1 ? `${dead.length} deleted objects` : "a deleted object";
    const cycle = never.length > 0 && gated.has(never[0]) && gated.get(never[0]).ws.some((w) => w.on.includes(x.hash));
    const message = dead.length && !S ? `${cap(name(x.hash))} is connected only to deleted objects.`
      : dead.length ? `${S}, but it needs ${lost}.`
      : `${S || cap(name(x.hash)) + " " + say}, but ${name(never[0])} never appears${cycle ? ` (each one needs the other first)` : ""}.`;
    const p = { message, hash: dead.length ? x.hash : never[0] || x.hash };
    if (dead.length && changes.unwire) {
      const target = x.hash;
      p.fix = { label: dead.length > 1 ? "Remove connections" : "Remove connection", run: () => {
        const run = () => { for (const d of dead) changes.unwire(target, d); return true; };
        if (changes.gesture) changes.gesture("Remove connection", run); else run();
        return `The deleted ${dead.length > 1 ? "objects' connections are" : "object's connection is"} off ${name(target)}.`;
      } };
    }
    out.blocks.push(p);
  }
  // gentle notes: a chest of ours (or one given Nothing) that's empty; a sign of ours with no words
  const dyn = (a) => (a && ((a.raw && a.raw.Dynamic) || a.dynamic)) || {};
  const edited = (h) => !!(changes.store && Array.isArray(changes.store.changes) && changes.store.changes.some((c) => c.op === "set" && c.hash === h && c.key === ACTOR));
  const types = new Map();
  for (const a of allOf(editor)) { const hash = a.hash;
    if (backend.thenOf && backend.slotsOf && backend.slotsOf(a).some((s) => s.then === "firewall_on") && changes.tuneOf
      && ((changes.tuneOf(hash) || {}).options || {}).starts === "off" && !backend.wiresInto(hash).some((w) => w.then === "firewall_on" && (w.on || []).some((o) => !gone(o)))) {
      const n = { message: `${cap(name(hash))} never turns on.`, hash };
      if (changes.tune) n.fix = { label: "Start it lit", run: () => { changes.tune(hash, { options: { starts: null } }, { label: "Starts: On" }); return `${cap(name(hash))} burns from the start now.`; } };
      out.notes.push(n);
    }
  }
  for (const a of allOf(editor)) { const hash = a.hash;
    const ours = !!a.added || String(hash).startsWith("@");
    if (/TBox/i.test(a.type || "") && dyn(a)[ACTOR] === "" && (ours || edited(a.storeHash || hash) || edited(hash)))
      out.notes.push({ message: `${cap(name(hash))} is empty.`, hash });
    else if (ours && signInfo && a.type) {
      if (!types.has(a.type)) types.set(a.type, Promise.resolve(signInfo(a.type)).then((r) => !!r, () => false));
      if (!(await types.get(a.type))) continue;
      const t = changes.textOf ? changes.textOf(hash) : null;
      if (!t || !String(t).trim()) out.notes.push({ message: `${cap(name(hash))} has no words yet.`, hash, sign: true });
    }
  }
  return out;
}

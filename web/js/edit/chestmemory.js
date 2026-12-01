// "On return" on a chest (MAKER 36: the milestone needs a chest that stays open).
// The server's oot/chestmem.py: a chest you added stays opened when its `add` carries "remember": "done" and the build can
// give it the memory of a spare game chest of the same area (one of the area's own chests the level removes). Without a
// spare it refills, every visit. POST /api/memory {doc} says, per area, which chests got a spare ({sets: {"<Area>/<Set>":
// {spare, wanting, willRefill, given: {changeId: hash}, message}}, limits}).
//   Properties, a "On return" tab on a chest: Stays opened / Refills (changes.addStays), what the area has
//   ("No spare chest memory in this area: this chest refills when you come back"), the server's limits in words; Stays
//   opened is marked "not seen in the game yet". A chest from the game: one line (the game remembers it).
//   installChestMemory(editor, changes, {properties, api}) → {isChest, check(hash) → Promise {spare: bool|null, say,
//   limits}, clear() (forget the answers: one per document and chest), dispose()}
import { h } from "./dom.js";

const UNTESTED = "Untested";
const NONE = "No spare chest memory here: it refills.";
// (server change b0242f9: the hash the editor pins on an add is only a placeholder, so a chest asking to stay opened gets a spare
// while one is free; it misses out only when the level's other chests took them all)
const TAKEN = "Spare chest memories all used: it refills.";
export const isChest = (a) => !!a && /^Obj_TBox_/.test(String(a.type || "")) && !/Pedestal/i.test(String(a.type || ""));

export function installChestMemory(editor, changes, { properties = changes.properties || null, api = null } = {}) {
  const apiOf = () => api || editor.api;   // (read when asked: a test stands in for it)
  const offs = [];
  const storeHash = (x) => String(changes.storeHash ? changes.storeHash(x) : x);
  const ours = (a) => storeHash(a.hash).startsWith("@");
  const ro = () => !!changes.readOnly;
  const cache = new Map();   // (the document's content + the chest -> Promise of the answer)
  // what the area can give this chest: the document as it is, this chest asking to stay opened
  function check(hash) {
    const id = storeHash(hash).replace(/^@/, "");
    const doc = changes.doc ? changes.doc() : null;
    if (!doc || !Array.isArray(doc.changes) || !apiOf() || !apiOf().post) return Promise.resolve({ spare: null, say: "", limits: "" });
    const key = `${id}|${JSON.stringify(doc.changes)}`;
    if (!cache.has(key)) {
      if (cache.size > 20) cache.clear();
      const ask = { ...doc, changes: doc.changes.map((c) => (c.op === "add" && String(c.id) === id ? { ...c, remember: "done" } : c)) };
      cache.set(key, apiOf().post("/api/memory", { doc: ask }).then((r) => {
        const sets = (r && r.sets) || {}, mine = Object.values(sets).find((s) => s && s.given && Object.prototype.hasOwnProperty.call(s.given, id));
        // (how many spares the area has: the server sends them as a list of hashes)
        const count = (s) => (!s ? 0 : Array.isArray(s.spare) ? s.spare.length : Number(s.spare) || 0);
        const spares = Math.max(0, ...Object.values(sets).map(count));
        return { spare: !!mine, spares, say: mine ? "" : NONE, limits: (r && r.limits) || "", message: mine ? mine.message || "" : "" };
      }, () => { cache.delete(key); return { spare: null, say: "Can't check chest memory yet.", limits: "" }; }));
    }
    return cache.get(key);
  }
  const choice = (on, value, title, text, run, { untested = false, blocked = null } = {}) =>
    h("button.z-choice", { type: "button", class: on ? "on" : null, "data-value": value, "aria-pressed": String(on), disabled: ro() || !!blocked, title: blocked || null,
      onclick: () => { if (!on) run(); } },
      h("span.z-radio"), h("span", h("b", title, untested ? h("span.z-mark", { title: UNTESTED, "aria-label": UNTESTED }) : null), h("small", blocked || text)));
  function set(a, on, ctx) {
    if (ro()) { if (ctx && ctx.toast) ctx.toast(`Read only: ${changes.readOnly}`, "warn"); return; }
    try { changes.addStays(a.hash, on); } catch (e) { if (ctx && ctx.toast) ctx.toast(e.message, "warn"); }
    if (ctx && ctx.rerender) ctx.rerender();
  }
  function render(host, a, ctx = {}) {
    host.append(h("h3.oe-props-h", "On return"), h("p.oe-props-lead", "After Link leaves and comes back."));
    if (!ours(a)) { host.append(h("div.z-field-say", { "data-k": "memory-game" }, "A game chest stays opened.")); return; }
    const on = !!(changes.addStaysOf && changes.addStaysOf(a.hash));
    const box = h("div.z-choices", { "data-setting": "memory" });
    const say = h("div.z-field-say", { "data-k": "memory-say" }, "Checking chest memory…");
    const limits = h("div.z-field-say.oe-mem-limits", { "data-k": "memory-limits" });
    const draw = (spare, spares = 0) => {
      box.replaceChildren(
        choice(on, "done", "Stays opened", "Stays open once opened.", () => set(a, true, ctx),
          { untested: true, blocked: spare === false && !on ? (spares > 0 ? TAKEN : NONE) : null }),
        choice(!on, "refill", "Refills", "Full again each visit.", () => set(a, false, ctx)));
    };
    draw(null);
    host.append(box, say, limits);
    check(a.hash).then((r) => {
      if (!say.isConnected && !host.isConnected) return;
      draw(r.spare, r.spares);
      say.textContent = r.spare === true
        ? `A spare chest memory is free.`
        : r.spare === false && r.spares > 0 ? `${TAKEN} Free one: delete a game chest.`
        : r.spare === false ? `${NONE} Free one: delete a game chest.` : r.say;
      say.dataset.spare = String(r.spare);
      limits.textContent = r.limits || "";
    });
  }
  if (properties) offs.push(properties.addSection({ id: "memory", label: "On return", order: 61, when: (a) => isChest(a), render,
    untested: (a) => (ours(a) && changes.addStaysOf && changes.addStaysOf(a.hash) ? [{ what: "Stays opened", why: "untested" }] : []),
    changed: (a) => ours(a) && !!(changes.addStaysOf && changes.addStaysOf(a.hash)),
    reset: (a) => { if (ours(a)) changes.addStays(a.hash, false); } }));
  return { isChest, check, clear: () => cache.clear(), dispose() { for (const o of offs) { try { o(); } catch (e) { /* ignore */ } } } };
}

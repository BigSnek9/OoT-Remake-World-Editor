// THE WARP CORRIDOR AND THE WARP DOOR (a design decision, 2026-12-01: any two doors joined through a small room out of the way, so walking through one
// door seems to lead, by magic, out of the other).
//   Warp Corridor   the kit's `warp_corridor`: a sealed room in the Water Temple's Dark Link style, walls and no ceiling, the sky dome over it. Its anchor
//                   is a Safe Box the size of its floor (Link never voids out in it, oot/bounds.py); two ENDS, A and B, each a Trigger Box (fires every
//                   time) by its doorway and a Teleport Spot 3 m further in, facing along the corridor.
//   Warp Door       the kit's `warp_door`: a Trigger Box (fires every time) to stand in a doorway, and its Teleport Spot 3 m in front of it.
// A Warp Door is paired with one corridor end: two ordinary Teleport Link wires, the door's box onto the end's spot and the end's box onto the door's
// spot. Each spot stands 3 m from its own box's middle: Link never lands inside a warp box (landing inside one sets it off: the game's own rule).
// The build sees only what it already builds: Trigger Boxes, Teleport Spots, a Safe Box, the "every time" setting and Teleport Link wires.
//
// The marks (`editor.warp`, changes.js warpOf; the build never reads them): every member of a corridor carries the corridor's number ("W" + n, one
// past the highest in the whole level) with its part and end; a Warp Door's box and spot carry the number and end they lead to while paired. The
// four wires are only ever written from the marks, by rewire(id).
//   installWarps(editor, changes, {properties}) → {fill(anchor, piece), copy(spec, o), pair(door, id, end), unpair(door), endsIn(), doorsIn(),
//     rewire(id), nextId(), dispose}
// One undo step for each: placing, a copy, a pairing, an unpairing. Deleting a corridor clears its doors' marks in its own step (changes.js revert).
// Not seen in the game yet.
import { h } from "./dom.js";
import { shownName } from "./labels.js";
import { cubeScaleOf, warpMarkOf } from "../logicbox.js";

const END = { 1: "A", 2: "B" };
const FIRES = { options: { fires: "every" } };
const idNum = (id) => { const m = /^W(\d+)$/.exec(String(id || "")); return m ? Number(m[1]) : 0; };
const clone = (v) => JSON.parse(JSON.stringify(v));

export function installWarps(editor, changes, { properties = null } = {}) {
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : undefined);
  const st = () => changes.store;
  const setKey = () => (editor.state.area && editor.state.set ? `${editor.state.area}/${editor.state.set}` : null);
  const sceneOf = (sh) => (changes.sceneHash ? changes.sceneHash(sh) : sh);
  const storeOf = (h) => (changes.storeHash ? changes.storeHash(h) : h);
  const addOf = (h) => st()._addOf(storeOf(h)) || null;
  const markOf = (c) => (c && c.editor ? warpMarkOf({ warp: c.editor.warp }) : null);
  const kitPiece = (id) => { try { return changes.kitPieceOf ? changes.kitPieceOf(id) || null : null; } catch (e) { return null; } };
  const refuse = () => { if (!changes.readOnly) return false; toast(`Read only: ${changes.readOnly}`, "warn"); return true; };

  // ---- the index of this map's corridors and doors: made from the level when asked, again only after a change (never per frame) ----------------------
  // {set, corridors: Map(id -> {id, n, anchor, ends: {1: {box, spot}, 2: {box, spot}}}), doors: [{box, spot, id, end}], byEnd: Map("W1:1" -> door)}
  // (store hashes, "@id")
  function scan(set = setKey()) {
    const out = { set, corridors: new Map(), doors: [], byEnd: new Map() };
    if (!set) return out;
    const groups = new Map();      // (a group's anchor -> its warp members)
    for (const c of st().changes) {
      if (c.op !== "add" || !st()._in(c, set)) continue;
      const w = markOf(c);
      if (!w) continue;
      const g = (c.editor && c.editor.group) || "@" + c.id;
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push([c, w]);
    }
    for (const [g, list] of groups) {
      const anchor = list.find(([c]) => "@" + c.id === g);
      if (!anchor) continue;
      const [a, wa] = anchor;
      if (wa.side === "corridor" && !wa.part && wa.id && !out.corridors.has(wa.id)) {
        const C = { id: wa.id, n: idNum(wa.id), anchor: "@" + a.id, ends: { 1: { box: null, spot: null }, 2: { box: null, spot: null } } };
        for (const [c, w] of list) if ((w.part === "box" || w.part === "spot") && (w.end === 1 || w.end === 2) && !C.ends[w.end][w.part]) C.ends[w.end][w.part] = "@" + c.id;
        out.corridors.set(wa.id, C);
      } else if (wa.side === "door" && wa.part === "box") {
        const sp = list.find(([, w]) => w.side === "door" && w.part === "spot");
        const D = { box: "@" + a.id, spot: sp ? "@" + sp[0].id : null, id: wa.id || null, end: wa.end || null };
        out.doors.push(D);
        if (D.id && D.end && !out.byEnd.has(`${D.id}:${D.end}`)) out.byEnd.set(`${D.id}:${D.end}`, D);
      }
    }
    return out;
  }
  let ix = null;
  const index = () => { const s = setKey(); if (!ix || ix.set !== s) ix = scan(s); return ix; };
  const dirty = () => { ix = null; };

  // the next free number: one past the highest of the whole level, every map
  function nextId() {
    let n = 0;
    for (const c of st().changes) { const w = c.op === "add" ? markOf(c) : null; if (w && w.id) n = Math.max(n, idNum(w.id)); }
    return `W${n + 1}`;
  }
  const corridorName = (C) => (C ? (changes.labelOf && changes.labelOf(sceneOf(C.anchor))) || `Corridor ${C.n || "?"}` : "Corridor");
  const endName = (C, e) => `${corridorName(C)} · End ${END[e]}`;
  const doorName = (D) => { const a = editor.objects.get(sceneOf(D.box)); return a ? shownName(editor, changes, a) : "Warp Door"; };

  // ---- writing (store hashes; inside one batch: one snapshot, one undo step with the caller's gesture) -----------------------------------------------
  const opts = () => ({ set: setKey() });
  function mark(sh, w) { return st().setWarp(sh, w, opts()); }
  // the four wires of a corridor, from the marks alone: each end's spot is teleported onto from its door's box only, the door's spot from the end's box only
  function rewire(id) {
    const I = scan(), C = I.corridors.get(id);
    if (!C) return false;
    for (const e of [1, 2]) {
      const E = C.ends[e];
      if (!E.box || !E.spot) continue;
      const D = I.byEnd.get(`${id}:${e}`);
      st().trigger(E.spot, null, { ...opts(), then: "teleport" });
      if (!D || !D.box || !D.spot) continue;
      st().trigger(E.spot, { when: "near", on: [D.box], then: "teleport" }, opts());
      st().trigger(D.spot, null, { ...opts(), then: "teleport" });
      st().trigger(D.spot, { when: "near", on: [E.box], then: "teleport" }, opts());
    }
    return true;
  }
  // a door leads nowhere: its marks lose the number, its spot's wire goes
  function clearDoor(D) {
    mark(D.box, { side: "door", part: "box" });
    if (D.spot) { mark(D.spot, { side: "door", part: "spot" }); st().trigger(D.spot, null, { ...opts(), then: "teleport" }); }
  }
  function batch(label, fn) {
    let out;
    changes.gesture(label, () => { out = st().batch(label, fn); });
    return out;
  }

  // a placed Warp Corridor or Warp Door (snap/index.js placeHere, inside its own step): the corridor's number on every member, every warp box set to fire
  // every time. false: it could not be (the caller undoes the placing)
  function fill(anchor, piece) {
    const a = addOf(anchor), w = markOf(a);
    if (!a || !w || changes.readOnly) return false;
    try {
      st().batch("Warp", () => {
        const members = [a, ...st().partsOf(a)];
        const id = w.side === "corridor" ? nextId() : null;
        for (const c of members) {
          const m = markOf(c);
          if (!m) continue;
          if (id) mark("@" + c.id, { ...m, id });
          if (m.part === "box") st().tune("@" + c.id, FIRES, { ...opts(), label: "Warp" });
        }
      });
    } catch (e) { console.error("editor: warp", e); return false; }
    return true;
  }

  // a copy of a corridor or a Warp Door (Duplicate, Paste: index.js add): made fresh, its own number, leading nowhere. Its members as they stand to the
  // copied one now; from the kit when the copied one is gone (a cut and paste). The scene hash of the copy's anchor, or null
  function copy(spec, o = {}) {
    if (refuse()) return null;
    const src = spec.from ? addOf(spec.from) : null, sw = markOf(src);
    const side = sw ? sw.side : spec.warpPiece === "warp_door" ? "door" : "corridor";
    const piece = kitPiece(side === "door" ? "warp_door" : "warp_corridor");
    const p = spec.p || spec.translate, r = spec.r || spec.rotate || (src && changes.current(spec.from) ? changes.current(spec.from).r : [0, 0, 0]);
    if (!Array.isArray(p) || (!src && !piece)) return null;
    const marksOf = (c) => {
      const w = markOf(c), out = { ...(w ? { warp: { side: w.side, ...(w.part ? { part: w.part } : {}), ...(w.end ? { end: w.end } : {}) } } : {}) };
      if (c.floorBox === true) out.floorBox = true;
      if (c.spot === "link") out.spot = "link";
      if (c.oob) out.oob = c.oob;
      if (c.lightZone) out.lightZone = clone(c.lightZone);
      if (typeof c.solid === "boolean") out.solid = c.solid;
      if (c.ages) out.ages = c.ages;      // (the same ages as the copied one: a copy is in its map)
      return out;
    };
    let made = null;
    try { batch(`Duplicate ${piece ? piece.name : "Warp"}`, () => {
      if (src && sw) {
        const now = changes.current(spec.from), moves = changes.companionMoves(spec.from, { p, r }, now);
        made = changes.add({ type: src.type, p, r, ...(now.hasScale ? { s: now.s.slice() } : {}), dynamic: clone(src.dynamic || {}), replace_dynamic: true, group: true, ...marksOf(src) }, { ...o, alone: true });
        if (!made) throw new Error("not copied");
        for (const m of moves) {
          const c = addOf(m.hash), cur = changes.current(m.hash);
          if (!c) continue;
          const s = m.s || (cur && cur.hasScale ? cur.s.slice() : null);
          changes.add({ type: c.type, p: m.p, r: m.r, ...(s ? { s } : {}), dynamic: clone(c.dynamic || {}), replace_dynamic: true, group: made, ...marksOf(c) }, { ...o, alone: true });
        }
      } else {
        const s = cubeScaleOf(piece);
        made = changes.add({ type: piece.type, p, r, ...(s ? { s } : {}), dynamic: clone(piece.dynamic || {}), replace_dynamic: true, group: true,
          ...(piece.oob ? { oob: piece.oob } : {}), ...(side === "door" ? { floorBox: true } : {}), warp: { side, ...(side === "door" ? { part: "box" } : {}) } }, { ...o, alone: true });
        if (!made) throw new Error("not copied");
        for (const q of changes.partSpecs(piece, p, r)) changes.add({ ...q, group: made }, { ...o, alone: true });
      }
      if (!fill(made, piece)) throw new Error("its warp could not be set up");
    }); } catch (e) { toast(`Not copied: ${e.message}`, "error"); return null; }
    return made;
  }

  // ---- pairing ------------------------------------------------------------------------------------------------------------------------------------------
  const doorOf = (I, h) => { const sh = storeOf(h); return I.doors.find((d) => d.box === sh || d.spot === sh) || null; };
  // a Warp Door leads to a corridor end (one undo step). The end's other door, if it had one, leads nowhere now, and says so
  function pair(door, id, end) {
    if (refuse()) return false;
    const I = scan(), D = doorOf(I, door), C = I.corridors.get(id), E = C && C.ends[end];
    if (!D || !C || !E || !E.box || !E.spot) return false;
    if (D.id === id && D.end === end) return false;
    const taken = I.byEnd.get(`${id}:${end}`) || null, old = D.id;
    batch("Warp Door leads to", () => {
      if (taken && taken !== D) clearDoor(taken);
      mark(D.box, { side: "door", part: "box", id, end });
      if (D.spot) mark(D.spot, { side: "door", part: "spot", id, end });
      if (old && old !== id) rewire(old);
      rewire(id);
    });
    if (taken && taken !== D) toast(`${endName(C, end)} led from ${doorName(taken)}: it leads from this door now, and that one leads nowhere.`, "info", { ms: 6000 });
    return true;
  }
  // a Warp Door leads nowhere (one undo step)
  function unpair(door) {
    if (refuse()) return false;
    const I = scan(), D = doorOf(I, door);
    if (!D || !D.id) return false;
    const old = D.id;
    batch("Warp Door leads nowhere", () => { clearDoor(D); rewire(old); });
    return true;
  }

  // ---- reading, for the panel and the tests (scene hashes) ----------------------------------------------------------------------------------------------
  function endsIn() {
    const I = index(), out = [];
    for (const C of [...I.corridors.values()].sort((x, y) => x.n - y.n)) for (const e of [1, 2]) {
      const E = C.ends[e], D = I.byEnd.get(`${C.id}:${e}`);
      out.push({ id: C.id, end: e, name: endName(C, e), corridor: sceneOf(C.anchor), box: E.box ? sceneOf(E.box) : null, spot: E.spot ? sceneOf(E.spot) : null, door: D ? sceneOf(D.box) : null });
    }
    return out;
  }
  const doorsIn = () => index().doors.map((D) => ({ box: sceneOf(D.box), spot: D.spot ? sceneOf(D.spot) : null, id: D.id, end: D.end, name: doorName(D) }));
  // what a selected member is: {kind: "door", door} | {kind: "end", C, end} | {kind: "corridor", C} | null
  function roleOf(a) {
    const w = warpMarkOf(a), I = index();
    if (!w) return null;
    if (w.side === "door") { const D = doorOf(I, a.hash); return D ? { kind: "door", D } : null; }
    const C = w.id ? I.corridors.get(w.id) : null;
    if (!C) return null;
    if (!w.part) return { kind: "corridor", C };
    if ((w.part === "box" || w.part === "spot") && (w.end === 1 || w.end === 2)) return { kind: "end", C, end: w.end };
    return { kind: "corridor", C };
  }

  // ---- Properties: one Warp section ---------------------------------------------------------------------------------------------------------------------
  const go = (sh) => { const x = sceneOf(sh); if (!editor.objects.get(x)) return; editor.select([x]); if (editor.frame) editor.frame(x); };
  // a row: its name, a list that clips its long names (the whole name on hover), a Show button
  function row(key, name, options, value, onPick, show, ro) {
    const sel = h("select.z-input.wp-select", { "data-k": key, "aria-label": name, disabled: ro || null },
      options.map((x) => h("option", { value: x.value, selected: x.value === value || null, title: x.text }, x.text)));
    const cur = () => (options.find((x) => x.value === sel.value) || options[0] || { text: "" }).text;
    sel.title = cur();
    sel.addEventListener("change", () => { sel.title = cur(); onPick(sel.value); });
    return h("div.z-field.wp-row", { "data-k": `${key}-row` },
      h("div.z-field-top", h("span.z-field-name", name)),
      h("div.wp-pick", sel, h("button.z-btn.wp-show", { type: "button", "data-k": `${key}-show`, disabled: show ? null : true, title: show ? "Select it" : "Nothing to show", onclick: () => { if (show) go(show); } }, "Show")));
  }
  const say = (key, head, hint) => h("div.z-empty.wp-none", { "data-k": key }, h("b", head), h("span", hint));
  // a corridor end's row: this map's Warp Doors that lead nowhere, and the one that leads here
  function endRow(host, C, e, ro, name = "Leads to") {
    const I = index(), now = I.byEnd.get(`${C.id}:${e}`) || null;
    const doors = I.doors.filter((D) => D.spot && (!D.id || D === now));
    if (!doors.length) {
      const any = I.doors.some((D) => D.spot);
      host.append(h("div.z-field-top", h("span.z-field-name", name)), any
        ? say(`warp-end-${END[e]}-none`, "No free door", "Every Warp Door here leads to another end. Place one more by a door.")
        : say(`warp-end-${END[e]}-none`, "No Warp Door here", "Place a Warp Door by a door first."));
      return;
    }
    const options = [{ value: "", text: "Nowhere" }, ...doors.map((D) => ({ value: D.box, text: doorName(D) }))];
    host.append(row(`warp-end-${END[e]}`, name, options, now ? now.box : "", (v) => { if (v) pair(v, C.id, e); else if (now) unpair(now.box); }, now ? now.box : null, ro));
  }
  function render(host, a, ctx) {
    const R = roleOf(a), ro = !!(ctx && ctx.readOnly) || !!changes.readOnly;
    host.append(h("h3.oe-props-h", "Warp"));
    if (!R) { host.append(h("p.oe-props-lead", "This part has lost its corridor.")); return; }
    if (R.kind === "door") {
      const D = R.D, ends = endsIn();
      host.append(h("p.oe-props-lead", "Walking in here leads to a corridor end; that end leads back here."));
      if (!ends.length) { host.append(h("div.z-field-top", h("span.z-field-name", "Leads to")), say("warp-door-none", "No corridor here", "Place a Warp Corridor first.")); return; }
      const options = [{ value: "", text: "Nowhere" }, ...ends.filter((x) => x.box && x.spot).map((x) => ({ value: `${x.id}:${x.end}`, text: x.name + (x.door && storeOf(x.door) !== D.box ? " · in use" : "") }))];
      const now = D.id && D.end ? `${D.id}:${D.end}` : "";
      const there = ends.find((x) => `${x.id}:${x.end}` === now);
      host.append(row("warp-door", "Leads to", options, now, (v) => { if (!v) { unpair(D.box); return; } const [id, e] = v.split(":"); pair(D.box, id, Number(e)); }, there ? storeOf(there.box) : null, ro));
      return;
    }
    if (R.kind === "end") {
      host.append(h("p.oe-props-lead", `End ${END[R.end]} of ${corridorName(R.C)}: walking in leads out of the Warp Door picked.`));
      endRow(host, R.C, R.end, ro);
      return;
    }
    host.append(h("p.oe-props-lead", "A room out of the way: each end leads out of its own Warp Door."));
    for (const e of [1, 2]) endRow(host, R.C, e, ro, `End ${END[e]}`);
  }
  const offs = [];
  if (properties) offs.push(properties.addSection({ id: "warp", label: "Warp", order: 7, when: (a) => !!warpMarkOf(a), render,
    summary: (a) => { const R = roleOf(a); if (!R) return ""; if (R.kind === "door") { const e = endsIn().find((x) => x.id === R.D.id && x.end === R.D.end); return e ? e.name : "Nowhere"; } return corridorName(R.C); } }));
  if (changes.on) offs.push(changes.on("changes:updated", dirty));
  if (editor.on) offs.push(editor.on("layout:loaded", dirty));

  return {
    fill, copy, pair, unpair, rewire: (id) => { if (refuse()) return false; let out = false; batch("Warp wires", () => { out = rewire(id); }); return out; },
    endsIn, doorsIn, nextId, roleOf,
    dispose() { for (const o of offs) { try { o(); } catch (e) { /* ignore */ } } },
  };
}

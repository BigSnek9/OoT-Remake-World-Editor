// Drag a wire (MAKER.md 30 C1). On one selected switch, torch, enemy, chest or Trigger Zone (a piece that can
// set something off: the trigger backend's canWire), a small round wire handle sits just above the piece. Drag it onto
// a chest, gate, platform, door or enemy: the same "When … then …" link the Properties tab's tiles make (the backend's
// wire → set → editor.changes.trigger), one undo step. While dragging, a line in the viewer's wire look (a dark band under
// dashes) runs from the handle to the mouse; over a piece that takes it, the line snaps to that piece and the tip says
// what happens ("Chest ✓ The chest appears."), over one that doesn't, why in plain words ("This gate needs a Floor
// Switch"). Esc or a drop on nothing changes nothing. A click on the handle without a drag just says what it is for.
// The viewer draws the saved wires (web/js/wires.js, from triggerOf); this file draws only the handle and the line being
// dragged, and the saved wire appears through changes:updated.
//   installWireHandle(editor, changes, {canvas, backend, pieceAt, input, busy})
//     → {handle (the element), get from, get over, get dragging, check(x), start(x, y), move(x, y), drop(x, y), cancel(),
//        place(), dispose}
import * as THREE from "three";
import { h } from "./dom.js";
import { pieceName } from "./labels.js";
import { clashOf, askClash } from "./clash.js";
import { WHEN_BROKEN, WHEN_NOT_YET } from "./triggers.js";
import { fxOf, wiEl, COLOR } from "./wireicons.js";

const LOOK = {
  lift: 0.8,     // m above the piece's point: where the viewer's wire ends (its badge)
  up: 30,        // px the handle sits above that point (clear of the badge)
  near: 26,      // px: a piece that takes the wire this near the mouse counts as under it
  color: "#9aa0a6", ok: COLOR.on, no: "#ee6b6b",
  dash: "6 5",
  drag: 12,      // px the mouse must travel before it is a wire drag (one was made by accident in testing: a click never wires)
};
const SAY = "Connect to an object";

export function installWireHandle(editor, changes, { canvas, backend, pieceAt = () => null, input = changes.input, busy = () => false } = {}) {
  const obj = (x) => editor.objects.get(x);
  const nameOf = (x) => pieceName(editor, changes, obj(x));
  const toast = (m, k = "info", o) => { try { editor.ui.toast(m, k, o); } catch (e) { /* (no toasts) */ } };
  const cam = () => editor.scene && editor.scene.three && editor.scene.three.camera;
  const pointOf = (x) => { const c = changes.current ? changes.current(x) : null, a = obj(x); return (c && c.p) || (a && a.p) || null; };
  const v = new THREE.Vector3();
  // a world point on screen (client px), or null behind the camera
  function screen(p, lift = LOOK.lift) {
    const c = cam();
    if (!c || !p || !canvas.getBoundingClientRect) return null;
    const r = canvas.getBoundingClientRect();
    v.set(p[0], p[1] + lift, p[2]).project(c);
    if (v.z > 1 || !r.width) return null;
    return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height];
  }

  const handle = h("button.oe-wirehandle", { type: "button", "aria-label": SAY, title: SAY, hidden: true },
    h("span.oe-wirehandle-dot", { "aria-hidden": "true" }));
  handle.innerHTML += '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M3 13c3-1 3.5-4 5-5.5S11 5 13 3"/><circle cx="13" cy="3" r="1.4"/><circle cx="3" cy="13" r="1.4"/></svg>';
  document.body.append(handle);
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg"), band = document.createElementNS(NS, "line"), dash = document.createElementNS(NS, "line"), end = document.createElementNS(NS, "circle");
  svg.setAttribute("class", "oe-wiredrag");
  svg.setAttribute("aria-hidden", "true");
  band.setAttribute("stroke", "rgba(8,10,14,.6)"); band.setAttribute("stroke-width", "5"); band.setAttribute("stroke-linecap", "round");
  dash.setAttribute("stroke-width", "2"); dash.setAttribute("stroke-dasharray", LOOK.dash); dash.setAttribute("stroke-linecap", "round");
  end.setAttribute("r", "5"); end.setAttribute("fill", "rgba(16,16,18,.92)"); end.setAttribute("stroke-width", "2");
  svg.append(band, dash, end);
  const tip = h("div.oe-wiretip", { role: "status" });

  // (a design decision, 2026-11-14, after a wire dragged at a gate went to the door behind it: each piece's actions are listed and a
  // trigger is added to any of them; wiring is done in the piece
  // panel, on the piece that acts. No handle is shown to drag in the view; `shown` is for this module's own tests of the drop rules.)
  let shown = false;
  let from = null;        // the selected piece the handle is on
  let drag = null;        // {from, x0, y0, x, y, over, check, targets}
  let raf = 0;

  const sel = () => (editor.selection ? editor.selection() : []);
  const mode = () => (editor.state && editor.state.mode) || "view";
  // the one selected piece the handle belongs on, or null
  function owner() {
    if (!shown || changes.readOnly || mode() !== "view" || busy()) return null;
    const s = sel();
    if (s.length !== 1) return null;
    const a = obj(s[0]);
    return a && backend.canWire(a) ? a.hash : null;
  }
  // keep the handle over its piece (a frame loop only while one is shown)
  function place() {
    raf = 0;
    const x = drag ? drag.from : owner();
    from = x;
    const at = x ? screen(pointOf(x)) : null;
    if (!at) { handle.hidden = true; return; }
    handle.hidden = false;
    handle.style.left = `${Math.round(at[0])}px`;
    handle.style.top = `${Math.round(at[1] - LOOK.up)}px`;
    handle.classList.toggle("on", !!drag);
    raf = requestAnimationFrame(place);
  }
  const kick = () => { if (!raf) raf = requestAnimationFrame(place); };

  // what a drop on piece x would do: the backend's wireCheck (null: nothing under the mouse)
  const check = (x) => (x ? backend.wireCheck(drag ? drag.from : from, x) : null);
  // the piece under the mouse: the one really under it when it takes the wire; else, of the ones that take it within
  // LOOK.near px, the nearest to the camera (a nearer piece covers a farther one: a chest in front of a gate, not a
  // Phantom Ganon 100 m away behind the walls that happens to line up); else whatever is under it
  function overAt(x, y) {
    const under = pieceAt(x, y);
    const o = under && changes.ownerOf ? changes.ownerOf(under) || under : under;
    const targets = drag ? drag.targets : [];
    if (o && targets.includes(o)) return o;
    const c = cam();
    let best = null, bd = Infinity;
    for (const t of targets) {
      const p = pointOf(t), s = screen(p, 0.4);
      if (!s || Math.hypot(s[0] - x, s[1] - y) >= LOOK.near) continue;
      const d = c ? c.position.distanceTo(v.set(p[0], p[1], p[2])) : 0;
      if (d < bd) { bd = d; best = t; }
    }
    if (best) return best;
    return o && o !== (drag && drag.from) && obj(o) ? o : null;
  }
  // the colour the wire will have: what it does (wireicons.js: turning a thing on, or taking it away)
  const colorFor = (then) => (fxOf(then).off ? COLOR.off : COLOR.on);
  function paint() {
    if (!drag) { svg.remove(); tip.remove(); return; }
    if (!svg.isConnected) document.body.append(svg);
    if (!tip.isConnected) document.body.append(tip);
    const a = screen(pointOf(drag.from)), c = drag.check;
    const snap = c && c.ok ? screen(pointOf(drag.over), 0.4) : null;
    const [bx, by] = snap || [drag.x, drag.y];
    const [ax, ay] = a ? [a[0], a[1] - LOOK.up] : [drag.x0, drag.y0];
    for (const l of [band, dash]) { l.setAttribute("x1", ax); l.setAttribute("y1", ay); l.setAttribute("x2", bx); l.setAttribute("y2", by); }
    // (two slots it fits: the one the drop will pick, likelySlot; else the first)
    const pick = c && c.ok && c.slots && c.slots.length > 1 && backend.likelySlot ? backend.likelySlot(drag.from, drag.over, c.slots) : null;
    const then = c && c.ok ? (pick ? pick.then : c.then) : null;
    const color = c && c.ok ? colorFor(then) : c && c.why ? LOOK.no : LOOK.color;
    dash.setAttribute("stroke", color);
    end.setAttribute("cx", bx); end.setAttribute("cy", by); end.setAttribute("stroke", color);
    svg.classList.toggle("ok", !!(c && c.ok));
    tip.className = `oe-wiretip on${c && c.ok ? " ok" : c && c.why ? " no" : ""}`;
    tip.textContent = "";
    if (c && c.ok) {
      // (a piece that already reacts to something: the drop asks what to do, so the tip says so)
      const cl = clashOf(editor, changes, backend, drag.over, { from: drag.from, check: c });
      const two = c.slots && c.slots.length > 1 && !pick ? c.slots.map((s) => fxOf(s.then).label).join(" or ") : null;   // (MAKER 36: a fire wall's Turn on / Turn off)
      const fx = fxOf(then);
      tip.dataset.say = two ? `${two}: drop to choose` : c.say;
      if (two) tip.append(h("b", nameOf(drag.over)), h("span", `${two}: drop to choose`));
      else {
        tip.append(wiEl(fx.icon), h("b", fx.label), h("span.oe-dot", "·"), h("span", nameOf(drag.over)));
        if (cl) tip.append(h("span.oe-wiretip-sub", "already connected: drop to choose"));
      }
    } else tip.append(c && c.why ? `${c.why}.`.replace(/\.\.$/, ".").replace(/([!?])\.$/, "$1") : "Drop it on an object");
    tip.style.left = `${Math.round(drag.x + 16)}px`;
    tip.style.top = `${Math.round(drag.y + 18)}px`;
  }

  function start(x, y) {
    const f = from || owner();
    if (!f || drag) return false;
    // (every piece the wire could go to or already goes to, for the near-the-mouse pick; others still say why when right
    // under it)
    const takes = (o) => { const c = backend.wireCheck(f, o.hash); return c.ok || !!c.already; };
    const targets = editor.objects.all().filter((o) => !o.ghost && o.hash !== f && backend.thenOf(o) && takes(o)).map((o) => o.hash);
    drag = { from: f, x0: x, y0: y, x, y, over: null, check: null, targets, moved: false };
    document.documentElement.classList.add("oe-wiring");
    paint();
    kick();
    return true;
  }
  function move(x, y) {
    if (!drag) return;
    drag.x = x; drag.y = y;
    if (Math.hypot(x - drag.x0, y - drag.y0) > LOOK.drag) drag.moved = true;
    drag.over = overAt(x, y);
    drag.check = check(drag.over);
    paint();
  }
  function end_() {
    drag = null;
    document.documentElement.classList.remove("oe-wiring");
    paint();
    kick();
  }
  // let go: over a piece that takes it, the link is made (one undo step)
  function drop(x, y) {
    if (!drag) return false;
    if (x !== undefined) move(x, y);
    const d = drag;
    end_();
    // (v1.0, a design decision, 2026-11-14: a wire dragged a long way is hard, so a Connect button waits for a click on the
    // object: a click on the handle, no drag, waits for a click on what it sets off)
    if (!d.moved) return pickTarget(d.from) ? "pick" : false;
    if (!d.over || !d.check) return false;
    return finish(d);
  }
  // the wire from d.from to d.over, as d.check allows it: made at once, or asked about (two slots, a clash); one undo step
  function finish(d) {
    if (!d.check.ok) { if (d.check.why && !d.check.already) toast(`Not wired: ${d.check.why.replace(/\.$/, "")}.`, "info", { ms: 3000 }); return false; }
    // (MAKER 36: a target with two slots it fits, a fire wall's Turn on when / Turn off when: the drop asks which, right
    // there; each choice is one undo step and joins what is in that slot already)
    const refused = (d.check.refused || []).filter((x) => x && x.slot);
    if (d.check.slots && (d.check.slots.length > 1 || refused.length)) {
      // (MAKER 36 polish: where the slot is clear, no question: a Trigger Box into a fire wall turns it on, beaten
      // enemies or a switch turn it off, open a gate, unlock a door. The toast offers the other one in one click.)
      const pick = !refused.length && backend.likelySlot ? backend.likelySlot(d.from, d.over, d.check.slots) : null;
      if (pick) {
        const r = backend.wire(d.from, d.over, pick.then);
        if (!r || !r.ok) return false;
        const other = d.check.slots.find((sl) => sl.then !== pick.then), step = changes.lastStep ? changes.lastStep() : null;
        said(d, r, other ? [{ label: `${other.label.replace(/ (when|while)$/, "")} instead`, fn: () => {
          if (changes.lastStep && changes.lastStep() !== step) { toast("Not changed: something else was done since.", "info", { ms: 4000 }); return; }
          changes.undo();
          const r2 = backend.wire(d.from, d.over, other.then);
          if (r2 && r2.ok) said(d, r2);
        } }] : []);
        return true;
      }
      const s = screen(pointOf(d.over), 0.4);
      let made = null;
      askClash(editor, changes, {
        say: `Connect ${backend.the(d.from)} to ${backend.the(d.over)}:`, to: d.over, from: d.from,
        choices: [...d.check.slots.map((sl) => ({ sl, ok: true, why: null })), ...refused.map((x) => ({ sl: x.slot, ok: false, why: x.why }))]
          .sort((p, q) => (p.sl.slot === "on" ? 0 : 1) - (q.sl.slot === "on" ? 0 : 1))
          .map(({ sl, ok, why }) => ({ k: `slot-${sl.slot}`, label: `${sl.label}…`, ok, why, run: () => { const r = backend.wire(d.from, d.over, sl.then); if (!r || !r.ok) throw new Error((r && r.why) || "not wired"); made = r; } })),
      }, { at: s ? { x: s[0], y: s[1] } : { x: d.x, y: d.y }, done: (k) => { if (k) said(d, made || d.check); } });
      return "ask";
    }
    // (the piece already reacts to something: ask right there (clash.js), not later when Play can't build it)
    const cl = clashOf(editor, changes, backend, d.over, { from: d.from, check: d.check });
    if (cl) {
      const s = screen(pointOf(d.over), 0.4);
      askClash(editor, changes, cl, { at: s ? { x: s[0], y: s[1] } : { x: d.x, y: d.y }, done: (k) => { if (k) said(d, d.check); } });
      return "ask";
    }
    const r = backend.wire(d.from, d.over);
    if (!r || !r.ok) return false;
    said(d, r);
    return true;
  }
  // (every new wire says what it does, in a sentence, with Undo: one made by accident is seen and taken back)
  function said(d, r, more = []) {
    // (what this wire made, not the target's whole story (MAKER 36 polish); and what came with it: a fire wall now
    // starting off, a slot that stays done by itself)
    const s0 = (backend.wireSay && r && r.then && backend.wireSay(d.from, d.over, r.then)) || (backend.sentence && backend.sentence(d.over)) || `${nameOf(d.from)} → ${nameOf(d.over)}: ${r.say}`;
    // (a floor plate's gate: it closes again when Link steps off, unless it stays done: said, with that one click)
    const sl = r && r.then && backend.slotFor ? backend.slotFor(editor.objects.get(d.over), r.then) : null;
    const back = sl && sl.staysDone && backend.resetsSay ? backend.resetsSay(d.over, sl) : null;
    if (back && changes.slotStays) more = [{ label: backend.keepWords(r.then), fn: () => changes.slotStays(d.over, r.then, true) }, ...more];
    const late = r && r.when === "enemies" && backend.appearsLater && backend.appearsLater(d.from) ? ` ${backend.lateSay()}` : "";
    const s = `${s0}${late}${r && r.startsOff ? " It starts off now." : ""}${r && r.startsSay ? ` ${r.startsSay}` : ""}${r && r.staysDone ? ` It ${(sl && backend.staysLabel ? backend.staysLabel(sl) : "Stays done").toLowerCase()}.` : ""}${back ? ` ${back}` : ""}`;
    // (from a When the game doesn't do yet, a Trigger Zone: said with the wire, the wire is still kept)
    const t = backend.get ? backend.get(d.over) : null, off = !!(t && WHEN_BROKEN.has(t.when));
    // (v1.0: said short, as the diagram reads: "Wired: Floor Switch → Fire Wall · Turn off"; the notes that matter after it)
    void s;
    const fx = fxOf(r && r.then), nm = (x) => (backend.numbered && backend.numbered(x)) || nameOf(x);
    // (an enemy that also appears when Link comes near, the wire joined to it: said, with which of the two it takes)
    const near = changes.tuneOf ? (changes.tuneOf(d.over) || {}).near : undefined, t0 = backend.get ? backend.get(d.over) : null;
    const nearSay = near !== undefined && near !== null ? ` ${t0 && t0.needs === "any" ? "Or" : "And"} when Link comes near.` : "";
    const stays = r && r.staysDone ? ` It ${(sl && backend.staysLabel ? backend.staysLabel(sl) : "Stays done").toLowerCase()}.` : "";
    const extra = `${nearSay}${late}${r && r.startsOff ? " It starts off now." : ""}${r && r.startsSay ? ` ${r.startsSay}` : ""}${stays}${back ? ` ${back}` : ""}`;
    // (a wire that joined others in its slot says how they join: "(ALL of 2)")
    const nowS = sl && backend.slotNow ? backend.slotNow(d.over, sl) : null;
    const joinSay = nowS && nowS.n > 1 ? ` (${nowS.needs === "any" ? "ANY" : "ALL"} of ${nowS.n})` : "";
    toast(`Connected: ${nm(d.from)} → ${nm(d.over)} · ${fx.label}${joinSay}.${extra}${off ? ` ${WHEN_NOT_YET}.` : ""}`, off ? "warn" : "info", { ms: 8000, actions: [...more, ...(changes.undo ? [{ label: "Undo", fn: () => changes.undo() }] : [])] });
  }
  function cancel() { if (!drag) return false; end_(); return true; }
  // ---- wiring without a drag ------------------------------------------------------------------------------------------
  // connect(from, to, {then}): the same wire a drop makes (the same questions, the same message). `then`: that slot, no
  // question (a row picked from a list says which).
  function connect(f, to, { then = null } = {}) {
    if (!obj(f) || !obj(to) || changes.readOnly) return false;
    const c = backend.wireCheck(f, to, then);
    const at = screen(pointOf(to), 0.4) || [innerWidth / 2, innerHeight / 2];
    const d = { from: f, over: to, check: c, x: at[0], y: at[1], x0: at[0], y0: at[1], moved: true };
    if (then && c.ok) {
      const r = backend.wire(f, to, then);
      if (!r || !r.ok) return false;
      said(d, r);
      return true;
    }
    return finish(d);
  }
  // pickTarget(from): the view waits for a click on what `from` should set off (chestlinks.js's pick mode: every piece
  // that can take the wire is lit, the camera still flies and looks); the click wires it. Esc stops.
  function pickTarget(f = from || owner()) {
    const links = changes.chestLinks;
    if (!f || !obj(f) || !links || !links.pick) return false;
    return links.pick(f, {
      kind: "target", many: false,
      can: (x) => { const c = backend.wireCheck(f, x); return c.ok ? true : c.already ? "Already connected" : c.why || false; },
      prompt: `Click what the ${nameOf(f)} sets off`,
      empty: "Nothing here can be set off",
      done: ([to]) => { if (to) connect(f, to); },
    });
  }

  // the pointer: down on the handle, the rest wherever the mouse goes (captured)
  handle.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    if (!start(e.clientX, e.clientY)) return;
    try { handle.setPointerCapture(e.pointerId); } catch (er) { /* (a test's synthetic pointer) */ }
  });
  handle.addEventListener("pointermove", (e) => { if (drag) move(e.clientX, e.clientY); });
  handle.addEventListener("pointerup", (e) => { if (drag) { e.stopPropagation(); drop(e.clientX, e.clientY); } });
  handle.addEventListener("pointercancel", () => cancel());
  handle.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toast(`${SAY}.`, "info", { ms: 2500 }); } });

  const offs = [];
  if (input) offs.push(input.on("cancel", () => cancel(), { priority: 60 }));
  offs.push(
    editor.on("selection:changed", () => { if (!drag) kick(); }),
    editor.on("mode:changed", () => { cancel(); kick(); }),
    editor.on("layout:loaded", () => { cancel(); kick(); }),
  );
  if (changes.on) offs.push(changes.on("changes:updated", () => kick()));
  kick();

  return {
    handle, check: (x) => backend.wireCheck(from, x), start, move, drop, cancel, place,
    connect, pickTarget,
    get from() { return from; }, get over() { return drag ? drag.over : null; }, get dragging() { return !!drag; },
    get shown() { return shown; }, set shown(v) { shown = !!v; kick(); },
    dispose() {
      cancel();
      if (raf) cancelAnimationFrame(raf);
      for (const off of offs) { try { off && off(); } catch (e) { /* */ } }
      handle.remove(); svg.remove(); tip.remove();
    },
  };
}

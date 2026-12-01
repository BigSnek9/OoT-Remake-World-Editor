// A wire you can read, change and take away (a design decision, 2026-11-13: a wire could not be undone, read or changed;
// 2026-11-14: simple icons instead of whole sentences, or a small window that shows the event groups and lets them be
// changed like nodes).
// A wire is shown as a small diagram, the same everywhere (wireicons.js): the pieces that set a thing off as chips
// with their icon, joined by ALL or ANY when there are two or more, then what the thing does (an icon and a word:
// Turn on, Unlock, Appear). The whole sentence is still there for whoever wants it: it is the diagram's tooltip.
//   - pointing at a wire in the view shows it as a tip: [switch] Floor Switch → [flame] Turn off · Fire Wall;
//   - a click or a right click on it selects the wire (drawn thicker) and opens that diagram as a card at the wire:
//     every piece wired into the same slot, ALL / ANY, Stays done, Focus cutscene, a × on each piece, Remove on the
//     one clicked. Delete removes the selected wire too. Esc, a click elsewhere or a piece selected closes it;
//   - the piece panel's Wires part shows the same diagrams for the selected piece: one per slot it reacts in (an
//     empty slot says what to drag to it), then what it sets off, one row each.
//   installWireCard(editor, changes, {canvas, backend, wires, triggerCard, properties, input, busy})
//     → {select({target, from}, at?), remove({target, from}), close(), get selected, get card, get tip, dispose}
import { h } from "./dom.js";
import { pieceName } from "./labels.js";
import { tabIcon } from "../tabs.js";
import { fxOf, wiEl, didOf, WHEN_KINDS } from "./wireicons.js";

const CLICK_PX = 5;   // a press that moved further is a look, not a click

export function installWireCard(editor, changes, { canvas, backend, wires = () => (editor.maker && editor.maker.wires) || null, triggerCard = null,
  properties = changes.properties || null, input = changes.input, busy = () => false } = {}) {
  const W = () => (typeof wires === "function" ? wires() : wires);
  const obj = (x) => editor.objects.get(x);
  const toast = (m, k = "info", o) => { try { editor.ui.toast(m, k, o); } catch (e) { /* (no toasts) */ } };
  const undoAction = () => (changes.undo ? [{ label: "Undo", fn: () => changes.undo() }] : []);
  const mode = () => (editor.state && editor.state.mode) || "view";
  const say = (w) => (w && backend.sentence ? backend.sentence(w.target) : "") || "Sets something off";
  const cap = (s) => s.replace(/^./, (c) => c.toUpperCase());
  const exists = (w) => !!w && !!obj(w.target) && !!obj(w.from) && (backend.wiresInto ? backend.wiresInto(w.target) : [backend.get(w.target)].filter(Boolean)).some((t) => t.on.includes(w.from));
  const usable = () => mode() === "view" && !busy();

  // ---- the tip (pointing at a wire) ------------------------------------------------------------------------------------
  const tip = h("div.oe-wiretip.oe-wiresay", { role: "tooltip" });
  let tipFor = null;
  // the wire from one piece, in icons: [when] Floor Switch → [fx] Turn off · Fire Wall
  const name = (x) => (backend.numbered && backend.numbered(x)) || pieceName(editor, changes, obj(x));
  const mineOf = (w) => (backend.wiresInto ? backend.wiresInto(w.target) : [backend.get(w.target)].filter(Boolean)).find((t) => (t.on || []).includes(w.from)) || null;
  function short(w) {
    const t = mineOf(w), fx = fxOf(t && t.then);
    // (a design decision, 2026-11-15: the skull means a death, so it is red: what a cause is has its kind's colour; an action is teal)
    const when = wiEl(t ? t.when : "arrow"), act = wiEl(fx.icon);
    if (t && WHEN_KINDS[t.when]) when.style.color = WHEN_KINDS[t.when][1];
    act.style.color = "var(--z-on, #46c2d3)";
    return [when, h("b", name(w.from)), wiEl("arrow"), act, h("b", { style: { color: "var(--z-on, #46c2d3)" } }, fx.label), h("span.oe-dot", "·"), h("span", name(w.target))];   // (the dot its own piece: the same space on both sides)
  }
  function showTip(w, x, y) {
    if (!w) { if (tip.isConnected) tip.remove(); tipFor = null; canvas.classList.remove("oe-onwire"); return; }
    const key = `${w.target}/${w.from}`;
    if (tipFor !== key) { tip.replaceChildren(...short(w)); tip.dataset.say = say(w); tip.setAttribute("aria-label", say(w)); tipFor = key; }
    if (!tip.isConnected) document.body.append(tip);
    tip.style.left = `${Math.round(x + 14)}px`;
    tip.style.top = `${Math.round(y + 16)}px`;
    canvas.classList.add("oe-onwire");
  }
  const hover = (e) => {
    if (e.buttons || !usable() || (card && card.isConnected && card.contains(e.target))) { showTip(null); return; }
    const ws = W();
    showTip(ws && ws.at ? ws.at(e.clientX, e.clientY) : null, e.clientX, e.clientY);
  };
  const leave = () => showTip(null);
  canvas.addEventListener("pointermove", hover);
  canvas.addEventListener("pointerleave", leave);

  // ---- the card ----------------------------------------------------------------------------------------------------------
  let card = null, sel = null;
  function close() {
    const had = !!sel || !!card;
    if (card) { card.remove(); card = null; }
    if (sel) { sel = null; const ws = W(); if (ws) ws.selected = null; }
    return had;
  }
  function select(w, at = null) {
    if (!exists(w)) return false;
    close();
    showTip(null);
    if (editor.selection && editor.selection().length) editor.select([]);   // (the wire is what is selected now)
    sel = { target: w.target, from: w.from };
    const ws = W();
    if (ws) { ws.selected = sel; if (ws.refresh) ws.refresh(); }
    // the card: the diagram of the slot this wire goes into (every piece wired into it, ALL / ANY, its switches), the
    // piece clicked marked, and Remove for this one wire
    const mine = mineOf(w), a = obj(w.target);
    const slot = mine && backend.slotsOf ? backend.slotsOf(a).find((sl) => sl.then === mine.then) : null;
    const fx = fxOf(mine && mine.then);
    card = h("div.oe-wirecard", { role: "dialog", "aria-label": say(w), "data-target": w.target, "data-from": w.from },
      h("div.oe-wirecard-h", { title: say(w) }, h("span", { style: { minWidth: "0", overflowWrap: "anywhere" } }, name(w.target))),
      slot ? group(w.target, slot, { mark: w.from }) : h("p.oe-wirecard-say", say(w)),
      h("div.oe-wirecard-btns",
        h("button.z-btn.sm.quiet", { type: "button", "data-k": "wire-change", title: "", onclick: () => change(w) }, "Go to object"),
        h("button.z-btn.sm.danger", { type: "button", "data-k": "wire-remove", title: `Remove this connection (Delete)`, disabled: !!changes.readOnly, onclick: () => remove(w) }, "Remove")));
    void fx;
    document.body.append(card);
    const r = canvas.getBoundingClientRect();
    const x = at ? at.x : r.left + r.width / 2, y = at ? at.y : r.top + r.height / 2;
    const cw = card.offsetWidth || 280, chh = card.offsetHeight || 100;
    card.style.left = `${Math.round(Math.max(8, Math.min(x + 12, innerWidth - cw - 8)))}px`;
    card.style.top = `${Math.round(Math.max(8, Math.min(y + 12, innerHeight - chh - 8)))}px`;
    return true;
  }
  function remove(w = sel) {
    if (!w || changes.readOnly || !exists(w)) return false;
    const said = say(w);
    close();
    const ok = backend.unwire(w.target, w.from);
    void said;
    if (ok) toast(`Connection removed: ${name(w.from)} → ${name(w.target)}`, "info", { ms: 6000, actions: undoAction() });
    return !!ok;
  }
  function change(w = sel) {
    if (!w) return false;
    close();
    void triggerCard;
    if (properties) { properties.open(w.target); return true; }
    if (editor.select) { editor.select([w.target]); return true; }
    return false;
  }

  // ---- the pointer: a click (no drag) on a drawn wire selects it, before the view's own click selects a piece --------
  let press = null, eatUp = false;
  const down = (e) => {
    if (card && card.contains(e.target)) return;
    const ws = W();
    const hit = e.button === 0 && e.target === canvas && usable() && ws && ws.at ? ws.at(e.clientX, e.clientY) : null;
    press = hit ? { x: e.clientX, y: e.clientY, id: e.pointerId, hit } : null;
    if (card && !hit) close();   // (a click elsewhere: the card goes)
  };
  const up = (e) => {
    const p = press;
    press = null;
    if (!p || e.pointerId !== p.id || e.button !== 0) return;
    if (Math.hypot(e.clientX - p.x, e.clientY - p.y) > CLICK_PX) { if (card) close(); return; }   // (a look)
    eatUp = true;   // (the mouse-up after it would select the piece under the badge: camera.js)
    setTimeout(() => { eatUp = false; }, 300);
    select(p.hit, { x: e.clientX, y: e.clientY });
  };
  const mouseUp = (e) => { if (eatUp && e.button === 0) { eatUp = false; e.stopPropagation(); } };
  addEventListener("pointerdown", down, true);
  addEventListener("pointerup", up, true);
  addEventListener("mouseup", mouseUp, true);

  const offs = [];
  if (input) {
    // (Delete or Backspace on a selected wire: before the pieces' Delete; Esc: the card first)
    offs.push(input.on("delete", () => (sel ? (remove(sel), true) : false), { priority: 70 }));
    offs.push(input.on("cancel", () => close(), { priority: 65 }));
    // (a right click on a drawn wire: its card, before a piece's menu)
    offs.push(input.on("menu", (d) => {
      const ws = W();
      const hit = d && d.x !== undefined && usable() && ws && ws.at ? ws.at(d.x, d.y) : null;
      if (!hit) return false;
      select(hit, { x: d.x, y: d.y });
      return true;
    }, { priority: 80 }));
  }
  offs.push(
    editor.on("selection:changed", () => { if (editor.selection && editor.selection().length) close(); }),
    // (the card is a live view of the slot: a switch flipped in it, a piece taken out of it, repaints it where it is)
    changes.on ? changes.on("changes:updated", () => {
      if (!card || !sel || !exists(sel)) return;
      const keep = { ...sel }, at = { x: parseFloat(card.style.left) - 12, y: parseFloat(card.style.top) - 12 };
      const was = editor.selection && editor.selection().length;
      if (!was) select(keep, at);
    }) : () => {},
    editor.on("layout:loaded", () => { close(); closeList(); showTip(null); }),
    editor.on("mode:changed", () => { close(); showTip(null); }),
  );
  if (changes.on) offs.push(changes.on("changes:updated", () => { if (sel && !exists(sel)) close(); }));

  // ---- wiring from a list, or by clicking in the view (v1.0; a design decision, 2026-11-14) ------------------------------------------
  const placeOf = (x) => { const a = obj(x), c = changes.current ? changes.current(x) : null; return (c && c.p) || (a && a.p) || [0, 0, 0]; };
  const far = (x, y) => { const p = placeOf(x), q = placeOf(y); return Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]); };
  let listEl = null, listOff = null;
  function closeList() { if (listEl) listEl.remove(); listEl = null; if (listOff) listOff(); listOff = null; }
  // a small list at a button: "Pick in 3D…" first, then every piece that fits, nearest first
  function openList(anchor, title, rows, pickInView) {
    closeList();
    // (a design decision, 2026-11-15: colour in this menu too, enemies always red, the action teal. A row that says what it does (`then`) has
    // its action and icon in the wires' own colours: teal for what turns a thing on, orange for what takes it away; a row about an enemy has its name in red)
    const isEnemy = (x) => { const a = x === undefined || x === null ? null : obj(x); return !!a && (a.role === "Enemy" || /^Enemy_/.test(String(a.type || ""))); };
    const item = (label, hint, run, k, icon, r = null) => {
      const b = h("button.oe-pm-item", { type: "button", "data-k": k, onclick: () => { closeList(); run(); } });
      const fx = r && r.then ? fxOf(r.then) : null;
      if (r && r.kind && WHEN_KINDS[r.kind]) { b.dataset.kind = r.kind; b.style.setProperty("--k", WHEN_KINDS[r.kind][1]); }
      if (icon) { const i = wiEl(icon); if (fx) i.classList.add(fx.off ? "off" : "on"); b.append(i); }
      if (r && (fx || r.piece !== undefined)) {
        const who = fx && label.startsWith(fx.label + " · ") ? label.slice(fx.label.length + 3) : label;
        b.append(h("span.oe-pm-label", fx && who !== label ? h("span.oe-act" + (fx.off ? ".off" : ".on"), fx.label) : null, fx && who !== label ? " · " : null,
          h("span.oe-who" + (isEnemy(r.piece) ? ".enemy" : ""), who)));
      } else b.append(h("span.oe-pm-label", label));
      if (hint) b.append(h("span.oe-pm-hint", hint));
      return b;
    };
    // (the pieces this level placed first; then the game's own within NEAR_GAME m, under their own heading: an area has
    // hundreds of the game's trigger boxes and enemies, and the one wanted is almost always one of yours)
    const mine = rows.filter((r) => r.own), game = rows.filter((r) => !r.own && r.d <= NEAR_GAME).slice(0, 40);
    // (a design decision, 2026-11-15: the When box grouped by kind, enemies, switches and so on, each group in its colour. Rows
    // that say what kind of cause they are (`kind`) stand under a heading for each kind, in the kind's colour, nearest first inside it)
    const shown = mine.slice(0, 80), kinds = [...new Set(shown.map((r) => r.kind).filter((k) => WHEN_KINDS[k]))];
    const row = (r) => item(r.label, r.hint, r.run, "connect-row", r.icon, r);
    const kids = kinds.length < 1 ? shown.map(row) : [
      ...Object.keys(WHEN_KINDS).filter((k) => kinds.includes(k)).flatMap((k) => { const rs = shown.filter((r) => r.kind === k); return [
        h("div.oe-pm-title.oe-pm-kind", { "data-k": "connect-kind", style: { color: WHEN_KINDS[k][1] } }, wiEl(k === "near" ? "near" : k), `${WHEN_KINDS[k][0]} · ${rs.length}`), ...rs.map(row)]; }),
      ...shown.filter((r) => !WHEN_KINDS[r.kind]).map(row)];
    if (game.length) kids.push(h("div.oe-pm-title", "Game objects nearby"), ...game.map((r) => item(r.label, r.hint, r.run, "connect-row", r.icon, r)));
    const scroll = h("div.oe-pm-scroll", kids.length ? kids : [h("div.oe-pm-empty", "Nothing here fits yet.")]);
    listEl = h("div.oe-pmenu.oe-connect", { role: "menu", "aria-label": title, "data-k": "connect-list" },
      h("div.oe-pm-title", title),
      // (a list with nothing to click in the view, the Encounter tab's: only the rows)
      pickInView ? item("Pick in 3D…", null, pickInView, "connect-pick", "wire") : null,
      pickInView ? h("div.oe-pm-sep") : null, scroll);
    document.body.append(listEl);
    const r = anchor.getBoundingClientRect(), w = listEl.offsetWidth || 260, hh = listEl.offsetHeight || 200;
    listEl.style.left = `${Math.round(Math.max(8, Math.min(r.right - w, innerWidth - w - 8)))}px`;
    listEl.style.top = `${Math.round(Math.max(8, Math.min(r.bottom + 4, innerHeight - hh - 8)))}px`;
    const away = (e) => { if (listEl && !listEl.contains(e.target) && e.target !== anchor && !anchor.contains(e.target)) closeList(); };
    const esc = (e) => { if (e.key === "Escape" && listEl) { e.preventDefault(); e.stopPropagation(); closeList(); } };
    addEventListener("pointerdown", away, true);
    addEventListener("keydown", esc, true);
    listOff = () => { removeEventListener("pointerdown", away, true); removeEventListener("keydown", esc, true); };
  }
  const metres = (d) => (d < 10 ? `${d.toFixed(1)} m` : `${Math.round(d)} m`);
  const NEAR_GAME = 60;
  const ownPiece = (x) => { const a = obj(x); return !!a && (a.added || !(editor.objects.original && editor.objects.original(x))); };
  // what can go INTO slot `s` of piece x: every piece the build takes there, nearest first
  function sourcesFor(x, s) {
    const out = [];
    for (const o of editor.objects.all()) {
      if (o.ghost || o.hash === x || !(backend.canWire && backend.canWire(o))) continue;
      const c = backend.wireCheck(o.hash, x, s.then);
      if (c.ok) out.push({ from: o.hash, when: c.when, d: far(o.hash, x), own: ownPiece(o.hash) });
    }
    return out.sort((p, q) => p.d - q.d);
  }
  function addInto(anchor, x, s) {
    const fx = fxOf(s.then);
    const wireAll = (list) => {
      if (!list.length) return;
      const run = () => list.map((f) => backend.wire(f, x, s.then)).filter((r) => r && r.ok).length;
      const n = changes.gesture ? changes.gesture(list.length === 1 ? "Connect" : `Connect ${list.length} objects`, run) : run();
      if (n) toast(n === 1 ? `Connected: ${name(list[0])} → ${name(x)} · ${fx.label}.` : `Connected ${n} objects → ${name(x)} · ${fx.label}.`, "info", { ms: 6000, actions: undoAction() });
    };
    // (a bug of 2026-11-14: a piece picked with the mouse still needed Enter, or the pick was undone; now it applies on the
    // click. Each click wires that piece at once; the mode stays on for the next
    // one, and Esc or Finish only ends it: nothing waits for an Enter.)
    const pick = (more = false) => changes.chestLinks && changes.chestLinks.pick(x, {
      kind: "source", many: false, endLabel: "Finish",
      can: (y) => { const c = backend.wireCheck(y, x, s.then); return c.ok ? true : c.already ? "Already connected" : c.why || false; },
      prompt: more ? `Connected. Click another, or Finish` : `Click what makes the ${name(x)} ${fx.label.toLowerCase()}`,
      empty: more ? "Connected. Nothing else fits" : "Nothing here can set it off",
      done: ([y]) => { if (!y) return; wireAll([y]); setTimeout(() => { if (obj(x)) pick(true); }, 0); },
    });
    openList(anchor, `${fx.label}: when…`, sourcesFor(x, s).map((r) => ({ label: name(r.from), hint: metres(r.d), icon: r.when, kind: r.when, own: r.own, d: r.d, piece: r.from, run: () => wireAll([r.from]) })), () => pick());
  }
  // what piece x can set off: every slot of every piece that takes its wire, nearest first
  function targetsFor(x) {
    const out = [];
    for (const o of editor.objects.all()) {
      if (o.ghost || o.hash === x || !backend.thenOf(o)) continue;
      const c = backend.wireCheck(x, o.hash);
      if (!c.ok) continue;
      for (const sl of (c.slots && c.slots.length ? c.slots : [{ then: c.then }])) out.push({ to: o.hash, then: sl.then, d: far(o.hash, x), own: ownPiece(o.hash) });
    }
    return out.sort((p, q) => p.d - q.d);
  }
  function connectFrom(anchor, x) {
    const wh = changes.wireHandle;
    openList(anchor, `${name(x)}: sets off…`, targetsFor(x).map((r) => { const fx = fxOf(r.then); return { label: `${fx.label} · ${name(r.to)}`, hint: metres(r.d), icon: fx.icon, own: r.own, d: r.d, then: r.then, piece: r.to,
      run: () => wh && wh.connect(x, r.to, { then: r.then }) }; }), () => wh && wh.pickTarget(x));
  }

  // ---- a slot as a diagram: its pieces, ALL / ANY, what it does, its switches ------------------------------------------
  // (the server's words, trigger.STAYS_VALUES)
  const LATCH = { solved: "Stays solved",
    resets: "Resets" };
  const tool = (icon, k, on, title, run, ro) => { const b = h("button.oe-wt" + (on ? ".on" : ""), { type: "button", "data-k": k, "aria-pressed": String(!!on), title, "aria-label": title.split(":")[0], disabled: !!ro, onclick: run }); b.append(wiEl(icon)); return b; };
  function group(x, s, { mark = null } = {}) {
    const now = backend.slotNow(x, s), ro = !!changes.readOnly, fx = fxOf(s.then);
    const said = now.n ? backend.slotSentence(x, s) : `${s.label}: nothing connected yet`;
    const box = h("div.oe-wg" + (now.n ? "" : ".empty"), { "data-slot": s.slot, "data-then": s.then, "data-k": "slot", "aria-label": said });
    const head = h("div.oe-wg-head", h("span.oe-wg-fx", { "data-k": "slot-say", title: said }, wiEl(fx.icon), fx.label));
    box.append(head);
    // (+: add what sets it off, from a list or by clicking it in the view; no drag needed)
    const add = tool("plus", "slot-add", false, `Connect something`, (e) => addInto(e.currentTarget, x, s), ro);
    if (!now.n) {
      head.append(h("div.oe-wg-tools", add));
      box.append(h("div.oe-wg-empty", { "data-k": "slot-none" }, "Nothing connected yet"));
      return box;
    }
    // its switches, as icon toggles in the head: Stays done, Resets, Focus cutscene, Remove all
    const tools = h("div.oe-wg-tools", add);
    const stays = backend.staysLabel ? backend.staysLabel(s) : "Stays done";
    const l = backend.latchOf ? backend.latchOf(x, s) : null, seg = !!(l && l.offered && changes.slotLatch);
    if (seg) tools.append(tool("loop", "slot-latch", l.now === "resets", LATCH[l.now], () => { const v = l.now === "resets" ? "solved" : "resets"; changes.slotLatch(x, s.then, v === l.dflt ? null : v); }, ro));
    if (s.staysDone) {
      const lim = backend.savedLimits ? backend.savedLimits() : "";
      tools.append(tool("pin", "slot-stays", now.stays, `${stays}`,
        () => { if (changes.slotStays) changes.slotStays(x, s.then, !now.stays); }, ro));
    }
    const cam = backend.camera ? backend.camera() : null;
    if (cam && cam.thens.includes(s.then) && changes.slotCamera) {
      tools.append(tool("camera", "slot-camera", !!now.camera, `Focus cutscene`,
        () => changes.slotCamera(x, s.then, !now.camera), ro));
    }
    // (a thing that brings its own scene, a chest that appears: its drop-in or sparkle, on or off (a design decision, 2026-11-23))
    if (cam && Array.isArray(cam.own) && cam.own.includes(s.then) && now.n && changes.slotScene) {
      const on = now.scene !== false;
      tools.append(tool("camera", "slot-camera-own", on, on ? `Focus cutscene: the chest drops in` : `No Focus cutscene: the chest is just there`, () => changes.slotScene(x, s.then, !on), ro));
    }
    tools.append(tool("x", "slot-remove", false, `Remove all connections`, () => {
      if (changes.trigger(x, null, { then: s.then })) toast(`Connections removed: ${name(x)} · ${fx.label}`, "info", { ms: 6000, actions: undoAction() });
    }, ro));
    head.append(tools);
    // the pieces (each: its icon, its name, a × that takes just its wire away), the joint, ALL / ANY
    const srcs = h("div.oe-wg-srcs");
    for (const w of now.wires) for (const from of w.on) {
      const chip = h("div.oe-wchip" + (from === mark ? ".on" : ""), { "data-k": "slot-src", "data-from": from, "data-kind": w.when, role: "button", tabindex: "0", title: `Select ${name(from)}`,
        onclick: (e) => { if (e.target.closest(".oe-wchip-x")) return; if (editor.select) editor.select([from]); } },
        wiEl(w.when), h("span.oe-wchip-n", name(from)),
        h("button.oe-wchip-x", { type: "button", "data-k": "src-remove", title: `Remove this connection`, "aria-label": `Remove this connection`, disabled: ro,
          onclick: () => remove({ target: x, from }) }, "×"));
      if (WHEN_KINDS[w.when]) chip.style.setProperty("--k", WHEN_KINDS[w.when][1]);      // (what a cause is has its kind's colour: an enemy's skull red)
      srcs.append(chip);
    }
    const join = h("div.oe-wg-join" + (now.n > 1 ? "" : ".one"));
    if (now.n > 1) {
      const any = now.needs === "any";
      join.append(h("button.oe-wgate", { type: "button", "data-k": "slot-join", "data-value": now.needs, disabled: ro,
        title: any ? "Any one is enough" : "Every one is needed",
        onclick: () => { if (changes.slotNeeds) changes.slotNeeds(x, s.then, any ? "all" : "any"); } }, any ? "ANY" : "ALL"));
    }
    box.append(h("div.oe-wg-body", srcs, join));
    // what the build says about it, one short line each
    const note = (k, text, title, quiet) => box.append(h("div.oe-wg-note" + (quiet ? ".quiet" : ""), { "data-k": k, title: title || null }, text));
    const back = s.staysDone && backend.resetsSay ? backend.resetsSay(x, s) : null;
    if (back) note("slot-resets", seg ? back : `${back}`, null, true);
    const late = backend.lateFrom ? backend.lateFrom(x, s.then) : [];
    if (late.length) note("slot-late", backend.lateSay(), backend.lateWhy(late));
    const two = backend.twoGroups ? backend.twoGroups(x, s.then) : null;
    if (two) note("slot-groups", `Can't build: ${two.why || two.message}${two.fix ? ` ${two.fix}` : ""}`, [two.detail, two.fix].filter(Boolean).join(" "));
    const room = /^enemy_/.test(s.then) && backend.otherRoomSay ? backend.otherRoomSay(x) : null;
    if (room) note("slot-room", room.text, room.title);
    return box;
  }
  // (a design decision, 2026-11-15: no wiring in Properties, only a button that goes to the logic view and puts the piece's node there in spare
  // space. The wires are edited in the Logic panel only (story.js; the node graph before 2026-11-25); the old Wires part is gone)
  function logicButton(host, a, ctx) {
    const x = a.hash, canOut = backend.canWire ? backend.canWire(a) : false, slots = backend.slotsOf ? backend.slotsOf(a) : [];
    if (!canOut && !slots.length && !(backend.wiresInto ? backend.wiresInto(x) : []).length) return;
    const n = (backend.setsOffWires ? backend.setsOffWires(x) : []).length + slots.reduce((k, s) => k + backend.slotNow(x, s).n, 0);
    // ("Add to Logic Graph": it puts its node there, in spare space, with its wires; a design decision, 2026-11-15. At the panel's top, beside Go To, when it has one)
    const b = h("button.z-btn.sm.oe-logicbtn.tabc-logic", { type: "button", "data-k": "wire-logic", title: "",
      onclick: () => { if (changes.graph && changes.graph.focusPiece) changes.graph.focusPiece(x); } }, tabIcon("graphbtn"), h("span.z-btn-t", "Logic"), n ? h("span.oe-sec-n", String(n)) : null);
    b.title = "Open the Logic page at the rules this object is in";      // ("Logic", one of the panel's six top buttons: a design decision, 2026-11-18)
    if (ctx && ctx.top && ctx.top.find) ctx.top.find.append(b);
    else host.append(h("div.oe-wires.oe-logic", { "data-k": "wires" }, b));
  }
  if (properties && properties.addGeneral) offs.push(properties.addGeneral(logicButton));

  return {
    select, remove, close, change,
    addInto, connectFrom, sourcesFor, targetsFor, closeList,
    // (for the Encounter tab, encounter.js: a slot's own row, the list popup, and the words and distances the rows use)
    group, openList, far, ownPiece, name, metres,
    get list() { return listEl; },
    get selected() { return sel; }, get card() { return card; }, get tip() { return tip.isConnected ? tip : null; },
    dispose() {
      close(); closeList(); showTip(null);
      canvas.removeEventListener("pointermove", hover); canvas.removeEventListener("pointerleave", leave);
      removeEventListener("pointerdown", down, true); removeEventListener("pointerup", up, true); removeEventListener("mouseup", mouseUp, true);
      for (const o of offs) { try { o && o(); } catch (e) { /* */ } }
    },
  };
}

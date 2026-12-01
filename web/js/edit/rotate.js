// Quick rotate on any axis: the right-click menu's Rotate ▸ (piecemenu.js) opens a small panel,
// Rotate around X / Y (vertical) / Z by 45°, 90°, 180° or a custom angle, either way, plus Reset rotation. Each piece
// turns about its own middle (its box's centre), all of them in one undo step; companions go with their piece.
// Rotations are written in radians, in the game's order (Euler Z·Y·X, as the viewer draws them).
//
//   installRotate(editor, changes, {canvas, locked, hoveredHash, boxAt}) → {rotate, reset, open, close, dispose}
//     rotate(axis "x" | "y" | "z", degrees, hashes?) → the hashes turned (default: the selection)
//     reset(hashes?)                                 → rotation back to none, about the same middle
//     open({x, y}, hashes?)                          → the menu at that screen point (client px), for those pieces
import { h } from "./dom.js";
import { rotX, rotY, rotZ, mul, apply, fromEuler, toEuler, boxOf } from "./snap/magnets.js";

const RAD = Math.PI / 180;
const r6 = (v) => Math.round(v * 1e6) / 1e6;
const AXES = { x: rotX, y: rotY, z: rotZ };
const NAMES = { x: "X", y: "Y (vertical)", z: "Z" };
const STEPS = [-90, -45, 45, 90, 180];

export function installRotate(editor, changes, { canvas, locked = () => false, hoveredHash = () => null, boxAt = () => null, rightClick = true } = {}) {
  const toast = (t, l = "info", o) => editor.ui && editor.ui.toast ? editor.ui.toast(t, l, o) : undefined;

  // the piece's middle in its own space (scaled): the kit's box, else the type's size, else its origin
  function localMiddle(a) {
    const pv = changes.pivotOf ? changes.pivotOf(a.hash) : null;   // (a Full Room: the room's own middle, where it is held; oot/fullrooms.py)
    if (pv) { const s = a.s || [1, 1, 1]; return pv.map((v, i) => v * s[i]); }
    const piece = changes.kitPieceOf ? changes.kitPieceOf(a.type) : null;
    let lo = null, hi = null;
    if (piece) ({ lo, hi } = boxOf(piece));
    else {
      const b = editor.scene.boundsOf ? editor.scene.boundsOf(a.type) : null;
      if (b && Array.isArray(b[0])) [lo, hi] = b;
      else if (b && b.lo) ({ lo, hi } = b);
    }
    const s = a.s || [1, 1, 1];
    return lo && hi ? [0, 1, 2].map((i) => (lo[i] + hi[i]) / 2 * s[i]) : [0, 0, 0];
  }
  const now = (hash) => {
    const a = editor.objects.get(hash);
    if (!a) return null;
    const c = changes.current ? changes.current(hash) : null;
    return { ...a, p: (c && c.p) || a.p, r: (c && c.r) || a.r || [0, 0, 0], s: (c && c.s) || a.s || [1, 1, 1] };
  };
  // the pieces a rotation acts on: those given (or the selection), less locked scenery
  function pick(hashes) {
    const hs = (hashes || (editor.selection ? editor.selection() : [])).filter((x) => editor.objects.get(x));
    const ok = hs.filter((x) => !locked(editor.objects.get(x)));
    if (hs.length > ok.length) toast(`${hs.length - ok.length} locked object${hs.length - ok.length === 1 ? "" : "s"} left out.`, "info", { ms: 3500 });
    return ok;
  }
  // each piece turned by the world rotation Q about its own middle (or, Q null: back to no rotation): [{hash, p, r}], nothing written
  function movesOf(hs, Q) {
    const moves = [];
    for (const hh of hs) {
      const a = now(hh);
      if (!a) continue;
      const R = fromEuler(a.r), lm = localMiddle(a);
      const c = a.p.map((v, i) => v + apply(R, lm)[i]);   // (the middle in the world)
      const R2 = Q ? mul(Q, R) : [1, 0, 0, 0, 1, 0, 0, 0, 1];
      const m2 = apply(R2, lm);
      moves.push({ hash: hh, p: c.map((v, i) => r6(v - m2[i])), r: toEuler(R2).map(r6) });
    }
    return moves;
  }
  // turn each piece by the world rotation Q about its own middle (or, Q null: back to no rotation); one undo step
  function apply_(hashes, Q, label) {
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return []; }
    const hs = pick(hashes);
    if (!hs.length) return [];
    const moves = movesOf(hs, Q);
    const skip = moves.map((m) => m.hash);   // (a companion that is itself selected turns once, about its own middle)
    changes.gesture(label, () => { for (const m of moves) changes.move(m.hash, { p: m.p, r: m.r }, { skip }); });
    if (open_) paint();
    return skip;
  }
  function rotate(axis, deg, hashes) {
    const f = AXES[String(axis).toLowerCase()];
    if (!f || !Number.isFinite(+deg) || Math.abs(+deg) < 1e-9) return [];
    const n = hashes ? hashes.length : (editor.selection ? editor.selection().length : 0);
    return apply_(hashes, f(+deg * RAD), `Rotate ${n === 1 ? "" : n + " objects "}${+deg > 0 ? "+" : ""}${+deg}° around ${String(axis).toUpperCase()}`);
  }
  const reset = (hashes) => apply_(hashes, null, "Reset rotation");
  // where rotate() would put them, nothing written (the wheel's turn, shown while the wheel turns: tools.js)
  function plan(axis, deg, hashes) {
    const f = AXES[String(axis).toLowerCase()];
    if (!f || !Number.isFinite(+deg)) return [];
    return movesOf((hashes || []).filter((x) => editor.objects.get(x) && !locked(editor.objects.get(x))), f(+deg * RAD));
  }

  // ---- the menu ---------------------------------------------------------------------------------------------------
  let open_ = null;   // {el, hashes}
  const fmt = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v)}°`;
  function row(axis) {
    const custom = h("input.oe-input.oe-small.oe-rot-custom", { type: "number", step: "any", placeholder: "°", title: `Degrees around ${axis.toUpperCase()}`,
      "aria-label": `Custom degrees around ${axis.toUpperCase()}`,
      onkeydown: (e) => { e.stopPropagation(); if (e.key === "Enter") { rotate(axis, +custom.value, open_ && open_.hashes); } if (e.key === "Escape") close(); } });
    return h("div.oe-rot-row", { role: "group", "aria-label": `Rotate around ${NAMES[axis]}` },
      h("span.oe-rot-axis", { class: `oe-rot-${axis}` }, NAMES[axis]),
      STEPS.map((d) => h("button.oe-btn.oe-small", { type: "button", title: `Rotate ${fmt(d)} around ${axis.toUpperCase()}`, "data-axis": axis, "data-deg": d,
        onclick: () => rotate(axis, d, open_ && open_.hashes) }, fmt(d))),
      custom,
      h("button.oe-btn.oe-small", { type: "button", title: "Turn by typed degrees", "data-axis": axis, "data-deg": "custom", onclick: () => rotate(axis, +custom.value, open_ && open_.hashes) }, "Custom…"));
  }
  function paint() {
    if (!open_) return;
    const hs = open_.hashes.filter((x) => editor.objects.get(x));
    const a = hs.length === 1 ? now(hs[0]) : null;
    open_.title.textContent = hs.length === 1 ? `Rotate ${a.label || a.type}` : `Rotate ${hs.length} objects`;
    open_.now.textContent = a ? `now ${a.r.map((v) => `${Math.round(v / RAD * 10) / 10}°`).join(" · ")}` : "each about its own middle";
  }
  // (opts.back: the piece menu it came from; ← or Backspace, or the ‹ button, goes back to it)
  function open(at = {}, hashes, opts = {}) {
    close();
    const hs = (hashes || (editor.selection ? editor.selection() : [])).filter((x) => editor.objects.get(x));
    if (!hs.length) return null;
    const back = typeof opts.back === "function" ? () => { close(); opts.back(); } : null;
    const title = h("div.oe-rot-title"), nowEl = h("div.oe-rot-now.oe-muted");
    const el = h("div.oe-rotmenu", { role: "dialog", "aria-label": "Rotate", tabindex: "-1",
      onkeydown: (e) => {
        if (e.key === "Escape") { e.stopPropagation(); close(); return; }
        if (back && (e.key === "ArrowLeft" || e.key === "Backspace") && !(e.target && e.target.tagName === "INPUT")) { e.preventDefault(); e.stopPropagation(); back(); }
      } },
      h("div.oe-rot-head", back ? h("button.oe-btn.oe-small.oe-rot-back", { type: "button", title: "Back to the menu (←)", "aria-label": "Back", onclick: back }, "‹") : null,
        title, h("button.oe-btn.oe-small.oe-rot-close", { type: "button", title: "Close (Esc)", "aria-label": "Close", onclick: () => close() }, "×")),
      nowEl,
      ["x", "y", "z"].map(row),
      h("div.oe-rot-foot", h("button.oe-btn.oe-small", { type: "button", "data-reset": "1", title: "", onclick: () => reset(open_ && open_.hashes) }, "Reset rotation"),
        h("span.oe-muted", "X, Z: tilt. Untested.")));
    open_ = { el, hashes: hs, title, now: nowEl };
    document.body.append(el);
    paint();
    // on screen, next to the mouse
    const W = innerWidth, H = innerHeight, r = el.getBoundingClientRect();
    el.style.left = `${Math.max(8, Math.min((at.x ?? W / 2) + 6, W - r.width - 8))}px`;
    el.style.top = `${Math.max(8, Math.min((at.y ?? H / 2) + 6, H - r.height - 8))}px`;
    setTimeout(() => { if (open_ && open_.el === el) addEventListener("pointerdown", outside, true); }, 0);
    try { (opts.back ? el.querySelector(".oe-rot-row button") || el : el).focus({ preventScroll: true }); } catch (e) { /* ignore */ }
    return el;
  }
  const outside = (e) => { if (open_ && !open_.el.contains(e.target)) close(); };
  function close() {
    if (!open_) return;
    open_.el.remove();
    open_ = null;
    removeEventListener("pointerdown", outside, true);
  }

  // a right click (no drag: a right-drag looks around) on a piece: select it (unless it is in the selection) and open
  let down = null;
  const pd = (e) => { down = e.button === 2 ? { x: e.clientX, y: e.clientY } : null; };
  const pu = (e) => {
    const d = down;
    if (e.button !== 2 || !d) return;
    down = null;
    if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) >= 4) return;
    if ((editor.state.mode || "view") !== "view") return;   // (pressed on the view: pd listens there only)
    // (the piece under the mouse: the view's hover, else an undrawn piece's box, else what the view picks there)
    let hit = hoveredHash();
    if (!hit) { const b = boxAt(e.clientX, e.clientY); hit = b ? b.hash : null; }
    if (!hit && editor.scene.groundAt) { const g = editor.scene.groundAt(e.clientX, e.clientY); hit = g && g.hash; }
    if (!hit || !editor.objects.get(hit) || locked(editor.objects.get(hit))) return;   // (not on the game's locked scenery)
    const sel = editor.selection ? editor.selection() : [];
    if (!sel.includes(hit)) editor.select([hit]);
    open({ x: e.clientX, y: e.clientY }, sel.includes(hit) ? sel : [hit]);
  };
  // (rightClick false: piecemenu.js owns the right click and opens this panel from its Rotate ▸)
  if (rightClick) { canvas.addEventListener("pointerdown", pd); addEventListener("pointerup", pu); }
  const offs = [editor.on("layout:loaded", close), editor.on("objects:changed", () => paint())];

  return {
    rotate, reset, plan, open, close, get menu() { return open_ ? open_.el : null; },
    dispose() { close(); if (rightClick) { canvas.removeEventListener("pointerdown", pd); removeEventListener("pointerup", pu); } for (const o of offs) o(); },
  };
}

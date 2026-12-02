// Several pieces at once (MAKER.md section 16, from the first hands-on test):
// - Ctrl+click (Cmd+click) on a piece adds it to the selection, or takes it out again; a click without Ctrl selects
//   just that piece, as before (the viewer's click), except on a piece of a multi-selection: there it waits a double-click's
//   time first, so a double-click grabs the whole selection. In Maker mode a part of a merged piece is its piece.
// - Each piece of a selection of two or more has a pale yellow outline (outline.js "sel").
// - What acts on the selection acts on all of it: a double-click on one grabs them all (grab.js: they move, turn and
//   size together around the one grabbed, one undo step); Duplicate (Ctrl+D) and Delete were already for all.
// - Ctrl+C copies the selection (Ctrl+X cuts it: tools.js); Ctrl+V pastes the copies as one group EXACTLY where the mouse is (a design
//   decision, 2026-11-17): the surface the mouse points at, a piece's top too, no grid rounding; the
//   group's middle across, its lowest point on that spot. The mouse off the view: where it last was over the view. The pasted ones are
//   selected; one undo step.
//   installSeveral(editor, changes, {canvas, locked, hoveredHash, boxAt, pickAt, copySpec, outlines, step})
//     → {toggle(hash), copy(), paste({x, y}?), get clip, dispose}
import * as keymap from "../keymap.js";      // (the user's clicks: Select, Add / remove; the Keybinds window)
import { reachOf } from "./reach.js";

const r6 = (v) => Math.round(v * 1e6) / 1e6;

export function installSeveral(editor, changes, { canvas, locked = () => false, hoveredHash = () => null, boxAt = () => null, pickAt = null, copySpec, outlines = null, step = () => 1, input = changes.input } = {}) {
  const toast = (t, l = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(t, l, o) : undefined);
  const inMaker = () => !!(editor.maker && editor.maker.active);
  const owner = (h) => (inMaker() && changes.ownerOf ? changes.ownerOf(h) || h : h);
  const sel = () => (editor.selection ? editor.selection() : []);
  const viewMode = () => (editor.state.mode || "view") === "view";
  const busy = () => !!((changes.chestLinks && changes.chestLinks.linking) || (changes.rails && changes.rails.editing));

  // ---- Ctrl+click ----------------------------------------------------------------------------------------------
  // an undrawn piece's box under the point, else the piece drawn there (the view's own ray), else the viewer's hover; the
  // game's locked scenery (a bridge under a crate) never counts, so the next way is asked
  function pieceAt(x, y) {
    const ok = (h) => { const a = h && editor.objects.get(h); return a && !a.ghost && !locked(a) ? h : null; };
    let hit = null;
    try { const b = boxAt(x, y); hit = ok(b && b.hash); } catch (e) { hit = null; }
    if (!hit) { try { hit = ok(pickAt ? pickAt(x, y) : null); } catch (e) { hit = null; } }
    if (!hit) hit = ok(hoveredHash());
    return hit ? owner(hit) : null;
  }
  function toggle(hash) {
    const s = sel();
    editor.select(s.includes(hash) ? s.filter((x) => x !== hash) : [...s, hash]);
    return sel().includes(hash);
  }
  // A plain click on a piece of a multi-selection waits a double-click's time before it selects just that piece: a
  // double-click there grabs them all (grab.js), so its first click must not drop the others.
  let down = null, took = false, narrow = null;
  const NARROW_MS = 360;
  const stopNarrow = () => { if (narrow) { clearTimeout(narrow); narrow = null; } };
  const pd = (e) => { down = viewMode() && !busy() ? { x: e.clientX, y: e.clientY, b: e.button } : null; };
  const pu = (e) => {
    const d = down;
    down = null;
    if (!d || e.button !== d.b || e.target !== canvas || Math.hypot(e.clientX - d.x, e.clientY - d.y) >= 4) return;
    const ctrl = keymap.mouseIs("mAdd", e, "click");      // (Ctrl+Click by default)
    const s = sel();
    if (!ctrl && (s.length < 2 || !keymap.mouseIs("mSelect", e, "click"))) return;   // (the viewer's own click)
    const hit = pieceAt(e.clientX, e.clientY);
    if (!hit) return;
    if (ctrl) { stopNarrow(); toggle(hit); took = true; return; }
    if (!s.includes(hit)) return;   // (a piece outside the selection: the viewer selects just it)
    stopNarrow();
    narrow = setTimeout(() => { narrow = null; if (sel().length > 1 && sel().includes(hit)) editor.select([hit]); }, NARROW_MS);
    took = true;
  };
  // (the viewer's own click, on mouseup, would then select only the piece under the mouse: this click is taken)
  const mu = (e) => { if (took) { took = false; e.stopImmediatePropagation(); } };
  canvas.addEventListener("pointerdown", pd, true);
  addEventListener("pointerup", pu, true);
  addEventListener("mouseup", mu, true);

  // ---- the outlines of a multi-selection -------------------------------------------------------------------------
  function paint() {
    if (!outlines) return;
    const s = sel().filter((x) => editor.objects.get(x));
    outlines.hideAll("sel");
    if (s.length < 2) return;
    s.forEach((x, i) => outlines.show(`sel:${i}`, x));
  }

  // ---- copy and paste --------------------------------------------------------------------------------------------
  let clip = null, pastes = 0;
  let last = null;   // (the mouse over the view, for where a paste goes)
  const pm = (e) => { last = { x: e.clientX, y: e.clientY }; };
  const pl = () => { /* (kept: off the view, a paste goes where the mouse last was over it) */ };
  canvas.addEventListener("pointermove", pm);
  canvas.addEventListener("pointerleave", pl);
  const textSelected = () => { try { return String(window.getSelection ? window.getSelection() : "").length > 0; } catch (e) { return false; } };
  function copy({ verb = "Copied" } = {}) {
    if (textSelected()) return false;   // (text picked on the page: the browser's own copy)
    let items = sel().map((x) => editor.objects.get(x)).filter((a) => a && !a.ghost && !locked(a));
    // (a warp member whose Warp Corridor or Warp Door is copied too: that one's paste brings it, edit/warp.js)
    const has = new Set(items.map((a) => a.hash));
    items = items.filter((a) => !(a.warp && a.warp.part && !(a.warp.side === "door" && a.warp.part === "box") && changes.ownerOf && has.has(changes.ownerOf(a.hash))));
    if (!items.length) return false;
    const at = items.map((a) => { const c = changes.current ? changes.current(a.hash) : null; return { a, p: ((c && c.p) || a.p).slice(), r: ((c && c.r) || a.r || [0, 0, 0]).slice(), s: ((c && c.s) || a.s || [1, 1, 1]).slice() }; });
    // (the group's base: the middle of it across, its lowest point up)
    const base = [at.reduce((t, q) => t + q.p[0], 0) / at.length, Math.min(...at.map((q) => q.p[1])), at.reduce((t, q) => t + q.p[2], 0) / at.length];
    clip = { base, items: at.map((q) => ({ spec: copySpec(q.a, { p: q.p, r: q.r, s: q.s }), d: [q.p[0] - base[0], q.p[1] - base[1], q.p[2] - base[2]] })) };
    pastes = 0;
    if (verb) toast(`${verb} ${at.length === 1 ? at[0].a.label || at[0].a.type : at.length + " objects"}.`, "info", { ms: 2000 });
    if (editor.emit) editor.emit("clip:changed", { n: at.length });
    return true;
  }
  // the spot under the mouse: what the mouse points at, however far (the view's own pick, a piece's top too); else the reach's ground
  function groundAt(x, y) {
    try { const g = editor.scene && editor.scene.groundAt ? editor.scene.groundAt(x, y) : null; if (g && g.point && g.point.every(Number.isFinite)) return g.point.slice(); } catch (e) { /* (below) */ }
    try { const g = reachOf(editor).ground(x, y); return g && g.point ? g.point : null; } catch (e) { return null; }
  }
  function paste(where = last) {
    if (!clip || !clip.items.length) return false;
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return true; }
    let base = where ? groundAt(where.x, where.y) : null;
    if (!base) {
      pastes++;
      base = [clip.base[0] + step() * pastes, clip.base[1], clip.base[2]];
    }
    const alive = (h) => !!h && !!editor.objects.get(h) && !(changes.isDeleted && changes.isDeleted(h));
    const made = [];
    const what = clip.items.length === 1 ? clip.items[0].spec.type : `${clip.items.length} objects`;
    try {
      changes.gesture(`Paste ${what}`, () => {
        for (const it of clip.items) {
          const spec = { ...it.spec, p: [base[0] + it.d[0], base[1] + it.d[1], base[2] + it.d[2]].map(r6) };
          if (!alive(spec.from)) delete spec.from;   // (the copied piece is gone: a plain copy of it)
          made.push(changes.add(spec));
        }
      });
    } catch (e) { toast(`Not pasted: ${e.message}`, "error"); return true; }
    const ok = made.filter(Boolean);
    if (ok.length) editor.select(ok);
    return true;
  }

  const offs = [
    editor.on("selection:changed", paint),
    editor.on("layout:loaded", () => { if (outlines) outlines.hideAll("sel"); }),
  ];
  if (changes.on) offs.push(changes.on("changes:updated", paint));
  if (input) offs.push(
    input.on("copy", () => copy()),
    input.on("paste", () => paste()),
    // (a double-click: the selection stays whole for the grab; asked before grab.js, never taken here)
    input.on("pick", () => { stopNarrow(); return false; }, { priority: 25 }),
  );
  paint();

  return {
    toggle, copy, paste, pieceAt,
    get clip() { return clip; },
    dispose() {
      stopNarrow();
      for (const o of offs) if (typeof o === "function") o();
      canvas.removeEventListener("pointerdown", pd, true); removeEventListener("pointerup", pu, true); removeEventListener("mouseup", mu, true);
      canvas.removeEventListener("pointermove", pm); canvas.removeEventListener("pointerleave", pl);
      if (outlines) outlines.hideAll("sel");
    },
  };
}

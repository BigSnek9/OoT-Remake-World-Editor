// The Wiring panel (a design decision, 2026-11-15).
// A panel in the left dock, beside the Toolbox and Words (one of them shows at a time; the left rail has a button for each). It is the Encounter tab of the
// piece panel (encounter.js) for the whole area at once: every group of pieces joined by wires is one card, and inside it one row per cause with what it sets
// off, drawn by the very same code (ruleBox), so the two can never differ and every button works here as it does there.
//
//     [ find a piece…                         ]                      3 encounters · 11 wires
//     ┌ 1  Trigger Box → Fire Wall, Stalfos…            5 pieces   [Show]
//     │  WHEN [Trigger Box]                         +
//     │    →  Turn on · Fire Wall      (pin)(camera) ×
//     │    →  Appear · Stalfos 1                     ×
//     │  WHEN [Stalfos 1] [Stalfos 2]  ALL          +
//     │    →  Turn off · Fire Wall                   ×
//     └
// A name clicked: that piece is selected and the camera goes to it. Show: the whole encounter selected and framed. Nothing here is saved on its own: it is
// read from the wires each time it is drawn.
// A second tab, "Saved": what the player's save remembers of the level (a design decision, 2026-11-15). Every outcome that stays done is one saved flag (oot/savedflags.py);
// the tab reads the save slots (GET /api/saved, oot/savedstate.py: read only) and says for each outcome of the last Play whether the newest save has it:
// Done, Not yet, or Not in this save. "Start fresh" makes every outcome start again from the next Play (the flags are renamed; no save file is written).
//   installWiring(editor, changes, {encounter, api}) → {open, close, toggle, isOpen, groups(), saved(), view, dispose}
import { h } from "./dom.js";
import { makeWindow } from "../win.js";
import { wiEl, fxOf } from "./wireicons.js";

// the camera's "look at this piece" (camera.js needs the app's own view, so it is fetched when first wanted: a page without the view simply does not move)
const lookAt = (a) => import("../camera.js").then((m) => m.frame(a)).catch(() => {});

const NAME = "Wiring";
const ICON = '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="3.5" cy="12.5" r="1.6"/><circle cx="12.5" cy="3.5" r="1.6"/><path d="M4.8 11.6c3.2-.8 3.4-3.6 4.6-4.9 .8-.9 1.4-1.4 2-1.9"/></svg>';

export function installWiring(editor, changes, { encounter, api = null } = {}) {
  const offs = [];
  let win = null, railBtn = null, q = "";
  let view = "wires", saved = null, asking = false, sure = false;      // (saved: the last answer of GET /api/saved, or {error})
  const ask = api || ((url, body) => fetch(url, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined)
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status))))));
  const toast = (m, k = "info") => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, { ms: 6000 }) : undefined);
  const E = encounter;
  const obj = (x) => editor.objects.get(x);
  const name = (x) => (E && E.name ? E.name(x) : (obj(x) || {}).type || "object");
  const others = () => [editor.maker && editor.maker.toolbox, changes.wordsPanel].filter(Boolean);

  function make() {
    if (win) return win;
    win = makeWindow({ id: "wiring", title: NAME, sub: "This area's wires", width: 560, height: 680, cls: "wd wr", panel: "left" });
    win.body.classList.add("wd-body");
    return win;
  }
  function rail() {
    const r = document.getElementById("railleft");
    if (!r || railBtn) return;
    railBtn = h("button.railbtn", { type: "button", id: "wiringbtn", "aria-label": NAME });
    railBtn.innerHTML = ICON;
    railBtn.dataset.tip = `${NAME}`;
    railBtn.onclick = () => (isOpen() ? close() : show());
    r.append(railBtn);
  }
  const isOpen = () => !!win && win.isOpen;
  const all = () => { try { return E && E.groups ? E.groups() : []; } catch (e) { return []; } };
  const wiresIn = (rules) => rules.reduce((n, r) => n + r.actions.length * r.sources.length, 0);
  function paintRail() {
    if (!railBtn) return;
    railBtn.classList.toggle("on", isOpen());
    railBtn.setAttribute("aria-expanded", String(isOpen()));
    railBtn.classList.toggle("has", all().length > 0);
  }
  function show() {
    make();
    for (const o of others()) if (o.isOpen) { if (o === changes.wordsPanel && o.win) o.win.close(); else o.close(); }      // (one panel in the left dock at a time)
    win.open();
    repaint();
    return api_;
  }
  function close() { if (win) win.close(); paintRail(); const tb = editor.maker && editor.maker.toolbox; if (tb && !tb.isOpen) tb.open(); return api_; }
  // (the Toolbox or Words opened while Wiring shows: Wiring steps back)
  const onDock = () => { if (isOpen() && others().some((o) => o.isOpen)) win.close(); paintRail(); };
  addEventListener("dock:changed", onDock);
  offs.push(() => removeEventListener("dock:changed", onDock));

  // a name clicked: the piece is selected and looked at (its card opens on its own Encounter tab when the piece panel shows)
  function goTo(x) {
    const a = obj(x);
    if (!a) return;
    if (editor.select) editor.select([x]);
    lookAt(a);
  }
  function showGroup(g) {
    if (editor.select) editor.select(g.filter((x) => obj(x)));
    const a = obj(g[0]);
    if (a) lookAt(a);
  }
  // what an encounter is, in a line: its first cause and what that sets off
  function title(rules, g) {
    const r = rules[0];
    if (!r) return name(g[0]);
    const from = r.sources.length > 2 ? `${name(r.sources[0].hash)} +${r.sources.length - 1}` : r.sources.map((s) => name(s.hash)).join(", ");
    const to = [...new Set(rules.flatMap((x) => x.actions.map((a) => name(a.target))))];
    return `${from} → ${to.slice(0, 2).join(", ")}${to.length > 2 ? "…" : ""}`;
  }
  const hit = (g) => { const t = q.trim().toLowerCase(); return !t || g.some((x) => name(x).toLowerCase().includes(t)) || (E.rulesOf(g) || []).some((r) => r.actions.some((a) => fxOf(a.then).label.toLowerCase().includes(t))); };

  function card(g, i) {
    const rules = E.rulesOf(g);
    const kinds = [...new Set(rules.flatMap((r) => r.sources.map((s) => s.when)))].slice(0, 4);
    const box = h("section.wr-card", { "data-k": "wiring-card", "data-i": String(i) },
      h("header.wr-head",
        h("span.wr-no", String(i + 1)),
        h("span.wr-kinds", ...kinds.map((k) => wiEl(k))),
        h("span.wr-title", { title: title(rules, g) }, title(rules, g)),
        h("span.wd-n", { title: `${g.length} objects, ${wiresIn(rules)} wires` }, String(g.length)),
        h("button.z-btn.sm", { type: "button", "data-k": "wiring-show", title: "Select its objects", onclick: () => showGroup(g) }, "Show")),
      h("div.wr-rules", ...rules.map((r) => E.ruleBox(r, null, goTo))));
    return box;
  }
  // ---- Saved: what the save remembers ----
  function loadSaved() {
    if (asking) return Promise.resolve(saved);
    asking = true;
    return ask("/api/saved").then((r) => { saved = r; }, (e) => { saved = { error: String(e && e.message || e) }; }).then(() => { asking = false; paint(); return saved; });
  }
  const STATE = { 1: ["Done", "done", "Done in newest save"],
    0: ["Not yet", "notyet", "Not done yet"],
    none: ["Not in this save", "none", "Save lacks this level"] };
  function savedView() {
    const s = saved;
    if (!s) return [h("div.wd-empty", "Reading your saves…")];
    if (s.error) return [h("div.wd-empty", "Your saves could not be read.", h("br"), h("button.z-btn.sm", { type: "button", onclick: () => { saved = null; paint(); loadSaved(); } }, "Try again"))];
    const kept = (s.rows || []).filter((r) => !r.resets);
    const newest = (s.slots || []).find((x) => x.has) || (s.slots || [])[0];
    const out = [h("p.wr-lead", "Read only, from your saves")];
    out.push(h("div.wd-bar", h("span.wd-count", { "data-k": "saved-count" }, !s.built ? "Play the level once first"
      : kept.length ? `${s.level || "This level"} · ${s.done} of ${kept.length} done${newest ? ` · newest save ${newest.when}` : ""}` : `${s.level || "This level"}: nothing stays done yet`),
      h("button.z-btn.sm", { type: "button", "data-k": "saved-refresh", title: "", onclick: () => { saved = null; paint(); loadSaved(); } }, "Refresh")));
    if (kept.length && !(s.slots || []).some((x) => x.has))
      out.push(h("div.wr-note", { "data-k": "saved-none" }, "No save has this level yet."));
    for (const r of kept) {
      const st = STATE[r.now === null || r.now === undefined ? "none" : r.now];
      const per = (s.slots || []).map((x, i) => `${x.when}: ${r.values[i] === 1 ? "done" : r.values[i] === 0 ? "not yet" : "not in it"}`).join("\n");
      const go = r.piece && obj(r.piece) ? () => goTo(r.piece) : null;
      const label = r.named ? r.label : go ? `${name(r.piece)}: ${r.words}` : r.label;      // (a piece of the area that shows now is named; one of another area is said by what happened)
      out.push(h("div.wr-saved", { "data-k": "saved-row", "data-now": String(r.now), title: `${st[2]}\n\nEach save:\n${per}` },
        wiEl("pin"),
        go ? h("button.oe-enc-name.wr-saved-l", { type: "button", title: "Go to this object", onclick: go }, label) : h("span.wr-saved-l", r.set && !r.named ? `${label} (${String(r.set).split("/")[0].replace(/([a-z])([A-Z])/g, "$1 $2")})` : label),
        h("span.wr-state." + st[1], st[0])));
    }
    if (kept.length) {
      const name = s.level;
      out.push(h("div.wr-fresh", { "data-k": "saved-fresh" },
        sure ? h("span.wr-fresh-q", "Start everything in this level again?") : h("span.wr-fresh-q", "Testing the same thing again?"),
        sure ? h("button.z-btn.sm.primary", { type: "button", "data-k": "saved-fresh-yes", onclick: () => {
          sure = false;
          ask("/api/saved", { fresh: true, name }).then(() => { toast("Level starts fresh next Play. Save untouched."); saved = null; paint(); loadSaved(); },
            () => { toast("That did not work: nothing was changed.", "warn"); paint(); });
        } }, "Yes, start fresh") : h("button.z-btn.sm", { type: "button", "data-k": "saved-fresh-ask", disabled: !name, title: "Starts again next Play",
          onclick: () => { sure = true; paint(); } }, "Start fresh"),
        sure ? h("button.z-btn.sm", { type: "button", onclick: () => { sure = false; paint(); } }, "No") : null,
        s.fresh ? h("span.wd-kind", `started fresh ${s.fresh} time${s.fresh === 1 ? "" : "s"}`) : null));
    }
    out.push(h("p.wr-lead.quiet", "Saving another level resets this one."));
    return out;
  }
  function tabs(n) {
    const tab = (id, label, count) => h("button.wd-tab" + (view === id ? ".on" : ""), { type: "button", role: "tab", "data-k": "wiring-tab", "data-view": id,
      onclick: () => { view = id; sure = false; if (id === "saved") { saved = null; loadSaved(); } paint(); } }, label, count ? h("span.wd-n", String(count)) : null);
    return h("div.wd-tabs", { role: "tablist" }, tab("wires", "Wires", n), tab("saved", "Saved", 0));
  }

  function paint() {
    if (!win || !win.isOpen) { paintRail(); return; }
    if (view === "saved") {
      const top = win.body.scrollTop;
      win.body.replaceChildren(tabs(all().length), h("div.wd-view.saved", ...savedView().filter(Boolean)));
      win.body.scrollTop = top;
      paintRail();
      return;
    }
    const at = win.body.scrollTop, focus = document.activeElement && document.activeElement.closest && document.activeElement.closest(".wr-search") ? document.activeElement.selectionStart : null;
    const gs = all(), shown = gs.filter(hit);
    const wires = gs.reduce((n, g) => n + wiresIn(E.rulesOf(g)), 0);
    const inp = h("input", { type: "search", placeholder: "Find an object or action", value: q, "aria-label": "Find in the wiring",
      oninput: (e) => { q = e.target.value; paint(); }, onkeydown: (e) => e.stopPropagation() });
    const body = [
      tabs(gs.length),
      h("div.wd-search.wr-search", inp),
      h("div.wd-bar", h("span.wd-count", { "data-k": "wiring-count" }, gs.length ? `${gs.length} encounter${gs.length === 1 ? "" : "s"} · ${wires} wire${wires === 1 ? "" : "s"}${shown.length !== gs.length ? ` · ${shown.length} shown` : ""}` : "")),
      ...(gs.length ? (shown.length ? shown.map((g) => card(g, gs.indexOf(g))) : [h("div.wd-empty", `Nothing wired matches “${q}”.`)])
        : [h("div.wd-empty", { "data-k": "wiring-empty" }, "Nothing wired yet.", h("br"), "Make wires in Logic.")]),
    ];
    win.body.replaceChildren(...body);
    win.body.scrollTop = at;
    if (focus !== null) { inp.focus({ preventScroll: true }); try { inp.setSelectionRange(focus, focus); } catch (e) { /* ignore */ } }
    paintRail();
  }
  // (the view keeps its own list of the wires and brings it up to date a moment after a change: drawn now, and once more when that has happened)
  let again = 0;
  const repaint = () => { paint(); clearTimeout(again); again = setTimeout(paint, 180); };
  if (changes.on) offs.push(changes.on("changes:updated", repaint));
  offs.push(() => clearTimeout(again));

  rail();
  paintRail();
  const api_ = { open: show, close, toggle: () => (isOpen() ? close() : show()), groups: all,
    saved: () => { view = "saved"; show(); return loadSaved(); },
    get isOpen() { return isOpen(); }, get win() { return win; }, get view() { return view; },
    dispose() { for (const o of offs) { try { if (typeof o === "function") o(); } catch (e) { /* ignore */ } } if (railBtn) railBtn.remove(); if (win) win.dispose(); } };
  return api_;
}

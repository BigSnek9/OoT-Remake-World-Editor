// THE LIGHT ZONE: its look (a design decision, 2026-11-24: a box that changes the lighting inside it, so rooms in a dark one can look like the Forest
// Temple; one box with presets anyone can change, its options in the Properties panel, with presets that can be saved; restyled the same day in the
// house style).
// A Light Zone is the Logic Boxes tab's periwinkle ball (../logicbox.js): the game's own look-zone actor with a mark on its add, `lightZone: {look, full, tweak}`
// (changes.js setLightZone). The build makes it the game's look zone of that kind, with its module and group (oot/lightzone.py). Here: its Look tab in Properties.
//   Look        a button with the look's name, its group and whether it has the sun; it opens the picker: a search over every look, the user's
//               presets first (each with a bin), then the game's groups with their counts (GET /api/looks; names oot/where.py look_name). Arrows
//               and Enter pick, Esc closes. The preset it is now under it: Save Preset (Save As when it is one) and Delete.
//   Strength    Full Strength: how much of the ball has the whole look (past it the look fades into the area's toward the edge)
//   Settings    for a one-place look, its own settings: each a row, its number (typed: a comma is a point, up and down step, Esc puts back) and a
//               slider over the game's own range with a mark at the look's own value; Reset shows when it differs. Only what that look has
// Save Preset keeps the look and its settings under a name for every mod (POST /api/looks/mine: kit/looks_mine.json; a name taken, any case,
// is replaced: the dialog says so). Each pick, slider let go, step or number typed is one undo step. Picking another look starts its settings
// again from that look's own. The right-click row "Look: <name>" opens the tab.
//   installLightZones(editor, changes, {addMenuItem, properties}) → {ready, isZone(object), of(hash), words(hash), presets(), openPicker(hash), dispose}
import { h, dialog } from "./dom.js";
import { openMenu, closeMenu } from "../ui.js";
import { helpMark } from "../tips.js";

// the settings an own look may change (oot/lightzone.py TWEAKS), in plain words. `curve`: the slider runs on the cube of its place (a range of
// 0 to 700,000 where the game's dark places sit near 0)
const FIELDS = [
  { f: "ExposureValue", name: "Exposure", tip: "The camera's exposure. The game's dungeons and caves use about 3, its sunny fields up to 18." },
  { f: "BgDifIntensity", name: "Sun", tip: "The sun's light. 0 in every dungeon and cave of the game.", curve: true },
  { f: "HemiLightIntensity", name: "Sky Light", tip: "Light from the sky and the ground around.", curve: true },
  { f: "AmbientIntensity", name: "Ambient", tip: "Light that comes from everywhere.", curve: true },
  { f: "WhiteBalanceTemperature", name: "White Balance", unit: "K", tip: "In kelvin. Lower looks warmer, higher looks colder." },
  { f: "FogStart", name: "Fog Start", unit: "m", tip: "Where the fog starts." },
  { f: "FogEnd", name: "Fog End", unit: "m", tip: "Where the fog is thickest." },
  { f: "BloomIntensity", name: "Glow", tip: "How much bright things glow." },
];
const STEPS = 1000;
const r4 = (v) => Math.round(v * 1e4) / 1e4;
const sameTweak = (a, b) => { const x = a || {}, y = b || {}; const k = Object.keys(x); return k.length === Object.keys(y).length && k.every((f) => Math.abs(x[f] - y[f]) < 1e-6); };
const parseNum = (s) => { const t = String(s).trim().replace(",", "."); return t === "" || !/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(t) ? NaN : Number(t); };      // (a comma is a point)
const ICON = {
  sun: '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="3"/><path d="M8 1.2v1.6M8 13.2v1.6M1.2 8h1.6M13.2 8h1.6M3.2 3.2l1.1 1.1M11.7 11.7l1.1 1.1M3.2 12.8l1.1-1.1M11.7 4.3l1.1-1.1"/></svg>',
  shade: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M12.8 10.2A5.6 5.6 0 015.8 3.2a5.6 5.6 0 107 7z"/></svg>',
  star: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.8l1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.6l-3.8 2 .7-4.3-3.1-3 4.3-.6z"/></svg>',
  chev: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4.5 6.5L8 10l3.5-3.5"/></svg>',
  reset: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.2 6.2A5 5 0 113 9.6"/><path d="M3 2.8v3.6h3.6"/></svg>',
  trash: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5"/></svg>',
  look: '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.2"/><path d="M8 2.8v10.4"/></svg>',
  find: '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.2"/><path d="M10.2 10.2L13.5 13.5"/></svg>',
};
// (each picture read once, then copied: the picker draws one per row, hundreds at a time)
const ICON_EL = new Map();
const ico = (k, cls = "oe-lz-ic") => {
  let svg = ICON_EL.get(k);
  if (!svg) { const t = document.createElement("template"); t.innerHTML = ICON[k]; svg = t.content.firstChild; ICON_EL.set(k, svg); }
  const s = h("span." + cls, { "aria-hidden": "true" });
  s.append(svg.cloneNode(true));
  return s;
};
// a look's mark: the sun when it has it, the shade when it has none (the game's dungeons and caves), plain when the look does not say (indoor,
// by the hour, weather: those lay over the area's own sun)
const sunIco = (sun, base) => (sun === false ? ico("shade", base + ".shade") : sun === true ? ico("sun", base + ".sun") : ico("look", base));
let uid = 0;

export function installLightZones(editor, changes, { addMenuItem = null, properties = null, fetchLooks = null } = {}) {
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : undefined);
  const obj = (hash) => editor.objects.get(hash);
  const json = (r) => r.json().catch(() => ({})).then((j) => (r.ok ? j : Promise.reject(new Error((j && j.message) || `HTTP ${r.status}`))));
  let data = null, mine = [], failed = false;
  const byId = new Map();      // (look id -> {look, group})
  let ready = null;
  const rerender = () => { if (properties) properties.rerender(); };
  // (the lists, once, kept for every zone. Failed: said in the tab with a Retry, not asked again on every paint)
  const load = () => (ready || (ready = Promise.all([
    (fetchLooks || (() => fetch("/api/looks").then(json)))(),
    fetch("/api/looks/mine").then(json).catch(() => ({ presets: [] })),
  ]).then(([j, m]) => {
    data = j && Array.isArray(j.groups) ? j : null;
    failed = !data;
    mine = (m && Array.isArray(m.presets) && m.presets) || [];
    byId.clear();
    if (data) for (const g of data.groups) for (const l of g.looks) byId.set(l.id, { look: l, group: g });
    rerender();
    return data;
  }).catch(() => { ready = null; failed = true; rerender(); return null; })));
  const retry = () => { failed = false; ready = null; rerender(); load(); };
  const isZone = (a) => !!a && !!a.lightZone && typeof a.lightZone === "object";
  const ours = (a) => isZone(a) && a.added === true && !!a.storeHash;
  const of = (hash) => { const a = obj(hash); return isZone(a) ? a.lightZone : null; };
  const lookId = (z) => (z && z.look) || (data && data.default) || "place/Default";
  const lookName = (id) => { const e = byId.get(id); return e ? e.look.name : String(id || "").split("/").pop(); };
  // the saved preset a zone is now (its look and settings the same), or null
  const presetOf = (z) => mine.find((p) => p.look === lookId(z) && sameTweak(p.tweak, z && z.tweak)) || null;
  function words(hash) {
    const z = of(hash);
    if (!z) return "";
    const p = presetOf(z);
    if (p) return p.name;
    return lookName(lookId(z)) + (z.tweak && Object.keys(z.tweak).length ? " (changed)" : "");
  }
  function put(hash, next, what) {
    const a = obj(hash);
    if (!ours(a)) return false;
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    try { changes.gesture(what, () => changes.store.setLightZone(a.storeHash, next)); }
    catch (e) { toast(`Not changed: ${e.message}`, "error"); return false; }
    return true;
  }
  // a look picked (a game look, or "preset:<id>"): one undo step; the same look again with nothing changed is nothing
  function pick(hash, v) {
    const cur = of(hash) || {};
    if (String(v).startsWith("preset:")) {
      const p = mine.find((x) => `preset:${x.id}` === v);
      if (!p) return false;
      if (p.look === lookId(cur) && sameTweak(p.tweak, cur.tweak) && (p.full === undefined || p.full === cur.full)) return false;
      return put(hash, { look: p.look, tweak: p.tweak || {}, full: p.full !== undefined ? p.full : cur.full }, `Light Zone: ${p.name}`);
    }
    if (v === lookId(cur) && !(cur.tweak && Object.keys(cur.tweak).length)) return false;
    return put(hash, { look: v, full: cur.full }, `Light Zone: ${lookName(v)}`);
  }

  // ---- presets: saved in the app's own dialog; a name another preset has (any case) is said, and the button says Replace
  async function savePreset(hash) {
    const z = of(hash);
    if (!z) return null;
    const was = presetOf(z);
    const input = h("input.z-input", { type: "text", maxLength: 60, value: was ? `${was.name} 2` : lookName(lookId(z)), "aria-label": "Preset name", "data-k": "lz-preset-name", autocomplete: "off", spellcheck: "false" });
    const over = h("div.oe-lz-over", { hidden: true, "data-k": "lz-preset-over" });
    const err = h("div.z-field-say", { hidden: true });
    const taken = () => { const n = input.value.split(/\s+/).filter(Boolean).join(" ").toLowerCase(); return n ? mine.find((p) => p.name.toLowerCase() === n) || null : null; };
    let busy = false;
    const d = dialog({ title: "Save Preset", width: 380, body: h("div.z-field.oe-lz-dlg",
      h("div.z-field-top", h("span.z-field-name", "Name")), input, over, err,
      h("div.z-field-sub", "For every mod. A zone keeps its own copy of the look, so changing or deleting the preset later leaves placed zones as they are.")),
    buttons: [{ label: "Cancel" }, { label: "Save", primary: true, onclick: async () => {
      if (busy) return false;
      const name = input.value.split(/\s+/).filter(Boolean).join(" ");
      if (!name) { err.hidden = false; err.textContent = "A preset needs a name."; input.focus(); return false; }
      const cur = of(hash) || z;
      const body = { name, look: lookId(cur), tweak: cur.tweak || {} };
      busy = true;
      const b = d.el.querySelector(".oe-primary");
      if (b) { b.disabled = true; b.textContent = "Saving…"; }
      try {
        const r = await fetch("/api/looks/mine", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(json);
        mine = r.presets || mine;
        toast(`Saved the preset ${name}.`, "info", { ms: 3000 });
        rerender();
      } catch (e) {
        busy = false;
        if (b) { b.disabled = false; check(); }
        err.hidden = false; err.textContent = `Not saved: ${e.message}`;
        return false;
      }
      return true;
    } }] });
    const check = () => {
      const t = taken(), b = d.el.querySelector(".oe-primary");
      over.hidden = !t;
      if (t) over.textContent = `${t.name} is a preset already: saving replaces it.`;
      if (b && !busy) b.textContent = t ? "Replace" : "Save";
      err.hidden = true;
    };
    input.addEventListener("input", check);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); const b = d.el.querySelector(".oe-primary"); if (b && !b.disabled) b.click(); } });
    check();
    setTimeout(() => { try { input.focus(); input.select(); } catch (e) { /* */ } }, 0);
    return d;
  }
  function deletePreset(p) {
    return dialog({ title: "Delete Preset", width: 380, body: h("p.oe-lz-dlg-p", "Delete the preset ", h("b", p.name), "? Zones that use it keep their look. This can't be undone."),
      buttons: [{ label: "Cancel" }, { label: "Delete", danger: true, onclick: async () => {
        try {
          const r = await fetch("/api/looks/mine/delete", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: p.id }) }).then(json);
          mine = r.presets || [];
          rerender();
        } catch (e) { toast(`Not deleted: ${e.message}`, "error"); }
        return true;
      } }] });
  }

  // ---- the picker: the user's presets, then the game's looks by group; a search over names, files and groups. Its rows are made when it opens
  // (about 260; a search shows and hides them, it makes nothing)
  function openPicker(hash, anchor) {
    if (!data || !anchor) return null;
    const z = of(hash) || {}, id = lookId(z), now = presetOf(z);
    const listId = `lz-list-${++uid}`;
    const rows = [];      // {el, hay, v, group}
    let act = null;
    const q = h("input.oe-lz-q", { type: "search", placeholder: "Find a look", "aria-label": "Find a look", "data-k": "lz-find", autocomplete: "off", spellcheck: "false",
      role: "combobox", "aria-expanded": "true", "aria-controls": listId, "aria-autocomplete": "list" });
    const list = h("div.oe-lz-list", { role: "listbox", id: listId, "aria-label": "Looks" });
    const none = h("div.oe-lz-empty", { hidden: true });
    const groups = [];      // {head, count, rows: []}
    const choose = (v) => { closeMenu(); pick(hash, v); };
    const setAct = (r, scroll = true) => {
      if (act) act.el.classList.remove("active");
      act = r;
      if (!r) { q.removeAttribute("aria-activedescendant"); return; }
      r.el.classList.add("active");
      q.setAttribute("aria-activedescendant", r.el.id);
      if (scroll) r.el.scrollIntoView({ block: "nearest" });
    };
    const row = (g, v, name, meta, { hay, on, sun, tip, trash } = {}) => {
      const el = h("div.oe-lz-opt" + (on ? ".on" : ""), { role: "option", id: `${listId}-${rows.length}`, "aria-selected": String(!!on), "data-k": "lz-opt", "data-v": v,
        "data-tip": tip || name },
        sun === undefined ? ico("star", "oe-lz-oi.star") : sunIco(sun, "oe-lz-oi"),
        h("span.oe-lz-on", name), meta ? h("span.oe-lz-om", meta) : null, trash || null);
      const r = { el, hay: `${name} ${hay || ""}`.toLowerCase(), v, g };
      el.addEventListener("pointermove", () => { if (act !== r) setAct(r, false); });
      el.addEventListener("click", (e) => { if (e.target.closest(".oe-lz-x")) return; choose(v); });
      rows.push(r); g.rows.push(r);
      return el;
    };
    const group = (name, n) => {
      const count = h("span.oe-lz-gn", String(n));
      const head = h("div.oe-lz-gh", { role: "presentation" }, h("span.oe-lz-gt", name), count);
      const g = { head, count, rows: [], hint: null };
      groups.push(g);
      list.append(head);
      return g;
    };
    // (my presets: always a group, its words when there is none, so the user sees where they go)
    const pg = group("My Presets", mine.length);
    if (!mine.length) { pg.hint = h("div.oe-lz-hint", "None yet. Set a look, then Save Preset."); list.append(pg.hint); }
    for (const p of mine) {
      const x = h("button.oe-lz-x", { type: "button", tabindex: "-1", "aria-label": `Delete the preset ${p.name}`, "data-tip": "Delete this preset", "data-k": "lz-opt-del",
        onclick: (e) => { e.stopPropagation(); closeMenu(); deletePreset(p); } }, ico("trash"));
      const ch = Object.keys(p.tweak || {}).length;
      list.append(row(pg, `preset:${p.id}`, p.name, lookName(p.look), { on: !!now && now.id === p.id, trash: x, hay: `${lookName(p.look)} ${p.look} my presets`,
        tip: `${p.name}: ${lookName(p.look)}${ch ? `, ${ch} setting${ch === 1 ? "" : "s"} changed` : ""}` }));
    }
    for (const gr of data.groups) {
      if (!gr.looks.length) continue;
      const g = group(gr.name, gr.looks.length);
      for (const l of gr.looks) {
        const file = l.id.split("/").pop();
        list.append(row(g, l.id, l.name, "", {      // (no sun: its mark says it, and its tip)
           on: !now && l.id === id, sun: l.sun === undefined ? null : l.sun, hay: `${file} ${gr.name}`,
          tip: `${l.name} (${gr.name}${l.sun === false ? ", no sun" : ""}). Game file ${file}` }));
      }
    }
    list.append(none);
    const filter = () => {
      const want = q.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      let shown = 0;
      for (const g of groups) {
        let n = 0;
        for (const r of g.rows) { const ok = want.every((w) => r.hay.includes(w)); if (r.el.hidden === ok) r.el.hidden = !ok; if (ok) n++; }
        g.count.textContent = String(n);
        g.head.hidden = want.length ? n === 0 : false;
        if (g.hint) g.hint.hidden = !!want.length;
        shown += n;
      }
      none.hidden = shown > 0;
      if (!shown) none.textContent = `No look matches “${q.value.trim()}”.`;
      if (!act || act.el.hidden) setAct(rows.find((r) => !r.el.hidden) || null);
    };
    let ft = 0;
    q.addEventListener("input", () => { clearTimeout(ft); ft = setTimeout(filter, 60); });      // (a moment after the typing stops)
    const step = (d) => {
      const vis = rows.filter((r) => !r.el.hidden);
      if (!vis.length) return;
      const i = act ? vis.indexOf(act) : -1;
      setAct(vis[Math.max(0, Math.min(vis.length - 1, i < 0 ? (d > 0 ? 0 : vis.length - 1) : i + d))]);
    };
    q.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); step(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); step(-1); }
      else if (e.key === "PageDown") { e.preventDefault(); step(8); }
      else if (e.key === "PageUp") { e.preventDefault(); step(-8); }
      else if (e.key === "Enter") { e.preventDefault(); clearTimeout(ft); filter(); if (act) choose(act.v); }
    });
    const back = anchor;
    const box = openMenu(anchor, (b) => {
      b.classList.add("oe-lz-menu");
      b.setAttribute("data-k", "lz-picker");
      b.style.maxHeight = `${Math.max(220, Math.min(460, innerHeight - 16))}px`;
      b.append(h("div.oe-lz-qbox", ico("find", "oe-lz-qi"), q), list);
    }, { width: Math.max(280, Math.round(anchor.getBoundingClientRect().width)), role: "dialog", cls: "oe-lz-pop",
      onClose: () => { clearTimeout(ft); if (box && box.contains(document.activeElement) && back.isConnected) back.focus({ preventScroll: true }); } });
    if (!box) return null;
    box.setAttribute("aria-label", "Pick a look");
    const cur = rows.find((r) => r.el.classList.contains("on")) || null;
    setAct(cur || rows[0] || null, false);
    if (cur) cur.el.scrollIntoView({ block: "center" });
    q.focus();
    return box;
  }

  // ---- the Look tab
  const pos = (f, t) => { const r = data.tweak[f.f]; const k = f.curve ? t * t * t : t; return r.min + (r.max - r.min) * k; };
  const place = (f, v) => { const r = data.tweak[f.f]; const k = r.max > r.min ? Math.min(1, Math.max(0, (v - r.min) / (r.max - r.min))) : 0; return f.curve ? Math.cbrt(k) : k; };
  const show = (v) => String(r4(v));
  // one setting: its name (a dot while it differs from the look's own), its number and unit, a Reset when it differs; under it the slider over the
  // game's range with a mark at the look's own. One undo step when the slider is let go, a number typed or a step taken
  function field({ name, key, tip, unit = "", value, own, at, from, lo, hi, nudge, changed, ro, set, reset }) {
    const num = h("input.z-input.oe-lz-num", { type: "text", inputmode: "decimal", autocomplete: "off", spellcheck: "false", value: show(value), disabled: ro,
      "aria-label": name, "data-k": `${key}-num` });
    const r = h("input.z-slider.oe-lz-sl", { type: "range", min: "0", max: String(STEPS), step: "1", value: String(Math.round(at(value) * STEPS)), disabled: ro,
      "aria-label": name, "aria-valuetext": `${show(value)}${unit ? " " + unit : ""}`, "data-k": key });
    const fill = () => r.style.setProperty("--p", `${(Number(r.value) / STEPS) * 100}%`);
    fill();
    let shown = num.value;
    const take = (n) => {
      if (!Number.isFinite(n)) { num.value = shown; num.classList.add("bad"); setTimeout(() => num.classList.remove("bad"), 600); return false; }
      n = r4(Math.max(lo, Math.min(hi, n)));
      num.value = show(n); shown = num.value;      // (as it is kept: "1,5" reads 1.5, past the range its end)
      if (Math.abs(n - value) > 1e-9) { set(n); return true; }
      r.value = String(Math.round(at(value) * STEPS)); fill();
      return false;
    };
    r.addEventListener("input", () => { num.value = show(from(Number(r.value) / STEPS)); fill(); });
    r.addEventListener("change", () => take(from(Number(r.value) / STEPS)));
    num.addEventListener("focus", () => { shown = num.value; num.select(); });
    num.addEventListener("change", () => take(parseNum(num.value)));
    num.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); num.blur(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); num.value = shown; num.blur(); }
      else if (e.key === "ArrowUp" || e.key === "ArrowDown") { e.preventDefault(); const v = parseNum(num.value); take(nudge(Number.isFinite(v) ? v : value, e.key === "ArrowUp" ? 1 : -1, e.shiftKey)); }
    });
    const ownAt = Math.round(Math.max(0, Math.min(1, at(own))) * 1e4) / 1e4;
    return h("div.oe-lz-row" + (changed ? ".changed" : ""), { "data-setting": key },
      h("div.oe-lz-top",
        h("span.oe-lz-n", h("i.oe-lz-dot", { "aria-hidden": "true" }), h("span.oe-lz-nt", { "data-tip": name }, name)),
        tip ? helpMark(tip) : null,
        h("span.oe-lz-grow"),
        h("label.oe-lz-numbox", num, unit ? h("span.oe-lz-unit", unit) : null),
        h("button.oe-lz-reset", { type: "button", "data-act": "reset", "data-k": `${key}-reset`, disabled: ro || !changed, "aria-label": `Reset ${name}`,
          "data-tip": `Back to the look's own: ${show(own)}${unit ? " " + unit : ""}`, onclick: reset }, ico("reset"))),
      h("div.oe-lz-track", { style: `--own:${ownAt}` }, r, h("i.oe-lz-mark", { "aria-hidden": "true" })));
  }
  function render(host, a, ctx) {
    const hash = a.hash, z = of(hash) || {}, ro = !!(ctx && ctx.readOnly) || !!changes.readOnly;
    host.append(h("h3.oe-props-h", "Look"), h("p.oe-props-lead", "Inside the ball the game takes this look, fading into the area's own toward the edge."));
    if (!data) {
      if (failed) host.append(h("div.oe-lz-state.bad", { "data-k": "lz-failed" }, h("span", "The game's looks could not be read. Is the server running?"),
        h("button.z-btn.sm", { type: "button", "data-k": "lz-retry", onclick: retry }, "Retry")));
      else { host.append(h("div.oe-lz-state", { "data-k": "lz-reading" }, h("i.oe-lz-spin", { "aria-hidden": "true" }), h("span", "Reading the game's looks…"))); load(); }
      return;
    }
    const wrap = h("div.oe-lz");
    host.append(wrap);
    const id = lookId(z), now = presetOf(z), e = byId.get(id), changed = Object.keys(z.tweak || {});
    // the look: one button, its name, its group (or the preset's look), the sun
    const meta = now ? `Preset · ${lookName(id)}` : e ? `${e.group.name}${e.look.sun === false ? " · No sun" : ""}` : "Not in this game's list";
    const name = now ? now.name : e ? e.look.name : id;
    const btn = h("button.oe-lz-pick", { type: "button", "data-k": "lz-look", disabled: ro, "aria-haspopup": "dialog", "aria-expanded": "false",
      "aria-label": `Look: ${name}. ${meta}`, "data-tip": `${name} (${meta})` },
      now ? ico("star", "oe-lz-pi.star") : sunIco(e ? e.look.sun : null, "oe-lz-pi"),
      h("span.oe-lz-pt", h("span.oe-lz-pn", name), h("span.oe-lz-pm", meta + (changed.length && !now ? ` · ${changed.length} changed` : ""))),
      ico("chev", "oe-lz-pc"));
    btn.addEventListener("click", () => openPicker(hash, btn));
    btn.addEventListener("keydown", (ev) => { if ((ev.key === "ArrowDown" || ev.key === "Enter" || ev.key === " ") && !ro) { ev.preventDefault(); openPicker(hash, btn); } });
    // its preset: the one it is, or a Save
    const bar = now
      ? h("div.oe-lz-preset", { "data-k": "lz-preset" }, h("span.oe-lz-pl", "Preset"), h("span.oe-lz-pv", { "data-tip": now.name }, now.name), h("span.oe-lz-grow"),
        h("button.z-btn.sm.quiet", { type: "button", "data-act": "lz-save", "data-k": "lz-save", disabled: ro, "data-tip": "Keep this look under another name, for every mod", onclick: () => savePreset(hash) }, "Save As"),
        h("button.oe-lz-reset.del", { type: "button", "data-act": "lz-delete", "data-k": "lz-delete", "aria-label": `Delete the preset ${now.name}`, "data-tip": `Delete the preset ${now.name}`, onclick: () => deletePreset(now) }, ico("trash")))
      : h("div.oe-lz-preset", { "data-k": "lz-preset" }, h("span.oe-lz-pl", "Preset"), h("span.oe-lz-pv.none", "Not saved"), h("span.oe-lz-grow"),
        h("button.z-btn.sm", { type: "button", "data-act": "lz-save", "data-k": "lz-save", disabled: ro, "data-tip": "Keep this look and its settings under a name, for every mod", onclick: () => savePreset(hash) }, "Save Preset"));
    wrap.append(h("div.oe-lz-card", btn, bar));
    // strength
    const dflt = data.full || 0.6, full = Number.isFinite(+z.full) ? +z.full : dflt, fullPct = Math.round(full * 100);
    wrap.append(h("div.oe-lz-h", h("span.oe-lz-ht", "Strength")),
      field({ name: "Full Strength", key: "lz-full", unit: "%", value: fullPct, own: Math.round(dflt * 100), lo: 5, hi: 100, ro,
        at: (v) => (v - 5) / 95, from: (t) => Math.round(5 + t * 95), nudge: (v, d, fine) => Math.round(v) + d * (fine ? 1 : 5),
        changed: z.full !== undefined && Math.abs(full - dflt) > 1e-6,
        tip: `How much of the ball has the whole look. Past it the look fades into the area's own toward the edge. The game's own zones: about ${Math.round(dflt * 100)}%.`,
        set: (n) => put(hash, { ...(of(hash) || {}), full: n / 100 }, "Light Zone: full strength"),
        reset: () => { const c = { ...(of(hash) || {}) }; delete c.full; put(hash, c, "Light Zone: full strength"); } }));
    // own settings: only what this look has (no value of ours where the game has none)
    const base = (data.defaults && data.defaults[id]) || null;
    const fields = base ? FIELDS.filter((f) => f.f in base && data.tweak[f.f]) : [];
    const head = h("div.oe-lz-h", h("span.oe-lz-ht", "Settings"), changed.length ? h("span.oe-lz-hn", { "data-k": "lz-changed" }, `${changed.length} changed`) : null, h("span.oe-lz-grow"),
      changed.length ? h("button.z-btn.sm.quiet", { type: "button", "data-k": "lz-reset-all", disabled: ro, "data-tip": "Every setting back to the look's own",
        onclick: () => { const c = of(hash) || {}; put(hash, { ...c, tweak: {} }, "Light Zone: its look's own settings"); } }, "Reset All") : null);
    wrap.append(head);
    if (!fields.length) wrap.append(h("div.oe-lz-note", { "data-k": "lz-no-settings" },
      id.startsWith("place/") ? "This look has no settings to change." : "Only a look of one place (Dungeons & caves, One hour, Story scenes) has settings of its own. Pick one to change its light."));
    else for (const f of fields) {
      const rg = data.tweak[f.f], has = !!(z.tweak && f.f in z.tweak), v = has ? z.tweak[f.f] : base[f.f];
      wrap.append(field({ name: f.name, key: `lz-${f.f}`, unit: f.unit, tip: f.tip, value: v, own: base[f.f], lo: rg.min, hi: rg.max, ro, changed: has,
        at: (x) => place(f, x), from: (t) => r4(pos(f, t)),
        nudge: (x, d, fine) => r4(pos(f, Math.max(0, Math.min(1, place(f, x) + d * (fine ? 0.001 : 0.01))))),
        set: (n) => { const c = of(hash) || {}, tw = { ...(c.tweak || {}) }; if (Math.abs(n - base[f.f]) < 1e-6) delete tw[f.f]; else tw[f.f] = n; put(hash, { ...c, tweak: tw }, `Light Zone: ${f.name}`); },
        reset: () => { const c = of(hash) || {}, tw = { ...(c.tweak || {}) }; delete tw[f.f]; put(hash, { ...c, tweak: tw }, `Light Zone: ${f.name}`); } }));
    }
  }
  const offs = [];
  if (properties) offs.push(properties.addSection({ id: "look", label: "Look", order: 12, when: (a) => ours(a), render,
    summary: (a) => words(a.hash),
    untested: (a) => (ours(a) ? [{ what: "Look", why: "made from the game's files, not yet tried in the game" }] : []),
    changed: (a) => !!(a && of(a.hash) && Object.keys(of(a.hash).tweak || {}).length),
    reset: (a) => { const z = a && of(a.hash); if (z && z.tweak && Object.keys(z.tweak).length) put(a.hash, { ...z, tweak: {} }, "Light Zone: its look's own settings"); } }));
  if (addMenuItem) {
    offs.push(addMenuItem({ id: "light-zone-look", quick: true, tag: () => null,
      when: (objs) => objs.length === 1 && ours(objs[0]),
      label: (objs) => `Look: ${words(objs[0].hash) || "…"}`,
      run: (hs) => { if (properties) properties.open(hs[0], { tab: "look" }); } }));
  }
  load();
  return { get ready() { return load(); }, isZone, of, words, presets: () => mine.slice(), pick, savePreset, deletePreset,
    openPicker: (hash, anchor) => openPicker(hash, anchor || document.querySelector('[data-k="lz-look"]')),
    dispose: () => { closeMenu(); for (const f of offs.splice(0)) if (typeof f === "function") f(); } };
}

// A DOOR'S TP CHANNEL (a design decision, 2026-12-02; the build: oot/tpdoor.py). Every door that can be Barred (the sliding, boss and hinged dungeon doors: the
// types of GET /api/roomdoors, ChangeStore.doorTypes), placed or one of the game's own, has a TP Channel in Properties, off unless ticked. On, it has a number 1..99:
// two doors of one map on the same number are a pair, and walking through one brings Link out of the other (the door's own opening, then a fade to black).
// Kept on the door's tune change (changes.js setTp): {ch, out?: "back", enter?: {pos, at}, exit?: {pos, at}}.
//   - Comes out: Front (the door's arrow side, +z) or Back, where Link comes out when this door is the other end.
//   - Entrance camera: where the camera goes while Link opens this door and walks in, looking at him. Exit camera: where it already stands as the picture
//     comes back at this door, looking at him, before it goes back to the player camera. Each set from the 3D view (changes.shotFromView), gone to, cleared.
// The pair index (channel -> doors of the open map) is made again only when the changes are updated, never per frame.
//   installTpDoors(editor, changes, {properties}) -> {isDoor(a), pairsOf(ch) -> [scene hashes], dispose()}
import { h } from "./dom.js";
import { helpMark } from "../tips.js";
import { ChangeStore, TP_CHANNELS, tpChannelOk } from "./changes.js";
import { pieceName } from "./labels.js";

const HELP = "Link walks through this door and comes out of the other door with the same number in this map, after a fade to black. "
  + "Front is the door's arrow side. The entrance camera follows Link as he walks in here; the exit camera is in place as the picture fades back in at this door. "
  + "A number no other door has: a normal door. Not tried in the game yet.";
const CAMS = [["enter", "Entrance camera"], ["exit", "Exit camera"]];

export function installTpDoors(editor, changes, { properties = changes.properties || null } = {}) {
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : undefined);
  const ro = () => !!changes.readOnly;
  const kitPiece = (type) => { try { return changes.kitPieceOf ? changes.kitPieceOf(type) || null : null; } catch (e) { return null; } };
  // (the doors: /api/roomdoors's types once loaded; before, a kit piece whose Starts has Barred, the same rule as oot/roomdoors.py door_types)
  function isDoor(a) {
    if (!a || !a.type) return false;
    if (ChangeStore.doorTypes) return ChangeStore.doorTypes.has(String(a.type));
    const p = kitPiece(a.type), o = p && Array.isArray(p.options) ? p.options.find((y) => y && y.id === "starts") : null;
    return !!(o && (o.values || []).some((v) => v.label === "Barred"));
  }
  // ---- the pair index: channel -> [scene hashes], made again on changes:updated
  let index = null;
  const build = () => {
    index = new Map();
    for (const d of changes.tpDoors ? changes.tpDoors() : []) { if (!index.has(d.ch)) index.set(d.ch, []); index.get(d.ch).push(d.hash); }
    return index;
  };
  const pairsOf = (ch) => ((index || build()).get(ch) || []).slice();
  const offs = [];
  if (changes.on) offs.push(changes.on("changes:updated", () => { index = null; }));
  if (editor.on) offs.push(editor.on("layout:loaded", () => { index = null; }));

  const tpOf = (a) => (changes.tpOf ? changes.tpOf(a.hash) : null);
  function put(a, patch, label, ctx) {
    if (ro()) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    let ok = false;
    try { ok = changes.setTp(a.hash, patch, { label }) !== false; } catch (e) { toast(e.message, "warn", { ms: 4000 }); }
    if (ctx && ctx.rerender) ctx.rerender();
    return ok;
  }
  const nameOf = (x) => { const o = editor.objects.get(x); return o ? pieceName(editor, changes, o) || o.type : "a door"; };
  function status(a, ch) {
    const others = pairsOf(ch).filter((x) => x !== a.hash);
    if (!others.length) return { k: "alone", text: "No other door on this channel: it works as a normal door." };
    if (others.length === 1) { const n = nameOf(others[0]); return { k: "pair", text: `Paired with ${n}`, title: `Paired with ${n}` }; }
    return { k: "crowd", text: `${others.length + 1} doors on this channel: only two can be paired.` };
  }
  // the 3D view put at a camera spot, looking at its point (the camera readout's own words, as index.js viewFrom)
  function goTo(spot) {
    const m = String(editor.camText ? editor.camText() : "").match(/^(\S+)\s+(\S+)\s+x/);
    if (!spot || !m || !editor.view) { toast("The view can't go there here.", "warn"); return false; }
    const d = spot.at.map((v, i) => v - spot.pos[i]), n = Math.hypot(...d) || 1, f = d.map((v) => v / n), deg = (v) => (v * 180 / Math.PI).toFixed(2);
    Promise.resolve(editor.view(`${m[1]} ${m[2]} x ${spot.pos[0].toFixed(3)} y ${spot.pos[1].toFixed(3)} z ${spot.pos[2].toFixed(3)} yaw ${deg(Math.atan2(-f[0], -f[2]))} pitch ${deg(Math.asin(Math.max(-1, Math.min(1, f[1]))))}`)).catch(() => {});
    return true;
  }
  const btn = (k, text, title, run, on = true) => h("button.z-btn.sm", { type: "button", "data-k": k, title, disabled: ro() || !on, onclick: run }, text);

  function render(host, a, ctx = {}) {
    const tp = tpOf(a), on = !!tp;
    host.append(h("h3.oe-props-h", "TP Channel ", helpMark(HELP)));
    const tick = h("input", { type: "checkbox", checked: on, disabled: ro(), "data-k": "tp-on",
      onchange: (e) => {
        if (!e.target.checked) { put(a, null, "TP Channel off", ctx); return; }
        const used = new Set((index || build()).keys());      // (a number no door of this map has yet, so a new one never joins a pair by chance)
        let ch = TP_CHANNELS[0];
        while (used.has(ch) && ch < TP_CHANNELS[1]) ch++;
        put(a, { ch }, `TP Channel ${ch}`, ctx);
      } });
    host.append(h("div.tp-grid", { "data-setting": "tp" },
      h("label.tp-row.tp-tick", tick, h("span", "TP Channel"))));
    if (!on) return;
    const grid = host.querySelector(".tp-grid");
    const num = h("input.z-input.tp-num", { type: "number", min: String(TP_CHANNELS[0]), max: String(TP_CHANNELS[1]), step: "1", value: String(tp.ch), disabled: ro(),
      "data-k": "tp-ch", "aria-label": `Channel (${TP_CHANNELS[0]} to ${TP_CHANNELS[1]})` });
    num.addEventListener("change", () => {
      const raw = num.value.trim(), v = Number(raw);
      if (!/^\d+$/.test(raw) || !tpChannelOk(v)) { num.value = String(tp.ch); toast(`A channel is a whole number from ${TP_CHANNELS[0]} to ${TP_CHANNELS[1]}.`, "warn", { ms: 4000 }); return; }
      if (v !== tp.ch) put(a, { ch: v }, `TP Channel ${v}`, ctx);
    });
    const st = status(a, tp.ch);
    grid.append(h("div.tp-row", h("span.tp-name", "Channel"), num),
      h("div.tp-say", { "data-k": "tp-status", "data-state": st.k, title: st.title || st.text }, st.text));
    const out = tp.out === "back" ? "back" : "front";
    const side = (v, label, title) => h("button.z-btn.sm", { type: "button", class: out === v ? "on" : null, "aria-pressed": String(out === v), "data-k": `tp-out-${v}`, title, disabled: ro(),
      onclick: () => { if (out !== v) put(a, { out: v }, `Comes out: ${label}`, ctx); } }, label);
    grid.append(h("div.tp-row", h("span.tp-name", "Comes out"), h("span.tp-btns", side("front", "Front", "The door's arrow side"), side("back", "Back", "The side away from its arrow"))));
    for (const [k, label] of CAMS) {
      const spot = tp[k] || null;
      grid.append(h("div.tp-row.tp-cam", { "data-k": `tp-${k}` },
        h("span.tp-name", { title: spot ? `${label}: x ${spot.pos[0]}, y ${spot.pos[1]}, z ${spot.pos[2]}` : `${label}: not set (the door's own camera)` }, label, h("small.tp-set", spot ? "Set" : "Not set")),
        h("span.tp-btns",
          btn(`tp-${k}-set`, "Set from view", "This camera spot becomes where your 3D view stands, looking where it looks", () => {
            const v = changes.shotFromView ? changes.shotFromView() : null;
            if (!v) { toast("No 3D view to take the spot from.", "warn"); return; }
            put(a, { [k]: { pos: v.pos, at: v.at } }, `${label} set`, ctx);
          }),
          btn(`tp-${k}-go`, "Go to", "Put the 3D view at this camera spot", () => goTo(spot), !!spot),
          btn(`tp-${k}-clear`, "Clear", "Take this camera spot away: the door's own camera", () => put(a, { [k]: null }, `${label} cleared`, ctx), !!spot))));
    }
  }
  if (properties) offs.push(properties.addSection({ id: "tp", label: "TP Channel", order: 61, when: (a) => isDoor(a), render,
    summary: (a) => { const tp = tpOf(a); return tp ? `Channel ${tp.ch}` : "Off"; },
    untested: (a) => (tpOf(a) ? [{ what: "TP Channel", why: "untested" }] : []),
    changed: (a) => !!tpOf(a),
    reset: (a) => { if (tpOf(a)) changes.setTp(a.hash, null, { label: "TP Channel off" }); } }));
  return { isDoor, pairsOf, dispose() { for (const o of offs) { try { o(); } catch (e) { /* ignore */ } } index = null; } };
}

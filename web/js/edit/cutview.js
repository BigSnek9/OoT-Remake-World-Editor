// THE HOLE IN THE VIEW (2026-12-01): after each check (check.js onCuts: /api/validate's `cuts`, oot/cut.py view_names) every piece a Cut Box reaches is
// drawn with its cut copy's model, as the build makes it (scene.js shapeType reads S.cutLook; GET /api/models serves the copies the server cut). A copy is
// its base cut, so it is drawn in the base's own box (scene.js kindOf and localBox read a type's size from the actor database, where a copy is not).
// THE CUTTING LIST (a design decision, 2026-12-02): a Cut Box's properties list every piece it reaches and the ground it lowers (the check's `cutReach`, oot/cut.py reach), each with a tick:
// unticked, the build leaves it whole (the box's `cutSkip`, `cutGround` false; changes.js setCutKeep, one undo step each).
//   installCutView(editor, changes, {properties}) → {onCuts(cuts, reach) (tests), reachOf(storeHash), dispose()}
import { S } from "../state.js";
import { ensureModels } from "../models.js";
import { requestDraw } from "../scene.js";
import { h } from "./dom.js";
import { pieceName } from "./labels.js";

const MAX_ROWS = 200;      // (a Cut Box that reaches more lists these, then says how many more)

export function installCutView(editor, changes, { properties = null } = {}) {
  const setKey = () => (S.area && S.set ? `${S.area}/${S.set}` : null);
  let cutKey = "", off = null, reach = {}, reachKey = "", last = [{}, {}];
  function onCuts(cuts, rch) {
    last = [cuts || {}, rch || {}];
    const rk = JSON.stringify(rch || {});
    if (rk !== reachKey) { reachKey = rk; reach = rch || {}; if (properties) properties.rerender(); }
    const k = setKey(), mine = (k && cuts && cuts[k]) || {};
    const pairs = Object.entries(mine).map(([ref, name]) => [changes.sceneHash ? changes.sceneHash(ref) : ref, name]);
    const key = `${k}|${JSON.stringify(pairs)}`;
    if (key === cutKey) return;
    cutKey = key;
    const names = [...new Set(pairs.map((p) => p[1]))];
    const done = () => {
      if (cutKey !== key) return;      // (a newer answer came first)
      const bounds = S.data && S.data.bounds;
      if (bounds) for (const [, n] of pairs) { const base = n.replace(/_MkC[0-9a-f]{8}$/, ""); if (!bounds[n] && bounds[base]) bounds[n] = bounds[base]; }
      S.cutLook = new Map(pairs.filter(([, n]) => S.geo && S.geo.has(n) && (!bounds || bounds[n])));
      requestDraw();
    };
    if (!names.length) { done(); return; }
    ensureModels(names).then(done, (e) => console.warn(e));
  }
  const hook = () => { if (!off && changes.checks && changes.checks.onCuts) off = changes.checks.onCuts(onCuts); };
  hook();
  const offUpd = changes.on ? changes.on("changes:updated", hook) : null;
  // (a map loaded, or its models: drawn again from the last answer. The answer can come before the map is in, and the map's own models replace S.geo)
  const again = () => { cutKey = ""; onCuts(last[0], last[1]); };
  const offLoad = editor.on ? ["layout:loaded", "models:loaded"].map((ev) => editor.on(ev, again)) : [];

  // ---- the Cutting list ----
  const isCut = (a) => !!a && a.type === "Area" && a.cutBox === true && a.added === true && typeof a.storeHash === "string" && a.storeHash.startsWith("@");
  const reachOf = (storeHash) => reach[String(storeHash).slice(1)] || null;
  const nameOf = (e) => {
    if (e.ref === "ground") return "Ground";
    const o = editor.objects && editor.objects.get(changes.sceneHash ? changes.sceneHash(e.ref) : e.ref);
    if (o) { try { return pieceName(editor, changes, o); } catch (x) { /* the type below */ } }
    return String(e.type || e.ref).replace(/^(Land|Obj)_/, "").replace(/_/g, " ");
  };
  function render(host, a, ctx) {
    const list = reachOf(a.storeHash);
    const ro = !!(ctx && ctx.readOnly);
    if (!list) { host.append(h("div.oe-cut-note", { "data-k": "cut-list-wait" }, "Checking what it reaches…")); return; }
    if (!list.length) { host.append(h("div.oe-cut-note", { "data-k": "cut-list-none" }, "It reaches nothing solid here.")); return; }
    const put = (ref, cut) => { try { changes.gesture(cut ? "Cut it" : "Leave it whole", () => changes.store.setCutKeep(a.storeHash, ref, cut)); } catch (x) { console.error(x); } };
    const rows = list.slice(0, MAX_ROWS).map((e) => {
      const cut = e.cut !== false;
      const name = nameOf(e);
      const box = h("input", { type: "checkbox", checked: cut, disabled: ro, "data-k": `cut-keep-${e.ref}`, onchange: (ev) => put(e.ref, ev.target.checked) });
      return h("label.oe-cut-row", { title: cut ? `${name}: cut where the box reaches it. Untick to leave it whole.` : `${name}: left whole. Tick to cut it.` },
        box, h("span.oe-cut-name", name), h("span.oe-cut-state", cut ? "Cut" : "Kept"));
    });
    const more = list.length > MAX_ROWS ? h("div.oe-cut-note", `and ${list.length - MAX_ROWS} more`) : null;
    const cutN = list.filter((e) => e.cut !== false).length;
    host.append(h("div.oe-cut-note", `${cutN} of ${list.length} cut. Untick what should stay whole.`), h("div.oe-cut-list", { "data-k": "cut-list" }, ...rows), more);
  }
  const offs = [];
  if (properties) offs.push(properties.addSection({ id: "cutting", label: "Cutting", order: 11, when: (a) => isCut(a), render,
    summary: (a) => { const l = reachOf(a.storeHash); return l ? `${l.filter((e) => e.cut !== false).length} of ${l.length} cut` : ""; },
    changed: (a) => !!(a && (Array.isArray(a.cutSkip) && a.cutSkip.length || a.cutGround === false)),
    reset: (a) => { for (const ref of [...(a.cutSkip || []), ...(a.cutGround === false ? ["ground"] : [])]) changes.store.setCutKeep(a.storeHash, ref, true); } }));
  return { onCuts, reachOf, dispose() { if (off) off(); if (typeof offUpd === "function") offUpd(); for (const o of [...offs, ...offLoad]) if (typeof o === "function") o(); S.cutLook = null; } };
}

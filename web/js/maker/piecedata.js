// A PIECE'S DATA (a design decision, 2026-11-17): the Pieces list's right-click menu → Data, a window of what the game itself says about the piece. From the
// kit (where the game places it and how many, its size, what it is) and, as they come in, the server: an enemy's stats and brain
// (/api/enemysettings, /api/enemybrain), the model's animations (/api/anim), and the game's events that give, take or check it (/api/refs).
//   openPieceData(piece, { type, picture })     (type: the look chosen, else the piece's own; picture: a url to show until the big one is in)
import { el, S, objects } from "../state.js";
import { editorRef } from "../editorref.js";
import { dialog } from "../edit/dom.js";
import { api } from "../api.js";
import { has as hasFeature } from "../features.js";
import { makeWindow } from "../win.js";
import { thumbAt } from "./thumbs.js";
import * as P from "./pieces.js";

let win = null, asked = 0;

const SOLID = { yes: "Solid", recipe: "Solid (made from its shape)", no: "Not solid" };
const TESTED = { game: "Works in the game", files: "From the game's files, not tried in the game", no: "Not tried in the game yet" };
const fmt = (n) => (Math.round(n * 100) / 100).toLocaleString();

function row(k, v) {
  if (v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length)) return null;
  const r = el("div", "pd-row");
  r.append(el("span", "pd-k", k), typeof v === "string" || typeof v === "number" ? el("span", "pd-v", String(v)) : v);
  return r;
}
function section(title, ...rows) {
  const kept = rows.flat().filter(Boolean);
  if (!kept.length) return null;
  const s = el("section", "pd-sec");
  s.append(el("h3", "pd-h", title), ...kept);
  return s;
}
const chips = (list, cls = "") => { const w = el("span", "pd-v pd-chips"); for (const x of list) w.append(el("span", "pd-chip" + (cls ? " " + cls : ""), x)); return w; };
const mono = (s) => el("code", "pd-code", s);

// ---- GO TO (a design decision, 2026-11-18: a Go To button that can load another map, after asking and offering to save; each
// place lists its placements, looked up only when opened, to pick from): a place's row opens to its own
// placements, asked of the server only then (/api/placements, once per piece), each map of it with its own, each with Go to. Another map is opened
// only after asking (and, with unsaved changes, asking to save first); there the piece is selected and put in front of the camera. ----
const mapWord = (set) => { const n = String(set || "").split("/").pop(); return /_Child\b|Child$/.test(n) ? "Child" : /_Adult\b|Adult$/.test(n) ? "Adult" : ""; };
const waitFor = async (hash, ms = 4000) => { const t = Date.now(); while (Date.now() - t < ms) { if (objects.get(hash)) return true; await new Promise((r) => setTimeout(r, 120)); } return !!objects.get(hash); };
async function arrive(pl) {
  const ed = editorRef;
  if (!pl.hash) return;      // (a map alone: the Export window's Maps; opening it is all)
  if (!(await waitFor(pl.hash))) { if (ed.ui && ed.ui.toast) ed.ui.toast("It isn't in this map now (your mod may have moved or removed it).", "warn"); return; }
  if (typeof ed.select === "function") ed.select([pl.hash]);
  if (typeof ed.frame === "function") ed.frame(pl.hash);
}
// (the question, reworded from "Go to Goron 12? This opens another map ..." (a design decision, 2026-11-18): 'This piece is in <MAP NAME>, do you
// want to leave this map and load <MAP NAME>?' Options Nevermind, Yes, save and go, Go without saving; with nothing unsaved there is nothing to save: Nevermind, Yes, go.
// The map is named as the Area menu names it, its age after it when it has one; the piece's own name is the title.)
const mapTitle = (area, set) => {
  const a = (S.areas || []).find((x) => x.name === area), s = a && a.sets.find((x) => x.name === set);
  return (s && s.kind === "Set" && s.title) || (a && a.title) || String(area || "").replace(/_/g, " ");
};
export function goToPlacement(pl, placeName) {
  const ed = editorRef;
  const setName = String(pl.set).split("/").pop();
  if (S.area === pl.area && S.set === setName) return arrive(pl);
  if (typeof ed.load !== "function") return null;
  const ch = ed.changes, dirty = !!(ch && ch.dirty);
  const age = mapWord(pl.set), map = `${mapTitle(pl.area, setName)}${age ? ` (${age})` : ""}`;
  const go = () => { Promise.resolve(ed.load(pl.area, setName)).then(() => arrive(pl), () => {}); };
  return dialog({
    title: placeName && placeName !== mapTitle(pl.area, setName) ? `Go to ${placeName}?` : `Go to ${map}?`,
    body: `This object is in ${map}. Do you want to leave this map and load ${map}?` + (dirty ? " You have changes that aren't saved yet." : ""),
    buttons: dirty
      ? [{ label: "Nevermind" },
         { label: "Yes, save and go", primary: true, onclick: async () => { let ok; try { ok = await ch.save(); } catch (e) { ok = false; } if (ok === false) return false; go(); } },
         { label: "Go without saving", onclick: go }]
      : [{ label: "Nevermind" }, { label: "Yes, go", primary: true, onclick: go }],
  });
}
let placed = null;      // {type, list: Promise}: this piece's placements, asked once
const placementsOf = (type) => {
  if (!placed || placed.type !== type) placed = { type, list: api.get(`/api/placements?type=${encodeURIComponent(type)}`).then((r) => (Array.isArray(r) ? r : [])) };
  return placed.list;
};
function placeRow(a, type) {
  const box = el("div", "pd-placebox");
  const r = el("button", "pd-place");
  r.type = "button";
  r.setAttribute("aria-expanded", "false");
  r.title = `Where in ${a.name}: pick one to go to it`;
  const chev = el("span", "pd-place-chev");
  chev.innerHTML = '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M3.5 2l3 3-3 3"/></svg>';
  const where = [a.dungeon, a.region].filter((x) => x && x !== a.name)[0];
  r.append(chev, el("span", "pd-place-n", a.name), el("span", "pd-place-r", where || ""), el("span", "pd-place-c", `${a.count || 0}`));
  const list = el("div", "pd-spots");
  list.hidden = true;
  let filled = false;
  r.onclick = () => {
    const open = list.hidden;
    list.hidden = !open;
    r.setAttribute("aria-expanded", String(open));
    box.classList.toggle("open", open);
    if (!open || filled) return;
    filled = true;
    list.append(el("div", "pd-spot-note", "Finding where…"));
    placementsOf(type).then((all) => {
      const mine = all.filter((x) => x.area === a.id);
      list.replaceChildren();
      if (!mine.length) { list.append(el("div", "pd-spot-note", "Not found in this place's maps.")); return; }
      // (each map of the place, its own numbered from 1; the one open now first)
      const bySet = new Map();
      for (const x of mine) { if (!bySet.has(x.set)) bySet.set(x.set, []); bySet.get(x.set).push(x); }
      const here = `${S.area}/${S.set}`;
      for (const [set, xs] of [...bySet].sort((p, q) => (q[0] === here) - (p[0] === here))) {
        const age = mapWord(set);
        if (bySet.size > 1 || age) list.append(el("div", "pd-spot-h", `${age ? `${age} map` : String(set).split("/").pop()}${set === here ? " · open now" : ""}`));
        xs.forEach((x, i) => {
          const s = el("div", "pd-spot");
          s.append(el("span", "pd-spot-n", `#${i + 1}`), el("span", "pd-spot-l", x.label || type));
          const b = el("button", "pd-go", set === here ? "Show" : "Go to");
          b.type = "button";
          b.title = set === here ? "Pick it and put it in view" : `Open the ${age ? age + " " : ""}map and pick it`;
          b.onclick = () => goToPlacement(x, a.name);
          s.append(b);
          list.append(s);
        });
      }
    }, () => { list.replaceChildren(el("div", "pd-spot-note", "Couldn't ask the game where.")); filled = false; });
  };
  box.append(r, list);
  return box;
}

export function openPieceData(p, { type = null, picture = null } = {}) {
  if (!p) return;
  if (!win) win = makeWindow({ id: "piecedata", title: "Data", width: 460, height: 620, cls: "pd-win", resize: { min: () => [340, 300] } });
  const ty = type || p.type || "";
  win.setTitle(p.name, "Data");
  win.open();
  const n = ++asked;
  const b = win.body;
  b.textContent = "";
  b.classList.add("pd");
  const add = (node) => { if (node) b.append(node); };      // (a section with nothing in it: none, not "null")

  // ---- the head: its picture, its names ----
  const head = el("div", "pd-head");
  const pic = el("div", "pd-pic");
  if (picture) { const i = el("img"); i.alt = ""; i.src = picture; pic.append(i); }
  if (ty) thumbAt(ty, 192).then((u) => { if (n !== asked || !u) return; const i = el("img"); i.alt = ""; i.src = u; pic.replaceChildren(i); }).catch(() => {});
  const names = el("div", "pd-names");
  names.append(el("div", "pd-name", p.name));
  if (ty) names.append(mono(ty));
  if (p.id && p.id !== ty) names.append(el("div", "pd-id", `Kit id ${p.id}`));
  head.append(pic, names);
  b.append(head);

  // ---- where the game places it ----
  const areas = (Array.isArray(p.areas) ? p.areas : []).filter((a) => a && a.name);
  const total = areas.reduce((s, a) => s + (Number(a.count) || 0), 0);
  const list = el("div", "pd-places");
  for (const a of [...areas].sort((x, y) => (Number(y.count) || 0) - (Number(x.count) || 0))) list.append(placeRow(a, p.type || ty));
  add(section("In the game",
    row("How many", total ? `${total.toLocaleString()} placed in ${areas.length} place${areas.length === 1 ? "" : "s"}` : "The game places none"),
    areas.length ? list : null));

  // ---- what it is ----
  const tg = P.tagsFor(p, null) || {};
  const sz = Array.isArray(p.size) && p.size.length === 3 ? `${fmt(p.size[0])} × ${fmt(p.size[1])} × ${fmt(p.size[2])} m (wide × tall × deep)` : null;
  add(section("The object",
    row("Kind", [p.category, p.section && p.section !== p.category ? p.section : null].filter(Boolean).join(" · ")),
    row("About", p.hint && !/^From .*: the game's own (piece|object)/.test(p.hint) ? p.hint : null),
    row("Size", sz),
    row("Solid", SOLID[p.solid] || (p.solid ? String(p.solid) : null)),
    row("Link's age", tg.age ? (tg.age === "child" ? "Met first as a child" : "Met first as an adult") : null),
    row("Listed under", tg.place || null),      // (its heading in the Enemies tab, maker/enemyplaces.js)
    row("Boss", tg.boss ? "Yes" : null),
    row("Needs", Array.isArray(p.needs) && p.needs.length ? chips(p.needs) : null),
    row("Tags", Array.isArray(p.tags) && p.tags.length ? chips(p.tags) : null),
    row("Turns in steps of", p.turn ? `${p.turn}°` : null),
    row("Tested", TESTED[p.proven] || null)));

  // ---- its looks and what it can do in Logic ----
  // (each option its own row, by its own name: a Kind with its looks, a switch with Off and On)
  const looks = (p.options || []).filter((o) => o && Array.isArray(o.values) && o.values.length)
    .map((o) => row(o.label || o.key || "Look", chips(o.values.map((v) => v && (v.label || String(v.value))).filter(Boolean))));
  const does = (p.reacts || []).filter((r) => r && r.label && r.available !== false).map((r) => r.label);
  const when = (p.slots || []).filter((s) => s && s.label).map((s) => s.label);
  add(section("Looks and Logic",
    ...looks,
    row("Logic can make it", does.length ? chips(does) : null),
    row("It can start", when.length ? chips(when) : null)));

  // ---- from the server, as each comes in (a section each, in this order) ----
  const slots = ["enemy", "anim", "refs"].map(() => { const s = el("div"); b.append(s); return s; });
  const put = (i, node) => { if (n === asked && node) slots[i].replaceWith(node); };
  if (!ty) return;
  const isEnemy = /^Enemy_/.test(ty) || p.category === "Enemies";
  if (isEnemy) {
    // (its brain's name and notes only while the Brain page is in the build, features.js: they are the Brain's own words, and not asked for without it)
    Promise.allSettled([api.get(`/api/enemysettings?type=${encodeURIComponent(ty)}`), hasFeature("brain") ? api.get(`/api/enemybrain?type=${encodeURIComponent(ty)}`) : Promise.resolve(null)]).then(([s, br]) => {
      const st = s.status === "fulfilled" && s.value && s.value.settings ? s.value.settings : {};
      const stats = st.stats || {}, brain = br.status === "fulfilled" ? br.value : null;
      const v = (k) => (stats[k] && typeof stats[k] === "object" ? stats[k].default : stats[k]);
      put(0, section("Enemy",
        row("Health", v("hp") !== undefined ? String(v("hp")) : null),
        row("Waits by", st.behaviour && st.behaviour.default ? (st.behaviour.default === "guard" ? "Standing guard" : st.behaviour.default === "patrol" ? "Walking a path" : st.behaviour.default) : null),
        row("Brain", brain && brain.slot ? mono(brain.slot) : null),
        row("Notes", brain && brain.note ? brain.note : null)));
    });
  }
  api.get(`/api/anim?type=${encodeURIComponent(ty)}`).then((a) => {
    const clips = (a && a.clips) || [];
    if (!clips.length) return put(1, section("Animations", row("Clips", "None: it doesn't move")));
    const w = el("span", "pd-v pd-chips");
    for (const c of clips) {
      const ch = el("span", "pd-chip" + (c.name === a.idle ? " on" : ""), c.name);
      ch.title = `${c.frames} frames${c.loop ? ", loops" : ""}${c.name === a.idle ? " · its idle" : ""}`;
      w.append(ch);
    }
    put(1, section("Animations", row("Clips", `${clips.length}${a.idle ? `, idle ${a.idle}` : ""}`), row("", w)));
  }).catch(() => {});
  api.get(`/api/refs?item=${encodeURIComponent(ty)}`).then((r) => {
    const c = (r && r.counts) || {};
    const any = (c.give || 0) + (c.take || 0) + (c.check || 0) + (c.mention || 0);
    if (!r || !r.known || !any) return;
    put(2, section("In the game's events",
      row("Gives it", c.give ? String(c.give) : null), row("Takes it", c.take ? String(c.take) : null),
      row("Checks for it", c.check ? String(c.check) : null), row("Mentions it", c.mention ? String(c.mention) : null)));
  }).catch(() => {});
}

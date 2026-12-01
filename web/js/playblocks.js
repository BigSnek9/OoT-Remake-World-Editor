// "Can't play yet" as a list (a design decision, 2026-11-16, of a one-line toast "Can't play yet: A piece you removed: It isn't in this
// part of the level any more. Undo the last thing you did to it, or take it away. (5 more to fix)": it said too little and
// did not show what was removed; now it shows each one, goes to it on a pick, and lets the level launch anyway).
// Every problem that stops Play is a row: the piece by name, the map it is in, and why, in plain words. A click on the row
// goes there (its area loaded, the piece selected and in front of the camera; a removed game piece: where it stood). A row
// may have its own fix button. "Play anyway" sends the level without the edits that stop it: the level itself keeps them.
// (a reported bug, 2026-11-18: a row "A piece · Hyrule Field, child · Something needs fixing" that went nowhere and a greyed Play anyway,
// though the problem was in another map): a person you made is named, in their own map, and
// Play anyway leaves them out; a problem that is no edit and no person is played past (anyway(ids, true)); a row with nowhere
// to go is not a button, and no row says a map it was not given.
//   rowsOf({server, local, ch, editor, areas, here, nameIn}) → [{title, where, why, set, hash, change, fixes: [{label, run}]}]
//   showBlocked({...the same, go(row), anyway(ids, past) | null, box?, toast?}) → close()   (ids: change ids, "char:<id>" for a person)
// No imports but playsay.js: tests.html loads it as it is.
import { blockedSay, reword } from "./playsay.js";

const VERB = { delete: "removed", move: "moved", set: "changed", tune: "changed", link: "linked", unlink: "unlinked", text: "written on",
  add: "added", rail: "given a path", condition: "linked to a switch", trigger: "wired", lock: "locked" };
const cap = (s) => String(s || "").replace(/^./, (c) => c.toUpperCase());

// "LostWood/LostWood_Adult" → "Lost Woods, adult"
export function placeOf(set, areas = []) {
  const [area, name] = String(set || "").split("/");
  if (!area) return "";
  const a = (areas || []).find((x) => x.name === area), s = a && (a.sets || []).find((x) => x.name === name);
  const age = s && (s.kind === "Child" || s.kind === "Adult") ? s.kind.toLowerCase() : /_Adult$/.test(name || "") ? "adult" : /_Child$/.test(name || "") ? "child" : null;
  return (a && a.title ? a.title : area.replace(/([a-z])([A-Z])/g, "$1 $2")) + (age ? `, ${age}` : "");
}
const sibling = (set) => (/_Adult$/.test(set) ? set.replace(/_Adult$/, "_Child") : /_Child$/.test(set) ? set.replace(/_Child$/, "_Adult") : null);

//   here: the map open now ("Area/Set"); nameIn(set, hash) → the piece's name when the editor can tell (its map open: the
//   game's piece as it was, for a removed one), else null
export function rowsOf({ server = [], local = [], ch = null, editor = null, areas = [], here = null, nameIn = () => null } = {}) {
  const list = ch && ch.store && Array.isArray(ch.store.changes) ? ch.store.changes : [];
  const byId = (id) => (id === undefined || id === null ? null : list.find((x) => String(x.id) === String(id)) || null);
  const people = ch && ch.store && ch.store.doc && Array.isArray(ch.store.doc.characters) ? ch.store.doc.characters : [];
  const rows = [];
  for (const p of server) {
    const c = byId(p.change !== undefined ? p.change : p.undo);
    const cid = p.character || (p.piece && p.piece.character) || null, who = cid ? people.find((x) => String(x.id) === String(cid)) || null : null;
    const set = (p.showMe && p.showMe.set) || p.set || (c && c.set) || (who && who.set) || "";
    const said = blockedSay(p, { ch, editor });
    // (a piece set up two ways: that piece, as playsay.js names it)
    const hash = said.show || (p.showMe && p.showMe.hash) || (p.piece && p.piece.hash) || (c && (c.op === "add" ? "@" + c.id : c.hash)) || null;
    const generic = !p.piece || !p.piece.name || /^An? (piece|sign|platform) you /.test(p.piece.name);
    const name = (!generic && p.piece.name) || (who && who.name) || nameIn(set, hash) || (c && c.op === "add" && c.type) || (cid ? "A person" : c || hash ? "An object" : "Your mod");
    const missing = /: no object /.test(String(p.detail || "")) && c;
    let why = said.text.replace(/^Can't play yet: /, "");
    if (!generic && p.piece && p.piece.name) why = why.replace(new RegExp("^" + p.piece.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ":\\s*"), "");
    why = cap(why.replace(/^An? (piece|sign|platform) you \w+( on| to a switch| a path)?:\s*/, ""));
    // (a fix the server describes as edits, e.g. Dead Hand's "Keep the nearest 4" / "Add 2 Hands" / "Use 6 Hands", oot/units.py _count_problem: it
    // replaces the bare undo, which would only take the Dead Hand away)
    const told = Array.isArray(p.fixes) ? p.fixes.filter((f) => f && f.label) : [];
    const fixes = told.length ? told.map((f) => ({ label: f.label, run: () => applyFix(ch, f) })) : said.actions.map((a) => ({ label: a.label, run: a.run }));
    if (missing) {
      // (the edit's piece is not in that map: the edit can do nothing there. Said as that, and in the other age's words when the
      // level removed the same piece there too)
      const other = sibling(c.set), twin = other && list.some((x) => x !== c && x.op === c.op && x.set === other && x.hash === c.hash);
      why = c.op === "delete"
        ? `${placeOf(c.set, areas)} doesn't have this object, so there is nothing to remove.`
        : `${placeOf(c.set, areas)} doesn't have this object, so this edit can't be made.`;
      fixes.length = 0;
      if (ch && typeof ch.revert === "function") {
        const label = c.op === "delete" ? "Forget this removal" : "Forget this edit";
        fixes.push({ label, run: () => { ch.revert(c.id, label); return `Done: ${label.toLowerCase()}.`; } });
      }
    }
    rows.push({ title: `${cap(name)}${c && VERB[c.op] ? ` (${VERB[c.op]})` : ""}`, where: placeOf(set, areas), why, set, hash, change: c ? String(c.id) : cid ? `char:${cid}` : null,
      character: cid ? String(cid) : null, fixes, lostRemoval: !!(missing && c.op === "delete") });
  }
  // FORGET ALL (seen in testing, 2026-11-24: 277 rows of "An object you removed", left by a Full Room's Delete before its fix, index.js remove): two or
  // more removals of objects their map doesn't have get one button that forgets them all, one undo step (one batch: one snapshot, not 277)
  const lost = rows.filter((r) => r.lostRemoval);
  if (lost.length > 1 && ch && ch.store && typeof ch.store.revert === "function") {
    const ids = lost.map((r) => r.change), label = `Forget ${lost.length} removals`;
    const run = () => {
      const s = ch.store, all = () => { for (const id of ids) s.revert(id, label); };
      if (typeof s.batch === "function") s.batch(label, all); else all();
      return `Done: ${lost.length} removals forgotten.`;
    };
    for (const r of lost) r.fixes.push({ label: `Forget all ${lost.length}`, run, all: ids });
  }
  for (const r of rows) delete r.lostRemoval;
  for (const p of local) {
    rows.push({ title: cap(p.name || (p.hash && nameIn(here, p.hash)) || "An object"), where: placeOf(here, areas), why: reword(p.message), set: here, hash: p.hash || null,
      change: null, local: true, fixes: p.fix ? [{ label: p.fix.label, run: p.fix.run }] : [] });
  }
  return rows;
}

// A fix the server describes (oot/units.py _count_problem, "unit-alone"): {label, set, remove?: [store hash], add?: [ChangeStore.add spec], tune?: {hash,
// options}, say?}. All of it is one undo step (store.batch); a removed piece takes what names it with it, as a Delete does. → what to say after
export function applyFix(ch, f) {
  const s = ch && ch.store;
  if (!s || typeof s.batch !== "function" || typeof s.add !== "function" || typeof s.remove !== "function") throw new Error("the editor can't make this edit here");
  s.batch(f.label, () => {
    for (const h of f.remove || []) s.remove(h, { set: f.set });
    for (const a of f.add || []) s.add(a, { set: f.set });
    if (f.tune && typeof s.tune === "function") s.tune(f.tune.hash, { options: f.tune.options }, { set: f.set, label: f.label });
  });
  return f.say || `Done: ${String(f.label).replace(/^./, (c) => c.toLowerCase())}.`;
}

// the card, in the toasts' place (one at a time: a new Play or a new list replaces it)
let open = null;
export function showBlocked({ server = [], local = [], ch = null, editor = null, areas = [], here = null, nameIn, go = null, anyway = null, box = null, toast = null } = {}) {
  if (open) open();
  const rows = rowsOf({ server, local, ch, editor, areas, here, nameIn });
  const host = box || document.getElementById("toasts") || document.body;
  const E = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined && text !== null) e.textContent = text; return e; };
  const card = E("div", "toast warn pb");
  card.dataset.stay = "1";
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-label", "Can't play yet");
  const close = () => { card.remove(); if (open === close) open = null; };
  const head = E("div", "pb-head");
  head.append(E("b", null, rows.length === 1 ? "Can't play yet: 1 thing stops it" : `Can't play yet: ${rows.length} things stop it`));
  const x = E("button", "x", "×");
  x.title = "Close";
  x.setAttribute("aria-label", "Close");
  x.onclick = close;
  head.append(x);
  card.append(head, E("div", "pb-sub", "Click one to go to it."));
  const ul = E("ul", "pb-list");
  const say = (t) => { if (t && toast) toast(t, "info"); };
  rows.forEach((r, i) => {
    const li = E("li", "pb-row");
    li.dataset.i = String(i);
    // (nowhere to go: no map, no piece, no person. Said as a plain line, not a button that does nothing)
    const goes = !!(go && (r.set || r.hash || r.character));
    const main = E(goes ? "button" : "div", goes ? "pb-go" : "pb-go pb-still");
    main.append(E("span", "pb-t", r.title), E("span", "pb-w", r.where), E("span", "pb-y", r.why));
    if (goes) {
      main.type = "button";
      main.title = r.hash || r.character ? "Go to it" : "Open its map";
      main.onclick = () => {
        for (const o of ul.children) o.classList.toggle("on", o === li);
        go(r);
      };
    }
    li.append(main);
    if (r.fixes.length) {
      const fx = E("div", "pb-fix");
      for (const f of r.fixes) {
        const b = E("button", null, f.label);
        b.type = "button";
        b.onclick = () => {
          let t = null;
          try { t = f.run(); } catch (e) { t = `That didn't work: ${e.message}`; }
          const fixed = f.all ? [...ul.children].filter((o) => f.all.includes(rows[+o.dataset.i].change)) : [li];      // (Forget all: every row it forgot)
          for (const o of fixed) { o.classList.add("done"); const ofx = o.querySelector(".pb-fix"); if (ofx) ofx.replaceChildren(E("span", "pb-ok", "Fixed")); }
          say(t && ul.querySelectorAll(".pb-row:not(.done)").length === 0 ? `${t} Press Play to try again.` : null);
        };
        fx.append(b);
      }
      li.append(fx);
    }
    ul.append(li);
  });
  card.append(ul);
  const foot = E("div", "pb-foot");
  const ids = rows.filter((r) => r.change).map((r) => r.change), stuck = rows.filter((r) => !r.change && !r.local).length;
  if (anyway) {
    const b = E("button", "pb-anyway", "Play anyway");
    b.type = "button";
    b.title = stuck ? "Play without those edits, and skip the other problems" : "Play without those edits";
    b.onclick = () => { close(); anyway(ids, stuck > 0); };
    foot.append(b);
  }
  const c2 = E("button", null, "Close");
  c2.type = "button";
  c2.onclick = close;
  foot.append(c2);
  card.append(foot);
  for (const o of [...host.children]) if (!o.dataset.stay && o._close) o._close();
  host.append(card);
  open = close;
  return close;
}
export const closeBlocked = () => { if (open) open(); };

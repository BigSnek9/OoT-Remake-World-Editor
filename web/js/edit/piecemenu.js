// The quick menu (MAKER.md 7 and 27, tasks/UI_DESIGN.md 2.3): a right click on a piece opens its menu, on empty
// ground the pieces placed most recently. Every row is a button, so focus navigation drives it (arrow keys, Home / End,
// Enter, Esc closes; ← or Backspace back from an inner view): a controller binds to the same focus moves later.
//   a piece:  the head (picture, name, kind, "○ N untested"), then at most six rows, none opening another menu:
//             Properties…, the piece's own row (one: Edit text for a sign; "Contents: …" / "Drops: …" (the kit's
//             offers.contents: Properties on its Contents / Drops tab, the item grid); or the first added item marked
//             `quick: true`: Lock it, Edit path, Break apart), Turn 90° (E; the menu stays), Duplicate, Bring here, Unlock (a locked
//             piece only, with a warning sign: tools.lockOf / unlockAsk), Delete (red; greyed with the reason).
//             Properties… opens the Properties window (props.js), which has everything else; so does the head's
//             "N untested" (on its Details tab).
//   rowSpecs(hashes) → the rows Properties draws: [{id, label, untested, tag, why, quick, section, choices, run}]
//   contentsSections() → the Contents (chests, pots) and Drops (enemies) tabs for props.js addSection (MAKER 27 C5)
//   ground:   the recent pieces (placed in this browser, else the hotbar's), placed where you clicked; "Edit <name>"
//             for the game's piece under the mouse; added ground items (Water here, Make a piece)
//
// It opens on input.js's "menu" action (a right click in the view, or the Menu key / Shift+F10).
//   installPieceMenu(editor, changes, {canvas, input, locked, hoveredHash, boxAt, rot, tools}) → {open, openGround, close, menu, dispose}
//     open({x, y}, hashes)   the piece menu for those pieces (client px)
//     openGround({x, y})     the recent pieces, placed at that point of the view
import * as THREE from "three";
import { h } from "./dom.js";
import { loadItems, itemName, pieceName, shownName, itemGroups } from "./labels.js";
import { GROUPS, groupItems, tile, loadIconNames } from "./itemgrid.js";
import { isEnemy } from "./chestlinks.js";
import { bringHere } from "./bring.js";
import { tileKeyOf } from "../logicbox.js";
import * as keymap from "../keymap.js";

// an item's game ID in words, for one no list names yet: "Item_ScrubBusinessSeed" -> "Scrub Business Seed" (never the ID itself)
const plainId = (v) => String(v).replace(/^(Item|Obj|TBox|Tbox|Weapon|Armor)_/, "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/\s+/g, " ").trim();
// (MAKER 16: on an enemy the word is "Drops": what it leaves when defeated; a chest or a pot: "Contents")
const holdWord = (a) => (isEnemy(a) ? "Drops" : "Contents");

const MAX = 8;   // (recent pieces on the ground menu)
// the piece's kind in a player's words, from its kit category
export const KIND = { Enemies: "Enemy", Props: "Prop", Treasure: "Treasure", Doors: "Door", Paths: "Moving object", Nature: "Nature", Rooms: "Room", People: "Person" };
const RECENT = "oot-editor:recentPieces";
const ACTOR = "Drop__DropActor", TABLE = "Drop__DropTable";
// The Small Key a level's locked doors take (MAKER 18): the server's (`offers.contents.smallKey`, an item with
// `levelKey: true`, or the kit's `keys` block: `item`, and what a chest / an enemy sets), else the characters code's recipe, the
// shop's key, which counts apart from any dungeon (STATUS_D, untested).
// The game's dungeon key (Item_Dungeon_SmallKey) counts toward a real dungeon, so the list leaves it out.
const LEVEL_KEY = "Item_Dungeon_SmallKey", KEYISH = /SmallKey/;   // (the dungeon's own key since 2026-11-14; the server's kit `keys` block says which)
function levelKey(offer, items, keys = null) {
  if (keys && keys.item) return { value: keys.item, proven: keys.proven, chest: keys.chest || null, enemy: keys.enemy || null };
  const k = offer && offer.smallKey;
  if (typeof k === "string") return { value: k, proven: offer.proven };
  if (k && k.value) return { value: k.value, proven: k.proven };
  const it = [...items.values()].find((i) => i.levelKey);
  return it ? { value: it.value, proven: it.proven } : { value: LEVEL_KEY, proven: "no" };
}
const typingIn = (t) => t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));

export function installPieceMenu(editor, changes, { canvas, input = changes.input, locked = () => false, hoveredHash = () => null, boxAt = () => null, rot = null, tools = null } = {}) {
  const toast = (t, l = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(t, l, o) : undefined);
  const M = () => editor.maker || null;
  const kitPiece = (type) => { try { return changes.kitPieceOf ? changes.kitPieceOf(type) || null : null; } catch (e) { return null; } };
  const dynOf = (a) => (a && ((a.raw && a.raw.Dynamic) || a.dynamic)) || {};
  const nameOf = (a) => shownName(editor, changes, a);
  const ro = () => !!changes.readOnly;

  // ---- recent pieces: kit piece ids, newest first (this browser) ------------------------------------------------------
  const readJSON = (k) => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } };
  function remember(id) {
    if (!id) return;
    const l = [id, ...(readJSON(RECENT) || []).filter((x) => x !== id)].slice(0, 20);
    try { localStorage.setItem(RECENT, JSON.stringify(l)); } catch (e) { /* (private mode) */ }
  }
  function recentPieces() {
    const own = readJSON(RECENT) || [];
    const bar = (readJSON("mapeditor.maker.hotbar") || []).filter((s) => s && s.id).sort((a, b) => (b.used || 0) - (a.used || 0)).map((s) => s.id);
    const out = [];
    for (const id of [...own, ...bar]) {
      const p = kitPiece(id);
      if (p && !out.includes(p)) out.push(p);
      if (out.length >= MAX) break;
    }
    return out;
  }

  // signs: the kit says (offers.text); other types are asked once (the viewer's editor.maker.signInfo, the server's /api/sign)
  const signs = new Map();   // type -> {proven} | false | undefined (asking)
  function signOf(a) {
    const p = kitPiece(a.type);
    if (p && p.offers && p.offers.text) return p.offers.text;
    if (p && p.offers) return false;
    if (!signs.has(a.type) && M() && M().signInfo) {
      signs.set(a.type, undefined);
      M().signInfo(a.type).then((si) => { signs.set(a.type, si ? { proven: si.proven === true || si.proven === "game" ? "game" : "no", talk: !!(si.limits && si.limits.talk) } : false); if (open_ && open_.hashes.includes(a.hash)) paint(); },
        () => signs.set(a.type, false));
    }
    return signs.get(a.type) || false;
  }
  const offerOfKit = (p) => { const c = p && p.offers && p.offers.contents; return c && Array.isArray(c.keys) && c.keys.includes(ACTOR) ? c : null; };
  // what a piece holds: its kit piece's offer; else a game piece holding an item (a game chest gives it, the rest drop
  // it; MAKER 27 C5, UI_DESIGN 97: the same grid as the kit's), with the server's table borrowed from the kit's own chest,
  // enemy or pot
  const BORROW = { chest: ["chest_small", "chest_large"], enemy: ["keese", "tektite_red", "deku_baba"], other: ["pot", "crate"] };
  function contentsOf(a) {
    const own = offerOfKit(kitPiece(a.type));
    if (own || kitPiece(a.type)) return own;
    const d = dynOf(a), v = d[ACTOR];
    if (typeof v !== "string" || !v) return null;
    const role = /TBox/i.test(a.type) ? "chest" : isEnemy(a) ? "enemy" : "other";
    let from = null;
    for (const id of BORROW[role]) { from = offerOfKit(kitPiece(id)); if (from) break; }
    return { keys: [ACTOR, ...(TABLE in d ? [TABLE] : [])], proven: (from && from.proven) || "no", game: true,
      ...(from && Array.isArray(from.values) ? { values: from.values } : {}), ...(from && from.groups ? { groups: from.groups } : {}) };
  }
  changes.contentsOffer = (a) => (a ? contentsOf(a) : null);
  const holding = (a) => { const v = dynOf(a)[ACTOR]; return typeof v === "string" && v ? (KEYISH.test(v) ? "Small Key" : itemName(v) || plainId(v)) : "Nothing"; };
  // the Properties window (props.js, editor.changes.properties), on a tab
  const openProps = (hs, tab = null) => { const p = changes.properties; if (p) p.open(hs.length === 1 ? hs[0] : null, tab ? { tab } : {}); else toast("The Properties window is not loaded.", "warn"); };

  // ---- the menu ---------------------------------------------------------------------------------------------------
  let open_ = null;   // {el, list, title, at, hashes | null, ground, view: "main" | "contents"}
  // (untested: one small amber ring, never a word chip; UI_DESIGN 2.6)
  const ring = () => h("span.oe-pm-tag.oe-pm-ring", { title: "Untested", "aria-label": "Untested" });
  const tag = (proven) => (proven === "game" ? null : ring());
  // (an orange padlock in the editor's stroked style, beside Unlock, in place of a caution sign: a design decision, 2026-11-18)
  const unlockIcon = () => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [k, v] of Object.entries({ viewBox: "0 0 16 16", width: "14", height: "14", "aria-hidden": "true", class: "oe-pm-unlockicon", style: "flex: none; color: #f0963c" })) svg.setAttribute(k, v);
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    for (const [k, v] of Object.entries({ d: "M3.5 7.5h9v6.5h-9Z M5.5 7.5V5a2.5 2.5 0 015 0v2.5 M8 10v1.6", fill: "none", stroke: "currentColor", "stroke-width": "1.4", "stroke-linejoin": "round", "stroke-linecap": "round" })) p.setAttribute(k, v);
    svg.append(p);
    return svg;
  };
  // Unlock (a design decision, 2026-11-16): on a locked piece only (tools.lockOf: the scenery lock, or the build's "can't be removed"), the warning sign
  // first; a short warning, then it is free (one undo step). `label`: "Unlock" on its own menu, "Unlock <name>" on the ground's
  function unlockRow(hs, label, why, after = null) {
    const b = h("button.oe-pm-item.oe-pm-unlock", { type: "button", role: "menuitem", disabled: ro(), "data-item": "unlock", title: why ? `Locked: ${why}` : "Locked",
      onclick: () => { if (ro()) return; close(); tools.unlockAsk(hs, { after }); } }, unlockIcon(), h("span.oe-pm-label", label));
    return b;
  }
  // Lock (a design decision, 2026-11-16, so a piece unlocked can be put back): on a piece unlocked before, a plain lock sign; locks it again, one undo step
  const lockIcon = () => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [k, v] of Object.entries({ viewBox: "0 0 16 16", width: "14", height: "14", "aria-hidden": "true", class: "oe-pm-lockicon", style: "flex: none" })) svg.setAttribute(k, v);
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    for (const [k, v] of Object.entries({ d: "M3.5 7.5h9v6.5h-9Z M5.5 7.5V5a2.5 2.5 0 015 0v2.5", fill: "none", stroke: "currentColor", "stroke-width": "1.4", "stroke-linejoin": "round" })) p.setAttribute(k, v);
    svg.append(p);
    return svg;
  };
  function lockRow(hs) {
    return h("button.oe-pm-item.oe-pm-lock", { type: "button", role: "menuitem", disabled: ro(), "data-item": "lock", title: "Lock it again",
      onclick: () => { if (ro()) return; close(); tools.relock(hs); } }, lockIcon(), h("span.oe-pm-label", "Lock"));
  }
  // Lock by hand (a design decision, 2026-11-24, so a piece is not selected by accident): any piece not under a lock; a click
  // goes through it from then on, and its own right-click menu offers Unlock (tools.hold, one undo step)
  function holdRow(hs) {
    return h("button.oe-pm-item.oe-pm-lock", { type: "button", role: "menuitem", disabled: ro(), "data-item": "hold", title: "Clicks go through it; right-click it to unlock",
      onclick: () => { if (ro()) return; close(); tools.hold(hs); } }, lockIcon(), h("span.oe-pm-label", "Lock"));
  }
  const freedOnes = (hs) => (tools && tools.relock && tools.isFreed ? hs.map((x) => editor.objects.get(x)).filter((a) => a && tools.isFreed(a)) : []);
  const lockedOnes = (hs) => (tools && tools.lockOf && tools.unlockAsk ? hs.map((x) => editor.objects.get(x)).filter((a) => a && tools.lockOf(a)) : []);
  function item(label, { run, sub = false, disabled = false, hint = null, extra = null, data = {}, key = null, cls = "" }) {
    return h("button.oe-pm-item" + cls, { type: "button", role: "menuitem", disabled, "aria-haspopup": sub ? "true" : null, ...data,
      onclick: () => { if (!disabled) run(); } },
      h("span.oe-pm-label", label), extra, hint ? h("span.oe-pm-hint", hint) : null, key ? h("kbd.oe-pm-key", key) : null,
      sub ? h("span.oe-pm-sub", { "aria-hidden": "true" }, "▸") : null);
  }
  // items other modules add (addItem): {id, label, when(objects) → bool, run(hashes), tag?, disabled?(objects) → a short
  //   reason (greyed, the reason shown) or false, quick?: true (it may be the quick menu's own row), choices?(objects)};
  //   the rest show under Properties
  const extra = [];
  function addItem(spec) {
    if (!spec || !spec.id || (typeof spec.run !== "function" && typeof spec.choices !== "function")) throw new Error("addItem: {id, label, run(hashes) or choices(objects)} needed");
    const it = { when: () => true, ...spec };
    extra.push(it);
    return () => { const i = extra.indexOf(it); if (i >= 0) extra.splice(i, 1); };
  }
  // items other modules add to the ground menu (addGroundItem): after the recent pieces; {id, label, when(at) → bool,
  //   run(at)} with at = {x, y} the point of the view (Make a piece from this room, makepiece.js)
  const ground = [];
  function addGroundItem(spec) {
    if (!spec || !spec.id || typeof spec.run !== "function") throw new Error("addGroundItem: {id, label, run(at)} needed");
    const it = { when: () => true, ...spec };
    ground.push(it);
    return () => { const i = ground.indexOf(it); if (i >= 0) ground.splice(i, 1); };
  }
  function groundExtra(at) {
    const out = [];
    for (const it of ground) {
      let label = null;
      try { if (!it.when(at)) continue; label = typeof it.label === "function" ? it.label(at) : it.label; } catch (e) { console.error(`editor: menu item ${it.id}`, e); continue; }
      if (label) out.push(item(label, { disabled: ro(), data: { "data-item": it.id }, run: () => { close(); try { it.run({ ...at }); } catch (e) { toast(`${it.id}: ${e.message}`, "error"); } } }));
    }
    return out;
  }
  function extraItems(hs) {
    const objs = hs.map((x) => editor.objects.get(x)).filter(Boolean), out = [];
    for (const it of extra) {
      let ok = false;
      let label = null;   // (only for an item that applies, and a label that fails drops just that item)
      let tg = null;   // (tag: a word, or tag(objects) → a word | null, e.g. "untested" only until proven)
      try { ok = !!it.when(objs); if (ok) { label = typeof it.label === "function" ? it.label(objs) : it.label; tg = typeof it.tag === "function" ? it.tag(objs) : it.tag; } } catch (e) { ok = false; console.error(`editor: menu item ${it.id}`, e); }
      const mark = tg ? (tg === "untested" ? ring() : h("span.oe-pm-tag", tg)) : null;
      // (a quick one with choices may be the quick menu's own row too: a Logic Box's kind, logicbox.js)
      if (ok && it.choices) out.push(item(label, { sub: true, extra: mark, data: { "data-item": it.id, "data-quick": it.quick ? "1" : null }, run: () => showChoices(label, it.choices(objs)) }));
      else if (ok) {
        let why = null;   // (disabled(objects) → a short reason: greyed, the reason beside it)
        try { why = it.disabled ? it.disabled(objs) || null : null; } catch (e) { console.error(`editor: menu item ${it.id}`, e); }
        out.push(item(label, { disabled: ro() || !!why, hint: why, extra: mark, data: { "data-item": it.id, title: why || null, "data-quick": it.quick ? "1" : null },
          run: () => { close(); try { it.run(hs.slice()); } catch (e) { toast(`${it.id}: ${e.message}`, "error"); } } }));
      }
    }
    return out;
  }
  // every row a piece (or several) can have: {own: the candidates for the quick menu's own row, more: the rest, shown
  // under Properties}
  function rowsOf(hs) {
    const one = hs.length === 1 ? editor.objects.get(hs[0]) : null, rd = ro(), own = [], more = [];
    if (one) {
      const sign = signOf(one);
      if (sign) own.push(item(sign.talk ? "Edit his words" : "Edit text", { disabled: rd, extra: tag(sign.proven), data: { "data-item": "text" },
        run: () => { close(); M() && M().editText ? M().editText(one.hash) : toast("The sign text box is not loaded.", "warn"); } }));
      const c = contentsOf(one);
      if (c) {
        const now = holding(one);
        own.push(item(`${holdWord(one)}: ${now}`, { disabled: rd, extra: tag(c.proven), data: { "data-item": "contents", title: `${holdWord(one)}: ${now}` },
          run: () => { close(); openProps([one.hash], contentsTab(one)); } }));
      }
    }
    for (const b of extraItems(hs)) (b.dataset.quick ? own : more).push(b);
    return { own, more };
  }
  // the rows the Properties window draws for these pieces (props.js): the sign's text, the contents, then every added
  // item that applies, as plain specs; `section` (an added item's own, else "general"; the viewer's "open-in-editor":
  // "details") says which tab
  function rowSpecs(hs) {
    const objs = hs.map((x) => editor.objects.get(x)).filter(Boolean), out = [];
    const one = objs.length === 1 ? objs[0] : null;
    if (one) {
      const sign = signOf(one);
      if (sign) out.push({ id: "text", label: sign.talk ? "Edit his words" : "Edit text", untested: sign.proven !== "game", run: () => (M() && M().editText ? M().editText(one.hash) : toast("The sign text box is not loaded.", "warn")) });
    }
    for (const it of [...extra.filter((x) => x.quick), ...extra.filter((x) => !x.quick)]) {   // (the quick ones first, as on the menu)
      let label = null, tg = null, why = null, choices = null, section = null, list = null;
      try {
        if (!it.when(objs)) continue;
        label = typeof it.label === "function" ? it.label(objs) : it.label;
        tg = typeof it.tag === "function" ? it.tag(objs) : it.tag;
        why = it.disabled ? it.disabled(objs) || null : null;
        choices = it.choices ? it.choices(objs) || [] : null;
        section = typeof it.section === "function" ? it.section(objs) : it.section;
        list = it.list ? it.list(objs) || [] : null;      // (Properties: the pieces it is about, in a fold, the action under them)
      } catch (e) { console.error(`editor: menu item ${it.id}`, e); continue; }
      if (!label) continue;
      out.push({ id: it.id, label, untested: tg === "untested", tag: tg && tg !== "untested" ? tg : null, why, quick: !!it.quick,
        section: section || (it.id === "open-in-editor" ? "details" : "general"),
        choices: choices ? choices.map((c) => ({ label: c.label, on: !!c.on, run: c.run })) : null,
        list, listLabel: it.listLabel || null, action: it.action || null,
        run: () => it.run(hs.slice()) });
    }
    return out;
  }
  // the item grid for a piece: Properties on its Contents / Drops tab → the window's element
  function openContents(hash) {
    const a = editor.objects.get(hash), c = a && contentsOf(a);
    if (!c) return null;
    close();
    openProps([hash], contentsTab(a));
    const w = changes.properties && changes.properties.window;
    return w ? w.el : null;
  }
  // what is not tried in the game yet, for the head's count: the Properties window's list (the piece, its rows, its
  // tabs' settings), else the piece itself (its kit piece) and every row marked so
  function untestedOf(hs, rows) {
    if (changes.properties && changes.properties.untestedOf) { try { return changes.properties.untestedOf(hs).length; } catch (e) { /* (below) */ } }
    const one = hs.length === 1 ? editor.objects.get(hs[0]) : null, kp = one && !one.camera ? kitPiece(tileKeyOf(one)) : null;
    const marked = [...rows.own, ...rows.more].filter((b) => b.querySelector(".oe-pm-ring")).length;
    return marked + (kp && kp.proven && kp.proven !== "game" ? 1 : 0);
  }
  // the quick menu: Duplicate, Bring here, Delete, and Unlock / Lock on the game's scenery, nothing more: no Properties, Drops or turn
  // rows (a design decision, 2026-11-17). The rest is in the Piece panel on the
  // right (the selected piece: its settings, Drops / Contents, Edit text, …; P shows it) and on the keys (Q / E turn); rowsOf still feeds the
  // head's untested count and the tests.
  // CUT, COPY, PASTE (a design decision, 2026-11-17): Paste puts the copies where the menu was opened. The keys shown are the
  // user's own (../keymap.js)
  const sev = () => changes.several || null;
  function clipItems(at, { pieces = true } = {}) {
    const rd = ro(), out = [], s = sev();
    if (!s) return out;
    if (pieces && tools && tools.cut) out.push(item("Cut", { disabled: rd, key: keymap.wordsOf("cut") || null, data: { "data-item": "cut" }, run: () => { close(); tools.cut(); } }));
    if (pieces) out.push(item("Copy", { key: keymap.wordsOf("copy") || null, data: { "data-item": "copy" }, run: () => { close(); s.copy(); } }));
    if (s.clip) out.push(item("Paste", { disabled: rd, key: keymap.wordsOf("paste") || null, data: { "data-item": "paste", title: "Here, where the menu opened" }, run: () => { close(); s.paste(at); } }));
    return out;
  }
  function pieceItems(hs, rows = rowsOf(hs)) {
    const rd = ro(), out = [];
    out.push(...clipItems(open_ ? { ...open_.at } : null));
    if (tools && tools.duplicate) out.push(item("Duplicate", { disabled: rd, key: keymap.wordsOf("duplicate") || null, data: { "data-item": "duplicate" }, run: () => { close(); tools.duplicate(); } }));
    // (on the ground right under the camera, one undo step (bring.js); B puts the selected piece where the mouse points instead)
    out.push(item("Bring here", { disabled: rd, data: { "data-item": "bring", title: "To the ground under the camera. B: where the mouse points" },
      run: () => { close(); if (tools && tools.bring) tools.bring(hs, "camera"); else bringHere(editor, changes, hs, "camera"); } }));
    // (the server's reasons up front, MAKER 20: Delete greyed with the reason when the build can't take it away)
    const info = changes.pieceInfo || null;
    const noDel = info ? hs.map((x) => info.refused(editor.objects.get(x), "delete")).find(Boolean) || null : null;
    const shut = lockedOnes(hs);
    if (shut.length) out.push(unlockRow(hs, "Unlock", tools.lockOf(shut[0]).why));
    else if (freedOnes(hs).length) out.push(lockRow(hs));
    else if (tools && tools.hold) out.push(holdRow(hs));
    // BREAK APART (a design decision, 2026-11-24: a placed Full Room is taken apart so the pieces inside can be moved
    // and given logic): a piece of several (a Full Room, a merged or captured piece) becomes its objects, each on its own, one undo
    // step (changes.breakApart; Properties has it too, under the piece's Objects)
    const grp = hs.length === 1 && changes.groupOf ? changes.groupOf(hs[0]) : null;
    if (grp) {
      const n = (changes.companionsOf ? changes.companionsOf(grp).length : 0) + 1;
      out.push(item(`Break apart (${n} objects)`, { disabled: rd, data: { "data-item": "break-apart", title: "Each object on its own, to move, connect and delete one by one. Undo puts them together again." },
        run: () => { close(); const free = changes.breakApart(hs[0]); if (free) { toast(`Broken apart: ${free.length} objects.`, "info", { ms: 3500 }); editor.select([hs[0]]); } } }));
    }
    if (tools && tools.del) out.push(item("Delete", { cls: ".oe-pm-danger", key: keymap.wordsOf("delete") || null, disabled: rd || (!!noDel && hs.length === 1), hint: noDel && hs.length === 1 ? "can't be removed" : null, data: { "data-item": "delete", title: noDel || null }, run: () => { close(); tools.del(); } }));
    return out;
  }
  // the head: the picture, the name, the kind, "○ N untested" (a press opens Properties on its Details tab)
  function head(hs, rows) {
    const one = hs.length === 1 ? editor.objects.get(hs[0]) : null, kp = one && !one.camera ? kitPiece(tileKeyOf(one)) : null;
    const pic = h("span.oe-pm-pic.oe-pm-headpic", { "aria-hidden": "true" });
    if (one && M() && M().thumb) M().thumb(kp ? kp.type : one.type).then((u) => { if (u) pic.style.backgroundImage = `url("${u}")`; }, () => {});
    const n = untestedOf(hs, rows);
    const kind = one ? (kp ? KIND[kp.category] || kp.category || "Object" : "Game Object") : "Several objects";
    return h("div.oe-pm-head", {}, one ? pic : null,
      h("div.oe-pm-headtext", {}, h("div.oe-pm-title", { title: one ? nameOf(one) : null }, one ? nameOf(one) : `${hs.length} objects`), h("div.oe-pm-kind", kind)),
      // (words only since the menu has no Properties row, a design decision, 2026-11-17: Properties on the right says what is untested)
      n ? h("span.oe-pm-untested", { title: "Some of it is not yet tried in the game: Properties shows what" }, ring(), `${n} untested`) : null);
  }
  // the item grid's wider menu (MAKER 26), kept inside the window
  function wide(on) {
    if (!open_) return;
    open_.el.classList.toggle("oe-pm-wide", !!on);
    if (on) { const r = open_.el.getBoundingClientRect(); if (r.right > innerWidth - 8) open_.el.style.left = `${Math.max(8, innerWidth - r.width - 8)}px`; }
  }
  // back one view: the quick menu
  function goBack() {
    if (!open_) return;
    open_.view = "main"; paint();
  }
  function paint() {
    if (!open_ || open_.view !== "main") return;
    wide(false);
    let kids;
    if (open_.ground) {
      // (no list of recent pieces to place here: a design decision, 2026-11-14.
      // What is left acts on this spot: the scenery under the mouse, a piece made from the room, water)
      // (a right click on the bare floor offers nothing but Unlock, when there is one: a design decision, 2026-11-17. The rows other modules add
      // (addGroundItem: Make a piece, Water here) are kept but not offered here; with nothing to unlock no menu opens at all)
      // (no heading: a design decision, 2026-11-18)
      open_.title.replaceChildren();
      kids = [];
      // (the game's scenery under the mouse, locked so the ground stays the ground: "<name> ▸" edits it, MAKER 20)
      // (a design decision, 2026-11-16: a locked piece gets Unlock with a warning sign, every lock the same rule: "Unlock <name>", a short warning, then its own menu)
      const sc = open_.scenery && editor.objects.get(open_.scenery);
      if (sc && tools && tools.unlockAsk && tools.lockOf && tools.lockOf(sc) && !ro()) {
        const at = { ...open_.at }, hh = sc.hash;
        const row = unlockRow([hh], `Unlock ${nameOf(sc)}`, tools.lockOf(sc).why, () => { editor.select([hh]); open(at, [hh]); });
        row.dataset.item = "scenery";
        kids.unshift(row);
      }
      if (!sc) kids.push(...clipItems({ ...open_.at }, { pieces: false }));      // (bare ground, something copied: Paste here)
      if (!kids.length) { close(); return; }   // (nothing to do on this spot: no empty box)
    }
    else {
      const hs = open_.hashes.filter((x) => editor.objects.get(x));
      if (!hs.length) { close(); return; }
      const rows = rowsOf(hs);
      open_.title.replaceChildren(head(hs, rows));
      kids = pieceItems(hs, rows);
      // (no long descriptions and no Notes: the head says only what it is, such as Game Object; a design decision, 2026-11-17.
      // No note on top; a greyed Delete still says why in its tip. Only an unlocked piece gets one short line)
      const freed = hs.length === 1 && changes.isUnlocked && changes.isUnlocked(hs[0]);
      if (freed) kids.unshift(h("div.oe-pm-note", { role: "note", "data-note": "pieceinfo" }, "Unlocked: the game may break."));
    }
    const had = open_.el.contains(document.activeElement) ? [...open_.list.querySelectorAll(".oe-pm-item")].indexOf(document.activeElement) : -1;
    open_.list.replaceChildren(...kids);
    if (ro() && !open_.ground) open_.list.append(h("div.oe-pm-empty", `Read only: ${changes.readOnly}`));
    focusAt(had >= 0 ? had : 0);
  }

  // an added item's choices ▸ ([{label, on, run}]): a short list, the current one ticked; a choice runs and closes
  function showChoices(label, choices) {
    if (!open_) return;
    open_.view = "choices";
    const back = h("button.oe-pm-item.oe-pm-back", { type: "button", role: "menuitem", onclick: () => goBack() }, h("span.oe-pm-label", `‹ ${label}`));
    open_.list.replaceChildren(back, ...(choices || []).map((c, i) => item(c.label, { hint: c.on ? "✓" : null, data: { "data-choice": String(i) },
      run: () => { close(); try { c.run(); } catch (e) { toast(e.message, "error"); } } })));
    focusAt(1 + Math.max(0, (choices || []).findIndex((c) => c.on)));
  }
  // ---- the Contents / Drops tab (Properties, MAKER 27 C5; UI_DESIGN 2.4) ------------------------------------------------
  // "Now: Megaton Hammer" with Empty it; Search; group chips; the grid of big pictures: Nothing and the Small Key first,
  // then the server's groups; the note of the item under the mouse at the foot. A pick is one undo step; the window stays.
  const contentsTab = (a) => (isEnemy(a) ? "drops" : "contents");
  const grid = { items: undefined, names: null, keys: undefined, asking: null };   // (read once: the item list, the viewer's icons, the kit's keys)
  const look = { hash: null, q: "", group: null };   // (the search and the chip, kept while the window shows the piece)
  function gridReady(offer, rerender) {
    const table = Array.isArray(offer.values) && offer.values.length > 0;
    // (with the kit's table the item list is not needed to draw, but its names are: what a game chest holds may not be in the table; read in the
    // background, then drawn again with the name)
    if (table && grid.items === undefined && !grid.naming) grid.naming = loadItems(editor.api).then((m) => { grid.items = m || null; if (changes.properties) changes.properties.rerender(); }, () => { grid.items = null; });
    if ((table || grid.items !== undefined) && grid.names && grid.keys !== undefined) return true;
    if (!grid.asking) {
      grid.asking = Promise.all([
        table || grid.items !== undefined ? null : loadItems(editor.api).then((m) => { grid.items = m || null; }, () => { grid.items = null; }),
        grid.names ? null : loadIconNames(editor.api).then((n) => { grid.names = n || new Set(); }, () => { grid.names = new Set(); }),
        grid.keys !== undefined ? null : Promise.resolve(changes.snap && changes.snap.placer ? changes.snap.placer.kit() : null)
          .then((k) => { grid.keys = (k && k.keys) || null; }, () => { grid.keys = null; }),
      ]).then(() => { grid.asking = null; if (rerender) rerender(); if (changes.properties) changes.properties.rerender(); });   // (whoever asked first: the window shows it)
    }
    return false;
  }
  // the items this piece can hold, and the Small Key, from the server's table on the offer (else the item list)
  function itemsFor(a, offer) {
    const table = Array.isArray(offer.values) && offer.values.length ? offer.values.map(fromTable) : null;
    const items = table ? new Map() : grid.items;
    if (!table && !items) return null;
    const all = table ? table.filter((i) => i.id !== "small_key")
      : [...items.values()].filter((i) => (!i.keys || i.keys[ACTOR]) && !KEYISH.test(i.value)).sort((x, y) => (y.uses || 0) - (x.uses || 0));
    const tk = table && table.find((i) => i.id === "small_key");
    const key = tk ? { ...tk, name: "Small Key", ...(tk.fields ? { [isEnemy(a) ? "enemy" : "chest"]: tk.fields } : {}) }
      : { ...levelKey(offer, items, grid.keys), name: "Small Key" };
    return { all, key };
  }
  // Nothing: no item (a chest of ours left empty has not been opened in the game yet)
  const nothingOf = (a, offer) => ({ value: "", name: "Nothing", nothing: true, proven: isEnemy(a) ? offer.proven : "no", icon: null,
    note: isEnemy(a) ? "It drops nothing of its own." : "The chest is empty." });
  const curOf = (a) => { const v = dynOf(editor.objects.get(a.hash) || a)[ACTOR]; return typeof v === "string" ? v : ""; };
  function renderContents(host, a, ctx) {
    const offer = contentsOf(a), rd = ro() || !!ctx.readOnly;
    // (the server's settings.drops, MAKER 29: `available: false` with a plain `why` greys it, as every enemy setting)
    const ds = isEnemy(a) && changes.enemyCard && changes.enemyCard.specOf ? (changes.enemyCard.specOf(a).settings || {}).drops : null;
    if (!offer || (ds && ds.available === false)) {
      if (isEnemy(a)) host.append(h("h3.oe-props-h", "Drops"), h("p.oe-props-lead", "What it drops where it dies."),
        h("div.z-field.oe-ec-off", { "data-setting": "drops", "aria-disabled": "true" }, h("div.z-field-top", h("span.z-field-name", "Drops"), h("span.z-field-val", "Nothing")),
          h("div.z-field-sub", (ds && ds.available === false && ds.why) || "Can't drop an item yet.")));
      return;
    }
    if (look.hash !== a.hash) { look.hash = a.hash; look.q = ""; look.group = null; }
    const word = holdWord(a), cur = curOf(a);
    host.append(h("h3.oe-props-h", word), h("p.oe-props-lead", isEnemy(a) ? "What it drops where it dies." : /TBox|Chest/i.test(a.type) ? "What the chest gives." : "What it holds."));
    if (!gridReady(offer, ctx.rerender)) { host.append(h("div.z-empty", "Reading the item list…")); return; }
    const got = itemsFor(a, offer);
    if (!got) { host.append(h("div.z-empty", "Couldn't read the item list.")); return; }
    const { all, key } = got, names = grid.names, nothing = nothingOf(a, offer);
    const known = [nothing, key, ...all].find((i) => i.value === cur) || null;
    const nowName = cur ? (known ? known.name || known.value : KEYISH.test(cur) ? "Small Key" : itemName(cur) || plainId(cur)) : "Nothing";
    const pick = (i) => {
      if (i.nothing) return setContents(a.hash, { value: "", name: "Nothing", nothing: true }, offer, { quiet: true, after: ctx.rerender });
      return setContents(a.hash, i, i === key ? { ...offer, proven: key.proven } : offer, { quiet: true, after: ctx.rerender });
    };
    // Now: the picture, the name, Empty it
    const nowPic = known ? tile(h, known, { look: "pic", names }) : null;
    host.append(h("div.z-field.oe-ct-now", { "data-setting": "contents" },
      h("div.z-field-top", nowPic, h("span.z-field-name", "Now: ", h("b.oe-ct-name", nowName)), h("span.z-grow"),
        h("button.z-btn.sm.quiet", { type: "button", "data-act": "empty", "data-k": "empty", disabled: rd || !cur, onclick: () => pick(nothing) }, "Empty it")),
      false ? h("div.z-field-sub", h("span.z-mark", { title: "Untested" }), isEnemy(a) ? " Untested." : " Untested.") : null));
    // Search and the group chips
    const note = h("div.oe-it-note.oe-ct-note", { role: "status", "aria-live": "polite" });
    const sayNote = (i) => { note.textContent = i && i.note ? `${i.name || i.value}: ${i.note}` : ""; };
    const order = (Array.isArray(offer.groups) && offer.groups.length ? offer.groups : null) || itemGroups() || GROUPS;
    const q = h("input.z-input.oe-ct-search", { type: "search", placeholder: "Search items", "aria-label": "Search items", "data-k": "search", value: look.q });
    const chips = h("div.oe-ct-chips", { role: "group", "aria-label": "Groups" });
    const box = h("div.oe-ct-grid", { role: "group", "aria-label": "Items" });
    const tileFor = (i, extra = {}, real = i) => tile(h, i, { look: "big", on: i.nothing ? !cur : i.value === cur, untested: i.proven !== undefined && i.proven !== "game", disabled: rd, names,
      data: { "data-value": i.value, "data-k": `item:${i.value}`, ...extra }, onNote: sayNote, run: () => pick(real) });
    const fill = () => {
      const s = look.q.trim().toLowerCase(), groups = groupItems(all, s, order);
      chips.replaceChildren(...[null, ...groupItems(all, "", order).map((g) => g.group)].map((g) => h("button.z-btn.sm.quiet.oe-ct-chip", {
        type: "button", class: look.group === g ? "on" : null, "aria-pressed": String(look.group === g), "data-group": g || "", "data-k": `chip:${g || ""}`,
        onclick: () => { look.group = g; fill(); } }, g || "All")));
      const out = [];
      if (!look.group) {
        const first = [nothing, key].filter((i) => !s || (i.nothing ? "nothing empty" : "small key").includes(s) || s.includes(i.nothing ? "nothing" : "key"));
        if (first.length) out.push(h("div.z-items.oe-it-key", { role: "group", "aria-label": "Nothing or Small Key" },
          ...first.map((i) => (i.nothing ? tileFor(i, { "data-nothing": "1" })
            : tileFor({ value: key.value, name: "Small Key", note: "Opens a locked door here.", icon: key.icon || null, proven: key.proven }, { "data-key": "small" }, key)))));
      }
      for (const g of groups) {
        if (look.group && g.group !== look.group) continue;
        out.push(h("div.z-label.oe-it-group", g.group), h("div.z-items", { role: "group", "aria-label": g.group }, ...g.items.map((i) => tileFor(i, { "data-group": g.group }))));
      }
      box.replaceChildren(...(out.length ? out : [h("div.z-empty", "Nothing matches.")]));
    };
    q.oninput = () => { look.q = q.value; fill(); };
    fill();
    host.append(q, chips, box, note);
  }
  const contentsUntested = (a) => {
    const offer = contentsOf(a), out = [];
    if (!offer) return out;
    if (offer.proven !== "game") out.push({ what: holdWord(a), why: isEnemy(a) ? "untested" : "untested" });
    const cur = curOf(a), got = cur && gridReady(offer, null) ? itemsFor(a, offer) : null;
    const it = got ? [got.key, ...got.all].find((i) => i.value === cur) : null;
    if (it && it.proven !== undefined && it.proven !== "game") out.push({ what: `${holdWord(a)}: ${it.name || it.value}`, why: it.note || "untested" });
    return out;
  };
  // (a game piece: back to the game's own item; a placed one: back to what it came with)
  const contentsChanged = (a) => !!(changes.store && changes.store.changes.some((x) => x.op === "set" && x.hash === a.hash && (x.key === ACTOR || x.key === TABLE)));
  const contentsReset = (a) => { const o = contentsOf(a); if (!o) return; changes.set(a.hash, ACTOR, null); if (o.keys.includes(TABLE)) changes.set(a.hash, TABLE, null); };
  // the two tabs, for props.js addSection (tools.js adds them)
  const contentsSections = () => [
    { id: "contents", label: "Contents", order: 60, when: (a) => !!contentsOf(a) && !isEnemy(a), render: renderContents, untested: contentsUntested, changed: contentsChanged, reset: contentsReset },
    // (every enemy has the Drops tab, after Stats: greyed with why where it can't drop an item; enemycard.js's order)
    { id: "drops", label: "Drops", order: 40, when: (a) => isEnemy(a), render: renderContents, untested: contentsUntested, changed: contentsChanged, reset: contentsReset },
  ];
  // a row of the server's table as the picker's item: `type` is what goes in Drop__DropActor; `icon` is the texture stem
  // /api/icon serves (itemgrid.js iconOf)
  function fromTable(r) {
    return { id: r.id, value: r.type || r.value, name: r.name, group: r.group, note: r.note || "", proven: r.proven, icon: r.icon || null, fields: r.fields || null };
  }
  // (quiet: from the tab, which shows the result; after(): redraw it)
  function setContents(hash, it, offer, { quiet = false, after = null } = {}) {
    const a = editor.objects.get(hash);
    if (!a) return;
    const clearTable = offer.keys.includes(TABLE) && dynOf(a)[TABLE] != null;
    const fields = it.chest || it.enemy ? (isEnemy(a) ? it.enemy : it.chest) : null;   // (the Small Key: the kit's keys block)
    wide(false);
    changes.gesture(`${holdWord(a)}: ${it.name || it.value}`, () => {
      if (fields) { for (const [k, v] of Object.entries(fields)) changes.set(hash, k, v); return; }
      changes.set(hash, ACTOR, it.value);   // (Nothing: "", as the game's own empty ones)
      if (it.nothing && offer.keys.includes(TABLE)) changes.set(hash, TABLE, "None");
      else if (clearTable) changes.set(hash, TABLE, null);   // (one or the other: the server's kit)
    });
    if (quiet) { if (after) after(); return; }
    close();
    const untried = offer.proven !== "game" || (it.proven !== undefined && it.proven !== "game");
    toast(`${nameOf(a)} now ${isEnemy(a) ? "drops" : "holds"} ${it.name || it.value}.`, "info", { ms: it.note ? 6000 : 3500 });
  }

  // ---- focus navigation -------------------------------------------------------------------------------------------
  const stops = () => (open_ ? [...open_.el.querySelectorAll(".oe-pm-item:not([disabled]), .oe-pm-search")] : []);
  function focusAt(i) { const s = stops(); if (s.length) try { s[Math.max(0, Math.min(i, s.length - 1))].focus({ preventScroll: true }); } catch (e) { /* ignore */ } }
  function keydown(e) {
    if (!open_) return;
    const s = stops(), i = s.indexOf(document.activeElement), inText = typingIn(e.target);
    const go = (j) => { e.preventDefault(); e.stopPropagation(); if (s.length) s[(j + s.length) % s.length].focus({ preventScroll: true }); };
    if (e.key === "ArrowDown") return go(i + 1);
    if (e.key === "ArrowUp") return go(i < 0 ? s.length - 1 : i - 1);
    if (!inText && e.key === "Home") return go(0);
    if (!inText && e.key === "End") return go(s.length - 1);
    if (!inText && e.key === "ArrowRight" && document.activeElement && document.activeElement.getAttribute("aria-haspopup")) { e.preventDefault(); e.stopPropagation(); document.activeElement.click(); return; }
    const backKey = e.key === "Escape" || (!inText && (e.key === "ArrowLeft" || e.key === "Backspace"));
    if (backKey && open_.view !== "main") { e.preventDefault(); e.stopPropagation(); goBack(); return; }
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
  }

  function show(at, state) {
    close();
    const title = h("div.oe-pm-top"), list = h("div.oe-pm-list");
    const el = h("div.oe-pmenu", { role: "menu", "aria-label": state.ground ? "Place a recent object" : "Object", tabindex: "-1", onkeydown: keydown,
      oncontextmenu: (e) => e.preventDefault() }, title, list);
    open_ = { el, list, title, at: { x: at.x ?? innerWidth / 2, y: at.y ?? innerHeight / 2 }, view: "main", ...state };
    document.body.append(el);
    paint();
    const W = innerWidth, H = innerHeight, r = el.getBoundingClientRect();
    el.style.left = `${Math.max(8, Math.min(open_.at.x + 4, W - r.width - 8))}px`;
    el.style.top = `${Math.max(8, Math.min(open_.at.y + 4, H - r.height - 8))}px`;
    setTimeout(() => { if (open_ && open_.el === el) addEventListener("pointerdown", outside, true); }, 0);
    return el;
  }
  function open(at = {}, hashes) {
    const hs = (hashes || (editor.selection ? editor.selection() : [])).filter((x) => editor.objects.get(x));
    return hs.length ? show(at, { hashes: hs, ground: false }) : null;
  }
  const openGround = (at = {}) => show(at, { hashes: [], ground: true, scenery: at.scenery || null });
  const outside = (e) => { if (open_ && !open_.el.contains(e.target)) close(); };
  function close() {
    if (!open_) return;
    open_.el.remove();
    open_ = null;
    removeEventListener("pointerdown", outside, true);
  }

  // ---- the "menu" action (input.js): a right click in the view opens a piece's menu, else the ground's; the keyboard's
  // Menu key or Shift+F10 opens the selection's menu, else the ground's, in the middle of the view ----------------------
  // the drawn piece under a point, from the view itself (the viewer's hover can lag behind: after placing, it still named the
  // placed piece while the mouse was on another one): the nearest instance of a mesh that names its objects (`ids`)
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  function pickAt(x, y, also = null) {
    const three = editor.scene && editor.scene.three;
    if (!three || !three.scene || !three.camera || !canvas.getBoundingClientRect) return null;
    const r = canvas.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    ndc.set((x - r.left) / r.width * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, three.camera);
    let best = null;
    three.scene.traverseVisible((o) => {
      const ids = o.isMesh && o.userData && o.userData.ids;
      if (!Array.isArray(ids) || !ids.length) return;
      if (also && !also.drawn && ids.includes(also.hash)) also.drawn = true;
      const hit = ray.intersectObject(o, false)[0];
      if (!hit) return;
      const hash = ids[hit.instanceId === undefined ? 0 : hit.instanceId];
      if (hash && (!best || hit.distance < best.d)) best = { d: hit.distance, hash };
    });
    // (and the pieces drawn as pins, glyphs or Camera cones, which name no objects here: the nearer wins, as grab.js under. A cone in front of a tree is the cone)
    let ph = null;
    try { ph = editor.scene.pickAt ? editor.scene.pickAt(x, y, { shapes: false }) : null; } catch (e) { ph = null; }
    if (ph && ph.hash && (!best || ph.distance < best.d)) best = { d: ph.distance, hash: ph.hash };
    return best ? best.hash : null;
  }
  function onMenu(d) {
    if ((editor.state.mode || "view") !== "view") return false;
    if (rot && rot.close) rot.close();
    const r = canvas.getBoundingClientRect ? canvas.getBoundingClientRect() : { left: 0, top: 0, width: 0, height: 0 };
    if (d.x === undefined) {   // (a key: no point)
      const at = { x: r.left + r.width / 2, y: r.top + r.height / 2 };
      return !!open(at);   // (no selection: nothing to offer, the ground's menu holds only Unlock, which needs a point)
    }
    // (what is drawn under the pointer first; else the viewer's hover (a glyph, a piece with no shape yet), its box, the ground)
    const hov = hoveredHash(), also = hov ? { hash: hov, drawn: false } : null;
    let hit = null;
    try { hit = pickAt(d.x, d.y, also); } catch (e) { hit = null; }
    let scenery = null;   // (the game's locked scenery under the mouse: offered on the ground menu)
    if (hit && editor.objects.get(hit) && locked(editor.objects.get(hit))) scenery = hit;
    if (hit && (!editor.objects.get(hit) || locked(editor.objects.get(hit)))) hit = null;
    if (hov && also && !also.drawn) hit = hov;   // (a glyph: drawn small in front of what is behind it)
    // (an added piece behind a wall never wins over the game's scenery in front, which is being unlocked to delete it: a design decision,
    // 2026-11-17. The game's scenery drawn nearest under the pointer is what was clicked: no added piece behind it, from the hover or a box, stands in for it)
    if (!hit && !scenery) hit = hov;
    // (a box the user locked by hand under the mouse, nothing else here: its Unlock. A click goes through it, so the view's own pick never names it)
    if (!hit && !scenery && editor.scene.boxUnder && changes.d && Array.isArray(changes.d.held) && changes.d.held.length) {
      const hb = editor.scene.boxUnder(d.x, d.y, changes.d.held.map((x) => editor.objects.get(x)).filter(Boolean));
      if (hb) scenery = hb.hash;
    }
    if (!hit && !scenery) { const b = boxAt(d.x, d.y); hit = b ? b.hash : null; }
    if (!hit && !scenery && editor.scene.groundAt) { const g = editor.scene.groundAt(d.x, d.y); hit = g && g.hash; }
    const a = hit ? editor.objects.get(hit) : null;
    if (a && !locked(a)) {
      const sel = editor.selection ? editor.selection() : [];
      if (!sel.includes(hit)) editor.select([hit]);
      open({ x: d.x, y: d.y }, sel.includes(hit) ? sel : [hit]);
      return true;
    }
    // (the game's locked scenery under the mouse: its Unlock, alone. The bare ground: no menu)
    if (!scenery && a && locked(a)) scenery = a.hash;
    if (scenery && tools && tools.lockOf && tools.lockOf(editor.objects.get(scenery)) && !ro()) { openGround({ x: d.x, y: d.y, scenery }); return !!open_; }
    if (!scenery && changes.several && changes.several.clip && !ro()) { openGround({ x: d.x, y: d.y }); return !!open_; }      // (only Paste)
    return false;
  }
  const offMenu = input ? input.on("menu", onMenu) : null;
  const offs = [
    editor.on("layout:loaded", close),
    editor.on("objects:changed", () => paint()),
    editor.on("maker:placed", (e) => { if (e && e.piece && e.piece.id) remember(e.piece.id); }),
  ];

  return {
    open, openGround, close, recentPieces, addItem, addGroundItem, pickAt, rowSpecs, openContents, contentsSections, get menu() { return open_ ? open_.el : null; },
    dispose() { close(); if (offMenu) offMenu(); for (const o of offs) o(); delete changes.contentsOffer; },
  };
}

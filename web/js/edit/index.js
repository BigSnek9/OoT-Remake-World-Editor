// The editing tools' entry point: install(editor) registers `editor.changes` (tasks\README.md 2.3), opens a mod, keeps the
// scene in step with the change store, saves, and mounts the editing panels. The viewer's shell calls it once:
//   import("./edit/index.js").then((m) => m.install(editor));
//
// Hashes: the store names an added object "@<change id>" (build.py's form, used in links and later changes). The
// scene needs a real hash for it, so every add made here carries a `hash` (random, 64-bit); `editor.changes` takes and
// gives scene hashes and translates. (An add without one, from an older document, is shown under a stand-in hash.)
import { ChangeStore, normHash } from "./changes.js";
import { Saver } from "./save.js";
import { offerEmergency, readOnlyDialog, conflictDialog } from "./savebar.js";
import { h, dialog, typing } from "./dom.js";
import { installChecks } from "./check.js";
import { installLoadMeter } from "./loadmeter.js";
import { installRoomPick } from "./roompick.js";
import { isStartPos, startPosText } from "./scenery.js";
import { labelOf, setTypeNames, setPlaceNames, pieceName } from "./labels.js";
import { fromEuler, toEuler, mul, apply as applyM } from "./snap/magnets.js";
import { filled } from "./fullrooms.js";
import { createInput } from "./input.js";
import * as keymap from "../keymap.js";
import { installGlow } from "./glow.js";
import { lookOf, specOf } from "./enemycard.js";
import { placeFor, focusChanges, forward } from "./camerapiece.js";

const LAST_MOD = "oot-editor:lastMod";
const AUTOSAVE = "oot-editor:autosave";   // "1": autosave on in this browser
// localStorage's shape, in memory (tests)
export const memoryStorage = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k), key: (i) => [...m.keys()][i] ?? null, get length() { return m.size; } }; };
const clone = (x) => JSON.parse(JSON.stringify(x));
const local = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* ignore */ } },
};

function cssOnce() {
  if (document.querySelector('link[data-oe-css]')) return;
  const href = new URL("../../edit.css", import.meta.url).href;
  document.head.append(h("link", { rel: "stylesheet", href, "data-oe-css": "" }));
}

export function randomHash(taken = () => false) {
  for (;;) {
    const b = new Uint8Array(8);
    crypto.getRandomValues(b);
    b[0] &= 0x7f;   // (below 2^63: safe as a signed or unsigned 64-bit value)
    const hx = "0x" + [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
    if (hx !== "0x0000000000000000" && !taken(hx)) return hx;
  }
}
// a stand-in scene hash for an add that has none (FNV-1a 64 of the mod name and change id; display only)
// a character's hash, as the view and the selection know it (share.js: the Export window's Go To on a person)
export const characterHash = (id) => standIn("character", id);
function standIn(name, id) {
  let x = 0xcbf29ce484222325n;
  for (const ch of `${name}/${id}`) { x ^= BigInt(ch.codePointAt(0)); x = (x * 0x100000001b3n) & 0xffffffffffffffffn; }
  return "0x" + ((x & 0x3fffffffffffffffn) | 0x4000000000000000n).toString(16).padStart(16, "0");
}

// A slot of the viewer's shell, or a stand-in host while the shell has none.
function mountSlot(editor, slot, el) {
  try { return editor.ui.mount(slot, el); } catch (e) { /* (no such slot yet) */ }
  let host = document.querySelector(`[data-oe-host="${slot}"]`);
  if (!host) {
    host = h("div.oe-host", { dataset: { oeHost: slot } });
    const view = document.getElementById("view");
    if (slot.startsWith("view:") && view) view.append(host);
    else document.body.append(host);
  }
  host.append(el);
  return () => el.remove();
}

export function install(editor, opts = {}) {
  if (editor.changes && editor.changes.__laneC) return editor.changes;
  cssOnce();
  const remember = (name) => { if (opts.remember !== false) local.set(LAST_MOD, name); };   // (tests pass remember: false)
  const toast = (text, level = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(text, level, o) : console.log(text));
  // (a part of the editor that did not load, a dropped connection as a rule: plain words and a Reload button. The technical words are in the console
  // and, as the toast's `detail`, kept for a bug report: shell.js toast, report.js)
  const reloadWith = (e) => ({ detail: e && e.message, actions: [{ label: "Reload", fn: () => location.reload() }] });
  const setKey = () => (editor.state.area && editor.state.set ? `${editor.state.area}/${editor.state.set}` : null);

  // originals: the loaded set from the viewer; sets seen earlier this session from a cache
  const seen = new Map();   // set -> Map(hash -> original)
  const original = (set, hash) => {
    if (set === setKey()) return editor.objects.original(hash);
    const m = seen.get(set);
    return m ? m.get(hash) || null : undefined;
  };
  const store = new ChangeStore({ original });
  store.scope = setKey();
  // (Link's age: an area's Child and Adult maps, from the area list; a Both ages piece is in both: changes.js `_in`, oot/ages.py)
  const ageMaps = (set) => {
    const [area, name] = String(set || "").split("/");
    const a = (editor.state && editor.state.areas || []).find((x) => x.name === area), s = a && a.sets.find((x) => x.name === name);
    const ch = a && a.sets.find((x) => x.kind === "Child"), ad = a && a.sets.find((x) => x.kind === "Adult");
    if (!s || !ch || !ad || (s.kind !== "Child" && s.kind !== "Adult")) return null;
    return { kind: s.kind, other: `${area}/${(s.kind === "Child" ? ad : ch).name}` };
  };
  store.siblingOf = (set) => { const m = ageMaps(set); return m ? m.other : null; };
  store.siblingKind = (set) => { const m = ageMaps(set); return m ? m.kind : null; };
  // "Added Chest · gives Blue Rupee": an added object by its plain name and what it gives now
  store.addLabel = (c) => {
    try {
      const parts = store.partsOf(c);
      if (parts.length && changes.kitPiecesOfType) {   // (a merged piece: the kit piece with these parts names it)
        const types = parts.map((x) => x.type).sort().join();
        // (a Full Room: its copy with parts once asked for (fullrooms.js); before that, after a reload, the room of this model with as many parts)
        const kps = changes.kitPiecesOfType(c.type).map((k) => filled(k) || k);
        const p = kps.find((k) => Array.isArray(k.parts) && k.parts.map((q) => q.type).sort().join() === types) ||
          (c.editor && c.editor.room ? kps.find((k) => k.fullRoom && k.id === c.editor.room) : null) ||   // (its kit id: its parts may be fewer, a door left out where it joins another room)
          (c.editor && c.editor.pivot ? kps.find((k) => k.fullRoom && k.partsCount === parts.length) : null);
        if (p && p.name) return p.name;
      }
      const o = store.current(c.set, "@" + c.id);
      if (!o || !o.raw || !o.raw.Gyaml) return null;
      // (named by the kit piece it matches, "Treasure Chest" not the type's other piece "Key Chest"; then what it gives)
      const lab = labelOf(o.raw), short = labelOf(o.raw, { names: true }).split(" · ")[0];
      const kitName = editor.maker && editor.maker.kit ? pieceName(editor, changes, o) : null;
      return kitName && kitName !== "object" && lab.startsWith(short) ? kitName + lab.slice(short.length) : lab;
    } catch (e) { return null; }
  };
  // undo / redo of an edit made in another area (MAKER 20: one mod, several areas; the document keeps them all):
  // nothing changes in the view, so say where it happened
  const areaName = (set) => String(set).split("/")[0].replace(/([a-z])([A-Z])/g, "$1 $2");
  function elsewhere(word, fn) {
    const set = setKey(), before = new Map(store.changes.map((c) => [c.id, JSON.stringify(c)]));
    const out = fn();
    if (!out || !set) return out;
    const sets = new Set(), now = new Set();
    for (const c of store.changes) { now.add(c.id); if (before.get(c.id) !== JSON.stringify(c)) sets.add(store._in(c, set) ? set : c.set); }   // (a Both ages piece is here too)
    for (const [id, j] of before) if (!now.has(id)) { try { sets.add(JSON.parse(j).set); } catch (e) { /* */ } }
    sets.delete(undefined);
    if (sets.size && !sets.has(set)) toast(`${word} in ${[...sets].map(areaName).join(", ")}.`, "info", { ms: 4000 });
    return out;
  }
  const holds = new Set();   // (holdUndo: a piece held by a grab answers the player's undo first)
  const learnNames = () => { setTypeNames(editor.objects.all().filter((a) => a.name).map((a) => [a.type, a.name])); setPlaceNames(editor.state && editor.state.areas); };

  // ---- scene hash <-> store hash -------------------------------------------------------------------------------
  const sceneOf = (h) => {
    if (typeof h !== "string" || !h.startsWith("@")) return h;
    const a = store.changes.find((c) => c.op === "add" && "@" + c.id === h);
    return a ? a.hash || standIn(store.doc.name || "", a.id) : h;
  };
  const storeOf = (hash) => {
    const hh = normHash(hash);
    if (hh.startsWith("@")) return hh;
    const a = store.changes.find((c) => c.op === "add" && (c.hash === hh || (!c.hash && standIn(store.doc.name || "", c.id) === hh)));
    return a ? "@" + a.id : hh;
  };
  store.sceneOf = sceneOf;      // (a map's old story names are keyed in the view's hashes: changes.js _oldNameOf)
  const toScene = (o) => {
    if (!o) return o;
    const out = { ...o, hash: sceneOf(o.hash) };
    if (o.raw && o.raw.Gyaml) out.label = labelOf(o.raw);   // (what it is now, in plain names: an edited chest's new drop)
    if (o.links) out.links = o.links.map((l) => ({ ...l, to: sceneOf(l.to) }));
    if (o.template) out.template = sceneOf(o.template);
    if (o.added) out.storeHash = o.hash;
    if (o.camera) { out.camera = { ...o.camera, for: sceneOf(o.camera.for) }; out.label = out.name = "Camera"; }
    if (o.loadZone && o.type === "Area") out.label = out.name = "Load Zone";   // (a Load Zone, oot/loadzone.py: not "Area")
    if (o.lightZone) out.label = out.name = "Light Zone";   // (a Light Zone, oot/lightzone.py: not the game's actor name)
    if (o.spot === "link") out.label = out.name = "Teleport Spot";   // (a Link Spot, changes.js SPOT: where Teleport Link puts Link)   // (name: the tip under the mouse, as a person's; not "Event anchor")   // (a Camera piece, camerapiece.js: what it films)
    // (the model its answers lead to, when that is another actor: the Torch's Model, an enemy's kind. enemycard.js lookOf; drawn by scene.js shapeType)
    try { const lk = typeof changes !== "undefined" && changes ? lookOf(editor, changes, out) : null; if (lk) out.look = lk; else delete out.look; } catch (e) { delete out.look; }
    return out;
  };

  // ---- characters in the scene: shown under a stand-in hash as their base type (display only; never a layout change)
  const startPosWarned = new Set();   // (the arrival toast once per StartPos per window)
  let previewDraft = null;   // a character draft shown in place of the saved one (previewCharacter)
  const charHash = (id) => standIn("character", id);
  const chars = () => {
    const list = (store.doc.characters || []).slice();
    if (previewDraft) { const i = list.findIndex((c) => c.id === previewDraft.id); if (i >= 0) list[i] = previewDraft; else list.push(previewDraft); }
    return list;
  };
  const charOf = (hash) => { const hh = typeof hash === "string" ? hash.toLowerCase() : ""; return (store.doc.characters || []).find((c) => charHash(c.id) === hh) || null; };
  const charObject = (c) => ({
    hash: charHash(c.id), added: true, character: c.id, type: c.base || "Npc_Unknown", file: "Dynamic", ...(c.name ? { name: c.name } : {}),   // (its own name: the tip under the mouse says "Sheik", not the game's type)
    p: c.translate.slice(), r: (c.rotate || [0, 0, 0]).slice(), s: [1, 1, 1], hasScale: false, hasRotate: !!c.rotate,
    raw: { Gyaml: c.base || "Npc_Unknown", ...(c.name ? { Name: c.name } : {}), Translate: c.translate.slice(), ...(c.rotate ? { Rotate: c.rotate.slice() } : {}) }, links: [], cond: null,
    ...(Number.isInteger(c.roomNo) && c.roomNo > 0 ? { roomNo: c.roomNo } : {}),      // (your room: changes.js newRoom)
  });

  // ---- the scene follows the store -----------------------------------------------------------------------------
  let touched = new Set();   // scene hashes this module changed in the loaded set
  const sig = (o) => o ? JSON.stringify([o.type, o.file, o.p, o.r, o.s, o.hasScale, o.raw, o.links, o.cond, o.look || null, o.loadZone || null, o.lightZone || null, o.solid === undefined ? null : o.solid, o.roomNo || null]) : "";      // (roomNo: your room, drawn dimmed when not the active one: scene.js roomDim)      // (solid: the Load meter counts a Solid piece by it)      // (loadZone: where a Load Zone leads, shown on its menu)
  function sync({ full = false } = {}) {
    const set = setKey();
    if (!set || !editor.scene) return;
    if (full) touched = new Set();
    const now = new Map();
    for (const c of store.changes) {
      if (!store._in(c, set)) continue;      // (its own, and the other age's Both ages pieces)
      if (c.op === "add") { const o = store.current(set, "@" + c.id); if (o) { const s = toScene(o); now.set(s.hash, s); } }
      else if (c.hash && !c.hash.startsWith("@") && !now.has(c.hash)) now.set(c.hash, toScene(store.current(set, c.hash)));
    }
    for (const c of chars()) if (c.set === set && Array.isArray(c.translate) && c.translate.length === 3) now.set(charHash(c.id), charObject(c));
    const ups = [], rems = [];
    for (const [hh, o] of now) {
      const shown = editor.objects.get(hh);
      if (o === null) { if (shown) rems.push(hh); }
      else if (o === undefined) continue;   // (not in the loaded layout)
      else if (!shown || sig(shown) !== sig(o)) ups.push(o);
    }
    for (const hh of touched) {
      if (now.has(hh)) continue;
      const orig = editor.objects.original(hh), shown = editor.objects.get(hh);
      if (orig) { if (!shown || sig(shown) !== sig(orig)) ups.push(orig); }
      else if (shown) rems.push(hh);
    }
    touched = new Set([...now.keys()].filter((k) => now.get(k) !== undefined));
    try {
      if (rems.length) editor.scene.remove(rems);
      if (ups.length) editor.scene.upsert(ups);
    } catch (e) { console.error("editor: the scene refused an object", e); toast(`Could not show an edit: ${e.message}`, "error"); }
  }
  store.on("changes:updated", (e) => { if (!e || e.reason !== "meta") sync(); });
  editor.on("layout:loaded", () => {
    const set = setKey();
    store.scope = set;
    if (set) seen.set(set, new Map(editor.objects.all().map((a) => [a.hash, editor.objects.original(a.hash) || a])));
    learnNames();
    sync({ full: true });
  });

  // ---- the mod being edited ------------------------------------------------------------------------------------
  // With no mod open, edits go into an untitled document held in this tab (a Saver with no name): nothing is written
  // under projects\ until the user saves it under a name (save / saveAs). Saving is explicit (Ctrl+S, the Save
  // button); autosave is a per-browser setting, off unless switched on. Unsaved work is kept safe meanwhile: the
  // ledger strip says "Unsaved changes", leaving the page warns, and an emergency copy in localStorage brings it back
  // after a crash or a closed tab (a recovery copy, not a saved mod).
  let saver = null, offUnload = null, opening = null;
  let autosave = opts.autosave !== undefined ? !!opts.autosave : local.get(AUTOSAVE) === "1";
  const saverListeners = new Set();
  const facadeListeners = new Map();
  const fire = (name, detail) => { for (const fn of facadeListeners.get(name) || []) { try { fn(detail); } catch (e) { console.error(e); } } };
  store.on("changes:updated", (e) => fire("changes:updated", e));
  // (tests pass remember: false: their documents stay out of this browser's real recovery copies)
  const storage = opts.storage !== undefined ? opts.storage : opts.remember === false ? memoryStorage() : undefined;
  function attachSaver(name, rev, savedAt) {
    if (saver) saver.dispose();
    saver = new Saver({ store, api: editor.api, name: name || null, rev, auto: autosave, storage });
    if (savedAt) saver.state.savedAt = savedAt;
    let last = saver.state.status;
    saver.on((st) => {
      if (st.status === "saved" && last !== "saved") fire("changes:saved", st);
      if ((st.status === "error" || st.status === "conflict") && last !== st.status) fire("changes:error", st);
      if (st.status === "saved" && saver.name && saver.name !== editor.state.mod) { editor.setMod(saver.name); remember(saver.name); }
      last = st.status;
      for (const fn of saverListeners) fn(st);
    });
    for (const fn of saverListeners) fn(saver.state);
    if (!offUnload) {
      const hnd = (ev) => {
        if (!(saver ? saver.unsafe : store.dirty)) return;
        ev.preventDefault();
        ev.returnValue = "Some edits are not saved yet.";
        return ev.returnValue;
      };
      window.addEventListener("beforeunload", hnd);
      offUnload = () => window.removeEventListener("beforeunload", hnd);
    }
    return saver;
  }
  const emptyDoc = () => ({ format: "oot-mod-changes", version: 2, name: "", changes: [] });
  const nChanges = () => store.changes.length + (store.doc.characters || []).length;

  // Unsaved edits and the user is about to open, switch or close: Save, Discard or Cancel. Resolves true to go on.
  async function confirmLeave(what) {
    if (!saver || !saver.unsafe) return true;
    if (autosave && saver.name && (await saver.flush())) return true;   // (autosave on: just finish saving)
    const n = nChanges();
    return new Promise((resolve) => {
      let decided = false;
      const go = (v) => { if (!decided) { decided = true; resolve(v); } };
      dialog({
        title: "Unsaved changes",
        body: [h("p", saver.name
          ? `Save ${saver.name} before ${what}?`
          : `Save ${n} unsaved change${n === 1 ? "" : "s"} before ${what}?`),
          h("p.oe-muted", "Discard loses these edits.")],
        buttons: [
          { label: "Cancel", onclick: () => go(false) },
          { label: "Discard", danger: true, onclick: () => { saver.discardEmergency(); go(true); } },
          { label: saver.name ? "Save" : "Save…", primary: true, onclick: () => { decided = true; save().then((ok) => resolve(!!ok), () => resolve(false)); } },
        ],
        onClose: () => go(false),
      });
    });
  }

  async function openMod(name, { asked = false } = {}) {
    if (!asked && saver && saver.name !== name && !(await confirmLeave(`opening ${name}`))) { editor.setMod(saver.name); return false; }
    const run = (async () => {
      const r = await editor.api.get(`/api/mod?name=${encodeURIComponent(name)}`);
      store.load(r.doc);
      attachSaver(name, r.rev, r.savedAt);
      editor.setMod(name);
      remember(name);
      sync({ full: true });
      if (r.recovered) toast(r.recovered, "warn", { ms: 10000 });
      if (r.upgraded) toast(`${name} was updated to the new mod format.`, "info", { ms: 8000 });
      const blocked = (r.problems || []).find((p) => p.code === "base-changed");
      if (blocked) { saver.setReadOnly(blocked.message); readOnlyDialog(saver, blocked.message); }
      else await offerEmergency(saver);
      fire("mod:opened", { name });
      return true;
    })();
    opening = run;
    try { return await run; } catch (e) {
      toast(`Could not open ${name}: ${e.message}`, "error", { retry: () => openMod(name) });
      if (saver && editor.state.mod !== saver.name) editor.setMod(saver.name);
      return false;
    } finally { if (opening === run) opening = null; }
  }

  // Close the mod (back to an empty untitled document), after asking about unsaved edits.
  async function closeMod({ asked = false } = {}) {
    if (!asked && !(await confirmLeave("closing it"))) { editor.setMod(saver ? saver.name : null); return false; }
    store.load(emptyDoc());
    attachSaver(null);
    remember(null);
    if (editor.state.mod) editor.setMod(null);
    sync({ full: true });
    fire("mod:opened", { name: null, fresh: true });      // (fresh: a new, empty document, not a restored one; the Logic graph drops its untitled picture)
    return true;
  }
  // The viewer's top bar opens and closes mods with editor.setMod: follow it.
  let wanted;   // (undefined while idle: setMod(null) must still close; the viewer's STATUS_B note)
  editor.on("mod:changed", ({ mod }) => {
    if ((mod || null) === (saver ? saver.name : null) || mod === wanted) return;
    wanted = mod;
    (mod ? openMod(mod) : closeMod()).finally(() => { wanted = undefined; });
  });

  // A new, empty mod (the top bar's "Make a new mod"). To keep the edits made so far, saveAs is the one.
  async function newMod(name) {
    if (!(await confirmLeave(`making ${name}`))) return null;
    const made = await editor.api.post("/api/mods", { name });
    await openMod(made.name || name, { asked: true });
    return made.name || name;
  }

  // Save as a new mod under `name` (the untitled document's first save, or a copy of the open mod: that one keeps its
  // last saved version). Throws with a plain message when the name is taken or the server refuses.
  async function saveAs(name) {
    name = String(name == null ? "" : name).trim();
    if (!name) throw new Error("Give the mod a name.");
    if (!saver) attachSaver(null);
    const was = saver.name;
    try { await saver.keepMineAsCopy(name); } catch (e) {
      if (saver.name && saver.name !== was) {   // (made, but the edits did not go in: it is the open mod now, Save retries)
        editor.setMod(saver.name); remember(saver.name); fire("mod:opened", { name: saver.name, from: was || null });
        toast(saver.state.message, "error", { ms: 10000, retry: () => saver.retry() });
        return saver.name;
      }
      if (e && e.status === 409) throw new Error(`A mod named ${name} already exists.`);
      throw e;
    }
    store.readOnly = null;   // (a copy records the game as it is now)
    editor.setMod(saver.name);
    remember(saver.name);
    fire("mod:opened", { name: saver.name, from: was || null });      // (from: the mod (null: the untitled document) this one is a copy of)
    toast(was ? `Now editing the copy, ${saver.name}.` : `Saved as ${saver.name}.`, "info", { ms: 6000 });
    return saver.name;
  }

  // The user's Save (Ctrl+S, the Save button): the untitled document asks for a name first. Resolves true when saved.
  async function save() {
    if (!saver) attachSaver(null);
    if (!saver.name) return !!(await askName({ title: "Save mod", action: "Save" }));
    if (saver.state.status === "conflict") { conflictDialog(saver); return false; }
    if (saver.state.status === "readonly") { readOnlyDialog(saver, saver.state.message); return false; }
    const ok = await saver.retry();
    if (!ok && saver.state.status === "error") toast(saver.state.message, "error", { ms: 8000 });
    return ok;
  }

  // The name dialog for Save (untitled) and Save as. Resolves to the saved name, or null when cancelled.
  function askName({ title, action, value = "" }) {
    return new Promise((resolve) => {
      let typed = !!value, done = false;
      const err = h("div.oe-error");
      const input = h("input.oe-input", { type: "text", value, placeholder: "Mod name", spellcheck: false, "aria-label": "Mod name", oninput: () => { typed = true; err.textContent = ""; } });
      const n = nChanges();
      const d = dialog({
        title,
        body: [h("p", saver && saver.name ? `A new mod with ${n} change${n === 1 ? "" : "s"}.`
          : `Saves ${n} change${n === 1 ? "" : "s"} as a mod.`), input, err],
        buttons: [
          { label: "Cancel", onclick: () => true },
          { label: action, primary: true, onclick: async () => {
            try { const got = await saveAs(input.value); done = true; resolve(got); }
            catch (e) { err.textContent = e.message; input.focus(); return false; }
          } },
        ],
        onClose: () => { if (!done) { done = true; resolve(null); } },
      });
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); d.el.querySelector(".oe-primary").click(); } });
      setTimeout(() => { input.focus(); input.select(); }, 0);
      if (!value) editor.api.get("/api/mods").then((r) => {   // (a free name to start from)
        if (typed) return;
        const taken = new Set(((r && r.mods) || []).map((m) => String(m.name).toLowerCase()));
        let name = "My mod";
        for (let i = 2; taken.has(name.toLowerCase()); i++) name = `My mod ${i}`;
        input.value = name; input.select();
      }, () => {});
    });
  }

  // ---- editor.changes --------------------------------------------------------------------------------------------
  function edit(fn) {
    if (store.readOnly) { toast(`Read only: ${store.readOnly}`, "warn"); return null; }
    store.scope = setKey();
    if (!saver) attachSaver(null);
    return fn();
  }
  // ---- companions (kit version 2): an extra object placed with a kit piece, which the piece links to ---------------
  // (a dungeon door's PushAirWall_DoorFront). Placed by the placer as two adds, the companion first. Recognised again
  // from the document alone: an add of a kit piece with `companions`, linking (with the companion's link name) to an
  // add of the companion's type. Moving, deleting and duplicating the piece carry its companions, in one undo step.
  const kitPiece = (type) => { try { return changes.kitPieceOf ? changes.kitPieceOf(type) || null : null; } catch (e) { return null; } };
  // ---- the Camera piece (camerapiece.js): where a new one goes for a piece (in front of it, on the view's side, facing its middle), with a fresh scene hash
  function cameraPlace(piece) {
    const a = editor.objects.get(piece);
    if (!a || !Array.isArray(a.p)) return null;
    const b = editor.scene && editor.scene.boundsOf ? editor.scene.boundsOf(a.look || a.type) : null, s = (a.s || [1, 1, 1]).map(Math.abs);
    const kp = b ? null : kitPiece(a.type), size = b ? [0, 1, 2].map((i) => (b[1][i] - b[0][i]) * s[i]) : kp && Array.isArray(kp.size) ? kp.size.slice() : [2, 2, 2];
    const cam = editor.scene && editor.scene.three && editor.scene.three.camera, view = cam ? [cam.position.x, cam.position.y, cam.position.z] : null;
    return { ...placeFor({ p: a.p, r: a.r || [0, 0, 0] }, size, view, b ? (b[0][1] + b[1][1]) / 2 * s[1] : null),
      hash: randomHash((x) => !!editor.objects.get(x) || store.changes.some((c) => c.hash === x)) };
  }
  // THE 3D VIEW AS A CAMERA PIECE (the Logic graph's Focus node; a design decision, 2026-11-17): {p, r} where the view stands, turned to look the way it looks (a piece looks along its own +z: camerapiece.js forward), or null
  function viewPlace() {
    const c = editor.scene && editor.scene.three && editor.scene.three.camera;
    if (!c || !c.matrixWorld) return null;
    c.updateMatrixWorld();
    const e = c.matrixWorld.elements, f = [-e[8], -e[9], -e[10]], n = Math.hypot(...f) || 1, r4 = (v) => Math.round(v * 1e4) / 1e4;      // (it looks along its own -z)
    return { p: [e[12], e[13], e[14]].map((v) => Math.round(v * 1000) / 1000), r: [r4(Math.atan2(-f[1] / n, Math.hypot(f[0], f[2]) / n)), r4(Math.atan2(f[0], f[2])), 0] };
  }
  // A STUDIO SHOT FROM THE VIEW (edit/cutstudio.js): where the view stands, the point the middle of the view meets (the ground or a solid piece, within 300 m) or
  // LOOK_FAR metres ahead, and the view's field of view (degrees, up and down: three.js's, as the game's TargetFovy reads, "Fovy")
  const LOOK_FAR = 10;
  function shotFromView() {
    const c = editor.scene && editor.scene.three && editor.scene.three.camera, cv = editor.scene && editor.scene.three && editor.scene.three.canvas;
    if (!c || !c.matrixWorld) return null;
    c.updateMatrixWorld();
    const e = c.matrixWorld.elements, f = [-e[8], -e[9], -e[10]], n = Math.hypot(...f) || 1, p = [e[12], e[13], e[14]];
    let far = LOOK_FAR, hit = false;
    if (cv && editor.scene.groundAt) {
      const r = cv.getBoundingClientRect(), g = editor.scene.groundAt(r.left + r.width / 2, r.top + r.height / 2);
      if (g && typeof g.distance === "number" && g.distance > 0.5 && g.distance < 300) { far = g.distance; hit = true; }
    }
    const r3 = (v) => Math.round(v * 1000) / 1000;
    return { pos: p.map(r3), at: p.map((v, i) => r3(v + f[i] / n * far)), fov: Math.round(c.fov * 10) / 10, hit };
  }
  // the 3D view put on a piece, looking the way it is turned: what a Camera piece's shot shows
  function viewFrom(hash) {
    const a = editor.objects.get(hash), m = String(editor.camText ? editor.camText() : "").match(/^(\S+)\s+(\S+)\s+x/);
    if (!a || !Array.isArray(a.p) || !m || !editor.view) return false;
    const f = forward(a.r || [0, 0, 0]), deg = (v) => (v * 180 / Math.PI).toFixed(2);
    const pitch = Math.asin(Math.max(-1, Math.min(1, f[1]))), yaw = Math.atan2(-f[0], -f[2]);
    Promise.resolve(editor.view(`${m[1]} ${m[2]} x ${(+a.p[0]).toFixed(3)} y ${(+a.p[1]).toFixed(3)} z ${(+a.p[2]).toFixed(3)} yaw ${deg(yaw)} pitch ${deg(pitch)}`)).catch(() => {});
    return true;
  }
  // select a piece's Camera piece for a moment, so the user can place it
  function selectCamera(piece, slotOrThen) {
    try { const c = store.cameraOf(storeOf(piece), slotOrThen, { set: setKey() }); if (c && editor.objects.get(sceneOf(c))) editor.select([sceneOf(c)]); } catch (e) { /* (nothing to select) */ }
  }
  const addOf = (sh) => (typeof sh === "string" && sh.startsWith("@") ? store.changes.find((c) => c.op === "add" && "@" + c.id === sh) || null : null);
  function companionAdds(add) {
    const piece = add && add.links && kitPiece(add.type);
    if (!piece || !Array.isArray(piece.companions) || !piece.companions.length) return [];
    const out = [];
    for (const comp of piece.companions) {
      for (const l of add.links) {
        if ((l.type || l.name || "Reference") !== (comp.link || "Reference")) continue;
        const t = addOf(l.to);
        if (t && t.type === comp.type && !out.some((x) => x.add === t)) { out.push({ add: t, comp }); break; }
      }
    }
    return out;
  }
  // ---- merged pieces (kit `parts`, STATUS_A MAKER 11): the anchor (the piece's `type`) and its parts, each its own
  // add, tagged with one group (`editor.group` = the anchor's "@id"). The parts are the anchor's companions: they move,
  // turn, delete and duplicate with it, in one undo step, and in Maker mode picking a part picks the anchor.
  // partSpecs(piece, p, r): the adds of a kit piece's parts for an anchor at p with rotation r (radians; `yaw` and `p`
  // of each part are in the anchor's frame). A captured piece (My pieces, the server's `anchor`; MAKER 17): r is the turn
  // the piece is given (the room as it was: [0, 0, 0]); each part's `p` and full `rotate` are as in the game, turned by r.
  function partSpecs(piece, p, r = [0, 0, 0]) {
    const ps = piece && Array.isArray(piece.parts) ? piece.parts : [];
    const RP = fromEuler(r || [0, 0, 0]), cap = !!(piece && piece.anchor);
    return ps.map((q) => {
      const w = applyM(RP, q.p || [0, 0, 0]);
      const own = cap ? fromEuler(q.rotate || [0, q.yaw || 0, 0]) : fromEuler([0, q.yaw || 0, 0]);
      const spec = { type: q.type, p: [p[0] + w[0], p[1] + w[1], p[2] + w[2]].map(r6), r: toEuler(mul(RP, own)).map(r6),
        dynamic: clone(q.dynamic || {}), replace_dynamic: true };
      if (q.solid === true) spec.solid = true;
      if (q.scale) spec.s = q.scale.slice();
      if (cap && q.file) spec.file = q.file;
      if (cap && q.hash) spec._hash = String(q.hash).toLowerCase();   // (addParts: links between the parts, by the game's hash)
      if (cap && Array.isArray(q.links) && q.links.length) spec._links = q.links;
      if (cap && typeof q.name === "string" && q.name) spec.name = q.name;   // (a named part: an event anchor its piece finds by name, the falling log's FallingFloorBreakPos)
      return spec;
    });
  }
  // add a merged piece's parts (partSpecs) to the anchor's group; a captured part keeps its links to the other parts
  // (the server's `links: [{to: game hash, name}]`, e.g. a door to its air wall): the linking parts come after their
  // targets, a link to what is not in the piece is left out. A link to a part made later (two parts that link each
  // other: the falling log and its stub) is added once all are made, as are the anchor's own (`anchorLinks`, the kit's
  // anchor.links: the anchor is `group`). seed: {game hash: scene hash} (the anchor). false: one failed.
  function addParts(specs, group, o = {}, seed = {}, anchorLinks = null) {
    const key = (h) => String(h).toLowerCase();
    const made = new Map(Object.entries(seed).map(([k, v]) => [key(k), v]));
    const later = Array.isArray(anchorLinks) ? anchorLinks.map((l) => [group, l]) : [];
    const as = (l, to) => ({ to, ...(l.name ? { name: l.name } : {}), ...(l.type ? { type: l.type } : {}) });
    // (one batch: a Full Room's hundreds of parts are one snapshot and one update, not one each (777 parts: 7 s, then 0.1 s); a part refused
    // or a throw leaves none of them, and the caller undoes the anchor with them)
    const all = () => {
      for (const s of [...specs.filter((x) => !x._links), ...specs.filter((x) => x._links)]) {
        const { _hash, _links, ...spec } = s;
        const wait = [];
        if (_links) {
          const ls = [];
          for (const l of _links) { if (!l) continue; const t = made.get(key(l.to)); if (t) ls.push(as(l, t)); else wait.push(l); }
          if (ls.length) spec.links = ls;
        }
        const h = changes.add({ ...spec, group }, { ...o, alone: true });
        if (!h) throw new Error("a part was refused");
        if (_hash) made.set(_hash, h);
        for (const l of wait) later.push([h, l]);
      }
      for (const [from, l] of later) {
        const t = l && made.get(key(l.to));
        if (t && !changes.link(from, t, { ...o, name: l.name || l.type || "Reference", ...(l.type ? { type: l.type } : {}) })) throw new Error("a link was refused");
      }
    };
    try { store.batch ? store.batch("Add parts", all) : all(); } catch (e) { console.error("editor: parts", e); return false; }
    return true;
  }
  // the anchor's own turn, size and layer for a piece given the turn r: a captured piece's anchor keeps its own
  // `rotate` (turned by r), `scale`, `file` and `solid`; any other piece: just r. {r, p?, s?, file?, solid?}
  // A piece held by its middle (a Full Room, oot/fullrooms.py: the room's middle at the cursor) has its anchor `p` away from the place the
  // piece is given: given p, the anchor's own place is p + that, turned by r.
  function anchorOf(piece, r = [0, 0, 0], p = null) {
    const a = piece && piece.anchor;
    if (!a) return { r: (r || [0, 0, 0]).slice() };
    const out = { r: toEuler(mul(fromEuler(r || [0, 0, 0]), fromEuler(a.rotate || [0, a.yaw || 0, 0]))).map(r6) };
    if (Array.isArray(a.p) && Array.isArray(p)) { const w = applyM(fromEuler(r || [0, 0, 0]), a.p); out.p = [p[0] + w[0], p[1] + w[1], p[2] + w[2]].map(r6); }
    // (and the middle in the anchor's own space, unscaled: kept on the placed room (changes.js editor.pivot), so a grab turns it about its middle)
    if (Array.isArray(a.p)) { const Rt = fromEuler(a.rotate || [0, a.yaw || 0, 0]), back = [-a.p[0], -a.p[1], -a.p[2]], k = a.scale || [1, 1, 1];
      out.pivot = [0, 1, 2].map((i) => r6((Rt[i] * back[0] + Rt[3 + i] * back[1] + Rt[6 + i] * back[2]) / (k[i] || 1))); }
    // (a Full Room's kit id, kept on it (changes.js editor.room): its name in the ledger (addLabel), whatever parts it has kept)
    if (piece.fullRoom && typeof piece.id === "string") out.room = piece.id;
    if (a.scale) out.s = a.scale.slice();
    if (a.file) out.file = a.file;
    if (a.solid === true) out.solid = true;
    if (typeof a.name === "string" && a.name) out.name = a.name;
    return out;
  }
  const partAdds = (add) => (add ? store.partsOf(add) : []);
  const isMerged = (p) => !!(p && Array.isArray(p.parts) && p.parts.length);
  function mergedPieceFor(type, id) {
    // (a Full Room by its id: the copy with its parts (fullrooms.js; the kit's own piece is frozen without them); not asked for yet: the anchor alone)
    if (id) { const k = typeof id === "object" ? id : kitPiece(id), p = filled(k) || k; return isMerged(p) && p.type === type ? p : null; }
    let all = [];
    try { all = changes.kitPiecesOfType ? changes.kitPiecesOfType(type) || [] : []; } catch (e) { all = []; }
    all = all.filter((p) => !p.mine && !p.fullRoom);   // (a captured piece or a Full Room only when asked for by id: its anchor's type is a plain piece too)
    return all.length === 1 && isMerged(all[0]) ? all[0] : null;
  }
  // scene hashes of a piece's companions (and a merged piece's parts)
  const companionsOf = (hash) => {
    const a = addOf(storeOf(hash));
    return [...companionAdds(a).map((x) => x.add), ...partAdds(a)].map((x) => sceneOf("@" + x.id));
  };
  // the piece a companion (or a part) belongs to (scene hash), or null
  function ownerOf(hash) {
    const sh = storeOf(hash);
    const me = addOf(sh);
    if (!me) return null;
    if (store.isPart(me)) return addOf(me.editor.group) ? sceneOf(me.editor.group) : null;
    for (const c of store.changes) if (c.op === "add" && c.links && c.links.some((l) => l.to === sh) && companionAdds(c).some((x) => "@" + x.add.id === sh)) return sceneOf("@" + c.id);
    return null;
  }
  // where a piece's companions go when the piece goes from `before` to `after` ({p, r}): they keep their place and
  // turn relative to it (a turn about the vertical as before; a tilt from the rotate menu: the whole rotation)
  const turnY = (v, yaw) => { const c = Math.cos(yaw), s = Math.sin(yaw); return [v[0] * c + v[2] * s, v[1], -v[0] * s + v[2] * c]; };
  const r6 = (v) => Math.round(v * 1e6) / 1e6;
  function companionMoves(hash, after, before = changes.current(hash)) {
    if (!before || !after) return [];
    const p0 = before.p, y0 = (before.r || [0, 0, 0])[1], p1 = after.p || p0, y1 = (after.r || before.r || [0, 0, 0])[1];
    const out = [];
    const rb = before.r || [0, 0, 0], ra = after.r || rb;
    // (resized: the offsets, in the piece's own frame, and the companions' sizes follow it)
    const sb = before.s || [1, 1, 1], sa = after.s || sb;
    const k = sa.map((v, i) => (Math.abs(sb[i]) > 1e-9 ? v / sb[i] : 1)), scaled = k.some((v) => Math.abs(v - 1) > 1e-9);
    const grow = (v) => (scaled ? v.map((x, i) => x * k[i]) : v);
    const sized = (c, m) => { if (scaled) m.s = (c.s || [1, 1, 1]).map((v, i) => r6(v * k[i])); return m; };
    const level = (r) => Math.abs(r[0]) < 1e-9 && Math.abs(r[2]) < 1e-9;
    if (!level(rb) || !level(ra)) {   // (tilted: the companion keeps its place and rotation relative to the piece)
      const B = fromEuler(rb), Bt = [B[0], B[3], B[6], B[1], B[4], B[7], B[2], B[5], B[8]], A = fromEuler(ra), D = mul(A, Bt);
      for (const ch of companionsOf(hash)) {
        const c = changes.current(ch);
        if (!c) continue;
        const w = applyM(A, grow(applyM(Bt, [c.p[0] - p0[0], c.p[1] - p0[1], c.p[2] - p0[2]])));
        out.push(sized(c, { hash: ch, p: [p1[0] + w[0], p1[1] + w[1], p1[2] + w[2]].map(r6), r: toEuler(mul(D, fromEuler(c.r || [0, 0, 0]))).map(r6) }));
      }
      return out;
    }
    for (const ch of companionsOf(hash)) {
      const c = changes.current(ch);
      if (!c) continue;
      const local = grow(turnY([c.p[0] - p0[0], c.p[1] - p0[1], c.p[2] - p0[2]], -y0));
      const w = turnY(local, y1);
      let r = (c.r || [0, 0, 0]).slice();
      if (level(r)) r[1] = r6(r[1] + (y1 - y0));
      else if (Math.abs(y1 - y0) > 1e-12) r = toEuler(mul(fromEuler([0, y1 - y0, 0]), fromEuler(r))).map(r6);   // (a tilted part of a captured room: exact)
      out.push(sized(c, { hash: ch, p: [p1[0] + w[0], p1[1] + w[1], p1[2] + w[2]].map(r6), r }));
    }
    return out;
  }
  const inMaker = () => !!(editor.maker && editor.maker.active);
  // a merged piece: the anchor (spec, as any add) and then its parts where they belong to it, one undo step. Returns
  // the anchor's scene hash (null, and nothing added, when the anchor fails; a part that fails undoes the whole piece).
  function addMerged(piece, spec, o = {}) {
    const p0 = spec.p || spec.translate, r0 = spec.r || spec.rotate || [0, 0, 0];
    let out = null, ok = false;
    store.begin("Add " + (piece.name || spec.type));
    try {
      if (piece.fullRoom) roomForFullRoom(piece.name);      // (a Full Room: one new room of its own, made active, in the same undo step)
      const { p: ap, ...a } = anchorOf(piece, r0, p0);   // (a captured piece: the anchor's own turn, size and layer; a Full Room's: its place)
      out = changes.add({ ...spec, ...a, ...(spec.rotate ? { rotate: a.r } : {}), ...(ap ? (spec.translate ? { translate: ap } : { p: ap }) : {}), group: true }, { ...o, alone: true });
      if (out && !addParts(partSpecs(piece, p0, r0), out, o, piece.anchor && piece.anchor.hash ? { [piece.anchor.hash]: out } : {}, piece.anchor && piece.anchor.links)) throw new Error("a part could not be added");
      ok = !!out;
    } catch (e) { toast(`The ${piece.name || spec.type} was not placed: ${e.message}`, "error"); }
    finally { store.end(); }
    if (out && !ok) { changes.undoLast(); return null; }
    return out;
  }

  // YOUR ROOMS (tasks/ROOMS_PLAN.md Step C0): a placed Full Room's objects all take ONE new room named after it, and it becomes the active room
  // (inside the placing's own undo step). At the game's limit (ROOM_MAX rooms in the map) it goes into the active room and says so.
  function roomForFullRoom(name) {
    try { store.newRoom(name || "Room", { label: "New room" }); }
    catch (e) { toast(`${e.message} This room went into ${store.roomName(store.roomActive())}.`, "warn", { ms: 6000 }); }
  }
  // the active room, kept per mod and map in this browser (a reload comes back to it; a room gone since: Outside)
  const ROOM_KEY = (k) => `oot-editor:activeRoom:${(saver && saver.name) || store.doc.name || "(untitled)"}:${k}`;
  const keepActive = () => { const k = store.roomKey(setKey()); if (k) local.set(ROOM_KEY(k), store.roomActive(setKey()) === null ? null : String(store.roomActive(setKey()))); };
  const restoreActive = () => {
    const set = setKey(), k = set && store.roomKey(set);
    if (!k || store.activeRooms.has(k)) return;
    const n = Number(local.get(ROOM_KEY(k)));
    if (Number.isInteger(n) && n > 0 && store.roomsOf(set).some((r) => r.n === n)) { try { store.setRoomActive(n, set); } catch (e) { /* (gone) */ } }
  };
  store.on("rooms:active", () => { keepActive(); fire("rooms:active", { n: store.roomActive(setKey()) }); });
  editor.on("layout:loaded", () => restoreActive());
  store.on("changes:updated", (e) => { if (e && e.reason === "load") restoreActive(); });

  // A character shown in the view takes moves and deletes from the tools (into doc.characters); the rest of her is the maker's.
  const charOnly = () => { toast("That can't be changed on a character. Use its Properties, or NPC Dialogue for what it says.", "info", { ms: 4000 }); return null; };
  // a turn about the vertical as one angle: past a quarter turn the same rotation is written [±π, π - yaw, ±π]
  const flipped = (r) => Math.abs(Math.abs(r[0]) - Math.PI) < 1e-4 && Math.abs(Math.abs(r[2]) - Math.PI) < 1e-4;
  const yawOf = (r) => (flipped(r) ? Math.PI - r[1] : r[1]);
  function moveCharacter(c, prs) {
    const n = clone(c);
    if (prs.p) n.translate = prs.p.slice();
    if (prs.r) { if (!flipped(prs.r) && (Math.abs(prs.r[0]) > 1e-6 || Math.abs(prs.r[2]) > 1e-6)) toast("A character can only turn left or right, so the tilt was left out.", "info", { ms: 3000 }); n.rotate = [0, yawOf(prs.r), 0]; }
    if (n.rotate && n.rotate.every((v) => Math.abs(v) < 1e-9)) delete n.rotate;
    return edit(() => store.upsertCharacter(n));
  }
  const changes = {
    __laneC: true,
    store,
    get saver() { return saver; },
    get mod() { return saver ? saver.name : null; },
    on(name, fn) {
      if (!facadeListeners.has(name)) facadeListeners.set(name, new Set());
      facadeListeners.get(name).add(fn);
      return () => facadeListeners.get(name).delete(fn);
    },
    onSave(fn) { saverListeners.add(fn); if (saver) fn(saver.state); return () => saverListeners.delete(fn); },

    // edits (hashes as the scene shows them)
    set: (hash, key, value, o = {}) => (charOf(hash) ? charOnly() : edit(() => store.set(storeOf(hash), key, value, o))),
    // a sign's own text (the viewer's sign text box): one undo step; empty text, or the same text again, is no change
    signText: (hash, text, o = {}) => (charOf(hash) ? charOnly() : edit(() => store.signText(storeOf(hash), text, o))),
    textOf: (hash, o = {}) => store.textOf(storeOf(hash), o),
    // a chest that appears / a gate that opens ({key: "gate"}) when its switch is done (the server's condition change):
    // one undo step; [] = an ordinary chest, a shut gate
    condition: (chest, on, o = {}) => edit(() => store.condition(storeOf(chest), (on || []).map(storeOf), o)),
    conditionOf: (chest, o = {}) => store.conditionOf(storeOf(chest), o).map(sceneOf),
    // "When … then …" (the server's trigger change; triggers.js): {when, on: [hashes], then, how?} or null; one undo step
    trigger: (piece, spec, o = {}) => edit(() => store.trigger(storeOf(piece), spec ? { ...spec, on: (spec.on || []).map(storeOf) } : null, o)),
    triggerOf: (piece, o = {}) => { const t = store.triggerOf(storeOf(piece), o); return t ? { ...t, on: t.on.map(sceneOf) } : null; },
    // MAKER 36: every wire into a piece; a wire into a slot (a second one joins it); the slot's join, Stays done
    triggersOf: (piece, o = {}) => store.triggersOf(storeOf(piece), o).map((t) => ({ ...t, on: t.on.map(sceneOf) })),
    // every wire and cutscene of the area at once, in scene hashes (the Logic panel, story.js): [{id, when, then}]
    triggers: () => {
      let list;
      try { store.scope = setKey(); list = store.triggers(); } catch (e) { return []; }      // (no area open: none)
      const sc = (x) => sceneOf(x), w = (x) => ({ ...x, on: (x.on || []).map(sc) });
      return list.map((c) => ({ id: c.id, when: w(c.when), then: { ...c.then, ...(c.then.target ? { target: sc(c.then.target) } : {}), ...(Array.isArray(c.then.also) ? { also: c.then.also.map(w) } : {}),
        ...(Array.isArray(c.then.steps) ? { steps: c.then.steps.map((s) => (s && "look" in s ? { ...s, look: sc(s.look), ...(s.acts ? { acts: s.acts.map(sc) } : {}) } : s)) } : {}) } }));
    },
    wireInto: (piece, w, o = {}) => edit(() => store.wireInto(storeOf(piece), { ...w, from: ["load", "talk", "flag", "check"].includes(w.when) ? null : storeOf(w.from) }, o)),      // (no piece: Link enters the area, a talk, a flag, Link's state)
    unwire: (piece, from, o = {}) => edit(() => store.unwire(storeOf(piece), storeOf(from), o)),
    unwireLoad: (piece, o = {}) => edit(() => store.unwireLoad(storeOf(piece), o)),      // (the "Link enters the area" wire: it has no piece)
    slotNeeds: (piece, then, needs, o = {}) => edit(() => store.slotNeeds(storeOf(piece), then, needs, o)),
    slotCameraLead: (piece, then, seconds, o = {}) => edit(() => store.slotCameraLead(storeOf(piece), then, seconds, o)),
    slotScene: (piece, then, on, o = {}) => edit(() => store.slotScene(storeOf(piece), then, on, o)),      // (a chest's own drop-in or sparkle scene on or off: then.scene)      // (how long after the Focus cutscene's camera starts the thing acts: then.camera_lead)
    slotWait: (piece, then, seconds, o = {}) => edit(() => store.slotWait(storeOf(piece), then, seconds, o)),      // (the Logic graph's Wait node: then.wait, seconds or null)
    slotAmount: (piece, then, amount, o = {}) => edit(() => store.slotAmount(storeOf(piece), then, amount, o)),      // (an enemy's hurt, heal or set health: then.amount, the Logic panel's number)
    // YOUR OWN CUTSCENE (changes.js cutscene, the Logic graph's Cutscene node): cutscenes() → [{id, when, on, steps}] in scene hashes; cutscene(id | null, spec | null)
    cutscenes: () => { try { store.scope = setKey(); return store.cutscenes().map((c) => ({ ...c, on: c.on.map(sceneOf), also: c.also.map((a) => ({ ...a, on: a.on.map(sceneOf) })), steps: c.steps.map((s) => ("look" in s ? { ...s, look: sceneOf(s.look), ...(s.acts ? { acts: s.acts.map(sceneOf) } : {}) } : s)) })); } catch (e) { return []; } },
    cutscene: (id, spec, o = {}) => edit(() => store.cutscene(id, spec ? { ...spec, on: (spec.on || []).map(storeOf), ...(Array.isArray(spec.also) ? { also: spec.also.map((a) => ({ ...a, on: (a && a.on || []).map(storeOf) })) } : {}), steps: (spec.steps || []).map((s) => (s && "look" in s ? { ...s, look: storeOf(s.look), ...(Array.isArray(s.acts) ? { acts: s.acts.map(storeOf) } : {}) } : s)) } : null, o)),
    // THE CUTSCENE STUDIO (changes.js cutStudio, edit/cutstudio.js): cutStudios({all}) in scene hashes; cutStudio(id | null, spec | null) (one undo step); shotFromView():
    // {pos, at, fov} where the 3D view stands and the point it looks at (what the middle of the view hits, else LOOK_FAR metres ahead); groundFromView(): that point, or null
    cutStudios: (o = {}) => { try { store.scope = setKey(); return store.cutStudios(o).map((c) => ({ ...c, on: c.on.map(sceneOf) })); } catch (e) { return []; } },
    cutStudio: (id, spec, o = {}) => edit(() => store.cutStudio(id, spec ? { ...spec, on: (spec.on || []).map(storeOf) } : null, o)),
    shotFromView: () => shotFromView(),
    groundFromView: () => { const s = shotFromView(); return s && s.hit ? s.at : null; },
    slotStays: (piece, then, done, o = {}) => edit(() => store.slotStays(storeOf(piece), then, done, o)),
    slotLatch: (piece, then, stays, o = {}) => edit(() => store.slotLatch(storeOf(piece), then, stays, o)),
    // (turned on, it also puts a Camera piece in front of the piece, facing it, and selects it to be placed; off takes it away. camerapiece.js)
    slotCamera: (piece, then, on, o = {}) => {
      const out = edit(() => store.slotCamera(storeOf(piece), then, on, { ...o, place: on ? cameraPlace(piece) : null }));
      if (on) selectCamera(piece, then);
      return out;
    },
    // the Camera piece of a piece's moment (slot "on" | "off" | "open", or a Then): its scene hash, or null
    cameraOf: (piece, slotOrThen) => { try { const c = store.cameraOf(storeOf(piece), slotOrThen, { set: setKey() }); return c ? sceneOf(c) : null; } catch (e) { return null; } },
    // A FOCUS CAMERA (the Logic graph's Focus node: changes.js focusCamera): focusCamera(null) puts a new one where the 3D view stands, looking the way it looks, and
    // gives its scene hash; focusCamera(hash) moves that one there (one undo step each). viewFrom(hash): the 3D view put on it, to see what its shot shows
    focusCamera: (hash = null) => {
      const pl = viewPlace();
      if (!pl) return null;
      if (hash && editor.objects.get(hash)) { changes.move(hash, { p: pl.p, r: pl.r }); return hash; }
      const id = edit(() => store.focusCamera({ ...pl, hash: randomHash((x) => !!editor.objects.get(x) || store.changes.some((c) => c.hash === x)) }));
      return id ? sceneOf(id) : null;
    },
    viewFrom: (hash) => viewFrom(hash),
    // a platform that moves along a path (the server's rail change): {points, closed?, wait?, speed?} or null; one undo step
    rail: (piece, spec, o = {}) => edit(() => store.rail(storeOf(piece), spec, o)),
    railOf: (piece, o = {}) => store.railOf(storeOf(piece), o),
    // a circling spike disc round a centre (the server's orbit change): {center, reverse?, speed?} or null; one undo step
    orbit: (piece, spec, o = {}) => edit(() => store.orbit(storeOf(piece), spec, o)),
    orbitOf: (piece, o = {}) => store.orbitOf(storeOf(piece), o),
    // a door locked with a small key (MAKER 18, locks.js): lock(piece, on), isLocked(piece), locked() → scene hashes
    lock: (piece, on = true, o = {}) => edit(() => store.lock(storeOf(piece), on, o)),
    // a piece's settings and options (MAKER 24 and 25, enemycard.js): tune(piece, {key: value | null}), tuneOf(piece)
    // (an option that turns a Focus cutscene on or off, oot/options.py `focus`: the Camera piece for its moment comes and goes with it, the same undo step)
    tune: (piece, patch, o = {}) => {
      let foc = [];
      try { const a = editor.objects.get(piece); foc = a ? focusChanges(specOf(editor, changes, a), patch, (store.tuneOf(storeOf(piece), { set: setKey() }).options) || {}) : []; } catch (e) { foc = []; }
      if (!foc.length) return edit(() => store.tune(storeOf(piece), patch, o));
      let out;
      store.begin(o.label || "Settings");
      try {
        out = edit(() => store.tune(storeOf(piece), patch, o));
        for (const f of foc) edit(() => store.pieceCamera(storeOf(piece), f.slot, f.on, { ...o, place: f.on ? cameraPlace(piece) : null }));
      } finally { store.end(); }
      for (const f of foc) if (f.on) selectCamera(piece, f.slot);
      return out;
    },
    tuneOf: (piece) => { try { return store.tuneOf(storeOf(piece), { set: setKey() }); } catch (e) { return {}; } },
    // the level's changed lines of the game's own text (words.js, oot/words.py): one entry per line, undone like any edit
    words: () => { try { return store.words(); } catch (e) { return []; } },
    wordOf: (file, label) => { try { return store.wordOf(file, label); } catch (e) { return null; } },
    setWord: (file, label, text, o = {}) => edit(() => store.setWord(file, label, text, o)),
    setWords: (list, o = {}) => edit(() => store.setWords(list, o)),
    groundOf: (scene) => { try { return store.groundOf(scene); } catch (e) { return []; } },      // (the level's own ground: ground.js, oot/ground.py)
    addGround: (scene, stamps) => edit(() => store.addGround(scene, stamps)),
    clearGround: (scene) => edit(() => store.clearGround(scene)),
    cubesOf: (key) => { try { return store.cubesOf(key); } catch (e) { return []; } },      // (cubes painted by hand: ground.js, oot/voxels.py _paint)
    addCubes: (key, dabs) => edit(() => store.addCubes(key, dabs)),
    clearCubes: (key) => edit(() => store.clearCubes(key)),
    clearWords: (o = {}) => edit(() => store.clearWords(o)),
    // steps of the level's own in a game person's talk (NPC Dialogue's padlock; oot/gametalk.py): talkSteps(flow?), setTalkSteps(flow, list)
    talkSteps: (flow = null) => { try { return store.talkSteps(flow); } catch (e) { return []; } },
    setTalkSteps: (flow, list, o = {}) => edit(() => store.setTalkSteps(flow, list, o)),
    // "When Link comes back" on an enemy (the server's 93cf70c, enemycard.js): remember(piece, "back" | "done" | null), rememberOf(piece)
    remember: (piece, value, o = {}) => edit(() => store.remember(storeOf(piece), value, o)),
    rememberOf: (piece) => { try { return store.rememberOf(storeOf(piece), { set: setKey() }); } catch (e) { return null; } },
    // an object's Light (oot/objlight.py; objlight.js): light(piece, "live" | "baked" | "none" | null), lightOf(piece)
    light: (piece, value, o = {}) => edit(() => store.light(storeOf(piece), value, o)),
    lightOf: (piece) => { try { return store.lightOf(storeOf(piece), { set: setKey() }); } catch (e) { return null; } },
    // a door's TP Channel (changes.js setTp, edit/tpdoor.js): setTp(piece, patch | null) one undo step; tpOf(piece) → {ch, out?, enter?, exit?} | null;
    // tpDoors() → [{hash (scene), ch}] of the open map
    setTp: (piece, patch, o = {}) => edit(() => store.setTp(storeOf(piece), patch, { set: setKey(), ...o })),
    tpOf: (piece) => { try { return store.tpOf(storeOf(piece), { set: setKey() }); } catch (e) { return null; } },
    tpDoors: () => { try { return store.tpDoors({ set: setKey() }).map((x) => ({ hash: sceneOf(x.hash), ch: x.ch })); } catch (e) { return []; } },
    // a chest you added that stays opened (the server's chestmem.py; chestmemory.js): addStays(piece, on), addStaysOf(piece)
    addStays: (piece, on, o = {}) => edit(() => store.addStays(storeOf(piece), on, o)),
    addStaysOf: (piece) => store.addStaysOf(storeOf(piece)),
    // where a falling ladder you placed lands (falls.js; oot/falls.py): fall(piece, {drop, speed} | null), fallOf(piece) → {drop?, speed?} | null
    fall: (piece, spec, o = {}) => edit(() => store.fall(storeOf(piece), spec, o)),
    fallOf: (piece) => { try { return store.fallOf(storeOf(piece)); } catch (e) { return null; } },
    isLocked: (piece) => { try { return store.isLocked(storeOf(piece), { set: setKey() }); } catch (e) { return false; } },
    lockedDoors: () => { try { return store.locksIn(setKey()).map(sceneOf); } catch (e) { return []; } },
    move: (hash, prs, o = {}) => {
      // (MAKER 36 item 4: an enemy that appears "Within X m": moved, the floor its ring lies on follows, in the same undo
      // step; set Within first and raise it to the ceiling after, and the zone still goes on the floor below it)
      let near = false;
      try { const v = prs && prs.p && typeof changes.nearFloorPatch === "function" ? changes.tuneOf(hash).near : undefined; near = v !== undefined && v !== null; } catch (e) { near = false; }
      if (!near) return changes._moveOne(hash, prs, o);
      store.begin("Move");
      try {
        const out = changes._moveOne(hash, prs, o);
        if (out) {
          const p = changes.nearFloorPatch(hash), now = changes.tuneOf(hash);
          if (Object.keys(p).some((k) => (p[k] === null ? undefined : p[k]) !== now[k])) changes.tune(hash, p, { label: "Move" });
        }
        return out;
      } finally { store.end(); }
    },
    _moveOne: (hash, prs, o = {}) => {
      const c = charOf(hash);
      if (c) return moveCharacter(c, prs);
      const skip = o.skip ? new Set(o.skip) : null;   // (companions moved by the same gesture themselves)
      const carry = (prs.p || prs.r || prs.s) ? companionMoves(hash, { p: prs.p, r: prs.r, s: prs.s }).filter((m) => !(skip && skip.has(m.hash))) : [];
      let out;
      if (carry.length) {
        store.begin("Move");
        try {
          // (one batch: a Full Room carries hundreds of parts; one snapshot and one update for all, not one each)
          edit(() => store.batch("Move", () => {
            out = store.move(storeOf(hash), prs, o);
            if (out) for (const m of carry) store.move(storeOf(m.hash), { p: m.p, r: m.r, ...(m.s ? { s: m.s } : {}) }, o);
          }));
        } finally { store.end(); }
      } else out = edit(() => store.move(storeOf(hash), prs, o));
      const a = out && prs.p && editor.objects.get(sceneOf(hash));
      if (a && isStartPos(a) && !startPosWarned.has(a.hash)) { startPosWarned.add(a.hash); toast(startPosText, "info", { ms: 8000 }); }
      return out;
    },
    add(spec, o = {}) {
      // (a copy of a Trigger Box is one too: it keeps the build's floorBox marker)
      if (spec.from && spec.floorBox === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.floorBox === true) spec = { ...spec, floorBox: true }; }
      if (spec.from && spec.cutBox === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.cutBox === true) spec = { ...spec, cutBox: true }; }      // (a copy of a Cut Box is one too)
      if (spec.from && spec.cutShape === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.cutBox === true && sa.cutShape) spec = { ...spec, cutShape: JSON.parse(JSON.stringify(sa.cutShape)) }; }      // (and of a Wall Eraser cut: the same shape)
      if (spec.from && spec.cutGround === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.cutBox === true && sa.cutGround === false) spec = { ...spec, cutGround: false }; }      // (a copy keeps the ground too; its own Cutting list starts full: it stands elsewhere)
      if (spec.from && spec.walkBox === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.walkBox === true) spec = { ...spec, walkBox: true }; }      // (and of a Walk Map Box)
      if (spec.from && spec.oob === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.oob) spec = { ...spec, oob: sa.oob }; }      // (a copy of a Safe Box or a Kill Box is one too)
      if (spec.from && spec.loadZone === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.loadZone) spec = { ...spec, loadZone: { ...sa.loadZone } }; }      // (a copy of a Load Zone leads to the same place)
      if (spec.from && spec.lightZone === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.lightZone) spec = { ...spec, lightZone: JSON.parse(JSON.stringify(sa.lightZone)) }; }      // (a copy of a Light Zone has the same look)
      if (spec.from && spec.roomChange === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.roomChange === true) spec = { ...spec, roomChange: true }; }      // (a copy of a Room Change box is one too)
      if (spec.from && spec.roomSides === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && Array.isArray(sa.roomSides)) spec = { ...spec, roomSides: sa.roomSides.slice() }; }      // (a copy of a door keeps its two sides: changes.js DOOR SIDES)
      // (a copy of a Link Spot is one too)
      if (spec.from && spec.spot === undefined) { const sa = addOf(storeOf(spec.from)); if (sa && sa.spot === "link") spec = { ...spec, spot: "link" }; }
      const src = spec.from && charOf(spec.from);
      if (src) {   // (a duplicate of a character is another character)
        const id = store.newCharacterId();
        const n = { ...clone(src), id, translate: (spec.translate || src.translate).slice() };
        delete n.roomNo;      // (a copy takes the active room, as anything placed)
        if (src.name) n.name = `${src.name} 2`;
        if (spec.rotate) n.rotate = [0, spec.rotate[1], 0];
        return edit(() => store.upsertCharacter(n)) ? charHash(id) : null;
      }
      // a copy of a piece with companions: its companions are copied too (clean adds, placed as they stand to it now)
      const comps = spec.from && !o.alone ? companionsOf(spec.from) : [];
      if (comps.length) {
        const src = changes.current(spec.from);
        const moves = companionMoves(spec.from, { p: spec.p || spec.translate, r: spec.r || spec.rotate || src.r }, src);
        let out = null;
        store.begin("Duplicate " + (spec.type || ""));
        // (one batch: a Full Room's hundreds of parts copied with one snapshot and one update, not one each; all or nothing)
        try { edit(() => store.batch("Duplicate " + (spec.type || ""), () => {
          const links = (spec.links || []).slice(), parts = [];
          const srcAdd = addOf(storeOf(spec.from)), srcParts = partAdds(srcAdd);
          // (a copy of a placed Full Room is another room: one new room of its own, as placing one; the game's two copies of a room never share a number, Step C)
          if (srcAdd && srcAdd.editor && typeof srcAdd.editor.room === "string" && spec.roomNo === undefined) {
            const kp = kitPiece(srcAdd.editor.room);
            roomForFullRoom((kp && kp.name) || store.addLabel(srcAdd) || "Room");
          }
          for (const m of moves) {
            const a = addOf(storeOf(m.hash)), cur = changes.current(m.hash);
            const cs = { type: a.type, p: m.p, r: m.r, dynamic: clone(a.dynamic || {}), replace_dynamic: true };
            if (cur && cur.s && cur.s.some((v) => Math.abs(v - 1) > 1e-9)) cs.s = cur.s.slice();
            if (srcParts.includes(a)) {   // (after the anchor; in its layer file and with its name: a named event anchor, the falling log's)
              if (typeof a.solid === "boolean") cs.solid = a.solid;
              if (a.file) cs.file = a.file;
              if (a.name !== undefined) cs.name = a.name;
              parts.push([a, cs]);
              continue;
            }
            const link = (companionAdds(srcAdd).find((x) => x.add === a) || {}).comp;
            const made = changes.add(cs, { ...o, alone: true });
            if (made) links.push({ to: made, type: (link && link.link) || "Reference" });
          }
          const own = srcAdd ? { ...(srcAdd.file && spec.file === undefined ? { file: srcAdd.file } : {}), ...(srcAdd.name !== undefined && spec.name === undefined ? { name: srcAdd.name } : {}) } : {};
          if (srcAdd && srcAdd.editor && Array.isArray(srcAdd.editor.pivot) && spec.pivot === undefined) own.pivot = srcAdd.editor.pivot.slice();   // (a Full Room's copy: held by its middle too)
          if (srcAdd && srcAdd.editor && typeof srcAdd.editor.room === "string" && spec.room === undefined) own.room = srcAdd.editor.room;   // (and the same room)
          out = changes.add({ ...spec, ...own, links, ...(parts.length ? { group: true } : {}) }, { ...o, alone: true });
          if (out && parts.length) {
            // the links between the piece's own members, onto the copies (the falling log and its stub link each other; the log, its break point)
            const twin = new Map([[storeOf(spec.from), out]]);
            for (const [a, cs] of parts) { const h = changes.add({ ...cs, group: out }, { ...o, alone: true }); if (h) twin.set("@" + a.id, h); }
            for (const [old, nu] of twin) {
              const was = addOf(old), cur = changes.current(sceneOf(old));
              for (const l of (cur && cur.links) || []) {
                const to = twin.get(storeOf(l.to));
                if (!to) continue;
                const typ = was && was.links ? (was.links.find((x) => x.to === storeOf(l.to) && (x.name || x.type) === l.name) || {}).type : undefined;
                changes.link(nu, to, { ...o, name: l.name, ...(typ ? { type: typ } : {}) });
              }
            }
          }
        })); } finally { store.end(); }
        return out;
      }
      // a new kit piece with companions from anywhere else (the viewer's strip duplicate, its own placing): the kit's
      // companions are added first and linked, as the placer does
      const kp = !o.alone && !spec.from && !(spec.links && spec.links.length) ? kitPiece(spec.type) : null;
      if (kp && Array.isArray(kp.companions) && kp.companions.length) {
        const p0 = spec.p || spec.translate, yaw = ((spec.r || spec.rotate || [0, 0, 0])[1]) || 0;
        let out = null;
        store.begin("Add " + (kp.name || spec.type));
        try {
          const links = [];
          for (const comp of kp.companions) {
            const w = turnY(comp.p || [0, 0, 0], yaw);
            const cs = { type: comp.type, p: [p0[0] + w[0], p0[1] + w[1], p0[2] + w[2]].map(r6), r: [0, r6(yaw + (comp.yaw || 0) * Math.PI / 180), 0],
              dynamic: clone(comp.dynamic || {}), replace_dynamic: true };
            if (comp.scale) cs.s = comp.scale.slice();
            const made = changes.add(cs, { ...o, alone: true });
            if (made) links.push({ to: made, type: comp.link || "Reference" });
          }
          // (a piece with companions AND parts, the hinged doors with their frames (2026-11-17): the anchor heads the group, its parts after it)
          const merged = isMerged(kp);
          out = changes.add({ ...spec, links, ...(merged ? { group: true } : {}) }, { ...o, alone: true });
          if (out && merged) addParts(partSpecs(kp, p0, spec.r || spec.rotate || [0, 0, 0]), out, o);
        } finally { store.end(); }
        return out;
      }
      // a new merged piece from anywhere else (the viewer's strip, its own placing): the anchor, then its parts, one step.
      // Which piece: {piece: kit id} says; else the type, when exactly one kit piece has it (a plain pillar and the
      // merged pillar built on it share a type: then only the anchor is added)
      const mp = !o.alone && !spec.from && !spec.group ? mergedPieceFor(spec.type, o.piece) : null;
      if (mp) return addMerged(mp, spec, o);
      const s = { ...spec };
      if (s.group && s.group !== true) s.group = storeOf(s.group);
      if (s.from) s.from = storeOf(s.from);
      if (s.links) s.links = s.links.map((l) => ({ ...l, to: storeOf(l.to) }));
      if (!s.hash) s.hash = randomHash((x) => !!editor.objects.get(x) || store.changes.some((c) => c.hash === x));
      // (a copy of a spike disc with its own path or circle (a rail / orbit change) gets the same path where the copy stands, in the same step; a
      // game spike's own path the build takes along itself: oot/movespike.py follow)
      const srcRail = s.from ? store.railOf(s.from, o) : null, srcOrbit = s.from ? store.orbitOf(s.from, o) : null;
      if (!srcRail && !srcOrbit) { const id = edit(() => store.add(s, o)); return id ? sceneOf(id) : null; }
      let id = null;
      store.begin("Duplicate " + (spec.type || ""));
      try {
        id = edit(() => store.add(s, o));
        const src = id ? store.current(setKey(), s.from) : null, at = s.translate || s.p;
        if (src && Array.isArray(at)) {
          const d = [0, 1, 2].map((i) => at[i] - src.p[i]), sh = (q) => q.map((x, i) => r6(x + d[i]));
          if (srcRail) edit(() => store.rail(id, { ...srcRail, points: srcRail.points.map(sh) }, o));
          if (srcOrbit) edit(() => store.orbit(id, { center: sh(srcOrbit.center), reverse: srcOrbit.reverse, ...(srcOrbit.speed !== null ? { speed: srcOrbit.speed } : {}) }, o));
        }
      } finally { store.end(); }
      return id ? sceneOf(id) : null;
    },
    remove: (hash, o = {}) => {
      const c = charOf(hash);
      if (c) return edit(() => store.removeCharacter(c.id));
      const comps = companionsOf(hash);
      if (!comps.length) return edit(() => store.remove(storeOf(hash), o));
      store.begin("Delete");   // (the piece and its companions: one undo step)
      try {
        // (one batch: a Full Room's hundreds of parts go with one snapshot and one update, not one each)
        // (each companion told by its own add before anything goes: the piece's own Delete may take its parts with it (a Full Room's, the store's
        // revert), and a part's hash asked after that finds no add and was written as a removal of a game object the map doesn't have: 277 of
        // them on Kakariko, seen 2026-11-24. A companion is always an add: one that is gone already is skipped, never removed as the game's)
        const ids = comps.map(storeOf).filter((x) => x.startsWith("@"));
        return edit(() => store.batch("Delete", () => {
          const out = store.remove(storeOf(hash), o);
          if (out) for (const id of ids) if (addOf(id)) store.remove(id, o);
          return out;
        }));
      } finally { store.end(); }
    },
    link: (hash, to, o = {}) => (charOf(hash) || charOf(to) ? charOnly() : edit(() => store.link(storeOf(hash), storeOf(to), o))),
    unlink: (hash, to, o = {}) => (charOf(hash) || charOf(to) ? charOnly() : edit(() => store.unlink(storeOf(hash), storeOf(to), o))),
    revert: (id) => edit(() => store.revert(id)),
    upsertCharacter: (spec) => edit(() => store.upsertCharacter(spec)),
    // a new character from a People tile (oot/people.py: a kit piece with `character`): the game character's look,
    // standing at p and saying one line until the user writes its own; the stand-in hash it is shown under
    addCharacter({ base, name = null, p, r = null, say = "Hello!" }) {
      const set = setKey();
      if (!set || !base || !Array.isArray(p)) return null;
      const id = store.newCharacterId();
      const n = { id, name: name || id, base, set, translate: p.slice(), says: say, talk: [{ say }] };
      if (r && Math.abs(yawOf(r)) > 1e-9) n.rotate = [0, yawOf(r), 0];
      return edit(() => store.upsertCharacter(n)) ? charHash(id) : null;
    },
    removeCharacter: (id) => edit(() => store.removeCharacter(id)),
    newCharacterId: () => store.newCharacterId(),
    // YOUR ROOMS (changes.js, tasks/ROOMS_PLAN.md Step C0), for the map open now: rooms() → [{n, name}]; activeRoom() → n | null (Outside);
    // setActiveRoom(n | null); newRoom(name) → n (made active; throws at the game's limit); renameRoom(n, name); deleteRoom(n) (its objects go Outside, one
    // undo step); roomOf(hash) → n | null (Outside) | undefined (a game object: never in a room here); moveToRoom(hashes, n) → how many moved (one undo step)
    rooms: () => { try { return store.roomsOf(setKey()); } catch (e) { return []; } },
    roomCounts: () => { try { return store.roomCounts(setKey()); } catch (e) { return new Map(); } },
    roomName: (n) => store.roomName(n, setKey()),
    activeRoom: () => { try { return store.roomActive(setKey()); } catch (e) { return null; } },
    setActiveRoom: (n) => { const set = setKey(); return set ? store.setRoomActive(n, set) : false; },
    newRoom: (name) => edit(() => store.newRoom(name, { set: setKey() })),
    renameRoom: (n, name) => edit(() => store.renameRoom(n, name, { set: setKey() })),
    deleteRoom: (n) => edit(() => store.deleteRoom(n, { set: setKey() })),
    roomOf: (hash) => { const c = charOf(hash); return store.roomOfObject(c ? { character: c.id } : storeOf(hash)); },
    // the objects of room n (null: Outside) in the map open now, as the view knows them (a merged piece by its anchor): what "Select" in the picker selects
    roomObjects: (n) => {
      const set = setKey(), out = [];
      if (!set) return out;
      const of = (x) => (Number.isInteger(x.roomNo) && x.roomNo > 0 ? x.roomNo : null);
      for (const c of store.changes) if (c.op === "add" && of(c) === n && store._in(c, set) && !store.isPart(c)) out.push(c.hash || standIn(store.doc.name || "", c.id));
      for (const c of store.doc.characters || []) if (c.set === set && of(c) === n) out.push(charHash(c.id));
      return out.filter((x) => editor.objects.get(x));
    },
    moveToRoom: (hashes, n) => edit(() => store.moveToRoom((hashes || []).map((x) => { const c = charOf(x); return c ? { character: c.id } : storeOf(x); }), n, { set: setKey() })),
    // DOOR SIDES (changes.js, tasks/ROOMS_PLAN.md Step C): roomSidesOf(hash) → [front, back] (0 Outside) | undefined (not a door of yours); roomSidesOld(hash):
    // an older level's one room, no side picked yet; setRoomSides(hash, [front, back]) and swapRoomSides(hash): one undo step each
    roomSidesOf: (hash) => store.roomSidesOf(storeOf(hash)),
    roomSidesOld: (hash) => store.roomSidesOld(storeOf(hash)),
    setRoomSides: (hash, sides) => edit(() => store.setRoomSides(storeOf(hash), sides)),
    swapRoomSides: (hash) => edit(() => store.swapRoomSides(storeOf(hash))),
    // one undo step for several edits (a drag, a group move): begin(label) ... end(). gesture(label, fn) does both.
    begin: (label) => store.begin(label),
    end: () => store.end(),
    gesture(label, fn) { store.begin(label); try { return fn(); } finally { store.end(); } },
    // Undo / Redo (Ctrl+Z / Ctrl+Y, every button, the history list): a piece still held (Maker's grab, grab.js)
    // answers first: what it moved since the last drag is put back, and that is the undo (a reported bug,
    // 2026-11-12: an undo while holding undid an earlier change). holdUndo(fn(kind) → true when it handled it) → off.
    // undoLast(): the store's own last step, for a rollback inside one gesture (half a placing)
    undo: () => { for (const f of [...holds]) { try { if (f("undo")) return true; } catch (e) { console.error(e); } } return elsewhere("Undone", () => edit(() => store.undo())); },
    redo: () => { for (const f of [...holds]) { try { if (f("redo")) return true; } catch (e) { console.error(e); } } return elsewhere("Redone", () => edit(() => store.redo())); },
    undoLast: () => edit(() => store.undo()),
    // a step that goes on (wheelburst.js: the wheel's burst): lastStep() is the newest undo step; joinStep(first) folds
    // the newest step into `first` when `first` is the one just before it (its "before" is kept, the newest label wins)
    lastStep: () => store.history.past[store.history.past.length - 1] || null,
    joinStep(first) {
      const p = store.history.past;
      if (p.length < 2 || p[p.length - 2] !== first) return false;
      first.label = p.pop().label || first.label;
      store.emit("changes:updated", { reason: "join" });
      return true;
    },
    holdUndo: (fn) => { holds.add(fn); return () => holds.delete(fn); },
    get canUndo() { return store.canUndo; },
    get canRedo() { return store.canRedo; },
    history: () => ({ past: store.history.entries(), future: store.history.redoEntries() }),

    // reading
    of: (hash) => (charOf(hash) ? [] : setKey() ? store.of(storeOf(hash), { set: setKey() }) : []),
    list: () => store.list(),
    current: (hash, set = setKey()) => { const c = charOf(hash); return c ? (c.set === set && c.translate ? charObject(c) : null) : toScene(store.current(set, storeOf(hash))); },
    // a piece's own name (the user's; the editor's only): labelOf → the name or null; setLabel(hash, "") gives the kit name back. A character's is its own name
    // Link's age of an added piece: "both", "Child", "Adult"; null for a game piece or a one-map area (age.js reads it)
    agesOf: (hash) => { if (charOf(hash)) return null; try { return store.agesOf(storeOf(hash)); } catch (e) { return null; } },
    // the age of the map being edited, "Child" or "Adult", when its area has a map for each; else null (the panel's toggle offers this age or both)
    mapAge: () => { try { return store.siblingKind(setKey()); } catch (e) { return null; } },
    // set it: one undo step; a piece for the other age only moves to that map (and says so)
    setAges: (hash, ages) => edit(() => {
      const home = store.setAges(storeOf(hash), ages);
      if (home && home !== setKey() && ages !== "both") toast(`Moved to the ${ages} map.`, "info", { ms: 4500 });
      return home;
    }),
    labelOf: (hash) => { const c = charOf(hash); if (c) return null; try { return store.labelOf(storeOf(hash)); } catch (e) { return null; } },
    setLabel: (hash, text) => {
      const c = charOf(hash), t = String(text || "").trim();
      if (c) return t && t !== c.name ? edit(() => store.upsertCharacter({ ...clone(c), name: t.slice(0, 60) })) : false;
      return edit(() => store.setLabel(storeOf(hash), t));
    },
    // a Logic story's own name, this map's (the panel's only, never built; changes.js setStoryName): one undo step; moveStoryName when its When changes
    storyNameOf: (key) => { try { return store.storyNameOf(setKey(), key); } catch (e) { return null; } },
    setStoryName: (key, text) => edit(() => store.setStoryName(setKey(), key, text)),
    moveStoryName: (from, to) => edit(() => store.moveStoryName(setKey(), from, to)),
    // THE LOGIC PAGE'S RULES, KEPT (changes.js rulesFor, logicrules.js; the editor's only, never built), this map's, in the view's hashes:
    // logicRules() → [{id, name?, when: [term], join?, fx: [{t, k, a?} | {c}]}]; newRuleId(); ruleEdit(aim, label, fn): fn's edits one undo step, new effects into the
    // rule aimed at ({id, name?, when?, join?, after?}); setRuleName(id, text), setRuleWhen(id, terms, join), removeRule(id), moveEffect(ref, to): one undo step each
    logicRules: () => {
      const set = setKey();
      if (!set) return [];
      let rules;
      try { rules = store.rulesFor(set); } catch (e) { console.error(e); return []; }
      const seen = new Map(), sc = (x) => { if (!seen.has(x)) seen.set(x, sceneOf(x)); return seen.get(x); };
      for (const r of rules) {
        r.when = (r.when || []).map((t) => ({ ...t, on: (t.on || []).map(sc) }));
        r.fx = (r.fx || []).map((f) => (f && typeof f.t === "string" ? { ...f, t: sc(f.t) } : f));
      }
      return rules;
    },
    rulesKept: () => { try { return store.hasRulesKept(setKey()); } catch (e) { return false; } },
    newRuleId: () => { try { return store.newRuleId(setKey()); } catch (e) { return "r1"; } },
    ruleEdit: (aim, label, fn) => {
      const set = setKey(), a = aim ? { ...aim, ...(Array.isArray(aim.when) ? { when: aim.when.map((t) => ({ ...t, on: (t.on || []).map(storeOf) })) } : {}) } : null;
      return edit(() => store.ruleEdit(set, a, label, fn));
    },
    setRuleName: (id, text) => edit(() => store.setRuleName(setKey(), id, text)),
    setRuleWhen: (id, terms, join) => edit(() => store.setRuleWhen(setKey(), id, (terms || []).map((t) => ({ ...t, on: (t.on || []).map(storeOf) })), join)),
    removeRule: (id) => edit(() => store.removeRule(setKey(), id)),
    moveEffect: (ref, to) => edit(() => store.moveEffect(setKey(), ref && typeof ref.t === "string" ? { ...ref, t: storeOf(ref.t) } : ref,
      to && typeof to === "object" && Array.isArray(to.when) ? { ...to, when: to.when.map((t) => ({ ...t, on: (t.on || []).map(storeOf) })) } : to)),
    // a locked piece unlocked (the level's own list, the editor's only; changes.js setUnlocked): one undo step
    isUnlocked: (hash) => { if (charOf(hash)) return false; try { return store.isUnlocked(storeOf(hash)); } catch (e) { return false; } },
    setUnlocked: (hash, on = true, label = null) => (charOf(hash) ? false : edit(() => store.setUnlocked(storeOf(hash), on, label))),
    // a piece locked by hand (the user's own lock, changes.js setHeld): clicks go through it, nothing moves it; one undo step
    isHeld: (hash) => { if (charOf(hash)) return false; try { return store.isHeld(storeOf(hash)); } catch (e) { return false; } },
    setHeld: (hash, on = true, label = null) => (charOf(hash) ? false : edit(() => store.setHeld(storeOf(hash), on, label))),
    // characters
    characterOf: (hash) => charOf(hash),
    characterHash: charHash,
    characters: () => (store.doc.characters || []).map(clone),      // (every character of the level: the Words panel's "Your people")
    previewCharacter(draft) { previewDraft = draft ? clone(draft) : null; sync(); },
    resync() { previewDraft = null; sync(); },
    sceneHash: sceneOf,
    storeHash: storeOf,
    // companions: a piece's (scene hashes), the piece a companion belongs to, and where they go for a move ({p, r})
    companionsOf, ownerOf, companionMoves,
    // a Full Room's middle in its model's own space (unscaled; anchorOf, changes.js editor.pivot), or null: grab.js and rotate.js turn it about that
    pivotOf: (hash) => { const a = addOf(storeOf(hash)); const v = a && a.editor && a.editor.pivot; return Array.isArray(v) ? v.slice() : null; },
    // merged pieces: the adds of a kit piece's parts for an anchor at p, r; add the anchor and its parts in one step
    partSpecs, anchorOf, addParts, addMerged: (piece, spec, o = {}) => addMerged(piece, spec, o),
    // Break apart (MAKER 17): a merged or captured piece (or one of its parts) becomes its pieces, each on its own, one
    // undo step; the scene hashes set free, or null when it is not one piece of several
    // a placed Trigger Box (its add carries the server's floorBox marker)
    floorBoxOf(hash) { const a = addOf(storeOf(hash)); return !!(a && a.floorBox === true); },
    groupOf(hash) { const sh = storeOf(hash), me = addOf(sh); if (!me || !me.editor || !me.editor.group) return null; const a = addOf(me.editor.group); return a && partAdds(a).length ? sceneOf("@" + a.id) : null; },
    breakApart(hash) {
      const g = changes.groupOf(hash);
      if (!g) return null;
      const a = addOf(storeOf(g)), all = [a, ...partAdds(a)].map((x) => sceneOf("@" + x.id));
      if (!edit(() => store.ungroup(storeOf(g)))) return null;
      return all;
    },
    get dirty() { return store.dirty; },
    get untitled() { return !saver || !saver.name; },
    // autosave: a per-browser setting (localStorage oot-editor:autosave), off unless the user switches it on
    get autosave() { return autosave; },
    set autosave(on) { autosave = !!on; local.set(AUTOSAVE, autosave ? "1" : null); if (saver) saver.setAuto(autosave); fire("autosave:changed", { on: autosave }); },
    // the document as it is in memory, saved or not: what Build, Play and Validate send ({doc}). With the Ground panel's test switch on (edit/ground.js),
    // `testCubes`: Play builds the cubes painted by hand then alone (oot/build.py)
    doc: () => { const d = store.toJSON(); try { if (d.cubes && localStorage.getItem("zm.testCubes") === "1") d.testCubes = true; } catch (e) { /* (no storage) */ } return d; },
    get saving() { return !!(saver && saver.busy); },
    get lastError() { return saver && (saver.state.status === "error" || saver.state.status === "conflict" || saver.state.status === "readonly") ? saver.state.message : null; },
    get readOnly() { return store.readOnly; },

    // the mod
    openMod: (name) => openMod(name), newMod, closeMod: () => closeMod(),
    save, saveAs, askSaveAs: () => askName({ title: "Save as", action: "Save as", value: saver && saver.name ? `${saver.name} copy` : "" }),
    // save the open mod now (what Retry does); false for the untitled document. (The user's Save is save().)
    flush: () => (saver ? saver.flush() : Promise.resolve(!store.dirty)),
  };
  changes.mountSlot = (slot, el) => mountSlot(editor, slot, el);
  editor.changes = changes;

  // ---- the action layer (input.js): keys, wheel and right click become actions; a gamepad is one more binding -------
  const input = createInput({ view: () => (editor.scene && editor.scene.three ? editor.scene.three.canvas : null) });
  changes.input = input;
  const offActs = [
    input.on("undo", () => { if (!changes.undo()) toast("Nothing to undo.", "info", { ms: 1500 }); return true; }, { priority: -10 }),
    input.on("redo", () => { if (!changes.redo()) toast("Nothing to redo.", "info", { ms: 1500 }); return true; }, { priority: -10 }),
    // (the viewer's Maker camera, README "Camera": for a binding with no camera of its own, e.g. a gamepad's stick)
    input.on("look", (d) => (editor.camera && editor.camera.look ? (editor.camera.look(+d.dx || 0, +d.dy || 0), true) : false), { priority: -10 }),
    input.on("step", (d) => (editor.camera && editor.camera.step ? (editor.camera.step(+d.n || 0), true) : false), { priority: -10 }),
  ];
  // Save and Save as (also while typing), Undo / Redo, Cut / Copy / Paste: the user's keys (../keymap.js; Ctrl+S, Ctrl+Z... by default), fired as
  // actions (Cut: tools.js, Copy / Paste: several.js, Save: below), so the Keybinds tests see each one taken
  offActs.push(
    input.on("save", () => { if (!document.querySelector(".oe-dialog")) save(); return true; }),
    input.on("saveAs", () => { if (!document.querySelector(".oe-dialog")) changes.askSaveAs(); return true; }),
  );
  const keys = (e) => {
    const sv = keymap.match(e, ["save", "saveAs"]);
    if (sv) { e.preventDefault(); keymap.did(sv); input.fire(sv, { source: "keys" }); return; }
    if (typing(e)) return;
    const act = keymap.match(e, ["undo", "redo", "cut", "copy", "paste"]);
    if (!act) return;
    keymap.did(act);
    if (input.fire(act, { source: "keys", repeat: e.repeat })) e.preventDefault();
  };
  window.addEventListener("keydown", keys);

  // ---- panels ----------------------------------------------------------------------------------------------------
  const unmount = [() => window.removeEventListener("keydown", keys), () => { for (const o of offActs) o(); input.dispose(); }];
  // the editing tools' marks stay bright in the lit view (glow.js)
  const glow = installGlow(editor);
  changes.glow = glow;
  unmount.push(() => glow.dispose());
  // In Maker mode a companion is not picked on its own: selecting it selects its piece (Editor mode: itself).
  let redirecting = false;
  unmount.push(editor.on("selection:changed", () => {
    if (redirecting || !inMaker() || !editor.selection || !editor.select) return;
    const sel = editor.selection();
    const to = sel.map((h) => ownerOf(h) || h);
    if (to.every((h, i) => h === sel[i])) return;
    redirecting = true;
    try { editor.select([...new Set(to)]); } finally { redirecting = false; }
  }) || (() => {}));
  if (opts.panels !== false) {
    // the level's checks (check.js: POST /api/validate after each edit) and the save chip for the status bar
    changes.checks = installChecks(editor, changes);
    unmount.push(() => changes.checks.dispose());
    const sb = document.querySelector('[data-slot="status:save"]');
    if (sb) { sb.append(changes.checks.el); sb.hidden = false; }
    // the top bar's Load meter (loadmeter.js): the map's full objects as built, kept up to date per change
    changes.load = installLoadMeter(editor, changes, store);
    unmount.push(() => { changes.load.dispose(); changes.load = null; });
    // the active room's chip at the top left of the view (roompick.js, tasks/ROOMS_PLAN.md Step C0): what is placed goes into it, the others dim
    changes.roomPick = installRoomPick(editor, changes);
    unmount.push(() => { changes.roomPick.dispose(); changes.roomPick = null; });
    // (three.js is loaded only here, so the store, saving and the checks work without it)
    changes.toolsReady = import("./tools.js").then((m) => {
      if (editor.changes !== changes) return null;
      changes.tools = m.installTools(editor, changes);
      unmount.push(() => changes.tools.dispose());
      // a door's two sides (roomdoors.js, tasks/ROOMS_PLAN.md Step C): the Sides row in Properties, the labels in the view, the defaults when a door is placed
      import("./roomdoors.js").then((rd) => {
        if (editor.changes !== changes) return;
        const three = (editor.scene && editor.scene.three) || {};      // (the viewer's scene and camera, as tools.js takes them: core.js is not imported, it makes the renderer)
        changes.roomDoors = rd.installRoomDoors(editor, changes, { scene: three.scene || null, camera: three.camera || null });
        unmount.push(() => { if (changes.roomDoors) { changes.roomDoors.dispose(); changes.roomDoors = null; } });
      }, (e) => console.error("door sides", e));
      return opts.snap === false ? changes.tools : import("./snap/index.js").then((sm) => {   // (Maker placing, magnets, grid)
        if (editor.changes !== changes) return changes.tools;
        changes.snap = sm.installSnap(editor, changes, changes.tools, { remember: opts.remember });
        changes.placeKit = changes.snap.placer;
        unmount.push(() => { changes.snap.dispose(); changes.snap = null; changes.placeKit = null; });
        return changes.tools;
      }, (e) => { console.error("editor: snap", e); toast("Placing on the grid didn't load. Reload the editor to try again.", "error", reloadWith(e)); return changes.tools; });
    }).catch((e) => { console.error("editor: tools", e); toast("The editor didn't finish loading. Reload it to try again.", "error", reloadWith(e)); return null; });
    if (opts.extraPanels) for (const [slot, make] of opts.extraPanels) unmount.push(mountSlot(editor, slot, make(editor, changes)));
  }
  changes.uninstall = () => { for (const u of unmount) u(); if (saver) saver.dispose(); if (offUnload) offUnload(); editor.changes = null; };

  // ---- start: an untitled document; its recovery copy if the last tab closed with one; else the last mod ------------
  attachSaver(null);
  // (no mod reopened by itself, so the user loads a map or mod when ready (a design decision, 2026-11-17); the start page's Continue opens the
  // last one, LAST_MOD, home.js)
  const want = opts.mod !== undefined ? opts.mod : editor.state.mod || null;
  const recover = opts.recover !== undefined ? opts.recover : opts.mod === undefined;
  changes.ready = (async () => {
    if (recover && saver.emergency()) {
      if ((await offerEmergency(saver)) === "restored") {
        if (editor.state.mod) editor.setMod(null);
        fire("mod:opened", { name: null });
        // (Restore & Load: no map open yet (the start page), the map the copy changes most is loaded)
        if (!editor.state.area && typeof editor.load === "function" && opts.loadRestored !== false) {
          const n = new Map();
          for (const c of store.changes) if (typeof c.set === "string" && c.set.includes("/")) n.set(c.set, (n.get(c.set) || 0) + 1);
          const top = [...n].sort((a, b) => b[1] - a[1])[0];
          if (top) { const [a, s] = top[0].split("/"); Promise.resolve(editor.load(a, s)).catch(() => {}); }
        }
        return false;
      }
    }
    if (!want) return false;
    const ok = await openMod(want, { asked: true });
    if (!ok) remember(null);
    return ok;
  })();
  if (editor.state.area) { learnNames(); store.scope = setKey(); if (setKey()) seen.set(setKey(), new Map(editor.objects.all().map((a) => [a.hash, editor.objects.original(a.hash) || a]))); }
  return changes;
}

// Play: builds the document as it is in memory (saved or not, untitled included) into the server's play-test slot, installs
// it as mods\EditorPlaytest and starts the game (POST /api/play {doc}). Nothing is saved and no mod is made.
// Maker mode's Play button and the top bar's Build & play (for an untitled document) both call it.
import { S, $, el, emit, objName } from "./state.js";
import { api } from "./api.js";
import { toast, select, load } from "./shell.js";
import { frame } from "./camera.js";
import { editorRef } from "./editorref.js";
import { showBlocked, closeBlocked } from "./playblocks.js";
import { playCheck } from "./edit/playcheck.js";
import { openMenu, closeMenu } from "./ui.js";
import * as keymap from "./keymap.js";
import { startFor, titleSkipFor, groundLightOn, walkRemakeOn } from "./playopts.js";
import { savesNotice } from "./savesnotice.js";
import { openCard, step as cardStep, endCard } from "./playcard.js";      // (each step as the server does it: a design decision, 2026-11-18)

const REFUSAL = {
  "game-running": "Close the game, then press Play.",
  "install-not-allowed": "Installing is switched off in settings.",
  "install-refused": "The game's size table couldn't be updated, so nothing was changed.",
  "no-mod": "That mod was not found.",
  "not-ours": "The mods folder already has an EditorPlaytest folder the editor didn't make. Move or rename it, then press Play.",
  "bad-doc": "Couldn't read your level: undo your last change and try again.",
  missing: "Place an object first, then press Play.",
};
let playing = false;
// a problem's piece: its area loaded if it is elsewhere, then selected and in front of the camera
async function showMe(sm) {
  const [area, set] = String(sm.set || "").split("/");
  if (area && set && (area !== S.area || set !== S.set)) await load(area, set);
  select([sm.hash], "api");
  frame(sm.hash);
}
export const isPlaying = () => playing;
// The trigger checks before the level goes (edit/playcheck.js): a slot that can never happen refuses, here, with Show me and
// a fix; an empty chest or a sign with no words is said gently with the "in the game" toast. Never refuses on its own
// failure (the server's checks still run).
async function checks(ch) {
  try {
    const backend = ch && ch.triggerCard && ch.triggerCard.backend;
    if (!backend || !editorRef.objects) return { blocks: [], notes: [] };
    const signInfo = editorRef.maker && editorRef.maker.signInfo ? (t) => editorRef.maker.signInfo(t) : null;
    return await playCheck({ editor: editorRef, changes: ch, backend, signInfo });
  } catch (e) { console.warn("play checks:", e); return { blocks: [], notes: [] }; }
}
const showAction = (hash, label = "Show me") => ({ label, keep: true, fn: () => showMe({ set: `${S.area}/${S.set}`, hash }) });
const noteActions = (n) => [...(n.hash || !n.load ? [showAction(n.hash, n.goLabel)] : []),
  ...(n.fix ? [{ label: n.fix.label, fn: () => { try { toast(n.fix.run(), "info"); } catch (x) { toast(`That didn't work: ${x.message}`, "warn"); } } }] : []),
  ...(n.sign && editorRef.maker && editorRef.maker.editText ? [{ label: "Write the words", fn: () => { showMe({ set: `${S.area}/${S.set}`, hash: n.hash }); editorRef.maker.editText(n.hash); } }] : [])];

// "Can't play yet" as a list (playblocks.js; a design decision, 2026-11-16): a row goes to its piece; Play anyway sends the level without
// the edits that stop it (the level keeps them)
const here = () => (S.area && S.set ? `${S.area}/${S.set}` : null);
function blockedList(ch, btn, { server = [], local = [] }) {
  const sh = (x) => (x && ch && ch.sceneHash ? ch.sceneHash(x) : x);
  const nameIn = (set, hash) => {
    if (!hash || set !== here()) return null;
    const o = S.objs.get(sh(hash)) || S.orig.get(sh(hash));
    return o ? objName(o) || o.type : null;
  };
  const go = async (r) => {
    const [area, set] = String(r.set || "").split("/");
    if (area && set && (area !== S.area || set !== S.set)) await load(area, set);
    // (a person: the stand-in hash the view shows them under; edit/index.js is loaded by then, as share.js asks for it)
    const h = sh(r.hash || (r.character ? (await import("./edit/index.js")).characterHash(r.character) : null));
    if (h && editorRef.objects && editorRef.objects.get(h)) { select([h], "api"); frame(h); return; }
    // (a removed game piece: where it stood)
    const o = h && S.orig.get(h);
    select([], "api");
    if (o) { try { frame(o); } catch (e) { console.warn("frame:", e); } }
  };
  showBlocked({ server, local, ch, editor: editorRef, areas: S.areas, here: here(), nameIn, go, toast,
    anyway: (ids, past) => play(btn, { leaveOut: ids, noChecks: true, anyway: !!past }) });
}

// PLAY'S KEY ASKS FIRST (a design decision, 2026-11-18: F5 asks for a second F5 within a short timer, so the game is never booted by
// accident; later the same day: the bar reaching its end cancels it, and the box has no Play button to click): the first press
// opens a small box under Play with a bar; a second press while the bar runs plays. When the bar reaches its end the box closes and nothing
// plays. A second press in the first moment (a double tap) does nothing. Esc or a click elsewhere close it too.
export const ASK_MS = 1000;
export const ASK_MIN_MS = 250;
let ask = null;
export function playKey(btn, now = performance.now()) {
  if (playing || !btn) return "busy";
  if (ask) {
    if (now - ask.at < ASK_MIN_MS) return "too-soon";
    if (now - ask.at > ASK_MS) { closeMenu(); return "closed"; }
    closeMenu();
    play(btn);
    return "played";
  }
  const key = keymap.wordsOf("play") || "the key";
  const box = openMenu(btn, (b) => {
    b.append(el("div", "pa-t", `Press ${key} again to play`));
    const bar = el("div", "pa-bar");
    bar.append(el("i"));
    bar.firstChild.style.animationDuration = ASK_MS + "ms";
    b.append(bar);
  }, { cls: "playask", alignRight: true, focus: false, onClose: () => { if (ask) clearTimeout(ask.timer); ask = null; } });
  if (!box) return "closed";
  ask = { at: now, box, timer: setTimeout(() => { if (ask && ask.box === box) closeMenu(); }, ASK_MS) };
  return "asked";
}
export const isAsking = () => !!ask;

// PLAY VANILLA (Play's arrow; a design decision, 2026-11-18):
// the game without the play test (mods\EditorPlaytest switched off, oot/play.py vanilla); a normal Play turns it back on. Their other
// mods stay as My mods has them.
export async function playVanilla(btn) {
  if (playing) return;
  closeBlocked();
  const lbl = btn && (btn.querySelector(".lbl") || null);
  const was = lbl ? lbl.textContent : null;
  playing = true;
  if (btn) btn.disabled = true;
  if (lbl) lbl.textContent = "Starting…";
  try {
    await api.post("/api/play/vanilla", {});
    toast("The game is starting without your mod.", "info", { ms: 8000 });
  } catch (e) {
    let text = REFUSAL[e.code];
    if (!text && (e.status === 404 || e.code === "no-route")) text = "Restart the editor to use Play Vanilla.";
    toast(text || `Play Vanilla didn't work: ${e.message}`, "warn", { ms: 10000 });
  } finally {
    playing = false;
    if (btn) btn.disabled = false;
    if (lbl) lbl.textContent = was;
  }
}

// btn: the button pressed (shows "Starting…" while it waits). opts.leaveOut: change ids this play sends without (Play anyway);
// opts.noChecks: the browser's own checks are skipped (Play anyway after they refused); opts.anyway: the server builds past its own
// (a problem that is no edit and no person). leaveOut "char:<id>": that person is left out
export async function play(btn, opts = {}) {
  if (playing) return;
  if (ask) closeMenu();
  // (the first Play: the editor changes saves, said once before anything is built or started; Not Now stops here: savesnotice.js)
  if (!(await savesNotice())) return;
  if (playing) return;      // (another press went on to play while the notice was up)
  closeBlocked();
  const ch = editorRef.changes;
  const lbl = btn && (btn.querySelector(".lbl") || null);
  const was = lbl ? lbl.textContent : null;
  playing = true;
  if (btn) btn.disabled = true;
  if (lbl) lbl.textContent = "Starting…";
  try {
    // the document in memory (the editing tools' doc()); without the editing tools, the saved mod by name
    const body = ch && typeof ch.doc === "function" ? { doc: ch.doc() } : {};
    const out = new Set((opts.leaveOut || []).map(String));
    if (body.doc && out.size) {
      body.doc = { ...body.doc, changes: (body.doc.changes || []).filter((c) => !out.has(String(c.id))) };
      if (Array.isArray(body.doc.characters)) body.doc.characters = body.doc.characters.filter((c) => !out.has(`char:${c.id}`));
    }
    if (body.doc && opts.anyway) body.anyway = true;
    const q = body.doc ? "" : S.mod ? `?name=${encodeURIComponent(S.mod)}` : null;
    if (q === null) { toast("Play is not ready yet: try again.", "info"); return; }
    openCard();
    cardStep({ step: "prepare", state: "start" });
    // (Play's options, Launch into map: the save the game will load is set to start in this map first, playopts.js / oot/play.py start_changes)
    const start = await startFor();
    if (start && start.error) { endCard(false, start.error); return; }      // (the card says it: no toast over it)
    if (start) body.start = { map: start.map, arrival: start.arrival, child: start.child, slot: start.slot };
    const skip = await titleSkipFor();
    if (skip && skip.error) { endCard(false, skip.error); return; }
    if (skip) body.titleSkip = { slot: skip.slot };
    body.groundLight = groundLightOn();      // (Play's options: Bake ground light, said either way: off unless switched on since 2026-12-01)
    if (walkRemakeOn()) body.walkMap = true;      // (Play's options: Remake enemy walk map on, a slower build)
    const pc = body.doc && !opts.noChecks ? await checks(ch) : { blocks: [], notes: [] };
    // (the Load meter's line, first: more full objects near one spot than the game itself ever has. A note, never a stop: edit/loadmeter.js note)
    try { const ln = body.doc && !opts.noChecks && ch && ch.load ? ch.load.note() : null; if (ln) pc.notes.unshift(ln); } catch (e) { console.warn("play: load", e); }
    if (pc.blocks.length) { endCard(false, "Some objects need fixing first"); blockedList(ch, btn, { local: pc.blocks }); return; }
    cardStep({ step: "prepare", state: "done", text: pc.notes.length ? `${pc.notes.length} note${pc.notes.length === 1 ? "" : "s"}` : "Ready" });
    const r = await api.postStream(`/api/play${q || "?"}${q ? "&" : ""}stream=1`, body, cardStep);
    endCard(true, r.launched ? "The game is starting" : "Installed: start the game");
    // (the editor's own code changed on disk since it was opened: this play was built by the code from before. Said first and for long: a fix made while
    // the editor is open looks like it failed otherwise. oot/play.py stale)
    if (Array.isArray(r.stale) && r.stale.length) toast("The editor was updated while it was open: restart it to use the new version.", "warn", { ms: 30000 });
    // (README rule 14: the player's words, "your level"; the build number stays in the server's log). The card says the game is starting: a toast
    // only for more than that (where Link starts, edits left out, other mods, a note)
    const more = (r.titleSkip && skip) || (r.start && start) || out.size || (Array.isArray(r.conflicts) && r.conflicts.length) || pc.notes.length;
    if (more) toast((r.launched ? "The game is starting…" : "Level installed: start the game.") +
      (r.titleSkip && skip ? ` It loads ${skip.label} by itself${r.start && start ? `: Link starts at ${start.label.split(": ").slice(1).join(": ")}` : ""}.`
        : r.start && start ? ` Load ${start.label.split(":")[0]} from the file screen: Link starts at ${start.label.split(": ").slice(1).join(": ")}.` : "") +
      (out.size ? ` ${out.size === 1 ? "One edit was" : `${out.size} edits were`} left out.` : "") +
      (Array.isArray(r.conflicts) && r.conflicts.length
        // (the server's plain message when it gives one: another mod in the mods folder can ship Kokiri Forest and win over the play-test)
        ? " " + (r.message || `Other mods may win: ${[...new Set(r.conflicts.map((c) => c.mod))].join(", ")}.`)
        : "") +
      // (gently: the level is in the game all the same)
      (pc.notes.length ? ` Note: ${pc.notes[0].message}${pc.notes.length > 1 ? ` (${pc.notes.length - 1} more)` : ""}` : ""),
      r.conflicts && r.conflicts.length ? "warn" : "info", { ms: pc.notes.length ? 14000 : 10000, actions: pc.notes.length ? noteActions(pc.notes[0]) : [] });
    emit("play:started", { launched: !!r.launched });   // (MAKER 30 B4: "Did it work?" once the game closes)
  } catch (e) {
    let text = REFUSAL[e.code], actions = [];
    if (!text && e.code === "blocked") {
      // (MAKER.md 16: which piece, why and what to do; playsay.js: in plain words, a piece set up two ways named
      // with both settings and a Keep button for each, a named action instead of a bare Undo. Show me selects it and
      // flies there)
      // (playblocks.js: every one as a row, playsay.js's words and buttons in each)
      const all = e.body && Array.isArray(e.body.problems) ? e.body.problems : [];
      const blocks = all.filter((x) => x.level === "blocks");
      if (blocks.length) { endCard(false, "Some objects need fixing first"); blockedList(ch, btn, { server: blocks }); return; }
      text = `Can't play yet: ${e.message}`;
    }
    if (!text && (e.status === 404 || e.code === "no-route")) text = "This editor's server is out of date: restart the editor to play.";
    // (the card says why, on the step that stopped; a toast too when it has buttons, or when the card never opened)
    if (!endCard(false, text || e.message) || actions.length) toast(text || `Play didn't work: ${e.message}`, "warn", { ms: actions.length ? 20000 : 10000, actions });
  } finally {
    playing = false;
    if (btn) btn.disabled = false;
    if (lbl) lbl.textContent = was;
  }
}

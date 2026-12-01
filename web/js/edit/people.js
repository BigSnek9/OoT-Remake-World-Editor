// A character's own part of the piece panel (a design decision, 2026-11-14). A character is one entry of doc.characters (the characters code's schema, oot/npc.py; built by
// oot/npc.py: a copy of a game character with its own schedule and its own talk, none of the game's scripts). It is
// placed from a People tile (oot/people.py: a kit piece with `character`) and shown in the view under a stand-in hash
// (index.js); moving, turning, duplicating and deleting it are the tools' own.
//
// Here, under Position and Facing:
//   Name    the editor's own label for it (never written to the game)
//   Talk    what its talk has (boxes, questions, talks for later) and one button, Open in NPC Dialogue: the talk is made there, on the canvas of nodes and
//           arrows (words.js, dialogue.js). Since 2026-11-16 (a design decision) the panel holds no speech, only a button that opens the person in
//           NPC Dialogue (the Says box, the animation for each box and Later in the story were here, and did not keep in step with the words panel's
//           cards: one place makes the talk now).
//   Idle    what it does while standing: the looping poses its look can play (GET /api/animations?actor=). Picking one
//           plays it once on the character in the view (editor.scene.previewClips), then its usual idle comes back.
//
//   wrapTalk(text, {line = 40, lines = 3}) → [box text, ...]   (exported for the tests)
//   installPeople(editor, changes, properties) → {dispose()}
import { h } from "./dom.js";

export const LINE = 40, LINES = 3, SETS_MAX = 8;
// words into lines of at most `line` letters (a word longer than a line goes on its own), lines into boxes of `lines`;
// a single line break typed is kept, a blank line starts a new box
export function wrapTalk(text, { line = LINE, lines = LINES } = {}) {
  const out = [];
  for (const para of String(text || "").replace(/\r/g, "").split(/\n[ \t]*\n+/)) {
    const rows = [];
    for (const typed of para.split("\n")) {
      let cur = "";
      for (const w of typed.trim().split(/\s+/).filter(Boolean)) {
        if (!cur) cur = w;
        else if ((cur + " " + w).length <= line) cur += " " + w;
        else { rows.push(cur); cur = w; }
      }
      if (cur) rows.push(cur);
    }
    for (let i = 0; i < rows.length; i += lines) out.push(rows.slice(i, i + lines).join("\n"));
  }
  return out;
}
const words = (cmd) => String(cmd || "").replace(/^Act_/, "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
// what a character's talk has, in a few words: "3 boxes · 1 question · 1 for later"
export function talkSummary(c) {
  let boxes = 0, asks = 0;
  const walk = (list) => { for (const st of Array.isArray(list) ? list : []) { if (!st) continue; if (typeof st.say === "string") { if (st.choice) asks++; else boxes++; } for (const a of st.choice || []) walk(a && a.then); walk(st.then); walk(st.else); } };
  walk(c && c.talk);
  for (const t of (c && c.talks) || []) walk(t && t.talk);
  const later = ((c && c.talks) || []).length;
  return [`${boxes} message box${boxes === 1 ? "" : "es"}`, asks ? `${asks} question${asks === 1 ? "" : "s"}` : null, later ? `${later} for later` : null].filter(Boolean).join(" · ");
}
// (only a child Kokiri has been seen loaded by the game: tasks\STATUS_D.md D4)
const seenLook = (base) => /^Npc_Kokiri_.*_Child$/.test(base || "");
// the clips a named pose strings together, in order ("Def_Angry_Talk_Hello -> Def_Angry_Talk_Wait (loop)")
export const clipsOfPose = (plays) => String(plays || "").split("->").map((s) => s.replace(/\(loop\)/g, "").trim()).filter(Boolean);

export function installPeople(editor, changes, properties) {
  const offs = [];
  const ro = () => !!changes.readOnly;
  // (the editor's own request first; a plain one when it has none or it fails: the tests' stand-in editor answers only what it knows)
  const getJson = async (path) => {
    try { const r = editor.api && editor.api.get ? await editor.api.get(path) : null; if (r) return r; } catch (e) { /* (fall through) */ }
    const f = await fetch(path);
    return f.ok ? f.json() : null;
  };
  const anims = new Map();   // base → Promise<[{command, usable, plays}]>: what it can stand and loop
  const idles = (base) => {
    if (!anims.has(base)) {
      anims.set(base, getJson(`/api/animations?actor=${encodeURIComponent(base)}`).then((r) =>
        ((r && r.commands) || []).filter((c) => (c.usable === "yes" || c.usable === "partly") && c.loops === "loop" && !/^Face_/.test(c.command)),
        () => { anims.delete(base); return []; }));
    }
    return anims.get(base);
  };
  const put = (c, patch, label) => {
    const n = JSON.parse(JSON.stringify(c));
    for (const [k, v] of Object.entries(patch)) { if (v === undefined || v === null) delete n[k]; else n[k] = v; }
    return changes.gesture(label, () => changes.upsertCharacter(n));
  };

  function render(host, a) {
    const c = changes.characterOf ? changes.characterOf(a.hash) : null;
    if (!c) return;
    const box = h("div.oe-people", { "data-k": "people" });
    // Name
    const name = h("input.z-input", { type: "text", "data-k": "person-name", value: c.name || "", maxLength: 40, disabled: ro(), "aria-label": "Name",
      onchange: () => { const v = name.value.trim(); if (v !== (c.name || "")) put(c, { name: v || undefined }, "Rename"); },
      onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); name.blur(); } } });
    box.append(h("div.oe-pr", h("span.oe-pr-l", "Name"), h("div.oe-pr-c", name)));
    // Talk: made in NPC Dialogue (one place, so nothing parts), through Speech at the panel's top as for any person of the game (animview.js)
    // Idle
    const sel = h("select", { "data-k": "person-idle", disabled: true, "aria-label": "Idle animation" }, h("option", { value: "" }, "Standing"));
    if (c.idle) sel.append(h("option", { value: c.idle, selected: true }, words(c.idle)));
    box.append(h("div.oe-pr", h("span.oe-pr-l", "Idle"), h("div.oe-pr-c", sel)));
    idles(c.base).then((list) => {
      if (!sel.isConnected) return;
      sel.replaceChildren(h("option", { value: "" }, "Standing"), ...list.map((x) => h("option", { value: x.command, selected: x.command === c.idle || null },
        words(x.command) + (x.usable === "partly" ? " (partly)" : ""))));
      if (c.idle && !list.some((x) => x.command === c.idle)) sel.append(h("option", { value: c.idle, selected: true }, words(c.idle)));
      sel.disabled = ro();
      sel.onchange = () => {
        // (a look at it at once, on the character in the view: the clips the pose strings together, each played once)
        const picked = list.find((x) => x.command === sel.value);
        const clips = picked ? clipsOfPose(picked.plays) : [];
        if (editor.scene && editor.scene.previewClips) Promise.resolve(editor.scene.previewClips(c.base, clips)).catch(() => {});
        put(c, { idle: sel.value || undefined }, "Idle animation");
      };
    });
    box.append(h("div.z-field-say", { "data-k": "person-note" }, seenLook(c.base)
      ? "Stands here and talks."
      : "Stands here and talks. This look is not yet tried in the game."));
    host.append(box);
  }
  if (properties && properties.addGeneral) offs.push(properties.addGeneral(render));
  return { dispose() { for (const off of offs.splice(0)) { try { off(); } catch (e) { /* ignore */ } } } };
}

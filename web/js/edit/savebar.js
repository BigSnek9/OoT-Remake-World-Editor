// What the user always sees about saving: a chip for the ledger strip (saved / saving / not saved, with Retry), and
// the dialogs for a conflict, an emergency copy left by a closed page, and a mod whose game files changed.
import { h, clear, dialog } from "./dom.js";

function ago(iso) {
  if (!iso) return "";
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "";
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  return s < 10 ? "just now" : s < 60 ? `${s} s ago` : s < 3600 ? `${Math.round(s / 60)} min ago` : new Date(t).toLocaleTimeString();
}

// The chip: <span class="oe-save" data-status="...">. Clicking it on a conflict or read-only state reopens the choice.
// opts.save: the facade's save (names an untitled document first); opts.auto(): whether autosave is on
export function saveChip(saver, opts = {}) {
  const saveBtn = (label = "Save") => h("button.oe-btn.oe-small", { type: "button", title: "Save", "data-keycmd": "save", onclick: () => (opts.save ? opts.save() : saver.flush()) }, label);
  const el = h("span.oe-save", { role: "status", "aria-live": "polite" });
  const render = (st) => {
    clear(el);
    el.dataset.status = st.status;
    const dot = h("span.oe-save-dot");
    switch (st.status) {
      case "saved":
        el.append(dot, h("span", st.message || `Saved${st.savedAt ? " " + ago(st.savedAt) : ""}`));
        el.title = `Saved, rev ${st.rev}`;
        break;
      case "untitled":
        el.append(dot, h("span", "Untitled"));
        el.title = "Not saved yet (Ctrl+S)";
        break;
      case "pending":
        if (opts.auto && opts.auto() && saver.name) { el.append(dot, h("span", "Unsaved edits…")); el.title = "Autosave is on"; break; }
        el.append(dot, h("span.oe-save-text", saver.name ? "Unsaved changes" : "Unsaved changes · untitled"), saveBtn(saver.name ? "Save" : "Save…"));
        el.title = "Not saved yet (Ctrl+S)";
        break;
      case "saving":
        el.append(dot, h("span", "Saving…"));
        el.title = "";
        break;
      case "error":
        el.append(dot, h("span.oe-save-text", st.message), h("button.oe-btn.oe-small", { type: "button", onclick: () => (saver.name ? saver.retry() : opts.save && opts.save()) }, "Retry"));
        el.title = "Edits kept in browser";
        break;
      case "conflict":
        el.append(dot, h("span.oe-save-text", "Not saved: changed in another tab"),
          h("button.oe-btn.oe-small", { type: "button", onclick: () => conflictDialog(saver) }, "Choose…"));
        el.title = st.message;
        break;
      case "readonly":
        el.append(dot, h("span.oe-save-text", "Read only: the game's files changed"),
          h("button.oe-btn.oe-small", { type: "button", onclick: () => readOnlyDialog(saver, st.message) }, "Choose…"));
        el.title = st.message;
        break;
    }
  };
  const off = saver.on(render);
  // (keep "2 min ago" fresh)
  const tick = setInterval(() => { if (saver.state.status === "saved") render(saver.state); }, 15000);
  el.dispose = () => { off(); clearInterval(tick); };
  return el;
}

export function conflictDialog(saver) {
  const n = saver.store.changes.length;
  const name = h("input.oe-input", { type: "text", value: `${saver.name} copy`, "aria-label": "Name of the copy", spellcheck: false });
  const err = h("div.oe-error");
  return dialog({
    title: "Saved elsewhere",
    body: [
      h("p", `${saver.name} was saved in another tab.`),
      h("div.oe-choice", h("b", "Keep mine"), h("span", "Saves yours as a new mod."), name, err),
      h("div.oe-choice", h("b", "Reload theirs"), h("span", `Sets your ${n} change${n === 1 ? "" : "s"} aside, not deleted.`)),
    ],
    buttons: [
      { label: "Not now", onclick: () => true },
      { label: "Reload theirs", onclick: async () => { try { await saver.reloadTheirs(); } catch (e) { err.textContent = e.message; return false; } } },
      { label: "Keep mine", primary: true, onclick: async () => {
        try { await saver.keepMineAsCopy(name.value.trim()); } catch (e) { err.textContent = e.message; return false; }
      } },
    ],
  });
}

export function readOnlyDialog(saver, reason) {
  return dialog({
    title: "Game files changed",
    body: [
      h("p", reason || "The game's layouts changed under this mod."),
      h("p", "Check your changes: they may have moved."),
    ],
    buttons: [
      { label: "Stay read only", onclick: () => true },
      { label: "Keep editing", primary: true, onclick: () => saver.acceptNewBase() },
    ],
  });
}

// Offer an emergency copy if there is one. Resolves to "restored" / "discarded" / "later" / null (none).
export function offerEmergency(saver) {
  const e = saver.emergency();
  if (!e) return Promise.resolve(null);
  return new Promise((resolve) => {
    // (the card's words, a design decision of 2026-11-17: "Unsaved Mod / The editor closed suddenly in your last session, and we stored an unsaved copy for
    // you. / (File Info) / Would you like to restore and load this file? / Decide Later, Discard (in red), Restore & Load")
    // (restyled 2026-11-18, a design decision: the words kept; a header with an icon, the file as the Continue card's
    // tile, what the copy holds as chips (it said "0 changes" for a copy of shaped ground or text only), Discard on its own at the left)
    const at = new Date(e.at);
    const svg = (d) => { const s = h("span.oe-rc-svg"); s.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${d}</svg>`; return s; };
    const head = h("div.oe-rc-head",
      h("span.oe-rc-ic", svg('<path d="M2.6 8a5.4 5.4 0 1 0 1.6-3.8"/><path d="M2.4 2.6v2.6H5"/><path d="M8 5.2V8l2 1.4"/>')),
      h("p.oe-rc-lead", "The editor closed suddenly in your last session, and we stored an unsaved copy for you."));
    const info = h("div.oe-recover-info",
      h("span.oe-rc-cube", svg('<path d="M8 1.8l5.7 3.2v6.1L8 14.2l-5.7-3.1V5z"/><path d="M2.3 5L8 8.1 13.7 5M8 8.1v6.1"/>')),
      h("span.oe-rc-file",
        h("span.oe-recover-name", saver.name || "Untitled"),
        h("span.oe-recover-meta", `Stored ${at.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}, ${at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`),
        h("span.oe-rc-chips", ...copyHolds(e.content).map((t) => h("span.oe-rc-chip", t)))));
    const d = dialog({
      title: "Unsaved Mod",
      body: [
        head,
        info,
        e.newerOnServer ? h("p.oe-warn.oe-rc-warn", "A newer version was saved since: restoring replaces it.") : null,
        h("p.oe-rc-q", "Would you like to restore and load this file?"),
      ],
      // (untitled: decide now; its next edit would write over the copy)
      sticky: !saver.name,
      buttons: [
        saver.name ? { label: "Decide Later", onclick: () => resolve("later") } : null,
        { label: "Discard", danger: true, onclick: () => { saver.discardEmergency(); resolve("discarded"); } },
        { label: "Restore & Load", primary: true, onclick: () => { saver.restoreEmergency(); resolve("restored"); } },
      ],
      onClose: () => resolve("later"),
    });
    if (d && d.el) d.el.classList.add("oe-recover");
  });
}
// What an emergency copy holds, as short chips: "3 changes", "Ground shaped", "2 lines of text"...; never empty
export function copyHolds(content) {
  let c = {};
  try { c = JSON.parse(content) || {}; } catch (x) { /* (unreadable: said as "Your edits") */ }
  const n = (v) => (Array.isArray(v) ? v.length : v && typeof v === "object" ? Object.keys(v).length : 0);
  const say = (k, one, many) => (k ? `${k} ${k === 1 ? one : many}` : null);
  const out = [
    say(n(c.changes), "change", "changes"),
    n(c.ground) ? "Ground shaped" : null,
    say(n(c.characters), "person", "people"),
    say(n(c.words), "line of text", "lines of text"),
    say(n(c.talkSteps), "talk step", "talk steps"),
    say(n(c.labels), "name", "names"),
    say(Object.values(c.storyNames || {}).reduce((k, m) => k + n(m), 0), "story name", "story names"),
    say(Object.values(c.rooms || {}).reduce((k, m) => k + n(m), 0), "room", "rooms"),      // (your rooms, changes.js newRoom)
    say(n(c.unlocked), "unlocked", "unlocked"),
  ].filter(Boolean);
  return out.length ? out : ["Your edits"];
}

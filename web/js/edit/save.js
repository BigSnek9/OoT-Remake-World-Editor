// Saving the mod to POST /api/mod, carrying the rev it was loaded at: when the user saves (flush), or about a second
// after the last change when autosave is on (`auto`, off in the editor unless the user switches it on). A Saver with
// no name is the untitled document: it keeps the emergency copy but cannot save until it is named (keepMineAsCopy).
// The user can always see the state; a failed save keeps everything in memory and in an emergency copy; a conflict
// (another tab or window saved first) stops autosaving until the user chooses. Pure logic plus localStorage: the UI
// (savebar.js) only shows `saver.state` and calls retry / reloadTheirs / keepMineAsCopy.
//
//   const saver = new Saver({ store, api, name, rev });
//   saver.state  // {status: "saved" | "untitled" | "pending" | "saving" | "error" | "conflict" | "readonly", message, rev,
//                //  savedAt, retryIn (ms, for "error"), theirRev (for "conflict")}
//   saver.on(fn) // fn(state) on every change of state
//   saver.flush() -> Promise: save now (also what Retry does)
//   saver.reloadTheirs() / saver.keepMineAsCopy(newName) / saver.emergency() / saver.restoreEmergency()
//
// Errors: a network failure or a 5xx retries by itself (2, 5, 10, 30 s, then every 30 s) and says so; a 4xx other
// than 409 waits for Retry (the document was refused: retrying the same thing would fail the same way).

export const UNTITLED = "(untitled)";
const KEY = (name) => `oot-editor:unsaved:${name || UNTITLED}`;
const BACKOFF = [2000, 5000, 10000, 30000];

function defaultStorage() {
  try { return window.localStorage; } catch (e) { return null; }
}

export class Saver {
  constructor({ store, api, name, rev, delay = 1000, storage, timers, auto = true } = {}) {
    this.store = store;
    this.api = api;
    this.name = name;
    this.rev = rev;
    this.delay = delay;
    this.auto = auto;
    this.storage = storage === undefined ? defaultStorage() : storage;
    this.timers = timers || { set: (f, ms) => setTimeout(f, ms), clear: (t) => clearTimeout(t) };
    this.listeners = new Set();
    this.timer = null;
    this.inFlight = null;
    this.failures = 0;
    this.stopped = false;     // (a conflict or read-only: no autosave until the user decides)
    this.rebaseNext = false;
    this.state = { status: name ? "saved" : "untitled", message: "", rev, savedAt: null };
    this.off = store.on("changes:updated", (e) => this._changed(e));
  }

  on(fn) { this.listeners.add(fn); fn(this.state); return () => this.listeners.delete(fn); }
  _set(st) {
    this.state = { rev: this.rev, ...st };
    for (const fn of this.listeners) { try { fn(this.state); } catch (e) { console.error(e); } }
  }
  get busy() { return !!this.inFlight; }
  // true while leaving the page would lose something the server hasn't confirmed
  get unsafe() { return this.store.dirty || !!this.inFlight; }

  dispose() {
    if (this.off) this.off();
    if (this.timer) this.timers.clear(this.timer);
    this.timer = null;
  }

  _changed(e) {
    if (e && (e.reason === "saved" || e.reason === "meta" || e.reason === "load")) return;
    this._writeEmergency();
    if (this.stopped) return;
    if (!this.store.dirty) {   // (undone back to what's saved: the server has it all, no copy is needed)
      this._clearEmergency();
      if (this.timer) { this.timers.clear(this.timer); this.timer = null; }
      if (!this.inFlight) { this.failures = 0; this._set({ status: this.name ? "saved" : "untitled", message: "", savedAt: this.state.savedAt }); }
      return;
    }
    if (this.state.status !== "error") this._set({ status: this.inFlight ? "saving" : "pending", message: "", savedAt: this.state.savedAt });
    if (this.auto && this.name) this._schedule(this.delay);   // (autosave off: the user saves)
  }

  // autosave on or off (per browser, the editor's setting); switching it on saves what is waiting
  setAuto(on) {
    this.auto = !!on;
    if (!this.auto && this.timer) { this.timers.clear(this.timer); this.timer = null; }
    if (this.auto && this.name && this.store.dirty && !this.stopped) this._schedule(this.delay);
  }

  _schedule(ms) {
    if (this.timer) this.timers.clear(this.timer);
    this.timer = this.timers.set(() => { this.timer = null; this.flush(); }, ms);
  }

  // Save now. Resolves to true when the server has everything that was in memory when it was called.
  async flush() {
    if (this.timer) { this.timers.clear(this.timer); this.timer = null; }
    if (this.state.status === "conflict" || this.state.status === "readonly") return false;
    if (!this.name) return !this.store.dirty;   // (untitled: it is saved by naming it, keepMineAsCopy)
    if (this.inFlight) { await this.inFlight.catch(() => {}); if (!this.store.dirty) return true; }
    if (!this.store.dirty && !this.rebaseNext) {
      if (this.state.status !== "saved") this._set({ status: "saved", message: "", savedAt: this.state.savedAt });
      return true;
    }
    const content = this.store.content();
    const doc = this.store.toJSON();
    this._set({ status: "saving", message: "", savedAt: this.state.savedAt });
    const body = { rev: this.rev, doc };
    if (this.rebaseNext) body.rebase = true;
    const p = this.api.post(`/api/mod?name=${encodeURIComponent(this.name)}`, body);
    this.inFlight = p;
    try {
      const r = await p;
      this.inFlight = null;
      this.failures = 0;
      this.rebaseNext = false;
      this.rev = r.rev;
      const meta = { version: 2, name: this.name };
      if (r.base !== undefined) meta.base = r.base;
      this.store.setMeta(meta);
      this.store.markSaved(content);
      this.lastProblems = r.problems || [];
      if (this.store.dirty) {   // (edits made while it was saving: go again when autosave is on)
        this._writeEmergency();
        this._set({ status: "pending", message: "", savedAt: r.savedAt });
        if (this.auto) this._schedule(this.delay);
      } else {
        this._clearEmergency();
        this._set({ status: "saved", message: "", savedAt: r.savedAt || new Date().toISOString() });
      }
      return !this.store.dirty;
    } catch (e) {
      this.inFlight = null;
      this._writeEmergency();
      if (e && e.status === 409 && e.code === "conflict") {
        this.stopped = true;
        const theirRev = e.body && e.body.rev;
        this._set({ status: "conflict", theirRev, savedAt: this.state.savedAt,
          message: "Saved in another tab." +
                   "" });
        return false;
      }
      const net = !e || !e.status || e.status >= 500;
      this.failures++;
      const why = !e || !e.status ? "the server did not answer" : (e.message || `error ${e.status}`);
      if (net && this.auto) {
        const wait = BACKOFF[Math.min(this.failures - 1, BACKOFF.length - 1)];
        this._schedule(wait);
        this._set({ status: "error", message: `Not saved: ${why}. Retry in ${Math.round(wait / 1000)} s.`, retryIn: wait,
          savedAt: this.state.savedAt });
      } else {
        this._set({ status: "error", message: `Not saved: ${why}.`, savedAt: this.state.savedAt });
      }
      return false;
    }
  }

  retry() { this.failures = 0; return this.flush(); }

  // ---- conflicts ---------------------------------------------------------------------------------------------------

  // Throw away the edits here and open what the other tab saved. The edits are kept in localStorage under a
  // "discarded" key, just in case.
  async reloadTheirs() {
    const r = await this.api.get(`/api/mod?name=${encodeURIComponent(this.name)}`);
    this._stash("discarded");
    this.store.load(r.doc);
    this.rev = r.rev;
    this.stopped = false;
    this._clearEmergency();
    this._set({ status: "saved", message: "", savedAt: r.savedAt });
    return r;
  }

  // Save the edits here as a new mod (their version stays as it is) and carry on editing the copy.
  async keepMineAsCopy(newName) {
    const made = await this.api.post("/api/mods", { name: newName });
    const name = (made && made.name) || newName;
    const rev = made && Number.isInteger(made.rev) ? made.rev : 0;
    const doc = this.store.toJSON();
    doc.name = name;
    delete doc.base;   // (recorded afresh by the server for the new mod)
    let r;
    try { r = await this.api.post(`/api/mod?name=${encodeURIComponent(name)}`, { rev, doc }); } catch (e) {
      // the new mod was made but the edits did not go in: carry on as that mod, so Save (Retry) writes into it
      this._clearEmergency();
      this.name = name;
      this.rev = rev;
      this.stopped = false;
      this.store.setMeta({ name, version: 2, base: undefined });
      this._writeEmergency();
      this._set({ status: "error", message: `${name} was made but not saved: ${(e && e.message) || e}.`, savedAt: null });
      throw e;
    }
    this._clearEmergency();
    this.name = name;
    this.rev = r.rev;
    this.store.setMeta({ name, version: 2, base: r.base });
    this.store.markSaved();
    this.stopped = false;
    this._set({ status: "saved", message: `Saved as ${name}.`, savedAt: r.savedAt });
    return name;
  }

  // ---- read-only (the game's files changed under the mod: base-changed) --------------------------------------------

  setReadOnly(reason) {
    this.stopped = true;
    this.store.readOnly = reason;
    this._set({ status: "readonly", message: reason, savedAt: this.state.savedAt });
  }
  // The user decided to keep editing against the game as it is now: the next save re-records `base`.
  acceptNewBase() {
    this.store.readOnly = null;
    this.stopped = false;
    this.rebaseNext = true;
    this._set({ status: "pending", message: "", savedAt: this.state.savedAt });
    return this.flush();
  }

  // ---- the emergency copy -----------------------------------------------------------------------------------------

  _writeEmergency() {
    if (!this.storage) return;
    try {
      if (!this.store.dirty) return;
      this.storage.setItem(KEY(this.name), JSON.stringify({ rev: this.rev, at: new Date().toISOString(), content: this.store.content() }));
    } catch (e) { /* (storage full or blocked: the in-memory copy and the visible state remain) */ }
  }
  _clearEmergency() {
    if (!this.storage) return;
    try { this.storage.removeItem(KEY(this.name)); } catch (e) { /* ignore */ }
  }
  _stash(tag) {
    if (!this.storage) return;
    try { this.storage.setItem(`${KEY(this.name)}:${tag}:${Date.now()}`, JSON.stringify({ rev: this.rev, content: this.store.content() })); } catch (e) { /* ignore */ }
  }

  // An emergency copy left by a page that closed before the server confirmed it, if it differs from what the
  // store holds now: {rev, at, content, newerOnServer: the mod was saved since that copy was made}. null if none.
  emergency() {
    if (!this.storage) return null;
    let e;
    try { e = JSON.parse(this.storage.getItem(KEY(this.name)) || "null"); } catch (x) { return null; }
    if (!e || typeof e.content !== "string") return null;
    if (e.content === this.store.content()) { this._clearEmergency(); return null; }
    return { ...e, newerOnServer: Number.isInteger(e.rev) && e.rev !== this.rev };
  }
  restoreEmergency() {
    const e = this.emergency();
    if (!e) return false;
    this.store.restoreContent(e.content);   // (where the session starts: Undo never goes back past it to the server's copy, changes.js)
    return true;
  }
  discardEmergency() { this._stash("dismissed"); this._clearEmergency(); }
}

// Warn before leaving while something isn't saved. Returns a function that removes the handler.
export function guardUnload(saver) {
  const h = (ev) => {
    if (!saver.unsafe) return;
    ev.preventDefault();
    ev.returnValue = "Some edits are not saved yet.";
    return ev.returnValue;
  };
  window.addEventListener("beforeunload", h);
  return () => window.removeEventListener("beforeunload", h);
}

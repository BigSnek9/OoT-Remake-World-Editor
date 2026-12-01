// Undo / redo for the change store: a stack of whole-document snapshots (the mod document is small: a few KB per
// hundred changes), one entry per user gesture. Unlimited within the session. Pure logic: no DOM, no three.js.
//
//   const h = new History();
//   h.record(beforeJSON, label)   // before a mutation that changed something: the document as it was (JSON string)
//   h.undo(currentJSON) -> JSON string to restore, or null      h.redo(currentJSON) -> same
//   h.begin(label) / h.end(currentJSON)   // a gesture: every record() between them is one step; a gesture that
//                                         // ends where it began leaves no step
//   h.canUndo, h.canRedo, h.entries() -> [{label, at}] (oldest first, for the History list)

export class History {
  constructor() {
    this.past = [];     // [{doc: JSON before the step, label, at}]
    this.future = [];
    this.depth = 0;     // open gestures (nested begin/end count as one)
    this.gestureRecorded = false;
    this.gestureLabel = "";
  }

  get canUndo() { return this.past.length > 0; }
  get canRedo() { return this.future.length > 0; }
  get inGesture() { return this.depth > 0; }

  begin(label = "") {
    if (this.depth++ === 0) { this.gestureRecorded = false; this.gestureLabel = label; }
  }

  end(current) {
    if (this.depth === 0) return;
    if (--this.depth > 0) return;
    const last = this.past[this.past.length - 1];
    if (this.gestureRecorded && last && current !== undefined && last.doc === current) this.past.pop();
    this.gestureRecorded = false;
  }

  record(before, label = "") {
    if (this.depth > 0) {
      if (this.gestureRecorded) return;      // (only the state before the whole gesture is kept)
      this.gestureRecorded = true;
      label = this.gestureLabel || label;
    }
    this.past.push({ doc: before, label, at: Date.now() });
    this.future = [];
  }

  undo(current) {
    const e = this.past.pop();
    if (!e) return null;
    this.future.push({ doc: current, label: e.label, at: Date.now() });
    return e.doc;
  }

  redo(current) {
    const e = this.future.pop();
    if (!e) return null;
    this.past.push({ doc: current, label: e.label, at: Date.now() });
    return e.doc;
  }

  clear() { this.past = []; this.future = []; this.depth = 0; this.gestureRecorded = false; }

  entries() { return this.past.map((e) => ({ label: e.label, at: e.at })); }
  redoEntries() { return this.future.map((e) => ({ label: e.label, at: e.at })).reverse(); }
}

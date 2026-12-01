// Round 2 (MAKER.md section 7): a sign's text, edited from its right-click menu. A game-style text box in a sign's own look
// (a wooden board), one box per page. The game's limits come from the server's GET /api/sign?type= (its
// msbt.SIGN_LIMITS: lines per page, pages, characters per line and in all) and are enforced while typing: a page takes
// no more lines than a sign shows, the text no more characters than the game's longest; long lines and many pages are
// warned about, as the build does. Stored as one string, pages split by a blank line (the server's msbt writer), through the
// editing tools' `editor.changes.signText(hash, text)` (the document's {"op": "text"} change, the server). Open with
// editor.maker.editText(hash) (the editing tools' right-click menu) or Properties > Text.
// UI_DESIGN.md B6: the box is a window (win.js, id "signtext"): it can be dragged off the sign being read, and it opens
// where it was left. Properties gets a "Text" tab for signs: the first lines of the text and Edit text.
import { el, on, objects, objName } from "../state.js";
import { api } from "../api.js";
import { editorRef } from "../editorref.js";
import { toast } from "../shell.js";
import { makeWindow } from "../win.js";

const info = new Map();   // type -> Promise of /api/sign's answer (null: not a sign / no route)
export function signInfo(type) {
  if (!info.has(type)) info.set(type, api.get(`/api/sign?type=${encodeURIComponent(type)}`).then((r) => (r && r.sign ? r : null), () => null));
  return info.get(type);
}

// the same checks as the server's msbt.sign_problems (errors refuse, warnings build)
export function pagesOf(text) {
  const t = String(text || "").replace(/\r\n?/g, "\n").replace(/^\n+|\n+$/g, "");
  if (!t) return [];
  return t.split(/\n[ \t]*\n+/).map((p) => p.replace(/^\n+|\n+$/g, "").split("\n").map((l) => l.replace(/\s+$/, ""))).filter((ls) => ls.some(Boolean));
}
export function signProblems(text, lim) {
  const out = [], P = (level, code, message) => out.push({ level, code, message });
  const pages = pagesOf(text);
  if (!pages.length) P("error", "sign.empty", "The sign is empty.");
  if (pages.length > lim.pages) P("warning", "sign.pages", `${pages.length} pages: at most ${lim.pages}.`);
  const total = pages.reduce((n, p) => n + p.reduce((m, l) => m + l.length, 0), 0);
  if (total > lim.chars) P("error", "sign.long", `${total} characters: at most ${lim.chars}.`);
  pages.forEach((p, i) => {
    if (p.length > lim.lines) P("error", "sign.lines", `Page ${i + 1}: at most ${lim.lines} lines.`);
    p.forEach((l, j) => {
      if (l.length > lim.perLine) P("warning", "sign.wide", `Page ${i + 1}, line ${j + 1} may be too long.`);
      if (/[\x00-\x08\x0a-\x1f]/.test(l)) P("error", "sign.char", `Page ${i + 1}, line ${j + 1}: letter not allowed.`);
    });
  });
  return out;
}

// the text this document already gives the sign (its latest text change), else ""
function currentText(hash) {
  const ch = editorRef.changes;
  let found = "";
  const all = [];
  const walk = (x) => {
    if (Array.isArray(x)) { x.forEach(walk); return; }
    if (!x || typeof x !== "object") return;
    if (x.op) all.push(x);
    for (const v of Object.values(x)) if (v && typeof v === "object") walk(v);
  };
  try { if (ch && typeof ch.doc === "function") walk(ch.doc()); } catch (e) { /* (no document) */ }
  // (a piece added in this document is named "@<its add's id>" by later changes)
  const names = new Set([hash, ...all.filter((x) => x.op === "add" && x.hash === hash && x.id).map((x) => "@" + x.id)]);
  for (const x of all) if (x.op === "text" && names.has(x.hash) && typeof x.text === "string") found = x.text;
  return found;
}

let open = null;   // the open sign window
export function closeSignText() { if (open) { const w = open; open = null; w.close(); } }
// (a sign placed in this document was read in the game, tried in Zora's Domain; a changed game sign is not tried yet)
const untestedSign = (hash) => !!(editorRef.objects && editorRef.objects.original(hash));

export async function editText(hash) {
  const a = objects.get(hash);
  if (!a) return false;
  const si = await signInfo(a.type);
  if (!si) { toast("This object has no text.", "info"); return false; }
  closeSignText();
  // (the server's msbt.SIGN_LIMITS when a field is missing from the answer: an older server)
  const lim = { lines: 3, pages: 6, perLine: 50, chars: 600, ...(si.limits || {}) };
  const talk = typeof lim.talk === "string" ? lim.talk : null;   // (a piece that speaks its words, the Business Scrub: oot/scrubtalk.py)
  const ch = editorRef.changes;
  const canSave = !!(ch && typeof ch.signText === "function" && ch.readOnly !== true);
  let pages = pagesOf(currentText(hash)).map((p) => p.join("\n"));
  if (!pages.length) pages = [""];
  let at = 0;

  const w = makeWindow({ id: "signtext", title: objName(a), sub: talk ? "His own words" : "Sign text", width: 560, cls: "signwin" + (talk ? " talkwin" : ""),
    onClose: () => { if (open === w) open = null; } });
  const box = w.el;
  if (untestedSign(hash)) {   // (the experimental flask, MAKER 30 B2; no mark: it works)
    const m = el("span", "z-mark");
    m.dataset.tip = "Experimental";
    m.setAttribute("aria-label", m.dataset.tip);
    w.actions.append(m);
  }
  const board = el("div", "signboard");
  const area = el("textarea", "signtext");
  area.spellcheck = false;
  area.rows = lim.lines;
  area.setAttribute("aria-label", "Text of this page");
  const tabs = el("div", "signpages");
  const meter = el("div", "signmeter");
  const probs = el("div", "signprobs");
  board.append(area);
  const cancel = el("button", "z-btn quiet", "Cancel");
  const ok = el("button", "z-btn primary signok", "Done");
  ok.dataset.tip = "Done (Ctrl+Enter)";
  cancel.type = ok.type = "button";
  w.foot.append(probs, el("span", "z-grow"), cancel, ok);
  const inner = el("div", "signin");
  if (talk) inner.append(el("div", "signnote talknote", talk));
  inner.append(board, tabs, meter);
  if (!canSave) inner.append(el("div", "signnote", "This text can't be saved yet."));
  w.body.replaceChildren(inner);

  const text = () => pages.map((p) => p.replace(/\n+$/, "")).filter((p, i, all) => p.trim() || all.length === 1).join("\n\n");
  const total = () => pages.reduce((n, p) => n + p.replace(/\n/g, "").length, 0);
  function paintTabs() {
    tabs.replaceChildren();
    pages.forEach((_, i) => {
      const b = el("button", "signpage" + (i === at ? " on" : ""), String(i + 1));
      b.title = `Page ${i + 1}`;
      b.onclick = () => { at = i; paint(); area.focus(); };
      tabs.append(b);
    });
    const add = el("button", "signpage add", "+ Page");
    add.disabled = pages.length >= lim.pages;
    add.title = add.disabled ? `${lim.pages} pages at most` : "Add a page";
    add.onclick = () => { pages.splice(at + 1, 0, ""); at++; paint(); area.focus(); };
    tabs.append(add);
    if (pages.length > 1) {
      const del = el("button", "signpage del", "Remove page");
      del.onclick = () => { pages.splice(at, 1); at = Math.max(0, at - 1); paint(); area.focus(); };
      tabs.append(del);
    }
  }
  function paint() {
    if (area.value !== pages[at]) area.value = pages[at];
    paintTabs();
    const lines = pages[at].split("\n");
    meter.textContent = `Page ${at + 1} of ${pages.length} · ${lines.length}/${lim.lines} lines · ${total()}/${lim.chars} letters`;
    const wide = lines.some((l) => l.length > lim.perLine);
    area.classList.toggle("wide", wide);
    const pr = signProblems(text(), lim).filter((p) => p.code !== "sign.empty" || total() > 0 || pages.length > 1);
    probs.replaceChildren(...pr.slice(0, 2).map((p) => el("span", p.level === "error" ? "perr" : "pwarn", p.message)));
    ok.disabled = !canSave || signProblems(text(), lim).some((p) => p.level === "error");
  }
  // (the limits while typing: no line past the page's last, no character past the sign's total, no control characters)
  area.addEventListener("beforeinput", (e) => {
    const t = e.inputType;
    if (t === "insertLineBreak" || t === "insertParagraph") {
      if (area.value.split("\n").length >= lim.lines) { e.preventDefault(); if (pages.length < lim.pages && area.selectionStart === area.value.length) { pages.splice(at + 1, 0, ""); at++; paint(); } }
      return;
    }
    if (t.startsWith("insert") && e.data) {
      const room = lim.chars - total() + (area.selectionEnd - area.selectionStart);
      if (room <= 0) { e.preventDefault(); return; }
    }
  });
  area.addEventListener("input", () => {
    let v = area.value.replace(/[\x00-\x08\x0b-\x1f]/g, "");
    let ls = v.split("\n");
    if (ls.length > lim.lines) ls = ls.slice(0, lim.lines);   // (a paste with more lines: the rest is cut)
    v = ls.join("\n");
    const others = total() - pages[at].replace(/\n/g, "").length, room = lim.chars - others;
    if (v.replace(/\n/g, "").length > room) { let n = 0; v = [...v].filter((c) => (c === "\n" ? true : ++n <= room)).join(""); }
    if (v !== area.value) { const p = area.selectionStart; area.value = v; area.selectionStart = area.selectionEnd = Math.min(p, v.length); }
    pages[at] = v;
    paint();
  });
  const close = () => { closeSignText(); };
  cancel.onclick = close;
  box.addEventListener("keydown", (e) => {
    e.stopPropagation();   // (typing never reaches the view's keys)
    if (e.key === "Escape") { e.preventDefault(); close(); }
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !ok.disabled) { e.preventDefault(); ok.click(); }
    if (e.key === "PageDown" || (e.key === "Tab" && !e.shiftKey && document.activeElement === area && at < pages.length - 1)) { e.preventDefault(); at = Math.min(pages.length - 1, at + 1); paint(); }
    if (e.key === "PageUp") { e.preventDefault(); at = Math.max(0, at - 1); paint(); }
  });
  ok.onclick = () => {
    const t = text();
    try { ch.signText(hash, t); } catch (err) { console.warn("maker: sign text", err); toast("Couldn't save the text.", "warn"); return; }
    toast(talk ? "Saved. Catch him to hear it." : "Saved. Press Play to read it.", "info", { ms: 3000 });
    close();
    const p = editorRef.changes && editorRef.changes.properties;
    if (p && typeof p.rerender === "function") p.rerender();   // (Properties > Text shows the new lines)
  };
  open = w;
  w.open();
  paint();
  area.focus();
  return true;
}

// ---------- Properties > Text (UI_DESIGN.md 2.4, B6): the first lines and Edit text ----------
const known = new Map();   // type -> true (a sign) | false; filled from /api/sign as pieces are shown
const talks = new Set();   // the types among them that speak their words (a Business Scrub)
let textHost = null;   // the Properties it was added to (the editing tools make a new one when their store attaches again)
function addTextSection() {
  const props = editorRef.changes && editorRef.changes.properties;
  if (!props || props === textHost || typeof props.addSection !== "function") return;
  textHost = props;
  props.addSection({
    id: "text", label: "Text", order: 15,
    when: (a) => {
      if (!a || !a.type) return false;
      if (!known.has(a.type)) {
        known.set(a.type, false);
        signInfo(a.type).then((si) => { if (si) { known.set(a.type, true); if (si.limits && si.limits.talk) talks.add(a.type); props.rerender(); } });
      }
      return known.get(a.type) === true;
    },
    untested: (a) => (untestedSign(a.hash) ? [{ what: "Its text", why: "Untested" }] : []),
    render: (host, a, ctx) => {
      const pages = pagesOf(currentText(a.hash));
      const talk = talks.has(a.type);
      const box = el("div", "signsec" + (talk ? " talksec" : ""));
      if (pages.length) {
        const first = el("div", "signsec-board");
        for (const l of pages[0].slice(0, 3)) first.append(el("div", null, l || "\u00a0"));
        box.append(first, el("div", "z-field-sub", pages.length === 1 ? "1 page" : `${pages.length} pages`));
      } else box.append(el("div", "z-field-sub", talk ? "Uses the game's lines." : "Uses the game's text."));
      const b = el("button", "z-btn", talk ? "Edit his words" : "Edit text");
      b.type = "button";
      b.disabled = !!(ctx && ctx.readOnly);
      b.onclick = () => editText(a.hash);
      box.append(b);
      host.append(box);
    },
  });
}
export function initSignText() {
  // (the editing tools install Properties after their store attaches: asked again when a piece is selected, the step before P)
  on("changes:attached", addTextSection);
  on("selection:changed", addTextSection);
  addTextSection();
}

// The experimental count by Play (MAKER.md 30, B3): "⚗ 2 experimental" left of Play while this level holds pieces
// or settings not yet seen working in the game. Hover lists them, a piece a line with its options ("Keese: Behaviour,
// Speed"); a click opens the same list as a menu, and a piece of this area there selects it.
// What counts: in the open area, each piece the level adds or changes (its own settings, a trigger), with the editing tools'
// Properties' own list (`editor.changes.properties.untestedOf([hash])`: the kit piece, marked rows, every tab's
// `untested`); without Properties, the kit's `proven`. In other areas, the pieces the level adds there whose kit piece
// is not proven (their options are only known once that area is open). Nothing is a guess: it is what the kit and
// Properties already mark with the flask.
//   initExperimental() once (maker/index.js); experimental() → [{hash?, set, piece, name, items: [what]}] (piece: the kit
//   piece's id, else the type; B4's "Did it work?" reads it)
import { $, el, S, on, objects, objName } from "../state.js";
import { maker } from "./api.js";
import { editorRef } from "../editorref.js";
import { openMenu, menuHead, menuItem } from "../ui.js";
import { select } from "../shell.js";

let btn = null, list = [], timer = 0, unhook = null;
export const experimental = () => list.slice();

const kitPieceOf = (type) => {
  const kit = maker.kit;
  if (!kit || !type) return null;
  return kit.pieces.find((p) => p.type === type) || kit.pieces.find((p) => ((maker.skinOption(p) || {}).values || []).some((v) => v && v.type === type)) || null;
};
const nameOf = (a) => { const p = kitPieceOf(a.type); return p ? p.name : objName(a); };
const pieceOf = (type) => { const p = kitPieceOf(type); return p ? p.id : type; };

function collect() {
  const ch = editorRef.changes;
  const out = [];
  if (!ch) return out;
  const props = ch.properties && typeof ch.properties.untestedOf === "function" ? ch.properties : null;
  const original = (h) => { try { return editorRef.objects && editorRef.objects.original(h); } catch (e) { return null; } };
  const has = (fn, h) => { try { const v = typeof ch[fn] === "function" ? ch[fn](h) : null; return v && (typeof v !== "object" || Object.keys(v).length); } catch (e) { return false; } };
  // the open area: what the level adds or changes here
  for (const a of objects.all()) {
    const added = !original(a.hash);
    if (!added && !has("tuneOf", a.hash) && !has("triggerOf", a.hash)) continue;
    let items = [];
    // (what the level uses: the piece if it adds it, the settings it set; not every untried setting a piece offers:
    // a test level, played and working, said "5 experimental" for Damage, Drops, Colour...)
    if (props) { try { items = props.untestedOf([a.hash], { used: true }).map((u) => u.what).filter(Boolean); } catch (e) { items = []; } }
    else if (added) { const p = kitPieceOf(a.type); if (p && p.proven !== "game") items = ["the object"]; }
    if (!items.length) continue;
    const name = nameOf(a);
    out.push({ hash: a.hash, set: S.set, piece: pieceOf(a.type), name, items: [...new Set(items.map((w) => (w === name ? "the object" : w)))] });
  }
  // other areas: the pieces added there (the kit says whether each is proven)
  let doc = null;
  try { doc = typeof ch.doc === "function" ? ch.doc() : null; } catch (e) { doc = null; }
  for (const c of (doc && doc.changes) || []) {
    // (a change's set is "Area/Set", e.g. "HyruleField/HyruleField_Child"; the open area's own adds are counted above)
    if (c.op !== "add" || c.set === S.set || String(c.set || "").split("/").pop() === S.set || (c.hash && objects.get(c.hash))) continue;
    const p = kitPieceOf(c.type);
    if (p && p.proven !== "game") out.push({ hash: null, set: c.set, piece: p.id, name: p.name, items: ["the object"] });
  }
  return out;
}

const friendlySet = (s) => String(s || "").split("/")[0].replace(/_(Child|Adult)$/, "").replace(/([a-z])([A-Z])/g, "$1 $2");
const lineOf = (x) => `${x.name}${x.hash ? "" : ` (${friendlySet(x.set)})`}: ${x.items.join(", ")}`;

function paint() {
  timer = 0;
  if (!btn) return;
  list = maker.active ? collect() : [];
  const n = list.length;
  btn.hidden = !n || !maker.active;
  if (!n) return;
  btn.querySelector(".xn").textContent = `${n} experimental`;
  const shownLines = list.slice(0, 12).map(lineOf);
  if (list.length > 12) shownLines.push(`and ${list.length - 12} more`);
  btn.dataset.tip = `Untested\n${shownLines.join("\n")}`;
  btn.setAttribute("aria-label", `${n} experimental`);
}
const later = () => { if (!timer) timer = setTimeout(paint, 250); };

function openList() {
  openMenu(btn, (box) => {
    box.append(menuHead(`${list.length} experimental`));
    for (const x of list) {
      const b = menuItem(lineOf(x), () => { if (x.hash && objects.get(x.hash)) select([x.hash]); });
      b.disabled = !(x.hash && objects.get(x.hash));
      b.classList.add("xrow");
      box.append(b);
    }
    box.append(el("div", "mnote", "These are not yet tried in the game."));
  }, { alignRight: true, width: 360 });
}

export function initExperimental() {
  const play = $("playbtn");
  if (!play || btn) return;
  btn = el("button", "z-btn quiet sm xcount");
  btn.type = "button";
  btn.hidden = true;
  btn.dataset.tiplist = "1";
  btn.append(el("span", "z-mark"), el("span", "xn"));
  btn.onclick = openList;
  play.before(btn);
  const hook = () => {
    if (unhook) { try { unhook(); } catch (e) { /* */ } unhook = null; }
    const ch = editorRef.changes;
    if (ch && typeof ch.on === "function") { const off = ch.on("changes:updated", later); unhook = typeof off === "function" ? off : null; }
    later();
  };
  on("changes:attached", hook);
  for (const ev of ["layout:loaded", "objects:changed", "object:changed", "maker:kit"]) on(ev, later);
  hook();
}

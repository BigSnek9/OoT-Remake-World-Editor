// "Tied to": how the game ties a piece to others, in words (a design decision, 2026-11-17: the game's own events and anchors shown, such as a
// Great Moblin's two spawn points, which could not be seen or edited before). A section of the piece panel, shown when there is
// something to say:
//   Other spot   a piece the game shows only while a flag is on (or off), and the same kind of piece shown the other way round: one enemy with
//                two spots, a door open or shut. "Other spot" sets that flag for the view only (editor.lens.setFlag: never the mod or a
//                save), selects the other one and frames it; "Reset" clears it.
//   Logic        the game's logic groups the piece is in (oot/ties.py: an exit's walk-in box is tied to its exit only this way), each with what
//                it does (marked when only read from its name) and its other pieces
//   Links        what each of its links is for ("Link walks out here", "Epona's spot"), and what links to it
// A row of a piece selects it; the mouse on a row shows that one line in the view.
import { h } from "./dom.js";
import { pieceName } from "./labels.js";
import { AGE_FLAG } from "./age.js";
import { helpMark } from "../tips.js";

const words = (s) => String(s || "").replace(/([a-z0-9])([A-Z])/g, "$1 $2").replace(/_/g, " ").trim();
const dist = (a, b) => Math.hypot(a.p[0] - b.p[0], a.p[1] - b.p[1], a.p[2] - b.p[2]);
const GUESS = "Worked out from the game's names, not checked in the game.";
// (headings are a word or two, what they mean is in a (?) card: a design decision, 2026-11-18)
const CARD = {
  flag: "Shown only while one of the game's flags is on (or off). Preview it here: the mod and the saves are not changed.",
  uses: "Objects this one points to: a spot its scene uses, the bars its switch opens.",
  usedBy: "Objects that point to this one.",
};

export function installGameTies(editor, changes, { properties = changes.properties || null } = {}) {
  const offs = [];
  const lens = () => editor.lens || null;
  const obj = (hash) => editor.objects.get(hash);
  const nameOf = (a) => pieceName(editor, changes, a);
  const flagOf = (a) => (a && a.cond && a.cond.flag && a.cond.flag !== AGE_FLAG ? a.cond : null);      // (Link's age has its own marker: age.js)
  // the same kind of piece shown the other way round on the same flag
  const twinsOf = (a) => {
    const c = flagOf(a);
    if (!c) return [];
    return editor.objects.all().filter((b) => b && b.hash !== a.hash && b.type === a.type && b.cond && b.cond.flag === c.flag && !!b.cond.not !== !!c.not);
  };
  const groupsOf = (a) => { const l = lens(); return l && l.groupsOf ? l.groupsOf(a.hash) : []; };
  const incoming = (a) => editor.objects.all().filter((b) => b && (b.links || []).some((l) => l.to === a.hash));
  const has = (a) => !!a && (!!flagOf(a) || groupsOf(a).length > 0 || (a.links || []).some((l) => obj(l.to)) || incoming(a).length > 0);

  const go = (b) => { editor.select([b.hash]); if (editor.frame) editor.frame(b.hash); };
  const hover = (b) => { try { editor.debug.S.linkHover = b ? b.hash : null; editor.scene.requestDraw(); } catch (e) { /* (no view) */ } };
  const pieceRow = (b, says, sure = true) => h("button.tie-row", { type: "button", "data-k": "tie-piece", "data-hash": b.hash, onclick: () => go(b),
      onmouseenter: () => hover(b), onmouseleave: () => hover(null), title: "Select it" },
    h("span.tie-says", says, sure ? null : helpMark(GUESS)), h("span.tie-who", nameOf(b)));

  function renderOtherSpot(host, a) {
    const c = flagOf(a), l = lens();
    if (!c) return;
    const flag = c.flag, on = l ? !!l.flagValue(flag) : false, setByHand = !!(l && l.isSet && l.isSet(flag));
    const box = h("div.tie-card", { "data-k": "tie-flag" },
      h("div.tie-flag", h("b", c.not ? "Hidden by flag" : "Shown by flag", helpMark(CARD.flag)), h("code", { title: flag }, words(flag))));
    const twins = twinsOf(a);
    for (const b of twins) {
      const m = Math.round(dist(a, b));
      box.append(h("p.tie-say", `Another spot is ${m} m away.`),
        h("button.z-btn.tie-go", { type: "button", "data-k": "tie-twin", onclick: () => { if (l) l.setFlag(flag, !b.cond.not); go(b); } }, "Other spot"));
    }
    if (!twins.length && l) box.append(h("button.z-btn.tie-go", { type: "button", "data-k": "tie-show", onclick: () => l.setFlag(flag, !on) }, on ? "Preview flag off" : "Preview flag on"));
    if (setByHand && l) box.append(h("div.tie-byhand", `Preview: flag ${on ? "on" : "off"}. `,
      h("button.z-link", { type: "button", "data-k": "tie-reset", onclick: () => l.setFlag(flag, null) }, "Reset")));
    host.append(box);
  }

  function renderGroups(host, a) {
    for (const g of groupsOf(a)) {
      const others = g.members.filter((m) => m.hash !== a.hash).map((m) => obj(m.hash)).filter(Boolean);
      // (its title, a word or two; what it does in its (?) card, with whether it is only read from a name)
      const card = h("div.tie-card", { "data-k": "tie-group", "data-logic": g.logic },
        h("div.tie-flag", h("b", g.title, helpMark(g.explain + (g.sure ? "" : " Worked out from its name, not checked in the game.")))));
      for (const b of others.slice(0, 12)) card.append(pieceRow(b, words(String((g.members.find((m) => m.hash === b.hash) || {}).slot || "").replace(/_[0-9a-f]{4}$/, "")) || "part"));
      if (others.length > 12) card.append(h("div.tie-more", `and ${others.length - 12} more`));
      host.append(card);
    }
  }

  function renderLinks(host, a) {
    const out = (a.links || []).map((l) => [l, obj(l.to)]).filter(([, b]) => b);
    const inc = incoming(a);
    if (!out.length && !inc.length) return;
    const card = h("div.tie-card", { "data-k": "tie-links" });
    if (out.length) card.append(h("div.tie-sub", "Uses", helpMark(CARD.uses)));
    for (const [l, b] of out.slice(0, 16)) card.append(pieceRow(b, l.says || words(l.name) || "Linked", !!l.sure));
    if (inc.length) card.append(h("div.tie-sub", "Used by", helpMark(CARD.usedBy)));
    for (const b of inc.slice(0, 16)) { const l = (b.links || []).find((x) => x.to === a.hash) || {}; card.append(pieceRow(b, l.says || words(l.name) || "Linked", !!l.sure)); }
    if (out.length > 16 || inc.length > 16) card.append(h("div.tie-more", `${out.length} it uses, ${inc.length} use it`));
    host.append(card);
  }

  function render(host, a) {
    host.append(h("h3.oe-props-h", "Tied to"));      // (a row selects its piece: its tip says so)
    renderOtherSpot(host, a);
    renderGroups(host, a);
    renderLinks(host, a);
  }
  if (properties) offs.push(properties.addSection({ id: "ties", label: "Tied to", order: 8, when: has, render }));
  if (editor.on) offs.push(editor.on("lens:changed", () => { if (properties && properties.rerender) properties.rerender(); }));
  return { twinsOf, has, dispose() { for (const o of offs) { try { o(); } catch (e) { /* ignore */ } } } };
}

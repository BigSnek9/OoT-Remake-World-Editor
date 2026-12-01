// The Maker's screen: the Toolbox (the server's kit) docked on the left, the drag and click hand-off to the placer (the editing
// tools, through editor.maker), the viewer's own simple placing while no placer is attached, Teleport and Play.
import { $, el, S, on } from "../state.js";
import { maker } from "./api.js";
import { thumb, thumbAt, spinner } from "./thumbs.js";
import { openPieceData } from "./piecedata.js";
import { sendMenu } from "./kitmenu.js";
import * as K from "./kits.js";
import { logicBoxOf } from "../logicbox.js";
import { openMenu, menuItem, openSubmenu, closeSubmenu } from "../ui.js";
import { play, playVanilla } from "../play.js";
import { openPlayOptions, paintCog } from "../playopts.js";
import { initRunner, toggleRunner } from "../runner.js";
import { initFx } from "./fx.js";
import { initToolbar } from "./toolbar.js";
import { initCamTools } from "./camtools.js";
import { TAB_ICONS } from "../tabs.js";
import { initSignText } from "./signtext.js";
import { initExperimental } from "./experimental.js";
import { initFeedback } from "./feedback.js";
import { initStatus } from "./status.js";
import { used, needsWords, isFav } from "./pieces.js";
import { initToolbox, TOOLBOX_NAME } from "./toolbox.js";
import * as keymap from "../keymap.js";
import { bindActions } from "../camera.js";

let editor = null;
const ROLE_OF = { Treasure: "interactive", Props: "interactive", Doors: "interactive", Enemies: "characters", People: "characters",
  Rooms: "scenery", Paths: "scenery", Nature: "scenery" };
let toolbox = null;
const typingIn = (t) => t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));

export function initMaker(ed) {
  editor = ed;
  maker._setThumb(thumb, spinner);
  toolbox = initToolbox(ed, { tileOf: (p) => tile(p), onOpen: paintToolboxBtn });
  // (a click in the 3D view, on a piece or not: the keys are the editor's again; its own press handlers stop the browser doing it, preventDefault)
  { const cv = $("canvas"); if (cv) cv.addEventListener("pointerdown", unfocusTyping, true); }
  maker.toolbox = toolbox;   // (tests, and the editing tools' own: editor.maker.toolbox)
  railButton();
  initFx();
  initToolbar();
  initCamTools();
  initStatus(ed);   // (the status bar's line: what the mouse and keys do now)
  initSignText();   // (Properties > Text for signs, once the editing tools' Properties is there)
  initExperimental();
  initFeedback();
  // (the editing tools' action layer drives the camera, and its "cancel" (Esc) ends a Toolbox drag first: it takes Esc before any
  // key listener of ours)
  let cancelOn = null, cancelOff = null;
  const camActions = () => {
    const ch = editor.changes;
    if (!ch || !ch.input) return;
    bindActions(ch.input);
    if (cancelOn === ch.input) return;
    if (cancelOff) cancelOff();
    cancelOn = ch.input;
    cancelOff = ch.input.on("cancel", () => {
      if (!drag) return false;
      endDrag(null, true); stopOwnPick(); maker.done();
      return true;
    }, { priority: 50 });
  };
  camActions();
  on("maker:placer", camActions);
  $("playbtn").onclick = () => play($("playbtn"));
  // PLAY'S COG (a design decision, 2026-11-18): Play's options (Launch into map, its load zone, age and save file),
  // then Play and Play Vanilla (the game without your mod). ../playopts.js
  if ($("playmore")) {
    paintCog($("playmore"));
    $("playmore").onclick = () => openPlayOptions($("playmore"), { play: () => play($("playbtn")), vanilla: () => playVanilla($("playbtn")) });
  }
  $("gamebtn").onclick = () => toggleRunner($("gamebtn"));
  initRunner($("gamebtn"));
  on("maker:held", () => { markHeld(); if (!maker.held && drag && drag.moved) endDrag(null, true); });   // (a hold ended by anyone, e.g. the editing tools' Esc, ends the drag)
  on("maker:placer", () => paintKit());
  addEventListener("keydown", (e) => {
    if (e.key === "Escape" && (drag || (maker.held && ownPick))) { e.preventDefault(); e.stopPropagation(); endDrag(null, true); stopOwnPick(); maker.done(); }
    // (Tab opens and closes the Toolbox, 1 to 9 pick its tabs while it is open, F over a tile stars it, typing while it
    // has focus goes to its search)
    const inSearch = toolbox && toolbox.ui && e.target === toolbox.ui.input;
    // (Show / hide Pieces: Tab by default, the user's key: ../keymap.js)
    if (keymap.match(e, ["togglePieces"]) && (inSearch || !typingIn(e.target))) { e.preventDefault(); e.stopPropagation(); if (!e.repeat) { keymap.did("togglePieces"); toggleToolbox(); } return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (typingIn(e.target)) return;
    const d = /^Digit([1-9])$/.exec(e.code);
    if (d && !e.repeat && toolbox && toolbox.tabKey(Number(d[1]))) { e.preventDefault(); e.stopPropagation(); return; }
    const k = toolbox ? toolbox.key(e) : false;
    if (k === true) { e.preventDefault(); e.stopPropagation(); }
    else if (k === "typed") e.stopPropagation();   // (the letter goes on into the search box)
  }, true);
  on("maker:placed", (e) => { if (e && e.piece && used(e.piece) && toolbox && toolbox.isOpen) toolbox.refresh(); });
  on("maker:skin", () => paintKit());   // (MAKER.md 25: a tile shows the skin chosen last)
  // (an area switch ends a drag and click-to-place, and puts every fade back)
  const reset = () => { if (drag) endDrag(null, true); stopOwnPick(); heal(); };
  on("layout:loaded", reset);
  paintKit();
  maker.loadKit().then(() => paintKit(), (e) => paintKit(e));
}

// ---------- the kit into the Toolbox ----------
function paintKit(err) {
  const kit = maker.kit;
  toolbox.setKit(kit, err || null);
  if (kit) askCoverage(kit);
  if (toolbox.wantsOpen && !toolbox.isOpen) toolbox.open();
  else if (toolbox.isOpen) toolbox.refresh({ rebuild: true });
  paintToolboxBtn();
}

// how much of each kit piece's real size its decoded shapes cover (the viewer's route); below 0.75: "≈ partly drawn"
const coverage = new Map();
// (a tile's picture is asked for when its rows first come near the view, not when it is made: the Game Scene tab holds thousands (a design
// decision, 2026-11-17). tile() leaves t.picture(px); the Pieces list calls it with the size its view shows (toolbox.js fill), and not in Big tiles, which draws
// no models. A small view gets a small copy (thumbs.js thumbAt); a bigger view later asks again and the same picture is swapped for a bigger one)
let coverAsked = null;
function askCoverage(kit) {
  if (coverAsked === kit) return;
  coverAsked = kit;
  // (each skin's own type too: MAKER.md 25)
  // (not the Game Scene's thousands, nor the Full Rooms: the server reads every model it is asked about)
  const types = kit.pieces.filter((p) => !p.scene && !p.fullRoom).flatMap((p) => [p.type, ...((maker.skinOption(p) || {}).values || []).map((v) => v && v.type).filter(Boolean)]);
  editor.api.post("/api/coverage", { types: [...new Set(types)] })
    .then((c) => { for (const [t, v] of Object.entries(c || {})) coverage.set(t, v); toolbox.refresh({ rebuild: true }); }).catch(() => {});
}

// ---------- the Toolbox (toolbox.js): docked on the left ----------
// Tab and the rail's button open and close it. A drag out of it never covers the view (it is beside it).
function toggleToolbox(open = !toolbox.isOpen) {
  if (open) toolbox.open(); else toolbox.close();
  paintToolboxBtn();
  if (open && toolbox.ui) toolbox.ui.input.focus({ preventScroll: true });
}
let railBtn = null;
function railButton() {
  const rail = $("railleft");
  if (!rail || railBtn) return;
  railBtn = el("button", "railbtn");
  railBtn.type = "button";
  railBtn.id = "toolboxbtn";
  railBtn.innerHTML = TAB_ICONS.toolboxbtn;      // (its tab's icon, tabs.js: one per part of the tool)
  railBtn.setAttribute("aria-label", TOOLBOX_NAME);
  railBtn.dataset.tip = TOOLBOX_NAME;      // (its keys: data-keycmd, tabs.js)
  railBtn.onclick = () => toggleToolbox();
  rail.append(railBtn);
}
function paintToolboxBtn() {
  if (!railBtn || !toolbox) return;
  railBtn.classList.toggle("on", toolbox.isOpen);
  railBtn.setAttribute("aria-expanded", String(toolbox.isOpen));
}
function toolboxAway() {
  if (!toolbox || !toolbox.isOpen || toolbox.isAway) return;
  toolbox.away(true);
  if (drag) drag.toolboxAway = true;
}

function tile(p) {
  const t = el("div", "tile");
  t.dataset.id = p.id;
  t.tabIndex = 0;
  t.setAttribute("role", "button");
  // (the hover tip: its friendly name over its one-line hint (the kit's words, MAKER.md 13); each mark is a tiny corner
  // badge on the picture with its own one-line tip)
  const marks = maker.marksOf(p);
  // (the name over its one line, then what it needs and what its marks say, a short line each: the marks themselves are small and quiet, TILE_MARKS)
  t.dataset.tip = [p.hint ? `${p.name}: ${p.hint}` : p.name, needsWords(p), ...marks.filter((m) => m.note).map((m) => m.note)].filter(Boolean).join("\n");
  if (marks.some((m) => m.cls === "dark")) t.classList.add("darkin");
  if (marks.some((m) => m.cls === "group")) t.classList.add("grouped");      // (a group of pieces: its mark by the name in the list, style.css)
  if (marks.some((m) => m.cls === "solid")) t.classList.add("unsolid");      // (not solid all over: the same)
  t.setAttribute("aria-description", `${marks.map((m) => m.text).join(". ")}. Drag it into the world, or click it and then double-click where it goes.`);
  const pic = el("div", "pic");
  const ty = maker.typeOf(p) || p.type;   // (MAKER.md 25: the skin chosen last, else the piece's own type)
  const skin = maker.skinOf(p);
  if (skin && skin.value && skin.value.label) t.dataset.tip = t.dataset.tip.replace(/^[^:\n]*/, (n) => `${n} (${skin.value.label})`);
  t.dataset.f = "tile-" + p.id;
  // (a fire enemy's card burns (MAKER.md 16): its flame is a game effect the model does not hold, so the card shows it)
  if (/_Fire(_|$)/.test(ty)) t.classList.add("fiery");
  const ph = el("i", "ph");
  ph.style.background = `var(--${ROLE_OF[p.category] || "scenery"})`;
  pic.append(ph);
  t.append(pic);
  const badges = el("span", "tbadges");
  // (only the marks worth a glance on the tile: dark indoors, a quirk, a boss away from its room. The rest, not solid among them, are a line of the tip)
  for (const m of marks) { if (!TILE_MARKS.has(m.cls)) continue; const b = el("span", "tb " + m.cls); b.innerHTML = BADGE[m.cls] || ""; b.dataset.tip = m.text; badges.append(b); }
  // (a Logic Box has no model: its tile is its see-through box in the colour the 3D view draws it, logicbox.js)
  const lb = logicBoxOf(p);
  if (lb) { t.classList.add("logicbox"); pic.replaceChildren(boxPicture(lb), badges); }
  else {
    let have = 0, img = null;
    t.picture = (px) => {
      if (px <= have || t.classList.contains("approx")) return;
      have = px;
      thumbAt(p.picture || ty, px).then((url) => {      // (a tile made in the Studio: its own picture, taken there; oot/capture.py)
        if (px !== have) return;            // (a bigger one was asked for since)
        // (the soft mark stays under the picture: Big tiles hides the picture and shows the mark again, style.css .tbx-big:not(.tbx-models))
        if (!url) { if (!img) { t.classList.add("approx"); pic.insertBefore(el("span", "approxmark", "≈"), badges); t.dataset.tip += "\nNo picture yet."; } return; }
        if (img) { img.src = url; return; }
        img = el("img"); img.alt = ""; img.draggable = false; img.decoding = "async"; img.src = url; pic.insertBefore(img, badges);
        t.classList.add("has-pic");
    const cover = coverage.get(ty);   // (from POST /api/coverage, asked once per kit)
    if (cover !== undefined && cover < 0.75) {   // (only partly drawn: say so on the tile, rule 7)
      t.classList.add("partly");
      const pm = el("span", "partlymark");
      pm.append(el("b", null, "≈"));
      pm.dataset.tip = "Partly drawn";
      pic.append(pm);
    }
      });
    };
  }
  pic.append(badges);
  const nm = el("div", "nm", p.name);
  t.append(nm);
  t.onpointerdown = (e) => startPress(e, asPlaced(p), t);
  t.oncontextmenu = (e) => { e.preventDefault(); keepMenu(t, p); };
  t.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(asPlaced(p)); } };
  return t;
}

// a Logic Box's picture: its box in three-quarter view, faces see-through and edges solid in its own colour, shaped as it is placed (a Trigger Box Link-sized,
// a Link Spot tall and narrow with the arrow he faces along, a wall wide and thin)
// (every Logic Box a cube of adult Link's height, logicbox.js BOX_M: the same cube on every tile, each in its own colour)
const BOX_SHAPE = {};
function boxPicture(lb) {
  const [w, hgt, d] = BOX_SHAPE[lb.id] || [40, 40, 40];
  const cx = 50, by = 82, dx = d * 0.62, dy = d * 0.36;      // (the depth goes up and to the right)
  const x0 = cx - (w + dx) / 2, x1 = x0 + w, y0 = by, y1 = by - hgt;
  const P = (pts) => pts.map((q) => q.join(",")).join(" ");
  const front = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], side = [[x1, y0], [x1 + dx, y0 - dy], [x1 + dx, y1 - dy], [x1, y1]], top = [[x0, y1], [x1, y1], [x1 + dx, y1 - dy], [x0 + dx, y1 - dy]];
  const back = `<path d="M${x0 + dx},${y0 - dy} L${x1 + dx},${y0 - dy} M${x0 + dx},${y0 - dy} L${x0 + dx},${y1 - dy} M${x0},${y0} L${x0 + dx},${y0 - dy}" stroke-dasharray="3 3" opacity=".55"/>`;
  const arrow = lb.id === "link_spot" ? `<path d="M${cx - 4},${by + 6} l12,-4 l-3,7 z" fill="${lb.color}" stroke="none"/>` : "";
  const svgEl = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svgEl.setAttribute("viewBox", "0 0 100 100");
  svgEl.setAttribute("class", "lbox");
  svgEl.innerHTML = `<g fill="${lb.color}" stroke="${lb.color}" stroke-width="2" stroke-linejoin="round">${back}` +
    `<polygon points="${P(side)}" fill-opacity=".28"/><polygon points="${P(top)}" fill-opacity=".4"/><polygon points="${P(front)}" fill-opacity=".2"/>${arrow}</g>`;
  return svgEl;
}

// MAKER.md 25: the piece the placer gets is the chosen skin's (its `type` that skin's game actor, `chosen` the option's
// key and value, the kit's own type in `pieceType`), so what is placed and drawn is that skin. Same id: everything that
// looks the piece up by id is unchanged.
function asPlaced(p) {
  const s = maker.skinOf(p);
  if (!s || !s.value || !s.value.type || s.value.type === p.type) return p;
  return Object.freeze({ ...p, type: s.value.type, pieceType: p.type, chosen: { [s.option.key]: s.value.value } });
}

// right-click a Toolbox tile: Favourite (this browser). (v1.0: "Keep with the main pieces" went: with no Experimental
// section left to keep a piece out of, it changed nothing you could see.)
function keepMenu(t, p) {
  const f = isFav(p.id);
  openMenu(t, (box) => {
    const fl = el("span", "mkeep");
    fl.innerHTML = BADGE.kept;
    fl.append(f ? "Remove from favourites" : "Add to favourites");
    const fi = menuItem(fl, () => toolbox.fav(p.id), { right: "F" });
    box.append(fi);
    // (to another section, or one of your own: maker/kitmenu.js: a design decision, 2026-11-18)
    // (it opens beside this menu, on the mouse over it or a click: a design decision, 2026-11-18)
    if (maker.kit) {
      let hoverT = 0;
      const send = menuItem("Send to", () => openSend(true), { keepOpen: true, right: "›", cls: "has-sub" });
      send.setAttribute("aria-haspopup", "menu");
      const openSend = (focus) => { clearTimeout(hoverT); openSubmenu(send, (sb) => sendMenu(sb, p, maker.kit, { fav: (id) => toolbox.fav(id), isFav, focus }), { cls: "kit-menu", width: 250 }); };
      send.addEventListener("mouseenter", () => { clearTimeout(hoverT); hoverT = setTimeout(() => openSend(false), 90); });
      send.addEventListener("keydown", (e) => { if (e.key === "ArrowRight") { e.preventDefault(); openSend(true); } });
      box.addEventListener("mouseover", (e) => { const r = e.target.closest && e.target.closest(".mi"); if (r && r !== send) { clearTimeout(hoverT); hoverT = setTimeout(closeSubmenu, 160); } });
      box.append(send);
    }
    const here = toolbox && toolbox.state.tab;
    if (K.isMine(here) && K.kitHas(here, p.id)) box.append(menuItem(`Take out of ${K.sectionName(here)}`, () => K.removeFrom(p, here)));
    // (the model on its own, with its animations: modelview.js)
    if (p.type && p.type !== "Area" && editor.ui && editor.ui.viewModel) box.append(menuItem("View model", () => editor.ui.viewModel(p.type, p.name)));
    // (what the game says about it, a window of its own: maker/piecedata.js: a design decision, 2026-11-17)
    box.append(menuItem("Data", () => { const img = t.querySelector(".pic img"); openPieceData(p, { type: maker.typeOf(p) || p.type, picture: img ? img.src : null }); }));
    fi.focus();
  }, { width: 220, focus: false });
}
// the marks' corner badges (16 x 16 icons, stroked), and the ones a tile shows
const TILE_MARKS = new Set(["dark", "solid", "group", "quirk", "untried", "untested"]);
const BADGE = {
  kept: '<svg viewBox="0 0 16 16"><path d="M8 1.9l1.85 3.85 4.2.55-3.07 2.9.78 4.17L8 11.35l-3.76 2.02.78-4.17L1.95 6.3l4.2-.55z"/></svg>',
  proven: '<svg viewBox="0 0 16 16"><path d="M3.8 8.4l2.6 2.6 5.8-6"/></svg>',
  untested: '<svg viewBox="0 0 16 16"><path d="M6.2 2.5h3.6M7 2.5v4.2L3.6 12.6a.8.8 0 0 0 .7 1.2h7.4a.8.8 0 0 0 .7-1.2L9 6.7V2.5"/></svg>',
  solid: '<svg viewBox="0 0 16 16"><rect x="3" y="3" width="10" height="10" rx="1.5" stroke-dasharray="2.2 1.8"/></svg>',      // (a dashed box: not solid all over, oot/collision.py)
  quirk: '<svg viewBox="0 0 16 16"><path d="M8 2.6l5.6 10H2.4z"/><path d="M8 6.6v3.1M8 11.4v.2"/></svg>',
  untried: '<svg viewBox="0 0 16 16"><path d="M6.2 2.5h3.6M7 2.5v4.2L3.6 12.6a.8.8 0 0 0 .7 1.2h7.4a.8.8 0 0 0 .7-1.2L9 6.7V2.5"/></svg>',
  dark: '<svg viewBox="0 0 16 16"><path d="M12.6 9.7A5.2 5.2 0 0 1 6.3 3.4a5.2 5.2 0 1 0 6.3 6.3z"/></svg>',      // (a crescent moon: dark indoors, oot/lit.py)
  group: '<svg viewBox="0 0 16 16"><rect x="2.5" y="5.5" width="8" height="8" rx="1.2"/><path d="M5.5 5.5V3.7c0-.7.5-1.2 1.2-1.2h5.6c.7 0 1.2.5 1.2 1.2v5.6c0 .7-.5 1.2-1.2 1.2h-1.8"/></svg>',      // (two squares, one behind the other: a group of pieces, api.js marksOf)
};

function markHeld() {
  if (toolbox) toolbox.markHeld();
}

// ---------- fades that must always come back ----------
// The Toolbox steps aside only while a piece is being dragged. It comes back on every end of a drag
// (drop, cancel, a lost pointer-up, window blur, the tab hidden, an area or mode switch, Esc), and a check once a second
// while anything is faded puts back whatever no drag explains (a reported bug: the UI sometimes stayed invisible).
let healT = 0;
function setDimmed(on) {
  if (on && !healT) healT = setInterval(heal, 1000);
}
export function heal() {
  if (drag) return false;
  let fixed = false;
  for (const g of document.querySelectorAll(".dragghost")) { g.remove(); fixed = true; }
  if (toolbox && toolbox.isAway) { toolbox.away(false); fixed = true; }
  clearInterval(healT); healT = 0;
  return fixed;
}

// ---------- drag and click ----------
// A drag listens on the window, not on the pressed tile: the Toolbox's tiles can be made again during a drag (the
// coverage answer, a skin chosen), and a removed tile gets no pointer-up. Every exit runs endDrag, which removes
// every listener it added.
let drag = null;   // {p, t, ghost, x0, y0, moved, id, off}
// THE KEYS BACK TO THE EDITOR ONCE A PIECE IS TAKEN (a design decision, 2026-11-18: W A S D typed into the search instead of flying): a press on a piece, or in the 3D view, lets go of a text box,
// the Pieces search with it, so the next key flies the camera. (A search typed again still works: typing over the Pieces list goes back into it.)
const TYPING = "input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=button]):not([type=color]), textarea, select, [contenteditable]:not([contenteditable=false])";
function unfocusTyping() {
  const a = document.activeElement;
  if (a && a !== document.body && a.matches && a.matches(TYPING)) a.blur();
}
function startPress(e, p, t) {
  if (e.button !== 0) return;
  e.preventDefault();
  unfocusTyping();
  if (drag) endDrag(null, true);   // (one that never ended)
  try { t.setPointerCapture(e.pointerId); } catch (x) { /* (a synthetic pointer) */ }
  const d = drag = { p, t, x0: e.clientX, y0: e.clientY, moved: false, id: e.pointerId, ghost: null };
  const mine = (ev) => ev.pointerId === d.id && drag === d;
  const move = (ev) => {
    if (!mine(ev)) return;
    if (ev.buttons === 0) { endDrag(null, true); return; }   // (the button came up where no pointer-up reached us)
    moveDrag(ev);
  };
  const up = (ev) => { if (mine(ev)) endDrag(ev, false); };
  const cancel = (ev) => { if (mine(ev)) endDrag(null, true); };
  const away = () => { if (drag === d) endDrag(null, true); };
  const hidden = () => { if (document.hidden) away(); };
  addEventListener("pointermove", move, true);
  addEventListener("pointerup", up, true);
  addEventListener("pointercancel", cancel, true);
  addEventListener("blur", away);
  document.addEventListener("visibilitychange", hidden);
  d.off = () => {
    removeEventListener("pointermove", move, true);
    removeEventListener("pointerup", up, true);
    removeEventListener("pointercancel", cancel, true);
    removeEventListener("blur", away);
    document.removeEventListener("visibilitychange", hidden);
  };
}
function evOf(e) {
  const r = editor.scene.three.canvas.getBoundingClientRect();
  // (the Toolbox stepped aside while dragging is not counted: it went away to show the world)
  const at = document.elementFromPoint(e.clientX, e.clientY);
  // (or a space of its own that takes pieces: the Studio's, edit/studio.js; its placer is attached while it shows)
  const inView = (e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom
    && at === editor.scene.three.canvas) || !!(at && at.dataset && at.dataset.placeView);
  return { x: e.clientX, y: e.clientY, inView, alt: keymap.holding("hNoSnap", e), shift: e.shiftKey };   // (alt: no snap, the No Snap hold (Ctrl) held)
}
function moveDrag(e) {
  if (!drag) return;
  if (!drag.moved) {
    if (Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 6) return;
    stopOwnPick();
    if (maker.held && maker.held !== drag.p) maker.cancel();   // (before `moved`: this hold ending is not the drag's)
    drag.moved = true;
    toolboxAway();   // (once a drag starts, the menu goes so the view can be seen)
    setDimmed(true);
    maker._hold(drag.p);
    const g = el("div", "dragghost");
    const img = drag.t.querySelector(".pic img");
    if (img) g.append(img.cloneNode());
    else g.append(el("span", null, drag.p.name));
    document.body.append(g);
    drag.ghost = g;
  }
  const ev = evOf(e);
  drag.ghost.style.left = e.clientX + "px";
  drag.ghost.style.top = e.clientY + "px";
  drag.ghost.classList.toggle("over", ev.inView);
  const pl = maker.placer;
  if (pl && pl.drag) { try { pl.drag(drag.p, ev); } catch (x) { console.error(x); } }
}
function endDrag(e, cancelled) {
  const d = drag;
  if (!d) return;
  drag = null;
  d.off();
  try { if (d.t.hasPointerCapture && d.t.hasPointerCapture(d.id)) d.t.releasePointerCapture(d.id); } catch (x) { /* (gone) */ }
  if (d.ghost) d.ghost.remove();
  setDimmed(false);
  if (!d.moved) { if (!cancelled) pick(d.p); return; }
  const ev = e ? evOf(e) : null;   // (read before the Toolbox comes back: a drop where it was lands in the world)
  if (toolbox && toolbox.isAway) toolbox.away(false);
  const pl = maker.placer;
  if (!cancelled && ev && ev.inView) {
    if (pl) { if (pl.drop) { try { pl.drop(d.p, ev); } catch (x) { console.error(x); } } }
    else placeAt(d.p, ev);
  } else if (pl && pl.cancel) { try { pl.cancel(d.p); } catch (x) { console.error(x); } }
  maker.done();
}
// a click on a tile: click-to-place (the same tile again puts it back)
function pick(p) {
  used(p);   // (its "Recent" time and one more use)
  // (the Toolbox stays open; the keys go back to the camera: nothing in it keeps the focus, its search neither, 2026-11-18)
  const f = document.activeElement;
  if (toolbox && toolbox.el && f && toolbox.el.contains(f)) f.blur();
  if (maker.held && maker.held.id === p.id) { maker.cancel(); stopOwnPick(); return; }
  if (maker.held) { maker.cancel(); stopOwnPick(); }
  maker._hold(p);
  const pl = maker.placer;
  if (pl) { if (pl.pick) { try { pl.pick(p); } catch (x) { console.error(x); } } return; }
  startOwnPick(p);
}

// ---------- the viewer's own placing (while no placer is attached) ----------
let ownPick = null;   // {p, off}
function startOwnPick(p) {
  stopOwnPick();
  const canvas = editor.scene.three.canvas;
  editor.setMode("maker-place");
  const down = (e) => {
    if (e.button !== 0) return;
    e.preventDefault(); e.stopPropagation();
    placeAt(p, { x: e.clientX, y: e.clientY, shift: e.shiftKey, alt: keymap.holding("hNoSnap", e) });   // (it stays picked: MAKER 32 item 14)
  };
  canvas.addEventListener("pointerdown", down, true);
  ownPick = { p, off: () => canvas.removeEventListener("pointerdown", down, true) };
  editor.ui.toast(`Click to place the ${p.name}.`, "info", { ms: 3000 });
}
function stopOwnPick() {
  if (!ownPick) return;
  ownPick.off();
  ownPick = null;
  if (S.mode === "maker-place") editor.setMode("view");
}
function placeAt(p, ev) {
  const ch = editor.changes;
  if (!ch || typeof ch.add !== "function") { editor.ui.toast("The editing tools did not load.", "warn"); return null; }
  const g = editor.scene.groundAt(ev.x, ev.y);
  if (!g) { editor.ui.toast("Drop the object on the ground.", "info"); return null; }
  const s = maker.settings, pt = g.point.slice();
  if (s.gridSnap && !ev.alt) { pt[0] = Math.round(pt[0] / s.gridStep) * s.gridStep; pt[2] = Math.round(pt[2] / s.gridStep) * s.gridStep; }
  let hash = null;
  try { hash = p.character && ch.addCharacter ? ch.addCharacter({ base: p.type, name: p.name, p: pt }) : ch.add({ type: p.type, p: pt, r: [0, 0, 0], dynamic: { ...p.dynamic } }); }
  catch (e) { console.warn("maker: place", p.id, e); editor.ui.toast(`The ${p.name} can't go there.`, "warn"); return null; }
  if (hash) { editor.scene.ensureModels([p.type]).catch(() => {}); maker.placed(p, hash); }
  return hash;
}

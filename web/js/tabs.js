// THE TOP BAR'S TABS: one look for all of them (a design decision, 2026-11-17).
// Each page still makes its own tab (maker/index.js Objects (the Toolbox), edit/studio.js Object Studio, edit/ground.js Ground, edit/words.js Dialogue,
// edit/story.js Logic, edit/brain.js Brain, edit/models.js Models); this gives each its icon and its place (GROUPS), whenever it is made. Their colours
// are in style.css (.railbtn svg by id). The 3D view has no tab (2026-11-23): it shows while no page covers it.
import { $, el, typing } from "./state.js";
import * as keymap from "./keymap.js";
import { tabOpened } from "./tour.js";

const svg = (body) => `<svg viewBox="0 0 16 16" aria-hidden="true">${body}</svg>`;
export const TAB_ICONS = {
  // (a block in 3D: the level itself)
  editorbtn: svg('<path d="M8 1.8l5.7 3.2v6.1L8 14.2l-5.7-3.1V5z"/><path d="M2.3 5L8 8.1 13.7 5M8 8.1v6.1"/>'),
  // (Pieces: three blocks stacked, the things you place)
  toolboxbtn: svg('<rect x="1.8" y="8.4" width="5.6" height="5.6" rx="1"/><rect x="8.6" y="8.4" width="5.6" height="5.6" rx="1"/><rect x="5.2" y="2" width="5.6" height="5.6" rx="1"/>'),
  // (two speech bubbles: people talking)
  wordsbtn: svg('<path d="M2.9 2.6h7a1 1 0 0 1 1 1v4.3a1 1 0 0 1-1 1H6.2L3.9 10.7V8.9h-1a1 1 0 0 1-1-1V3.6a1 1 0 0 1 1-1z"/><path d="M12.6 5.6h.5a1 1 0 0 1 1 1v4.3a1 1 0 0 1-1 1h-.9v1.8l-2.3-1.8H7.5a1 1 0 0 1-1-1v-.4"/>'),
  // (blocks joined by wires: when this, then that)
  graphbtn: svg('<rect x="1.6" y="2.2" width="4.6" height="3.6" rx="1"/><rect x="1.6" y="10.2" width="4.6" height="3.6" rx="1"/><rect x="9.8" y="6.2" width="4.6" height="3.6" rx="1"/><path d="M6.2 4h1.6a.8.8 0 0 1 .8.8v6.4a.8.8 0 0 1-.8.8H6.2M8.6 8h1.2"/>'),
  // (hills on the ground line: the land you shape)
  groundbtn: svg('<path d="M1.5 12.2l3.7-5.4 2.6 3.3 2-2.5 4.7 4.6z"/><path d="M1.5 14.4h13"/><circle cx="11.6" cy="3.9" r="1.3"/>'),
  // (a brain: how an enemy thinks)
  // (a person on a turntable: the Models page, edit/models.js; its own drawing moved here so every Model button draws the same)
  modelsbtn: svg('<path d="M8 1.8a2.1 2.1 0 1 0 0 4.2 2.1 2.1 0 0 0 0-4.2zM4.6 11.6c.2-2.6 1.6-4.3 3.4-4.3s3.2 1.7 3.4 4.3M2.6 11.2c-.9.6-1.1 1.2-.4 1.8 1.2 1 3.4 1.5 5.8 1.5s4.6-.5 5.8-1.5c.7-.6.5-1.2-.4-1.8M12.4 14.1l1.4-.9-.6-1.5"/>'),
  // (two blocks set together: the Studio, edit/studio.js, where tiles are lined up into one)
  studiobtn: svg('<rect x="1.6" y="7.4" width="6.4" height="6.4" rx=".7"/><rect x="8" y="2.2" width="6.4" height="6.4" rx=".7"/><path d="M8 9.6v1.6M6.4 7.4h1.6"/>'),
  brainbtn: svg('<path d="M7.4 2.9a2.2 2.2 0 0 0-3.9.8 2.2 2.2 0 0 0-1.6 3.2 2.4 2.4 0 0 0 .6 3.7 2.2 2.2 0 0 0 2.6 2.4 1.9 1.9 0 0 0 2.3.8z"/><path d="M8.6 2.9a2.2 2.2 0 0 1 3.9.8 2.2 2.2 0 0 1 1.6 3.2 2.4 2.4 0 0 1-.6 3.7 2.2 2.2 0 0 1-2.6 2.4 1.9 1.9 0 0 1-2.3.8z"/><path d="M4.6 6.4c.8 0 1.4.5 1.4 1.3M11.4 6.4c-.8 0-1.4.5-1.4 1.3M5.2 10.4h1.4M10.8 10.4H9.4"/>'),
};
// a tab's icon as an element (class "wi", the editor's stroked icons), for a button that leads to that part of the tool: one icon per part, the
// tab's (a design decision, 2026-11-18). Parsed once, then cloned
const parsedIcons = new Map();
export function tabIcon(id, cls = "wi") {
  let s = parsedIcons.get(id);
  if (!s) { const t = document.createElement("template"); t.innerHTML = TAB_ICONS[id] || ""; s = t.content.firstElementChild; if (!s) return null; parsedIcons.set(id, s); }
  const c = s.cloneNode(true);
  c.setAttribute("class", cls);
  return c;
}
const NO_TIP = new Set(["brainbtn"]);      // (a design decision: no tooltip on the Brain tab)
const PAGES = ["wordsbtn", "graphbtn", "brainbtn", "modelsbtn", "studiobtn"];      // (the pages that cover the 3D view; Logic again since 2026-11-28, logicpage.js)
// THE TABS' ORDER AND GROUPS (a design decision, 2026-11-23). Each page makes its own tab whenever it is installed; arrange() puts them
// in this order with a thin line between groups (only between groups that have a tab here). A tab not listed goes after, in the order it came.
const GROUPS = [["toolboxbtn", "studiobtn", "groundbtn"], ["wordsbtn", "graphbtn", "brainbtn"], ["modelsbtn"]];
const RANK = new Map(GROUPS.flatMap((g, i) => g.map((id, j) => [id, [i, j]])));

// each tab's hotkeys, for its tooltip (tips.js reads data-keycmd: the user's keys, live)
const KEYCMD = { toolboxbtn: "togglePieces goPieces", wordsbtn: "goWords", graphbtn: "goLogic", groundbtn: "goGround", brainbtn: "goBrain" };
function skin(btn) {
  if (btn && KEYCMD[btn.id] && btn.dataset.keycmd !== KEYCMD[btn.id]) btn.dataset.keycmd = KEYCMD[btn.id];
  if (!btn || !btn.id || btn.dataset.skin === "1" || !TAB_ICONS[btn.id]) return;
  const label = btn.querySelector(".tablbl");
  btn.innerHTML = TAB_ICONS[btn.id];
  if (label) btn.append(label);
  btn.dataset.skin = "1";
  if (NO_TIP.has(btn.id)) { delete btn.dataset.tip; btn.removeAttribute("title"); }
}
// THE 3D VIEW IS THE DEFAULT (a design decision, 2026-11-23): no tab of its own; it shows whenever no page covers it. Its key
// (goEditor, "3D view") closes the page that does.
const pageOpen = () => PAGES.some((id) => { const b = $(id); return !!b && b.classList.contains("on"); });
export function toView() { for (const id of PAGES) { const b = $(id); if (b && b.classList.contains("on")) b.click(); } paintPaged(); return !pageOpen(); }
function paintPaged() {
  const page = pageOpen();
  // (the status bar's 3D-view controls (Hidden Boxes & Wires, Gizmo, Rooms, Shaders, Camera) hidden while a page covers the view, style.css #statusbar.paged:
  // a design decision, 2026-11-18: the 3D view's controls do not apply to a page such as the Models page, so they hide. The hint line follows the page, maker/status.js)
  const sb = $("statusbar");
  if (sb && sb.classList.contains("paged") !== page) sb.classList.toggle("paged", page);
}
// the tabs in GROUPS order, a divider between groups. Moves nothing when they already stand right (the observer below calls it on every change,
// and a move is itself a change): one pass over a dozen buttons
function arrange(rail) {
  const tabs = [...rail.children].filter((n) => n.classList.contains("railbtn"));
  const pos = (b, i) => RANK.get(b.id) || [GROUPS.length, i];
  const want = tabs.map((b, i) => [b, pos(b, i)]).sort((x, y) => x[1][0] - y[1][0] || x[1][1] - y[1][1]);
  const kids = [];
  let g = null;
  for (const [b, [gi]] of want) {
    if (!b.hidden) {      // (a hidden tab starts no group: no line next to nothing, never two lines together)
      if (g !== null && gi !== g) kids.push(`div${gi}`);
      g = gi;
    }
    kids.push(b);
  }
  // (the dividers are kept, one per group that starts after another; reused, not made again each pass)
  const divs = new Map([...rail.querySelectorAll(":scope > .raildiv")].map((d) => [d.dataset.g, d]));
  const nodes = kids.map((k) => {
    if (typeof k !== "string") return k;
    let d = divs.get(k);
    if (!d) { d = el("span", "raildiv"); d.dataset.g = k; d.setAttribute("aria-hidden", "true"); }
    divs.delete(k);
    return d;
  });
  for (const d of divs.values()) d.remove();
  const now = [...rail.children];
  if (now.length === nodes.length && now.every((n, i) => n === nodes[i])) return;
  rail.append(...nodes);
}
export function initTabs() {
  const rail = $("railleft");
  if (!rail) return;
  // (a tab turned on: its part's tour the first time, tour.js tabOpened)
  const wasOn = new Set();
  const all = () => {
    for (const b of rail.querySelectorAll(".railbtn")) {
      skin(b);
      const on = b.classList.contains("on");
      if (on && !wasOn.has(b.id)) { wasOn.add(b.id); tabOpened(b.id); } else if (!on) wasOn.delete(b.id);
    }
    arrange(rail);
    paintPaged();
  };
  // (the pages make their tabs when they are installed, and repaint them: their icons and places follow, and the status bar follows their "on")
  new MutationObserver(all).observe(rail, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "hidden"] });
  all();
  // THE TAB HOTKEYS (a design decision, 2026-11-17): Alt+1 to Alt+6 by default, 3D view to Brain;
  // the Keybinds window changes them. A press goes to that tab (a tab already open stays open).
  addEventListener("keydown", (e) => {
    if (typing()) return;
    const c = keymap.match(e, GO);
    if (!c) return;
    e.preventDefault();
    if (e.repeat) return;
    keymap.did(c);
    goTab(c);
  });
}
const GO = keymap.COMMANDS.filter((c) => c.tab || c.view).map((c) => c.id);
// to the tab of command id ("goLogic"); true when it is there now
export function goTab(id) {
  const c = keymap.command(id);
  if (c && c.view) return toView();
  const b = c && c.tab ? $(c.tab) : null;
  if (!b || b.hidden || b.disabled || !b.isConnected) return false;
  if (!b.classList.contains("on")) b.click();
  paintPaged();
  return b.classList.contains("on");
}

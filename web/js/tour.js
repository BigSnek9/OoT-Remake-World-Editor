// THE TOUR (a design decision, 2026-11-17): a first start offers it (a small card on the start page: Show me around / No thanks); Options > Tours has it again.
// Six stops, each a soft spotlight on a part of the screen with a line or two beside it. Next / Back / Skip, or the keys: Enter or Right for next,
// Left for back, Esc to stop. Nothing on the page is pressed while it runs (a see-through cover takes the clicks). Seen once (either answer) it is
// not offered again (this browser: maker.tour).
// EACH PART ITS OWN TOUR (a design decision, 2026-11-18): Pieces, Dialogue, Logic, Ground, Brain and Models each have a few stops in tours/<part>.js (each written alongside that part), shown
// the first time its tab is opened (tabs.js tells tabOpened) and again from Options > Tours. Seen per part (maker.tour.<part>). The editor's own is STOPS.
import { S, $, el, local } from "./state.js";
import * as keymap from "./keymap.js";
import { has as hasFeature } from "./features.js";

const KEY = "maker.tour";
const key = (id) => { try { return keymap.wordsOf(id) || ""; } catch (e) { return ""; } };
// a stop: what it lights (one element, or the span from the first to the last), its heading and words (made when shown: the user's keys, live)
const STOPS = [
  { at: ["#homestart"], title: "Load", text: () => "Carry on where you left off, or load a map. Your recent maps are listed underneath." },
  { at: ["#modbtn"], title: "Mod", text: () => "The mod you're working on. Click it to open another, or start a new one." },
  { at: ["#optbtn"], title: "Options", text: () => "Everything to do with mods: start a new one, save it, export it, or open one you made before. Keybinds and Tours live here too." },
  { at: ["#areabtn"], title: "Map", text: () => `The map you're editing. Click it to change map${key("changeMap") ? `, or press ${key("changeMap")}` : ""}.` },
  { at: ["#toolboxbtn", "#modelsbtn"], title: "Tabs", text: () => `Objects holds everything you can place${key("togglePieces") ? ` (${key("togglePieces")} shows or hides it)` : ""}, Object Studio lines objects up, and Ground shapes the land. Dialogue is what people say${hasFeature("brain") ? ", Logic is what happens when, and Brain is how enemies fight" : ", and Logic is what happens when"}. Close a tab to come back to your map.` },
  { at: ["#livebtn", "#playbtn"], title: "Play", text: () => `Build your map and play it in the game${key("play") ? ` (${key("play")})` : ""}. Save Manager edits your saves: items, hearts, flags and where Link starts.` },
  { at: ["#statusbar"], title: "Hint bar", text: () => `Shows what your mouse and keys do right now. Click an object in the 3D view to see its settings in Properties${key("properties") ? ` (${key("properties")})` : ""}.` },
];

// [part, name, its tab]: the Tours list in Options, in the top bar's order
// ("editor" is the tour of the whole screen: no tab of its own since 2026-11-23)
export const TOURS = [["editor", "Editor", null], ["pieces", "Objects", "toolboxbtn"], ["ground", "Ground", "groundbtn"], ["dialogue", "Dialogue", "wordsbtn"],
  ["logic", "Logic", "graphbtn"], ["brain", "Brain", "brainbtn"], ["models", "Models", "modelsbtn"]].filter(([id]) => id !== "brain" || hasFeature("brain"));      // (Brain: off for v1, features.js)
const keyOf = (id) => (id === "editor" ? KEY : `${KEY}.${id}`);
const stopsOf = new Map([["editor", Promise.resolve(STOPS)]]);      // (part -> its stops, each file fetched once, when first needed)
function loadStops(id) {
  if (!stopsOf.has(id)) stopsOf.set(id, import(`./tours/${id}.js`).then((m) => m.default || [], (e) => { console.warn("tour", id, e); return []; }));
  return stopsOf.get(id);
}
let cover = null, spot = null, card = null, step = 0, list = [], offer = null, keysWere = false, part = "editor";
export const tourOn = () => !!cover;
export const tourSeen = (id = "editor") => !!local.get(keyOf(id), null);
// a part's tab turned on (tabs.js): its tour, the first time only, once the part has drawn
const PART_OF = new Map(TOURS.filter((t) => t[0] !== "editor").map((t) => [t[2], t[0]]));
export function tabOpened(tabId) {
  const id = PART_OF.get(tabId);
  if (!id || tourSeen(id) || cover || offer) return;
  setTimeout(() => {
    const b = $(tabId);
    if (!b || !b.classList.contains("on") || cover || tourSeen(id)) return;      // (shut again before it drew: next time)
    const home = $("home");
    if (home && !home.hidden) return;      // (a panel kept open from last time, under the start page: when it is next opened on a map)
    if (!S.area) return;      // (no map yet: the start page is still coming (a first start reads the game for seconds) and offers the editor's tour)
    startTour(id);
  }, 550);
}
// Options > Tours: to that part's tab, then its tour (seen or not)
export function playTour(id) {
  const t = TOURS.find((x) => x[0] === id);
  if (!t) return;
  const b = $(t[2]);
  if (b && !b.disabled && !b.classList.contains("on")) b.click();
  setTimeout(() => startTour(id), b && b.classList.contains("on") ? 550 : 0);
}

// the first start: the offer, once
export function offerTour() {
  if (tourSeen() || offer || cover) return;
  offer = el("div", "tour-offer");
  offer.setAttribute("role", "dialog");
  offer.setAttribute("aria-label", "Tour");
  offer.append(el("div", "tour-t", "New here?"), el("div", "tour-x", "Take a quick tour of the editor. It only takes a minute."));
  const row = el("div", "tour-row");
  const no = el("button", "tour-b", "No thanks");
  no.type = "button";
  no.onclick = () => { local.set(KEY, "skipped"); closeOffer(); };
  const yes = el("button", "tour-b tour-go", "Show me around");
  yes.type = "button";
  yes.onclick = () => { closeOffer(); startTour(); };
  row.append(no, yes);
  offer.append(row);
  document.body.append(offer);
}
function closeOffer() { if (offer) { offer.remove(); offer = null; } }

export async function startTour(id = "editor") {
  if (typeof id !== "string") id = "editor";      // (a click handler's event)
  closeOffer();
  if (cover) return;
  const stops = await loadStops(id);
  if (cover) return;
  list = stops.filter(present);      // (on the page; one scrolled out of its panel is scrolled in when its turn comes, show)
  if (!list.length) return;
  part = id;
  step = 0;
  cover = el("div", "tour-cover");
  spot = el("div", "tour-spot");
  card = el("div", "tour-card");
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-live", "polite");
  document.body.append(cover, spot, card);
  keysWere = keymap.choosing;
  keymap.setChoosing(true);      // (the editor's keys rest while the tour runs: Tab, P, the tabs' keys ...)
  addEventListener("keydown", onKey, true);
  addEventListener("resize", place);
  show();
}
export function endTour(how = "done") {
  if (!cover) return;
  local.set(keyOf(part), how);
  removeEventListener("keydown", onKey, true);
  removeEventListener("resize", place);
  keymap.setChoosing(keysWere);
  for (const n of [cover, spot, card]) n.remove();
  cover = spot = card = null;
}

// the screen box of a stop (null when none of it is shown)
const present = (s) => s.at.some((q) => { const n = document.querySelector(q); return !!n && n.getClientRects().length > 0 && !n.closest("[hidden]"); });
// (each element's box cut to what can be seen: the window, and the panel it scrolls in; a long list lit only where it shows)
function seen(n) {
  const r = n.getBoundingClientRect();
  let t = Math.max(r.top, 0), l = Math.max(r.left, 0), b = Math.min(r.bottom, innerHeight), rt = Math.min(r.right, innerWidth);
  for (let p = n.parentElement; p && p !== document.body; p = p.parentElement) {
    const o = getComputedStyle(p).overflowY;
    if (o !== "auto" && o !== "scroll" && o !== "hidden") continue;
    const c = p.getBoundingClientRect();
    t = Math.max(t, c.top); l = Math.max(l, c.left); b = Math.min(b, c.bottom); rt = Math.min(rt, c.right);
    break;
  }
  return { left: l, top: t, right: rt, bottom: b };
}
function box(s) {
  const rs = s.at.map((q) => document.querySelector(q)).filter((n) => n && n.getClientRects().length && !n.closest("[hidden]")).map(seen).filter((r) => r.right > r.left && r.bottom > r.top);
  if (!rs.length) return null;
  const r = { left: Math.min(...rs.map((x) => x.left)), top: Math.min(...rs.map((x) => x.top)), right: Math.max(...rs.map((x) => x.right)), bottom: Math.max(...rs.map((x) => x.bottom)) };
  return r.right - r.left > 0 && r.bottom - r.top > 0 ? r : null;
}
function show() {
  const s = list[step];
  card.textContent = "";
  card.append(el("div", "tour-n", `${step + 1} of ${list.length}`), el("div", "tour-t", s.title), el("div", "tour-x", typeof s.text === "function" ? s.text() : s.text));
  const row = el("div", "tour-row");
  if (step < list.length - 1) {
    const skip = el("button", "tour-b tour-skip", "Skip");
    skip.type = "button";
    skip.onclick = () => endTour("skipped");
    row.append(skip);
  } else row.append(el("span", "tour-skip"));
  if (step > 0) { const back = el("button", "tour-b", "Back"); back.type = "button"; back.onclick = () => go(-1); row.append(back); }
  const next = el("button", "tour-b tour-go", step === list.length - 1 ? "Done" : "Next");
  next.type = "button";
  next.onclick = () => go(1);
  row.append(next);
  card.append(row);
  // (a stop low in a scrolled panel, on a short window: scrolled into view first, then lit; 2026-11-18, Brain's Plans stop)
  const first = s.at.map((q) => document.querySelector(q)).find((n) => n && n.getClientRects().length);
  if (first) first.scrollIntoView({ block: "nearest", inline: "nearest" });
  place();
  next.focus({ preventScroll: true });
}
function go(d) {
  const n = step + d;
  if (n >= list.length) { endTour("done"); return; }
  if (n < 0) return;
  step = n;
  show();
}
// the light round the stop, and the card beside it: under it when there is room, else over it; kept on the screen
function place() {
  if (!cover) return;
  const r = box(list[step]);
  if (!r) { go(1); return; }
  const pad = 6;
  Object.assign(spot.style, { left: `${r.left - pad}px`, top: `${r.top - pad}px`, width: `${r.right - r.left + pad * 2}px`, height: `${r.bottom - r.top + pad * 2}px` });
  const cw = card.offsetWidth, ch = card.offsetHeight, gap = 14, W = innerWidth, H = innerHeight;
  let top = r.bottom + pad + gap;
  if (top + ch > H - 8) top = r.top - pad - gap - ch;
  if (top < 8) top = Math.min(H - ch - 8, Math.max(8, r.top + 16));      // (a tall stop: over it, near its top)
  const left = Math.min(W - cw - 12, Math.max(12, (r.left + r.right) / 2 - cw / 2));
  Object.assign(card.style, { left: `${left}px`, top: `${top}px` });
}
function onKey(e) {
  if (!cover) return;
  if (e.key === "Escape") { endTour("skipped"); }
  else if (e.key === "ArrowRight" || (e.key === "Enter" && !(e.target && e.target.closest && e.target.closest(".tour-card button")))) go(1);
  else if (e.key === "ArrowLeft") go(-1);
  else if (e.key === "Tab" || e.key === "Enter" || e.key === " ") { e.stopPropagation(); return; }      // (the card's buttons take these; the editor does not)
  e.preventDefault();
  e.stopPropagation();
}
export const _test = { STOPS, get step() { return step; }, go };

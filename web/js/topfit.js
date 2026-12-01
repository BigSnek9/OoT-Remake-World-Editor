// THE TOP BAR FITS ITS WINDOW. The bar holds more than a small window has room for (the mod's and the map's names, six tabs, Load, the game, Save
// Manager, Play), and how much it needs depends on names only known at run time, so a media query can't decide it. This measures the bar and sets
// #top[data-fit] to the first level that fits (style.css "THE TOP BAR FITS ITS WINDOW"):
//   0 everything   1 the side words go (Options, Load, the game's name, Save Manager, Play's key)   2 the tabs' words go (their tips keep them)
//   3 "Mod" and "Map" go, their names stay   4 the names clip (the full name is each button's tip)   5 the Load meter goes too
// Until level 4 nothing in the bar shrinks, so nothing can slide under its neighbour (2026-12-01: at 1400 px the Mod and Map buttons were 17 px wide
// under the undo arrows and Play was cut off).
//
// COST: the widths each level needs are measured once (five layouts of the bar's ~60 elements, about 1 ms in all) and kept until the bar's content
// changes; a window resize then only compares numbers and writes the attribute when the level changes. Nothing runs per frame, and nothing waits
// for a frame either: a page in the background gets none, and the bar must be right the moment it shows.
export const LEVELS = 6;
const RIGID = LEVELS - 1;      // (levels 0 .. RIGID-1 are measured; the last one is what is left when none of them fits)

// the width the bar's content needs at each measured level: its last child's right edge with the bar squeezed to nothing (so each child stands at
// its smallest: its natural width, or at level 4 the name buttons' floor), plus the bar's own right padding
export function measure(bar) {
  const was = bar.dataset.fit, width = bar.style.width;
  const pad = parseFloat(getComputedStyle(bar).paddingRight) || 0;
  const need = [];
  bar.style.width = "0px";
  for (let i = 0; i < RIGID; i++) {
    bar.dataset.fit = String(i);
    let right = 0;
    const left = bar.getBoundingClientRect().left;
    for (let c = bar.lastElementChild; c; c = c.previousElementSibling) {      // (the last child that is shown)
      const r = c.getBoundingClientRect();
      if (r.width || r.height) { right = r.right - left; break; }
    }
    need.push(Math.ceil(right + pad));
  }
  bar.style.width = width;
  if (was === undefined) delete bar.dataset.fit; else bar.dataset.fit = was;
  return need;
}
// the first level whose need is within `width`; the level after them all when none is
export function levelFor(need, width) {
  const i = need.findIndex((n) => n <= width);
  return i < 0 ? need.length : i;
}

// a change inside the bar that can't change what it needs: the Load meter (a fixed width, and it counts on every edit) and a tab going on or off
const idle = (m) => {
  const t = m.target && m.target.nodeType === 1 ? m.target : m.target && m.target.parentElement;
  if (!t) return false;
  if (t.closest && t.closest("#loadmeter")) return true;
  return m.type === "attributes" && m.attributeName === "class" && t.classList.contains("railbtn");
};

// keeps `bar` fitted: on its width changing and on its content changing. → { refit(), resized(), measures, dispose() }
// (resized: what a change of the bar's width does, for the tests: a page in the background gets no resize calls. measures: how often it measured)
export function initTopFit(bar = document.getElementById("top")) {
  if (!bar) return { refit() {}, resized() {}, measures: 0, dispose() {} };
  let need = null, dead = false, measures = 0;
  const apply = () => {
    if (dead) return;
    const w = bar.clientWidth;
    if (!w) return;      // (not laid out: a hidden page keeps the level it had)
    if (!need) { need = measure(bar); measures += 1; }
    const lv = String(levelFor(need, w));
    if (bar.dataset.fit !== lv) bar.dataset.fit = lv;
  };
  const changed = () => { need = null; apply(); };
  // (the bar's own width changing: compare only. Its children changing size does not call this; the level changing never changes the bar's width)
  const ro = typeof ResizeObserver === "function" ? new ResizeObserver(apply) : null;
  if (ro) ro.observe(bar);
  // (its content changing: one measure for each batch of changes, before the next paint)
  const mo = new MutationObserver((ms) => { if (!ms.every(idle)) changed(); });
  mo.observe(bar, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["hidden", "class"] });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(changed, () => {});      // (the words' widths change when the font arrives)
  apply();
  return {
    refit() { need = null; apply(); },
    resized: apply,
    get measures() { return measures; },
    dispose() { dead = true; if (ro) ro.disconnect(); mo.disconnect(); },
  };
}

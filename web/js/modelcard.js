// The Model Viewer's loading card (a design decision, 2026-11-18). The area loader's card (loader.js, #loader in style.css) in small, for one model:
// a row a part (Model, Pictures, Animations, Game shaders) with its own bar and count, the whole as a percentage, and the seconds it has
// taken, counted while it works and left standing when it is ready. It sits in the viewer's bottom-left corner and fades away by itself.
// Its look is its own few rules (written once into the page), so the area loader's are not touched; the numbers are the loader's own
// (the card's size, corner radius, bar heights and colours), so the two read as one thing.
//   makeLoadCard(host) -> { begin(title), part(key, state, text?, share?), end(text?), dispose() }
//     state: "wait" | "busy" | "done" | "none" (not part of this load) | "fail";  share: 0..1 of the part done (busy)
// Cheap by design: nothing runs while the card is hidden; shown, one 250 ms timer writes the seconds, and a part's change writes its own
// row. Only transform and opacity are animated.
const PARTS = [["model", "Model"], ["pictures", "Pictures"], ["anims", "Animations"], ["shaders", "Game shaders"]];
const CSS = `
.mvc { position: absolute; left: 16px; bottom: 34px; width: 330px; padding: 12px 14px; border-radius: 10px; z-index: 3; pointer-events: none;
  background: rgba(24,24,27,.94); border: 1px solid var(--z-line-2, #3a3a40); box-shadow: 0 8px 24px rgba(0,0,0,.45); color: var(--z-text, #e8e8ea);
  font-size: var(--z-fs-s, 12px); opacity: 0; transform: translateY(8px); transition: opacity .25s, transform .25s; }
.mvc.on { opacity: 1; transform: none; }
.mvc.ready { border-color: rgba(79,174,98,.55); }
.mvc-head { display: flex; align-items: baseline; gap: 10px; }
.mvc-title { flex: 1; min-width: 0; font-size: 14px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mvc-pct { font-size: 13px; font-weight: 600; color: #f0b06a; font-variant-numeric: tabular-nums; }
.mvc.ready .mvc-pct, .mvc.ready .mvc-sub { color: #6fcf86; }
.mvc-sub { margin: 2px 0 10px; color: var(--z-text-3, #9a9aa2); min-height: 1.3em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }
.mvc-rows { display: grid; gap: 7px; }
.mvc-row { --c: #9aa3b2; display: grid; grid-template-columns: 92px 1fr 92px; align-items: center; gap: 10px; color: var(--z-text-3, #9a9aa2); }
.mvc-row[data-k="model"] { --c: #f47c9b; } .mvc-row[data-k="pictures"] { --c: #e8c84a; } .mvc-row[data-k="anims"] { --c: #3fc1b0; } .mvc-row[data-k="shaders"] { --c: #9cc2ff; }
.mvc-name { display: flex; align-items: center; gap: 7px; white-space: nowrap; }
.mvc-name::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--c); opacity: .35; flex: none; }
.mvc-row[data-s="busy"], .mvc-row[data-s="done"] { color: var(--z-text, #e8e8ea); }
.mvc-row[data-s="busy"] .mvc-name::before, .mvc-row[data-s="done"] .mvc-name::before { opacity: 1; }
.mvc-val { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--z-text-2, #c4c4ca); }
.mvc-row[data-s="done"] .mvc-val { color: var(--c); }
.mvc-row[data-s="fail"] .mvc-val { color: var(--z-danger, #e5484d); }
.mvc-bar, .mvc-all { position: relative; height: 6px; border-radius: 3px; background: rgba(0,0,0,.35); overflow: hidden; }
.mvc-bar i, .mvc-all i { position: absolute; inset: 0; transform-origin: 0 50%; transform: scaleX(0); border-radius: inherit; transition: transform .3s; }
.mvc-bar i { background: var(--c); opacity: .85; }
.mvc-row[data-s="none"] .mvc-bar i { background: var(--z-line-2, #3a3a40); }
.mvc-all { margin-top: 12px; height: 4px; }
.mvc-all i { background: linear-gradient(90deg, #f47c9b, #e8c84a 45%, #3fc1b0 70%, #9cc2ff); opacity: .9; }
.mvc.ready .mvc-all i { background: #4fae62; }
`;
let styled = false;
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const secs = (ms) => (ms < 9950 ? (ms / 1000).toFixed(1) : String(Math.round(ms / 1000))) + " s";

export function makeLoadCard(host) {
  if (!styled) { styled = true; const s = document.createElement("style"); s.textContent = CSS; document.head.append(s); }
  const box = el("div", "mvc");
  box.setAttribute("role", "status");
  box.setAttribute("aria-live", "polite");
  box.dataset.k = "mv-card";
  const title = el("div", "mvc-title"), pct = el("div", "mvc-pct", "0%"), sub = el("div", "mvc-sub"), rows = el("div", "mvc-rows"), all = el("div", "mvc-all");
  const head = el("div", "mvc-head");
  head.append(title, pct);
  const row = {};
  for (const [k, label] of PARTS) {
    const r = el("div", "mvc-row"), bar = el("div", "mvc-bar"), fill = el("i"), val = el("span", "mvc-val");
    r.dataset.k = k; r.dataset.s = "wait";
    bar.append(fill);
    r.append(el("span", "mvc-name", label), bar, val);
    rows.append(r);
    row[k] = { r, fill, val, share: 0, state: "wait" };
  }
  const allFill = el("i");
  all.append(allFill);
  box.append(head, sub, rows, all);
  host.append(box);

  let t0 = 0, tick = 0, hide = 0, doing = "Loading", gone = false;
  const total = () => PARTS.reduce((s, [k]) => s + row[k].share, 0) / PARTS.length;
  const paintAll = () => { const f = total(); allFill.style.transform = `scaleX(${f})`; pct.textContent = `${Math.round(f * 100)}%`; };
  const paintTime = () => { sub.textContent = `${doing} · ${secs(performance.now() - t0)}`; };
  const stop = () => { if (tick) { clearInterval(tick); tick = 0; } };
  return {
    el: box,
    // a load begins (a model picked, or its Game shaders asked for): every part waits again, the seconds start at 0
    begin(name, what = "Loading") {
      if (gone) return;
      clearTimeout(hide); stop();
      title.textContent = name || "";
      doing = what; t0 = performance.now();
      for (const [k] of PARTS) { const p = row[k]; p.share = 0; p.state = "wait"; p.r.dataset.s = "wait"; p.fill.style.transform = "scaleX(0)"; p.val.textContent = ""; }
      box.classList.remove("ready");
      box.classList.add("on");
      paintAll(); paintTime();
      tick = setInterval(paintTime, 250);
    },
    part(k, state, text = "", share = state === "done" || state === "none" || state === "fail" ? 1 : 0) {
      const p = row[k];
      if (!p || gone) return;
      share = Math.max(0, Math.min(1, share));
      if (p.state !== state) { p.state = state; p.r.dataset.s = state; }
      if (p.share !== share) { p.share = share; p.fill.style.transform = `scaleX(${share})`; paintAll(); }
      if (p.val.textContent !== text) p.val.textContent = text;
    },
    // it is ready (or has stopped): the seconds it took stay; the card goes after a moment
    end(text = "Ready") {
      if (gone || !tick) return;
      stop();
      sub.textContent = `${text} in ${secs(performance.now() - t0)}`;
      box.classList.add("ready");
      paintAll();
      clearTimeout(hide);
      hide = setTimeout(() => box.classList.remove("on"), 3200);
    },
    get seconds() { return (performance.now() - t0) / 1000; },
    dispose() { gone = true; stop(); clearTimeout(hide); box.remove(); },
  };
}

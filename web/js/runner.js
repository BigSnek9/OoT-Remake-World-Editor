// Which game (a design decision, 2026-11-16): a menu beside Play. It lists the game folders the editor knows
// (HeyListen, Hookshot: oot/runner.py tells them apart by bin\HeyListen.exe or bin\hookshot.exe), the one in use ticked, and takes a
// new folder's path. Install and Play write to the chosen game's mods folder and Play starts that game (GET / POST /api/runner).
//   initRunner(button) shows the chosen game's name on the button; toggleRunner(button) opens or closes the menu under it.
// (2026-11-21: the menu is the app's own popover now, ui.js openMenu: its old .tp-menu styles left with the Teleport menu, 2ede93d, so the
// button seemed to do nothing. Longshot added: its launcher's folder can be picked, oot/runner.py.)
import { api, getSession } from "./api.js";
import { toast } from "./shell.js";
import { openMenu, closeMenu, menuHead } from "./ui.js";

let menu = null, data = null, btn = null;
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const close = () => { if (menu) { menu = null; closeMenu(); } };
const same = (a, b) => (a || "").toLowerCase() === (b || "").toLowerCase();

function label() {
  if (!btn) btn = document.getElementById("gamebtn");
  if (!btn || !data) return;
  const c = data.current || {};
  const name = c.ok ? c.kind : "No game";
  btn.querySelector(".val").textContent = name;
  btn.title = c.ok ? `Play starts ${c.name}` : (c.problem || "Choose the game");
  btn.classList.toggle("warn", !c.ok);
}
async function post(body, say) {
  try {
    data = await api.post("/api/runner", body);
    label();
    if (data && data.restart) { close(); await restarted(); return true; }
    if (say) toast(say, "info", { ms: 3500 });
    if (menu) render();
    return true;
  } catch (e) {
    toast(e && e.code === "game-running" ? "Close the game first, then switch games." : `${(e && e.message) || e}`, "warn", { ms: 6000 });
    return false;
  }
}
// A first run (no game until now): the server starts again to read the chosen game's files (server.py restart_soon()); the page loads again
// once the new one answers (a new session token), checked every half second for at most 40 s.
async function restarted() {
  toast("Reading the game's files…", "info", { ms: 40000 });
  const old = (await getSession()).token;
  for (let k = 0; k < 80; k++) {
    await new Promise((ok) => setTimeout(ok, 500));
    try {
      const r = await fetch("/api/session", { cache: "no-store" });
      if (r.ok && (await r.json()).token !== old) { location.reload(); return; }
    } catch (e) { /* (not back yet) */ }
  }
  toast("The editor did not start again: close it and open it again.", "error");
}
function render() {
  menu.replaceChildren();
  if (!data) { menu.append(el("div", "note", "Loading…")); return; }
  const cur = data.current || {};
  menu.append(menuHead("Play in"));
  for (const g of data.known || []) {
    const on = g.ok && same(g.folder, cur.folder);
    const r = el("div", "gm-row" + (on ? " on" : "") + (g.ok ? "" : " bad"));
    const pick = el("button", "gm-pick");
    pick.type = "button";
    pick.append(el("span", "gm-tick", on ? "✓" : ""), el("span", "gm-name", g.ok ? g.name : g.name + " (not found)"), el("span", "gm-path", g.folder));
    pick.title = g.ok ? `Mods go into ${g.mods}` : g.problem;
    pick.disabled = !g.ok;
    pick.onclick = async () => { if (!on && await post({ folder: g.source || g.folder }, `Play now starts ${g.name}.`)) close(); };
    const x = el("button", "gm-x", "×");
    x.type = "button";
    x.title = "Remove from list";
    x.onclick = () => post({ forget: g.source || g.folder });
    r.append(pick);
    if (!g.home) r.append(x);
    menu.append(r);
  }
  menu.append(menuHead("Add a game"));
  const form = el("form", "gm-add");
  const inp = el("input");
  inp.type = "text";
  inp.placeholder = "Paste the game's folder here";
  inp.spellcheck = false;
  const go = el("button", "", "Add");
  go.type = "submit";
  form.append(inp, go);
  form.onsubmit = async (e) => { e.preventDefault(); if (inp.value.trim() && await post({ folder: inp.value.trim() }, "Added: Play now starts it.")) inp.value = ""; };
  menu.append(form);
  menu.append(el("div", "note", "Your recomp's folder: one with bin\\hookshot.exe, bin\\HeyListen.exe or bin\\longshot.exe, or the Longshot Launcher's folder."));
}
// (Play options' Recomp field, playopts.js: the same list and the same switch, so the Game button's name follows)
export async function listGames() {
  try { data = await api.get("/api/runner"); label(); } catch (e) { /* (an older server) */ }
  return data || { current: {}, known: [] };
}
export const chooseGame = (folder, say) => post({ folder }, say);
export async function initRunner(button) {
  btn = button;
  try { data = await api.get("/api/runner"); label(); } catch (e) { /* (an older server: the button just says Game) */ }
}
export async function toggleRunner(button) {
  btn = button;
  // (openMenu closes it when the same button is pressed again, on Escape and on a click elsewhere)
  const box = openMenu(button, (b) => { menu = b; render(); }, { cls: "gm-menu", width: 400, alignRight: true, focus: false, onClose: () => { menu = null; } });
  if (!box) { menu = null; return; }
  try { data = await api.get("/api/runner"); label(); } catch (e) { data = { current: {}, known: [] }; }
  if (menu === box) render();
}

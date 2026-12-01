// THE SAVES NOTICE (a design decision, 2026-12-01). The editor changes saves: Play's Launch into map sets where a save starts, the Save
// Manager writes them, and a save made in the game while a mod is on keeps what the mod did. So the FIRST time Play is pressed, before
// anything is built or started, a window says so: copy the save folder somewhere safe, use a spare slot. Its own button opens that folder
// (POST /api/saves/open, oot/savegame.py), so backing up is two clicks.
//   Play        goes on, and the notice is not shown again (kept per browser: local "maker.savesNotice")
//   Not Now     Play does not start; so do Esc and the ✕. The notice comes again at the next press: it was not answered
// A second press of Play while it is up joins the one window (no second one), and gets the same answer.
//   savesNotice() -> Promise<boolean>     true: go on with Play (answered before, or Play pressed in it now)
//   seen() -> bool, forget()              (forget: the tests, and anyone who wants it shown again)
import { local } from "./state.js";
import { api } from "./api.js";
import { h, dialog } from "./edit/dom.js";

const KEY = "maker.savesNotice";
export const seen = () => local.get(KEY, "") === "seen";
export const forget = () => local.set(KEY, "");
let asking = null;      // the notice on screen: its promise

export function savesNotice() {
  if (seen()) return Promise.resolve(true);
  if (asking) return asking;
  asking = new Promise((resolve) => {
    let go = false;
    const where = h("p.sn-where", { "data-k": "saves-where", role: "status" });      // (what the button did: the folder it opened, or why it could not)
    const openBtn = h("button.z-btn.sm", { type: "button", "data-k": "saves-open" }, "Open Save Folder");
    openBtn.onclick = async () => {
      if (openBtn.disabled) return;      // (a double press: one folder window)
      openBtn.disabled = true;
      try {
        const r = await api.post("/api/saves/open", {});
        where.textContent = `Opened ${r.folder}`;
        where.title = r.folder;
      } catch (e) {
        where.textContent = e && e.code === "no-saves" ? "This game has no saves yet, so there is nothing to back up."
          : e && (e.status === 404 || e.code === "no-route") ? "Restart the editor to use this button." : `Couldn't open the save folder${e && e.message ? `: ${e.message}` : "."}`;
        where.removeAttribute("title");
      } finally { openBtn.disabled = false; }
    };
    dialog({
      title: "Back Up Saves",
      width: 460,
      cls: "sn-dialog",
      body: [
        h("p.sn-lead", "This editor changes your saves."),
        h("ul.sn-list",
          h("li", "Play can change where a save starts."),
          h("li", "The Save Manager edits a save directly."),
          h("li", "Anything you save in the game while your mod is on stays in that save.")),
        h("p", "A backup is kept each time the editor writes to a save, but don't count on that alone. Copy your save folder somewhere safe first, and use a spare slot for testing."),
        h("div.sn-open", openBtn, where),
      ],
      buttons: [
        { label: "Not Now", onclick: () => true },
        { label: "Play", primary: true, onclick: () => { go = true; return true; } },
      ],
      onClose: () => { asking = null; if (go) local.set(KEY, "seen"); resolve(go); },
    });
  });
  return asking;
}

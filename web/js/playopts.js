// PLAY OPTIONS (Play's cog; a design decision, 2026-11-18).
//   Launch into map (a switch): Play sets the picked save to start in the map open in the editor, at the picked arrival point, as the picked age
//   (oot/play.py start_changes: written with the save editor, a backup of the slot first, just before the game starts). The player loads that save
//   from the game's file screen. The game's own warp cannot do this: it knows 31 places, each at its entrance (oot/play.py).
//   Load zone: the map's arrival points (GET /api/loadzones): the ones a load zone of the game leads to first (a door: an exit of the same name stands
//   there), most used first, then the others (story and boss arrivals).
//   Age: Child or Adult (an area with a map per age: that age's map) or As saved (the save's own age, the map open in the editor).
//   Save file: which slot (GET /api/saves), the newest by default.
//   Skip the title screen (a switch; a design decision, 2026-11-18): the game
//   loads the save file at once, through a changed copy of its own title module in the play-test mod (oot/titleskip.py). No runner cheat, no
//   pressed buttons. With no save at all the game shows its title as usual.
//   Boot into (a design decision, 2026-11-19): the title screen, or a save; a save
//   is Skip the title screen with that slot, so the switch for it is this one field now.
//   Bake ground light (a switch, on; a design decision, 2026-11-23): off, Play builds without the ground's light made again (oot/groundlight.py), the ground keeping the game's
//   own light and shadows where the level changed it. Only Play: a mod built to keep always has it.
//   Remake enemy walk map (a switch, off; a design decision, 2026-11-24): on, Play makes the enemies' walk map of every area the
//   level changes again, whole, the game's makers' way (oot/navgen.py, oot/navbake.py files_generated): enemies can walk the rooms you build.
//   Minutes in a big area the first time (kept after); off, the build's quick patch (oot/navbake.py files).
// The choices are this browser's own (local storage), per map for the load zone.
//   openPlayOptions(anchor, {play, vanilla}), startFor() -> {map, arrival, child?, slot, label} | {error} | null,
//   titleSkipFor() -> {slot, label} | {error} | null, groundLightOn() -> bool, walkRemakeOn() -> bool, paintCog(btn)
import { S, el, local } from "./state.js";
import { api } from "./api.js";
import { openMenu, closeMenu, menuItem, menuHead } from "./ui.js";
import { listGames, chooseGame, toggleRunner } from "./runner.js";
import * as keymap from "./keymap.js";

const KEY = "maker.playopts";
// (bake: Bake ground light, off unless switched on. It was `light`, on unless switched off, until 2026-12-01: light baking is very experimental, so
// the choice starts again at off for everyone, under a new name; a `light` kept from before is not read)
export const DEFAULTS = Object.freeze({ into: false, skip: false, age: "", slot: "", zones: {}, bake: false, walk: false });
const opts = Object.assign({}, DEFAULTS, local.get(KEY, {}) || {});
const keep = () => local.set(KEY, opts);
let placesP = null;
const places = () => (placesP = placesP || api.get("/api/loadzones").then((r) => r.places || [], () => { placesP = null; return []; }));
const saves = () => api.get("/api/saves").then((r) => r.slots || [], () => []);

const placeOf = (ps, set) => ps.find((p) => p.id === set) || ps.find((p) => p.child === set || p.adult === set) || null;
const kindOf = (set) => (/_Child$/.test(set || "") ? "child" : /_Adult$/.test(set || "") ? "adult" : "");
// the age asked for: the one picked, else the map's own (a map for one age), else As saved
function ageOf(p) {
  const a = opts.age || kindOf(S.set) || "save";
  if (a === "child" && p && !p.arrivals.some((x) => x.ages.includes("child"))) return "adult";
  if (a === "adult" && p && !p.arrivals.some((x) => x.ages.includes("adult"))) return "child";
  return a;
}
const mapFor = (p, age) => (age === "child" && p.child !== p.adult ? p.child : age === "adult" && p.child !== p.adult ? p.adult : S.set);
// the arrival points of that map: an area with a map per age lists each point's ages; As saved: the ages of the map open
function arrivalsFor(p, age) {
  if (p.child === p.adult) return p.arrivals;
  const ag = age === "save" ? (S.set === p.adult ? "adult" : "child") : age;
  return p.arrivals.filter((x) => x.ages.includes(ag));
}
function arrivalOf(p, age) {
  const list = arrivalsFor(p, age);
  return list.find((x) => x.name === opts.zones[p.id]) || list[0] || null;
}
const slotName = (s) => "Slot " + (parseInt(String(s.slot).slice(5), 10) + 1);
const slotOf = (ss) => ss.find((s) => s.key === opts.slot) || ss.find((s) => s.newest) || ss[0] || null;

// what Play sends: null when Launch into map is off
export async function startFor() {
  if (!opts.into) return null;
  if (!S.area || !S.set) return { error: "Launch into map: open a map first, or switch it off in Play's options." };
  const [ps, ss] = await Promise.all([places(), saves()]);
  const p = placeOf(ps, S.set);
  if (!p) return { error: "Launch into map: this map has no arrival points. Switch it off in Play's options." };
  const age = ageOf(p), a = arrivalOf(p, age), s = slotOf(ss);
  if (!a) return { error: "Launch into map: this map has no arrival point for that age." };
  if (!s) return { error: "Launch into map: the game has no save yet. Start a game once, save, then try again." };
  return { map: mapFor(p, age), arrival: a.name, child: age === "child" ? true : age === "adult" ? false : undefined, slot: s.key,
    label: `${slotName(s)}: ${p.name}, ${a.label}` };
}

// what Play sends for Skip the title screen: null when it is off
export async function titleSkipFor() {
  if (!opts.skip) return null;
  const s = slotOf(await saves());
  if (!s) return { error: "Skip the title screen: the game has no save yet. Start a game once, save, then try again." };
  return { slot: s.key, label: slotName(s) };
}

// Bake ground light: off unless switched on (experimental: a design decision, 2026-12-01)
export const groundLightOn = () => opts.bake === true;
// Remake enemy walk map: off unless switched on
export const walkRemakeOn = () => opts.walk === true;

export function paintCog(btn) {
  if (!btn) return;
  const on = [opts.skip && "Boot into a save", opts.into && "Launch into map", groundLightOn() && "Ground light baked", walkRemakeOn() && "Enemy walk map remade"].filter(Boolean);
  btn.classList.toggle("on", !!on.length);
  btn.title = on.length ? `Play options: ${on.join(", ")}` : "Play options";
}

export function openPlayOptions(anchor, { play, vanilla }) {
  const box = openMenu(anchor, (b) => b.append(el("div", "po-wait", "Reading…")), { cls: "playopts", focus: false });
  if (!box) return;
  Promise.all([places(), saves(), listGames()]).then(([ps, ss, gs]) => { if (box.isConnected) fill(box, ps, ss, gs); });
  function fill(b, ps, ss, gs) {
    b.textContent = "";
    b.append(menuHead("Play options"));
    const p = S.set ? placeOf(ps, S.set) : null;
    // the switch: Launch into map (the map's name under it)
    // (tag: a short word beside the name, "Experimental". The line under the name clips by rule, so the whole of it is the row's hover text)
    const toggle = (key, title, sub, tag = "") => {
      const sw = el("button", "po-row po-into" + (opts[key] ? " on" : ""));
      sw.type = "button";
      sw.setAttribute("role", "switch");
      sw.setAttribute("aria-checked", String(!!opts[key]));
      const t = el("span", "po-t");
      const name = el("b", "", title);
      if (tag) name.append(el("i", "po-tag", tag));
      t.append(name, el("span", "", sub));
      sw.title = sub;
      sw.append(t, el("span", "po-sw"));
      sw.onclick = () => { opts[key] = !opts[key]; keep(); paintCog(anchor); fill(b, ps, ss, gs); };
      b.append(sw);
    };
    const saveOpt = (s) => new Option(`${slotName(s)} · ${s.areaWords || "?"}${s.newest ? " · newest" : ""}`, s.key);
    // boot into: the title screen or a save (a save: the title skipped, that save loaded at once)
    {
      const card = el("div", "po-card po-boot");
      // RECOMP (a design decision, 2026-11-23): every game folder the editor knows (oot/runner.py: Longshot,
      // HeyListen, Hookshot or any other of the family), by name and version. Picked, Play, Install, the saves and the game's shaders all follow
      // at once; Add another… opens the Game menu, where a folder is added
      const gsel = el("select", "po-sel");
      gsel.dataset.k = "play-recomp";
      const same = (a, x) => !!a && !!x && a.toLowerCase() === x.toLowerCase();
      const cur = gs.current || {};
      let at = "";
      for (const g of (gs.known || []).filter((x) => x.ok)) {
        const v = g.source || g.folder;
        gsel.append(new Option(g.name, v));
        if (same(v, cur.source) || same(g.folder, cur.folder)) at = v;
      }
      if (!at) gsel.append(new Option(cur.ok ? cur.name : "No game chosen", ""));
      gsel.append(new Option("Add another…", "+"));
      gsel.value = at;
      gsel.onchange = async () => {
        if (gsel.value === "+") { closeMenu(); toggleRunner(document.getElementById("gamebtn")); return; }
        if (!gsel.value) return;
        gsel.disabled = true;
        const name = gsel.selectedOptions[0] ? gsel.selectedOptions[0].text : "";
        await chooseGame(gsel.value, `Play now starts ${name}.`);
        const [ss2, gs2] = await Promise.all([saves(), listGames()]);      // (its own saves)
        if (b.isConnected) fill(b, ps, ss2, gs2);
      };
      card.append(field("Recomp", gsel));
      const bsel = el("select", "po-sel");
      bsel.dataset.k = "play-boot";
      bsel.append(new Option("Title screen", ""));
      for (const s of ss) bsel.append(saveOpt(s));
      const sk = opts.skip ? slotOf(ss) : null;
      bsel.value = sk ? sk.key : "";
      bsel.onchange = () => { opts.skip = !!bsel.value; if (bsel.value) opts.slot = bsel.value; keep(); paintCog(anchor); fill(b, ps, ss, gs); };
      card.append(field("Boot into", bsel));
      if (!ss.length) card.append(el("div", "po-note", "No saves yet: the game shows its title."));
      b.append(card);
    }
    toggle("into", "Launch into map", S.set ? (p ? p.name : "This map") : "Open a map first");
    const saveField = (card) => {
      const ssel = el("select", "po-sel");
      if (!ss.length) ssel.append(new Option("No saves yet", ""));
      for (const s of ss) ssel.append(saveOpt(s));
      const sk = slotOf(ss);
      if (sk) ssel.value = sk.key;
      ssel.disabled = !ss.length;
      ssel.onchange = () => { opts.slot = ssel.value; keep(); };
      card.append(field("Save file", ssel));
    };
    if (opts.into) {
      const card = el("div", "po-card");
      if (!S.set) card.append(el("div", "po-note", "Open a map in the editor: Play starts there."));
      else if (!p) card.append(el("div", "po-note", "This map has no arrival points, so the game can't start in it."));
      else {
        const age = ageOf(p);
        // age
        const seg = el("div", "po-seg");
        const hasAge = (g) => p.arrivals.some((x) => x.ages.includes(g));
        for (const [v, w, tip] of [["child", "Child", "Young Link"], ["adult", "Adult", "Adult Link"], ["save", "As saved", "The save's own age"]]) {
          const x = el("button", age === v ? "on" : "", w);
          x.type = "button"; x.title = tip;
          x.disabled = (v === "child" || v === "adult") && !hasAge(v);
          x.onclick = () => { opts.age = v; keep(); fill(b, ps, ss, gs); };
          seg.append(x);
        }
        card.append(field("Age", seg));
        // load zone
        const list = arrivalsFor(p, age), cur = arrivalOf(p, age);
        const sel = el("select", "po-sel");
        const doors = list.filter((x) => x.door), other = list.filter((x) => !x.door);
        const group = (label, xs) => {
          if (!xs.length) return;
          const g = el("optgroup"); g.label = label;
          for (const x of xs) { const o = new Option(x.label, x.name); g.append(o); }
          sel.append(g);
        };
        group("Load zones", doors);
        group("Story and boss arrivals (may need their story event)", other);
        if (cur) sel.value = cur.name;
        sel.onchange = () => { opts.zones[p.id] = sel.value; keep(); };
        card.append(field("Load zone", sel));
        // save file: the one booted into, or, booting to the title, its own
        if (!opts.skip) saveField(card);
        card.append(el("div", "po-note", opts.skip ? "Play sets the save above to start here (a backup is kept), and the game loads it at once."
          : "Play sets this save to start here (a backup is kept). Load it from the game's file screen."));
      }
      b.append(card);
    }
    toggle("bake", "Bake ground light", opts.bake ? "Light and shadows are worked out again where you changed the map. May not look right yet"
      : "Off: the ground keeps the game's own light", "Experimental");
    toggle("walk", "Remake enemy walk map", opts.walk ? "Enemies can walk on what you built. Takes minutes on a big map, and may not work yet"
      : "Off: enemies may not walk your rooms", "Experimental");
    b.append(el("div", "sep"));
    b.append(menuItem("Play", play, { right: keymap.wordsOf("play"), title: "Your mod in the game" }));
    b.append(menuItem("Play Vanilla", vanilla, { title: "The game without your mod" }));
  }
}
function field(label, control) {
  const f = el("label", "po-f");
  f.append(el("span", "po-l", label), control);
  return f;
}

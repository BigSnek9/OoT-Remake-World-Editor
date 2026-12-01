// Locked doors (MAKER.md section 18): right-click a door → "Lock it" / "Unlock"; a
// small lock icon floats on each locked door. The door opens with a small key from a chest or an enemy's drops
// (piecemenu.js puts "Small Key" first in Contents / Drops).
// The server's "locked" option decides how a lock is kept. Until a door's kit piece has `offers.lock`, "Lock it" is
// greyed ("coming soon"): the build refuses ops it does not know. With it:
//   offers.lock {proven?}                    → the server's {"op": "lock", "set", "hash", "key": "small"} (changes.lock)
//   offers.lock {key, on, off?, proven?}     → a Dynamic option on the door instead: key = on (off, or no value, unlocks)
// MAKER 21: where the server's /api/triggers has a "door_unlock" combo (the lock opens when its When happens: a switch,
// enemies defeated, a chest opened), "Lock it…" opens the "When … then …" card on the door instead (triggers.js:
// Then "The door unlocks."): the door is locked once something is picked to open it; "Unlock" removes that trigger.
// "Unlock" always works on a locked door. The lock goes with the door when it is deleted.
// MAKER 27 step C4: a door's Properties window has a Lock tab: Lock it / Unlock, and where a When unlocks it, the When
// tiles inline (triggers.js renderWhens) with "→ The door unlocks."
// EVERY DOOR IS BARRED OR NEEDS A SMALL KEY IN ITS SETTINGS (a design decision, 2026-11-24: Logic has its own menu, and the
// lock options other doors already have are used, nothing new: every door is Barred or locked in its properties): a door with those settings (oot/options.py: the sliding doors, and the hinged ones since then) has no Lock tab, no "Lock it…" and no When tiles;
// what opens it is wired in Logic. The When card's lock (MAKER 21) is gone; a door an older level locked through it, or with the server's lock op, keeps its Unlock
//   installLocks(editor, changes, {scene, addMenuItem, properties}) → {isDoor(a), isLocked(a), setLocked(hash, on), icons, dispose}
import * as THREE from "three";
import { h } from "./dom.js";
import { fromEuler, apply } from "./snap/magnets.js";

const DOOR = /^Obj_\w*_Door_[A-Z]_\d+$/;   // (the game's doors: Obj_ForestTemple_Door_A_01, Obj_HrlCity_Shop_Door_A_01, …)
const LIFT = 1.4;   // m above the door's foot: where a lock hangs

// a padlock drawn once (64 x 64): a gold body, a grey shackle, a dark keyhole
function lockTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d");
  if (g) {
    g.lineWidth = 7; g.strokeStyle = "#c9ced6";
    g.beginPath(); g.arc(32, 26, 13, Math.PI, 0); g.lineTo(45, 34); g.moveTo(19, 26); g.lineTo(19, 34); g.stroke();
    g.fillStyle = "#f2c230"; g.strokeStyle = "#5a4300"; g.lineWidth = 3;
    g.beginPath(); g.roundRect ? g.roundRect(10, 30, 44, 30, 6) : g.rect(10, 30, 44, 30); g.fill(); g.stroke();
    g.fillStyle = "#3a2c00"; g.beginPath(); g.arc(32, 42, 5, 0, Math.PI * 2); g.fill(); g.fillRect(30, 44, 4, 10);
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

export function installLocks(editor, changes, { scene = null, addMenuItem = null, properties = changes.properties || null } = {}) {
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : undefined);
  const kitPiece = (type) => { try { return changes.kitPieceOf ? changes.kitPieceOf(type) || null : null; } catch (e) { return null; } };
  const dynOf = (a) => (a && ((a.raw && a.raw.Dynamic) || a.dynamic)) || {};
  const offerOf = (a) => { const p = a && kitPiece(a.type); return (p && p.offers && p.offers.lock) || null; };
  // (the server: {available: false, why} until its module is in; {via: "trigger"} was the When card's lock, MAKER 21: gone, its doors are Barred in their settings)
  const ready = (a) => { const o = offerOf(a); return !!o && o.available !== false && o.via !== "trigger"; };
  const isDoor = (a) => !!a && (!!offerOf(a) || DOOR.test(String(a.type)));
  // (MAKER 21: locked by a trigger, the card's Then "The door unlocks")
  const backend = () => (changes.triggerCard && changes.triggerCard.backend) || null;
  const byCard = () => false;      // (the When card's lock: gone, 2026-11-24. cardLock still finds a door an older level locked through it)
  const cardLock = (a) => { const b = backend(), t = a && b && b.thenOf(a) === "door_unlock" ? b.get(a.hash) : null; return t && t.on.length ? t : null; };
  function isLocked(a) {
    if (!a) return false;
    if (cardLock(a)) return true;
    const o = offerOf(a);
    if (o && o.key && o.available !== false) return dynOf(a)[o.key] === o.on;
    return !!(changes.isLocked && changes.isLocked(a.hash));
  }
  function setLocked(hash, on) {
    const a = editor.objects.get(hash);
    if (!a) return false;
    const o = offerOf(a);
    if (on && !ready(a)) return false;
    if (on && byCard(a)) return !!changes.triggerCard.open(hash);   // (locked once something is picked to open it)
    const t = !on ? cardLock(a) : null;
    if (t) return changes.gesture("Unlock", () => { backend().set(hash, t.when, []); if (changes.isLocked && changes.isLocked(hash)) changes.lock(hash, false); }) !== false;
    if (o && o.key) return changes.set(hash, o.key, on ? o.on : o.off === undefined ? null : o.off);
    return changes.lock(hash, !!on);
  }

  // ---- the icons ------------------------------------------------------------------------------------------------------
  const group = new THREE.Group();
  group.name = "tool lock icons";
  if (scene) scene.add(group);
  let tex = null;
  const mat = () => {
    if (!tex) tex = lockTexture();
    return new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true });
  };
  // where the icon hangs: the middle of the door (its box: a door's pivot is its hinge), LIFT above its foot, turned
  // with the door
  function spot(a) {
    const b = (editor.scene.boundsOf && editor.scene.boundsOf(a.type)) || ((kitPiece(a.type) || {}).bounds) || null;
    const s = a.s || [1, 1, 1], m = b ? [(b[0][0] + b[1][0]) / 2 * s[0], 0, (b[0][2] + b[1][2]) / 2 * s[2]] : [0, 0, 0];
    const v = apply(fromEuler(a.r || [0, 0, 0]), m);
    return [a.p[0] + v[0], a.p[1] + LIFT * s[1], a.p[2] + v[2]];
  }
  function paint() {
    const doors = new Set(changes.lockedDoors ? changes.lockedDoors() : []);
    for (const a of editor.objects.all ? editor.objects.all() : []) {   // (a Dynamic-option lock: the doors that have it on)
      const o = DOOR.test(String(a.type)) || offerOf(a) ? offerOf(a) : null;
      if (o && o.key && o.available !== false && dynOf(a)[o.key] === o.on) doors.add(a.hash);
      if (DOOR.test(String(a.type)) && cardLock(a)) doors.add(a.hash);
    }
    const want = [...doors].map((h) => editor.objects.get(h)).filter((a) => a && Array.isArray(a.p));
    while (group.children.length > want.length) { const s = group.children.pop(); s.material.dispose(); }
    while (group.children.length < want.length) { const s = new THREE.Sprite(mat()); s.scale.set(0.7, 0.7, 0.7); s.renderOrder = 998; group.add(s); }
    want.forEach((a, i) => { const s = group.children[i]; s.position.set(...spot(a)); s.userData.hash = a.hash; });
  }
  const offs = [];
  if (changes.on) offs.push(changes.on("changes:updated", () => paint()));
  if (editor.on) for (const ev of ["objects:changed", "layout:loaded"]) offs.push(editor.on(ev, () => paint()));
  paint();

  // ---- the menu ---------------------------------------------------------------------------------------------------------
  if (addMenuItem) offs.push(addMenuItem({ id: "lock", quick: true,   // (a door's own row on the quick menu)
    when: (objs) => objs.length === 1 && isDoor(objs[0]) && !settled(objs[0]) && (isLocked(objs[0]) || !!offerOf(objs[0])),
    label: (objs) => (isLocked(objs[0]) ? "Unlock" : byCard(objs[0]) ? "Lock it…" : "Lock it"),
    tag: (objs) => { if (byCard(objs[0])) return backend().unproven(objs[0].hash) || !cardLock(objs[0]) ? "untested" : null; const o = offerOf(objs[0]); return o && o.proven !== "game" ? "untested" : null; },
    disabled: (objs) => (!ready(objs[0]) && !isLocked(objs[0]) ? "This door can't be locked yet" : false),
    run: ([x]) => {
      const a = editor.objects.get(x), on = !isLocked(a);
      if (on && byCard(a)) { setLocked(x, true); return; }   // (the Lock tab: pick what opens it)
      lockNow(x, on);
    } }));

  // A Door that starts Locked or Unlocked (the server's `starts` option on the sliding doors; a design decision, 2026-11-13: a simple tick, and a wire dragged over
  // does the rest): its own row on the quick menu, a tick. One undo step; the Properties option says the same.
  // (only on a door you placed: the map's own doors keep their bars and locks; a design decision, 2026-11-18)
  const placed = (a) => !!a && (!!a.added || String(a.hash || "").startsWith("@"));
  // (a door its settings lock or bar: no Lock tab or "Lock it". One an older level locked keeps its Unlock until it is unlocked)
  const settled = (a) => (!!startsOpt(a) || !!keyOpt(a)) && !isLocked(a);
  const startsOpt = (a) => { if (!placed(a)) return null; const p = a && kitPiece(a.type); const o = p && Array.isArray(p.options) ? p.options.find((y) => y && y.id === "starts") : null; return o && (o.values || []).some((v) => v.value === "locked") ? o : null; };
  const startsLocked = (a) => { const o = startsOpt(a); if (!o) return false; const v = (((changes.tuneOf ? changes.tuneOf(a.hash) : {}) || {}).options || {}).starts; return (v === undefined || v === null ? o.default : v) === "locked"; };
  if (addMenuItem) offs.push(addMenuItem({ id: "door-locked", quick: true, tag: () => null,
    when: (objs) => objs.length === 1 && !!startsOpt(objs[0]) && !!changes.tune,
    label: (objs) => `${startsLocked(objs[0]) ? "☑" : "☐"} Barred`,      // (bars are not a lock: a design decision, 2026-11-15. The key is its own tick below)
    run: ([x]) => {
      const a = editor.objects.get(x), on = !startsLocked(a);
      if (changes.tune(x, { options: { starts: on ? "locked" : "unlocked", ...(on ? { key: "off" } : {}) } }, { label: on ? "Starts: Barred" : "Starts: Open" }) === false) return;
      toast(on ? "Barred. Open it with a Logic rule." : "Open. It slides open for Link.", "info", { ms: 3500 });
    } }));
  // "Needs Small Key" (a design decision, 2026-11-15: a tick box, as Barred is): the door's `key` option, built as the game's chain-lock set (oot/lock.py)
  const keyOpt = (a) => { if (!placed(a)) return null; const p = a && kitPiece(a.type); const o = p && Array.isArray(p.options) ? p.options.find((y) => y && y.id === "key") : null; return o && (o.values || []).some((v) => v.value === "on") ? o : null; };
  const needsKey = (a) => { const o = keyOpt(a); if (!o) return false; const v = (((changes.tuneOf ? changes.tuneOf(a.hash) : {}) || {}).options || {}).key; return (v === undefined || v === null ? o.default : v) === "on"; };
  if (addMenuItem) offs.push(addMenuItem({ id: "door-key", quick: true, tag: () => null,
    when: (objs) => objs.length === 1 && !!keyOpt(objs[0]) && !!changes.tune,
    label: (objs) => `${needsKey(objs[0]) ? "☑" : "☐"} Needs Small Key`,
    run: ([x]) => {
      const a = editor.objects.get(x), on = !needsKey(a);
      if (changes.tune(x, { options: { key: on ? "on" : "off", ...(on ? { starts: "unlocked" } : {}) } }, { label: on ? "Needs Small Key" : "No key" }) === false) return;
      toast(on ? "Chained. A Small Key opens it." : "No key: the chains are gone.", "info", { ms: 4000 });
    } }));

  // ---- the Lock tab (Properties) -------------------------------------------------------------------------------------------
  const mark = () => h("span.z-mark", { title: "Untested", "aria-label": "Untested" });
  function lockNow(hash, on) {
    if (!setLocked(hash, on)) return;
    toast(on ? "Locked. A Small Key opens it." : "Unlocked.", "info", { ms: on ? 4500 : 2000 });
  }
  function renderLock(host, a, ctx) {
    const locked = isLocked(a), card = !!cardLock(a), o = offerOf(a);      // (card: a door an older level locked through the When card: a wire opens it)
    host.append(h("h3.oe-props-h", "Lock"), h("p.oe-props-lead", card ? "Opens by a Logic rule or a Small Key." : "Opens with a Small Key."));
    const can = ready(a) || locked;
    const untested = card ? false : !!(o && o.proven !== "game");
    host.append(h("div.z-field", { "data-setting": "lock" },
      h("div.z-field-top", h("span.z-field-name", locked ? "Locked" : "Unlocked", untested ? mark() : null), h("span.z-grow"),
        locked ? h("button.z-btn.sm", { type: "button", "data-act": "unlock", disabled: !!changes.readOnly, onclick: () => ctx.run(() => lockNow(a.hash, false)) }, "Unlock")
          : card ? null : h("button.z-btn.sm.primary", { type: "button", "data-act": "lock", disabled: !!changes.readOnly || !can, title: can ? null : "This door can't be locked yet", onclick: () => ctx.run(() => lockNow(a.hash, true)) }, "Lock it")),
      !can ? h("div.z-field-say", "This door can't be locked yet.") : null));
  }
  function lockUntested(a) {
    if (byCard(a)) return changes.triggerCard && changes.triggerCard.untestedOf ? changes.triggerCard.untestedOf(a) : [];
    const o = offerOf(a);
    return o && o.proven !== "game" ? [{ what: "Lock it", why: "untested" }] : [];
  }
  if (properties) offs.push(properties.addSection({ id: "lock", label: "Lock", order: 30, when: (a) => isDoor(a) && !settled(a) && (isLocked(a) || ready(a)), render: renderLock, untested: lockUntested,
    changed: (a) => isLocked(a), reset: (a) => { if (isLocked(a)) setLocked(a.hash, false); } }));

  return {
    isDoor, isLocked, setLocked, get icons() { return group.children.map((s) => s.userData.hash); }, paint,
    dispose() {
      for (const o of offs) { try { o(); } catch (e) { /* ignore */ } }
      if (scene) scene.remove(group);
      for (const s of group.children) s.material.dispose();
      if (tex) tex.dispose();
    },
  };
}

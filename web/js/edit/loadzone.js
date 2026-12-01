// THE LOAD ZONE: where it leads (a design decision, 2026-11-16).
// A Load Zone is the Logic Boxes tab's blue box (../logicbox.js): the game's invisible box with a mark on its add, `loadZone: {child, adult, start}` (changes.js
// setLoadZone), the two maps' names (each age loads its own map of the place, as every exit of the game names both) and the arrival point's name. The build puts the
// game's own exit set around the box (oot/loadzone.py). Here: the pick, from the piece's right-click menu.
//   "Leads to: <place> · <arrival> ▸"   the quick row: the arrival points of the place it leads to now (↳), then every place. A place picked: its arrival the game's
//                                       own exits use most. The arrivals no exit of the game uses come last, marked.
//   "Arrives at: <arrival> ▸"           the same arrivals, under Properties
// The list is the server's (GET /api/loadzones: the game's arrival table and its exits, read from the files).
// The game's own exits (FieldAndDungeonEntranceEventRequestActor, 2026-11-17) get the same two rows: a pick sets the exit's own three settings (the two maps and the
// arrival point) in one undo step, and its arrival scene to the plain one (a story arrival of the old place may not fit the new one); the old place again puts
// its own scene back. Not tried in the game yet.
//   installLoadZones(editor, changes, {addMenuItem}) → {ready, places(), isZone(object), of(hash), words(hash), setPlace(hash, placeId), setArrival(hash, name), dispose}
export function installLoadZones(editor, changes, { addMenuItem = null, fetchPlaces = null } = {}) {
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : undefined);
  const obj = (h) => editor.objects.get(h);
  let places = [];
  const get = fetchPlaces || (() => fetch("/api/loadzones").then((r) => (r.ok ? r.json() : null)));
  const ready = Promise.resolve().then(get).then((j) => { places = (j && Array.isArray(j.places) && j.places) || []; return places; }).catch(() => (places = []));
  const isZone = (a) => !!a && a.type === "Area" && !!a.loadZone && typeof a.loadZone === "object";
  const mine = (a) => isZone(a) && a.added === true && !!a.storeHash;
  const EXIT = "FieldAndDungeonEntranceEventRequestActor", PLAIN_ARRIVAL = "Dm_SY_BancChangeArrive";
  const isExit = (a) => !!a && a.type === EXIT && !a.added;
  const dynOf = (a) => (a && a.raw && a.raw.Dynamic) || {};
  const zoneOf = (a) => (isZone(a) ? a.loadZone : isExit(a) ? { child: dynOf(a).NextBancParamNameChild || "", adult: dynOf(a).NextBancParamNameAdult || "", start: dynOf(a).NextStartPosName || "" } : null);
  const canPick = (a) => mine(a) || isExit(a);
  const placeOf = (z) => (z && z.child ? places.find((p) => p.child === z.child && p.adult === (z.adult || z.child)) || null : null);
  const arrivalOf = (z) => { const p = placeOf(z); return (p && p.arrivals.find((x) => x.name === z.start)) || null; };
  const of = (hash) => { const z = zoneOf(obj(hash)); return z ? { ...z, place: placeOf(z), arrival: arrivalOf(z) } : null; };
  // an arrival's row: its name in words, and what the user should know before picking it
  const arrivalWords = (x) => x.label + (x.ages.length === 1 ? ` · ${x.ages[0] === "child" ? "young" : "adult"} only` : "") + (x.door ? "" : " · may not work");
  function words(hash) {
    const z = of(hash);
    if (!z) return "";
    if (!z.child || !z.start) return "Leads nowhere yet";
    return `${z.place ? z.place.name : z.child} · ${z.arrival ? z.arrival.label : z.start}`;
  }
  function put(hash, zone, say) {
    const a = obj(hash);
    if (isExit(a)) return putExit(a, zone, say);
    if (!mine(a)) return false;
    try { changes.gesture("Load Zone leads to", () => changes.store.setLoadZone(a.storeHash, zone)); }
    catch (e) { toast(`Not changed: ${e.message}`, "error"); return false; }
    if (say) toast(say, "info", { ms: 4000 });
    return true;
  }
  // a game exit: its own settings. Back to the game's own place: its own arrival scene too
  function putExit(a, zone, say) {
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    const orig = (editor.objects.original && editor.objects.original(a.hash)) || a, o = dynOf(orig);
    const home = zone.child === o.NextBancParamNameChild && zone.adult === o.NextBancParamNameAdult;
    try {
      changes.gesture("Exit leads to", () => {
        changes.set(a.hash, "NextBancParamNameChild", zone.child);
        changes.set(a.hash, "NextBancParamNameAdult", zone.adult);
        changes.set(a.hash, "NextStartPosName", zone.start);
        if (o.NextEventName !== undefined) changes.set(a.hash, "NextEventName", home ? o.NextEventName : PLAIN_ARRIVAL);
      });
    } catch (e) { toast(`Not changed: ${e.message}`, "error"); return false; }
    if (say) toast(say + (home ? "" : " Untested."), "info", { ms: 6000 });
    return true;
  }
  function setPlace(hash, id) {
    const p = places.find((x) => x.id === id);
    if (!p || !p.arrivals.length) return false;
    const x = p.arrivals[0];      // (the server's order: the arrival the game's own exits use most)
    return put(hash, { child: p.child, adult: p.adult, start: x.name }, `Leads to ${p.name} · ${x.label}.`);
  }
  function setArrival(hash, name) {
    const z = of(hash), x = z && z.place && z.place.arrivals.find((y) => y.name === name);
    if (!x) return false;
    return put(hash, { child: z.child, adult: z.adult, start: x.name }, `Arrives at ${x.label}.${x.door ? "" : " No exit of the game arrives there: it may not work."}`);
  }
  const arrivalRows = (o, mark = "") => { const z = of(o.hash); return z && z.place ? z.place.arrivals.map((x) => ({ label: mark + arrivalWords(x), on: x.name === z.start, run: () => { setArrival(o.hash, x.name); } })) : []; };
  const placeRows = (o) => { const z = of(o.hash), now = z && z.place; return places.map((p) => ({ label: p.name, on: !!now && now.id === p.id, run: () => { setPlace(o.hash, p.id); } })); };
  const offs = [];
  if (addMenuItem) {
    offs.push(addMenuItem({ id: "load-zone-leads", quick: true, tag: (objs) => (of(objs[0].hash).start ? null : "pick"),
      when: (objs) => objs.length === 1 && canPick(objs[0]),
      label: (objs) => `Leads to: ${words(objs[0].hash).replace(/^Leads /, "")}`,
      choices: (objs) => [...arrivalRows(objs[0], "↳ "), ...placeRows(objs[0])] }));
    offs.push(addMenuItem({ id: "load-zone-arrival", tag: () => null,
      when: (objs) => objs.length === 1 && canPick(objs[0]) && !!(of(objs[0].hash) || {}).place,
      label: (objs) => { const z = of(objs[0].hash); return `Arrives at: ${z.arrival ? z.arrival.label : z.start}`; },
      choices: (objs) => arrivalRows(objs[0]) }));
  }
  return { ready, places: () => places.slice(), isZone, isExit, of, words, setPlace, setArrival, dispose: () => { for (const f of offs) if (typeof f === "function") f(); } };
}

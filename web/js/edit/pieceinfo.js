// What the build can and can't do with the game's own pieces, told up front (MAKER.md section 20).
// The server's GET /api/pieceinfo?set=<Area>/<Set> → {set, pieces: {"0x<hash>": {type, move: {ok, note?, why?},
// delete: {ok, note?, why?}}}}: only pieces with something to say are listed; any other game piece moves and deletes
// like a placed one. Read once per area (when it loads), kept for the session.
//   ok false + why   refused: the menu greys the item with `why`, Delete leaves the piece and says why
//   ok true + note   allowed, with a catch: one plain line at the top of the piece's menu
// A piece placed in this mod (an add) has nothing to say.
// MAKER 24 and 25: an entry may also carry `settings` and `options` (enemycard.js), and the answer may have
// `types: {<actor type>: {settings?, options?}}` for what every piece of a type supports (placed ones too): ofType(t).
//   installPieceInfo(editor, changes) → {load(set?), of(a), ofType(type), refused(a, what, {raw}), note(a), loaded(set?), dispose}
export function installPieceInfo(editor, changes) {
  const setKey = () => (editor.state.area && editor.state.set ? `${editor.state.area}/${editor.state.set}` : null);
  const sets = new Map();   // set → {pieces} | Promise | null (could not be read)
  const game = (a) => !!a && !a.added && typeof a.hash === "string" && !a.hash.startsWith("@") && !(editor.objects.original && !editor.objects.original(a.hash));

  function load(set = setKey()) {
    if (!set || !editor.api || !editor.api.get) return Promise.resolve(null);
    const had = sets.get(set);
    if (had && typeof had.then === "function") return had;
    if (had) return Promise.resolve(had);
    const p = editor.api.get(`/api/pieceinfo?set=${encodeURIComponent(set)}`).then((r) => {
      const pieces = new Map(Object.entries((r && r.pieces) || {}).map(([k, v]) => [k.toLowerCase(), v]));
      const out = { pieces, types: new Map(Object.entries((r && r.types) || {})) };
      sets.set(set, out);
      return out;
    }, () => { sets.delete(set); return null; });   // (tried again on the next load)
    sets.set(set, p);
    return p;
  }
  // what the server says about a game piece of the loaded area: {type, move, delete} or null
  function of(a) {
    if (!game(a)) return null;
    const s = sets.get(setKey());
    return (s && s.pieces && s.pieces.get(String(a.hash).toLowerCase())) || null;
  }
  // why "move" / "delete" is refused for this piece, or null (allowed). A piece the user unlocked (the level's own list,
  // changes.isUnlocked) is refused nothing: the build's word stays in its note and in the Problems tab. `raw`: the word anyway
  const freed = (a) => { try { return !!(a && changes && changes.isUnlocked && changes.isUnlocked(a.hash)); } catch (e) { return false; } };
  function refused(a, what, { raw = false } = {}) {
    if (!raw && freed(a)) return null;
    const i = of(a), x = i && i[what];
    return x && x.ok === false ? x.why || "The build can't do this to this object." : null;
  }
  // the one plain line for the top of its menu: a refusal first, else a catch of moving or deleting
  function note(a) {
    const i = of(a);
    if (!i) return null;
    for (const w of ["delete", "move"]) if (i[w] && i[w].ok === false) return i[w].why || null;
    return (i.move && i.move.note) || (i.delete && i.delete.note) || null;
  }
  const offs = [];
  if (editor.on) offs.push(editor.on("layout:loaded", () => { load(); }));
  if (setKey()) load();
  return {
    load, of, refused, note,
    ofType: (type, set = setKey()) => { const s = sets.get(set); return (s && s.types && s.types.get(String(type))) || null; },
    loaded: (set = setKey()) => { const s = sets.get(set); return !!s && typeof s.then !== "function"; },
    dispose() { for (const o of offs) { try { o(); } catch (e) { /* ignore */ } } },
  };
}

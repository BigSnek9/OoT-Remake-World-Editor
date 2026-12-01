"""The one "When Link comes back" setting of an enemy (MAKER 34, MAKER 33 point 6): `remember` "back" | "done" on a change (an `add`, a `tune`, a `set` of the enemy).

    back  the enemy is there again every time Link comes back to the area. This is what the game does for a placement that has no saved kill, and **every enemy the editor adds is
          such a placement** (a new `Hash` has no `Bool64bitKey` row, so nothing is ever recorded: tasks/specs/saving.md, "a new enemy returns anyway"), so for an added enemy
          "back" needs nothing. A **game placement** that the document keeps is different: its kill is recorded (row reset type 280), so "back" swaps it for the game's own
          `_AlwaysRespawn` actor where there is one (Armos, Shabom, ReDead, Stalfos): the files differ in exactly one thing, the death procedures table
          (`IsSetRespawnFlagToFalse` false: the kill is never recorded) and the ActorGameDataSetting (`AlwaysRespawn`, not `BancResetNoItemWarp`); the ReDead also has
          `RedeadParam.IsRespawn`. It does NOT ignore a room-clear flag; it never sets the kill flag. Weak / For-a-child Stalfos and every other kind have no such actor.
    done  stays beaten: a saved flag (a `Bool64bitKey` row for the placement). Not built: the saved-flag step waits for proof in the game (the API says so).

Not seen in the game: the swap is built from the game's own actors."""
from . import enemyset, options
from .build import W, hexh, parse_hash


def actor_for(t):
    """the game's _AlwaysRespawn actor for the enemy type `t` (a variant of it counts), or None"""
    return options.RESPAWN_ACTORS.get(enemyset.base_of(t) or t)


def make_back(b, lay, a, h, touched=None):
    """a game placement made to come back every visit -> a log text. An enemy the document added is left as it is: it comes back anyway."""
    t = str(a["Gyaml"])
    if (touched if touched is not None else getattr(b, "touched_all", {}).get(lay.id, {})).get(h) == "add":
        return f"{t} {hexh(h)}: an enemy you added comes back every visit anyway"
    base = enemyset.base_of(t)
    if base is None and t in options.RESPAWN_ACTORS.values(): return f"{t} {hexh(h)}: already comes back"
    new = options.RESPAWN_ACTORS.get(base or t)
    if new is None: return None
    if base is not None:     # (it has its own numbers: a copy of the _AlwaysRespawn actor with the same numbers)
        old = b.variants.get(t)
        if old is None: return None
        v = enemyset.variant_name(new, old[1])
        b.variants[v] = (new, old[1])
        a["Gyaml"] = v
    else:
        a["Gyaml"] = new
    return f"{t} {hexh(h)}: comes back every visit (the game's {a['Gyaml']})"


def apply_all(b, changes, layouts, made, warn, touched):
    """after all changes: every change that says `remember` for an enemy that is a game placement. (log lines)"""
    out = []
    for c in changes:
        r = c.get("remember")
        if c.get("op") == "trigger" or r not in ("back", "done"): continue
        try:
            area, name = b.set_id(c.get("set"))
            lay = layouts.get(f"{area}/{name}")
            h = parse_hash(made[str(c["id"])], made) if c.get("op") == "add" else parse_hash(c.get("hash"), made)
        except Exception:
            continue
        w, a = lay.find(h) if lay is not None else (None, None)
        if a is None or not str(a["Gyaml"]).startswith("Enemy_"): continue
        if r == "done": continue      # (the info line `remember-not-built` is said where the change is applied)
        text = make_back(b, lay, a, h, touched.get(lay.id, {}))
        if text is None:
            warn.append(W("info", "remember-no-actor", f"The game has no 'comes back every time' version of this {a['Gyaml']}: it keeps the game's own rule.", change=str(c.get("id")), set=lay.id, hash=h))
        else:
            out.append(f"[{c.get('id')}] {lay.id}: {text}")
    return out

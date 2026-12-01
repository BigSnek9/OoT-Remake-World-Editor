"""WHAT LIGHT EACH OBJECT GETS, CHOSEN PER OBJECT (a design decision, 2026-11-24: baked light for
switches and other objects, chosen per object: what is baked and what is not).

The game lights a placed piece in one of two ways (tasks/atlas/look.md "Baked-lit or probe-lit"; FINDINGS):
  - BAKED: a material with `o_enable_bake_texture` reads the area's baked light pictures at the piece's entry in the bake table (oot/bakeentry.py).
    That light was made for where the piece stands, and stays there: a switch that sinks or a block that slides keeps the light of its first spot.
  - LIVE: a material with the option off reads the area's light probes where the piece is now, as pots, chests and enemies do (oot/probelit.py).
And the ground's baked light holds the shadow of every piece the bake counts (lightbake.bakes: Bakeable, or a Tree_ type); a piece that moves
away leaves its shadow behind (oot/groundlight.py makes the ground's light again where the level changed what shades it).

THE CHOICE, `"light"` on the piece's `tune` change (left out: Auto):
  - Auto (as before): a piece the level adds is turned Live where the game has the shader for it, the rest gets a Baked entry; it shades the
    ground's baked light when its type does in the game. A game piece: as the game has it.
  - "live": its model reads the light probes, and it casts no baked shadow on the ground. Materials the game has no probe shader for keep a Baked
    entry (or they would be black indoors).
  - "baked": its model is left baked-lit and it gets a Baked entry (a piece the level adds; a game piece has the game's own).
  - "none": the build gives it no light of its own: the model not turned, no new entry, and no baked shadow on the ground.
ONE MODEL, ONE WAY: the probe-lit model is the type's own file (probelit HOW IT SHIPS), so every piece drawing that model in the level is lit the
same way. So a model is turned when one of its pieces is Live, or when one the level adds is on Auto and none is Baked or None. A model with
pieces set Live and others Baked or None is turned (Live wins), said in a warning; Auto pieces next to Baked or None ones go Baked with them.
"""
from . import probelit

CHOICES = ("live", "baked", "none")
GAME_CHOICES = ("live", "none")      # (a game piece has the game's own baked light: Baked is what it already has)
WORDS = {"live": "Live", "baked": "Baked", "none": "None", "auto": "Auto"}


def check(choice, ours):
    """the error for a choice that a piece cannot take, or None"""
    if choice not in CHOICES: return "light is live, baked or none"
    if not ours and choice not in GAME_CHOICES: return "a game object already has the game's baked light: light is live or none"
    return None


def model_type(b, sid, h, a):
    """the type whose model a piece draws (a solid copy draws its base's: probelit.added_types)"""
    return getattr(b, "clones", {}).get((sid, h)) or str(a.get("Gyaml", ""))


def plan(b, layouts, cat):
    """-> {"turn": {type: model}, "no_entry": {(set id, hash)}, "no_shadow": {(area, set name): {hash}}, "mixed": {type: [choices]}, "follow": {type}}"""
    choice = getattr(b, "light_choice", None) or {}
    by_model = {}      # model path (or type) -> {"types": set, "choices": set, "auto_add": bool}
    no_entry, no_shadow = set(), {}
    for lay in layouts.values():
        adds = {h for h, w in (getattr(b, "touched_all", {}) or {}).get(lay.id, {}).items() if w == "add"}
        mine = {h for (sid, h) in choice if sid == lay.id}
        for h in adds | mine:
            a = lay.find(h)[1]
            if a is None: continue
            t = model_type(b, lay.id, h, a)
            g = by_model.setdefault(cat.model.get(t) or t, {"types": set(), "choices": set(), "auto_add": False})
            c = choice.get((lay.id, h))
            if c is None:
                if h not in adds: continue
                g["auto_add"] = True
            else:
                g["choices"].add(c)
                if c == "none": no_entry.add((lay.id, h))
                if c in ("live", "none"): no_shadow.setdefault((lay.area, lay.name), set()).add(h)
            g["types"].add(t)
    turn, mixed, follow = {}, {}, set()
    for model, g in by_model.items():
        held = g["choices"] & {"baked", "none"}
        if "live" in g["choices"] or (g["auto_add"] and not held):
            for t in g["types"]: turn[t] = model
            if held:
                for t in g["types"]: mixed[t] = sorted(g["choices"])
        elif g["auto_add"]:
            follow |= g["types"]
    return {"turn": turn, "no_entry": no_entry, "no_shadow": no_shadow, "mixed": mixed, "follow": follow}


def kind(game, cat, t, first=None):
    """what the Light choice means for type `t`: {"model": it has one, "baked": its model has baked-lit materials, "live": the probes can light them all (True),
    some (False) or it has none (None), "shadow": it shades the ground's baked light (lightbake.bakes on a placement of it, `first`)}"""
    from . import lightbake as lb
    path = cat.model.get(t) if t else None
    out = {"model": bool(path), "baked": False, "live": None, "shadow": bool(lb.bakes(dict(first) if first else {"Gyaml": t}))}
    if not path: return out
    try: v = probelit.verdicts(game, path)
    except Exception: return out
    out["baked"] = bool(v["flip"] or v["keep"] or v["unknown"])
    if out["baked"]: out["live"] = not (v["keep"] or v["unknown"]) if v["flip"] else False
    return out


def routes(ApiError, game, index):
    """GET /api/objlight?types=a,b -> {"types": {type: kind}}; `index()` the build's Index (each type's first placement: its Bakeable)"""
    seen, held = {}, {}

    def get(q, body):
        names = [x for x in str(q.get("types", "") or "").split(",") if x][:200]
        if not names: raise ApiError(400, "bad-query", "send ?types=<type>,<type>")
        cat = probelit.catalog(game)
        out = {}
        for t in names:
            if t not in seen:
                if "ix" not in held: held["ix"] = index()      # (made once: the game's placements do not change while the server runs)
                from . import cut, solid
                base = solid.base_of(t) or cut.base_of(t) or t      # (a copy draws, and is baked as, its base: groundlight._base)
                first = held["ix"].first.get(base)
                seen[t] = kind(game, cat, base, first[2] if first else None)
            out[t] = seen[t]
        return 200, {"types": out}
    return {("GET", "/api/objlight"): get}

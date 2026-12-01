"""Which pieces go dark indoors when you add them, read from their models (a design decision, 2026-11-15: known for sure before testing, and every object
that won't light properly indoors marked).

There is: a material's shader option `o_enable_bake_texture` (FINDINGS, "Baked-lit or probe-lit"). 1 = the material takes its light from the area's baked light
pictures, which the game made for the places its own pieces stand in; a piece the editor adds has no entry there, so indoors (no sun) it gets no light. 0 or absent =
lit from the area's light probes, as pots, chests and enemies are: right anywhere. So a type is dark indoors when any material of its model has the option on.
It was seen in the game on the Stone Sign Board and the Spirit Warp Pad in the Fire Temple; that the same pieces are fine outdoors is not seen in the game.

`baked(game, cat, t)`: whether type `t` has such a material (False for a type with no model). The answers are kept in cache/lit.json by model file: the game's
files do not change (one copy of the game is read), and reading ~400 models takes a few seconds the first time.
`decorate(kit, game, cat)` (GET /api/kit): `darkIndoors: true` on each such piece, and on each option value whose own actor is one (a Torch's Model, a skin).
Since 2026-11-16 the build lights these pieces from the area's light probes wherever the game's shaders allow it (oot/probelit.py, one rule for every piece), so the
mark stays only on a piece with a part the rule cannot turn (`dark`): the warp pads' glass, Red Ice, the big halls, many field rocks and cliffs.
"""
import json
import os
import struct

from . import bfres

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(HERE, "cache", "lit.json")
OPTION = "o_enable_bake_texture"
WHY = ("May be dark indoors. The game can't light part of this object (glass, ice, some rocks and cliffs) from the room's light, so that "
       "part gets the area's own baked light instead. Not seen in the game yet.")      # (oot/bakeentry.py, 2026-11-16)      # (the rule was seen lighting fences and archways in the game, 2026-11-16)
_seen = None      # {model path: True / False}
_hash = None      # the option's name hash


def _load():
    global _seen
    if _seen is None:
        try:
            with open(CACHE, encoding="utf-8") as f: _seen = {k: bool(v) for k, v in json.load(f).items()}
        except (OSError, ValueError): _seen = {}
    return _seen


def _save():
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        tmp = CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(_seen, f)
        os.replace(tmp, CACHE)
    except OSError:
        pass      # (the answers are still in memory: the cache only saves the next start a few seconds)


def model_baked(game, d):
    """whether any material of the model file `d` (decompressed) is lit from the baked light pictures"""
    global _hash
    if _hash is None: _hash = next(h for h, n in bfres.hash_names(game).items() if n == OPTION)
    if d[:4] != b"FRES": return False
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    try:
        mdl = q(0x28)
        mats, n = q(mdl + 0x38), struct.unpack_from("<H", d, mdl + 0x6C)[0]
    except struct.error:
        return False
    for k in range(n):
        m = mats + k * 0xB0
        if d[m:m + 4] == b"FMAT" and bfres.shader_options(d, m).get(_hash) == "1": return True
    return False


def baked(game, cat, t, save=True):
    """whether the type `t`'s model has a baked-lit material: a piece of it added to an indoor area gets no light"""
    path = cat.model.get(t) if t else None
    if not path: return False
    seen = _load()
    if path not in seen:
        try: seen[path] = model_baked(game, game.read(path)[0])
        except (OSError, ValueError, KeyError): return False      # (a model the game does not have: nothing to say)
        if save: _save()
    return seen[path]


def dark(game, cat, t, save=True):
    """whether a piece of type `t` the level adds stays (partly) dark indoors: its model is baked-lit and the build's probe-lit rule cannot turn all of it"""
    if not baked(game, cat, t, save): return False
    from . import probelit
    if not probelit.enabled(): return True
    try: return probelit.covers(game, cat, t, save) is not True
    except Exception: return True      # (the shader table could not be read: the mark as before)


def decorate(kit, game, cat):
    """the kit with `darkIndoors` on the pieces (and the option values) whose model is baked-lit (a copy); the kit as it is when the models cannot be read"""
    n0 = len(_load())
    try:
        out = []
        for p in kit.get("pieces", []):
            e = {}
            if dark(game, cat, p.get("type"), save=False): e["darkIndoors"] = True
            opts = p.get("options")
            if isinstance(opts, list):
                new = []
                for o in opts:
                    vals = o.get("values") if isinstance(o, dict) else None
                    if isinstance(vals, list):
                        o = dict(o, values=[dict(v, darkIndoors=True) if isinstance(v, dict) and dark(game, cat, v.get("actor") or v.get("type"), save=False) else v
                                            for v in vals])
                    new.append(o)
                e["options"] = new
            out.append(dict(p, **e) if e else p)
    except Exception:      # (the Toolbox still loads without the marks)
        return kit
    if len(_seen) != n0: _save()
    from . import probelit
    probelit._save()
    return dict(kit, pieces=out, darkIndoorsWhy=WHY)

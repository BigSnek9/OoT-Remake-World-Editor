"""ONE RULE FOR THE PIECES THAT GO DARK INDOORS (a design decision, 2026-11-16).

Why a piece is black (FINDINGS, "Baked-lit or probe-lit"): a material whose shader option `o_enable_bake_texture` is on takes its light from the area's baked light
pictures, made for the game's own pieces where they stand. A piece the editor adds has no entry there, so indoors (no sun) it gets none. With the option off a material
is lit from the area's light probes, as pots, chests and enemies are: right anywhere.

THE RULE. For every type the level adds (a solid copy counts as its base: it draws the base's model), each baked-lit material of its model has the option turned off,
where the game already compiled the shader for that: the model shader's variations are built ahead, one per option set the game's own materials use (the shader's
key table, Shader/Model.Product.110...bfsha), so a material is turned only when EVERY variation it can use exists with the option off (the engine's own `gsys_*`
options left out of the comparison: it sets them itself). A material with no such variation stays as it is, and the build says which.

HOW IT SHIPS. The type's own model file, same name and same size (one bit per material): FINDINGS, "Two ways to ship a flipped model", (a). No new name and no size
row. The price: while the level is installed, the game's own pieces of those types are lit from the probes too (lit, a little differently).
A copy of the model for the new pieces alone was tried by the recolour work and never loaded reliably.

`verdicts(game, path)` -> {"flip": [material names], "keep": [names it cannot turn], "unknown": [names this reading cannot place]} (cached in cache/probelit.json).
`files(game, types, cat)` -> ([{path, data, dict_id, original_size}], report). `covers(game, cat, type)` -> True / False / None (no baked material).
NOT SEEN IN THE GAME: that the engine picks the variation from the options at load (no cached key in the material was found), and that the pieces look right.
Off with ZMAKER_PROBELIT=0."""
import itertools
import json
import os
import struct

from . import bfres

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(HERE, "cache", "probelit.json")
SHADER = "Shader/Model.Product.110.product.Nin_Ounce_NVN2.bfsha.zs"
OPTION = "o_enable_bake_texture"
SM = 0x80      # (the file's shading model "model": FINDINGS)
VERSION = 3      # (2: the option names the game's name list lacks are learned, see names(); 3: light-path companions turned too, see turn())
_table = None
_learned = None
_seen = None


def enabled():
    return os.environ.get("ZMAKER_PROBELIT", "1") != "0"


def _str(d, p):
    n = struct.unpack_from("<H", d, p)[0]
    return d[p + 2:p + 2 + n].decode("latin1")


def table(game):
    """the model shader's static options and its compiled variations (experiments/shader_variations.py, bake_flip_census.py)"""
    global _table
    if _table is not None: return _table
    import numpy as np
    d = game.read(SHADER)[0]
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    n_static = struct.unpack_from("<H", d, SM + 0xE4)[0]
    n_prog, klen_s, klen_d = struct.unpack_from("<HBB", d, SM + 0xE8)
    opts_at, keys_at = q(SM + 8), q(SM + 0x90)
    opts = {}
    for i in range(n_static):
        o = opts_at + i * 0x28
        dic = q(o + 8)
        default = struct.unpack_from("<H", d, o + 0x1A)[0]
        mask, idx, shift = struct.unpack_from("<IBB", d, o + 0x20)
        cnt = struct.unpack_from("<i", d, dic + 4)[0]
        opts[_str(d, q(o))] = {"choices": [_str(d, q(dic + 8 + 16 * k + 8)) for k in range(1, cnt + 1)], "default": default, "mask": mask, "word": idx, "shift": shift}
    K = np.frombuffer(d, dtype="<u4", count=n_prog * (klen_s + klen_d), offset=keys_at).reshape(n_prog, klen_s + klen_d)
    SK = np.unique(K[:, :klen_s], axis=0)
    M = np.zeros(klen_s, dtype=np.uint32)
    for nm, o in opts.items():
        if not nm.startswith("gsys_"): M[o["word"]] |= np.uint32(o["mask"])
    proj = {}
    for r in SK: proj.setdefault((r & M).tobytes(), []).append(r)
    _table = {"opts": opts, "klen": klen_s, "full": {r.tobytes() for r in SK}, "proj": proj, "M": M, "np": np}
    return _table


def names(game):
    """{option name hash: name}: the game's name list (bfres.hash_names), plus the options it lacks, learned from the game's own materials. The list names every
    model shader option but one (`ns_texture0_texcoord`, 2026-11-16), and the materials carry one hash it does not name. Each unnamed hash is given the unnamed option
    under which the game's own materials that carry it all match a compiled variation (they must: the game draws them). Without this a material that sets the option
    was read as having the default, matched no variation, and was left dark (a Land_HrlField_Stone_B_04 rock placed in the Lost Woods)."""
    global _learned
    hn = dict(bfres.hash_names(game))
    if _learned is None:
        seen = _load_names()
        _learned = seen if seen is not None else _learn(game, hn)
    hn.update(_learned)
    return hn


def _learn(game, hn):
    t = table(game)
    known = set(hn.values())
    cands = [n for n in t["opts"] if n not in known and not n.startswith("gsys_")]
    out, samples = {}, {}
    if not cands: return out
    from . import level
    for path in sorted(set(level.catalog(game).model.values())):
        try: d = game.read(path)[0]
        except OSError: continue
        for m in _materials(d):
            try: so = bfres.shader_options(d, m)
            except (struct.error, IndexError, UnicodeDecodeError): continue
            miss = [k for k in so if k not in hn]
            if len(miss) == 1 and len(samples.setdefault(miss[0], [])) < 40: samples[miss[0]].append(so)
        if samples and all(len(v) >= 40 for v in samples.values()) and len(samples) >= len(cands): break
    for h, sos in samples.items():
        fits = []
        for c in cands:
            ok = 0
            for so in sos:
                named = {hn.get(k, c if k == h else None): v for k, v in so.items()}
                named.pop(None, None)
                k_ = _key(t, named)
                if k_ is not None and t["proj"].get((k_ & t["M"]).tobytes()): ok += 1
            if ok == len(sos): fits.append(c)
        if len(fits) == 1: out[h] = fits[0]      # (only when exactly one option fits every sample)
    _save_names(out)
    return out


def _key(t, so):
    np = t["np"]
    w = [0] * t["klen"]
    for nm, o in t["opts"].items():
        v = so.get(nm)
        if v is None: c = o["default"]
        elif v in o["choices"]: c = o["choices"].index(v)
        else: return None
        w[o["word"]] |= (c << o["shift"]) & o["mask"]
    return np.array(w, dtype=np.uint32)


def _family(t):
    """the on/off options of the light path a material may also turn, beside OPTION: the other bake and probe options (by name; the engine's own `gsys_*` left out)"""
    if "family" not in t:
        t["family"] = [n for n, o in t["opts"].items() if not n.startswith("gsys_") and n != OPTION and ("bake" in n or "probe" in n) and o["choices"] == ["0", "1"]]
    return t["family"]


def _set(t, row, sets):
    f = row.copy()
    for n, v in sets.items():
        o = t["opts"][n]
        f[o["word"]] = (f[o["word"]] & ~t["np"].uint32(o["mask"])) | t["np"].uint32((o["choices"].index(v) << o["shift"]) & o["mask"])
    return f


def turn(t, so):
    """the options to set on a material -> ("probe", None) lit from the probes already; ("flip", {option: value}) every variation it can use exists so set;
    ("keep", None) none found; ("unknown", None) no variation matches it at all.
    Tried in order: OPTION off alone; then with one or two of its light-path companions it stores (_family) turned too, fewest first (the census, 2026-11-16:
    `o_enable_bake_texture_fetch_on_vertex` off, or `o_enable_probe_fetch_vertex` on, made 14 more kit pieces whole). Each try needs EVERY variation of the
    material (the engine's `gsys_*` ones included) to exist so set: the engine may ask for any of them."""
    if so.get(OPTION) != "1": return "probe", None
    k = _key(t, so)
    mine = t["proj"].get((k & t["M"]).tobytes()) if k is not None else None
    if not mine: return "unknown", None
    stored = [n for n in _family(t) if n in so]
    for size in range(3):
        for extra in itertools.combinations(stored, size):
            sets = {OPTION: "0"}
            sets.update({n: ("0" if so[n] == "1" else "1") for n in extra})
            if all(_set(t, row, sets).tobytes() in t["full"] for row in mine): return "flip", sets
    return "keep", None


def verdict(t, so):
    """"probe", "flip", "keep" or "unknown" (see turn)"""
    return turn(t, so)[0]


def _materials(d):
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    if d[:4] != b"FRES": return []
    try:
        mdl = q(0x28)
        mats, n = q(mdl + 0x38), struct.unpack_from("<H", d, mdl + 0x6C)[0]
    except struct.error:
        return []
    return [mats + k * 0xB0 for k in range(n) if d[mats + k * 0xB0:mats + k * 0xB0 + 4] == b"FMAT"]


def _bit(d, m, h):
    """(byte offset, bit) of the boolean option `h` (its name hash) in the material at m, or None"""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    si = q(m + 0x10)
    a = q(q(si) + 0x40)
    if not a or not q(si + 0x28): return None
    n = struct.unpack_from("<I", d, a + 4)[0]
    names = [q(a + 8 + 16 * i + 8) for i in range(1, n + 1)]
    n_bool = struct.unpack_from("<H", d, si + 0x46)[0]
    ip = q(si + 0x38)
    idx = struct.unpack_from("<%dh" % n_bool, d, ip) if ip else range(n_bool)
    for i in range(n_bool):
        if 0 <= idx[i] < n and names[idx[i]] == h: return q(si + 0x28) + i // 8, i % 8
    return None


def flip(game, d):
    """(the model's bytes with the light-path options turned on every material that can take it (see turn), {"flip", "keep", "unknown"}: material names)"""
    t = table(game)
    hn = names(game)
    by_name = {nm: k for k, nm in hn.items()}
    out = bytearray(d)
    res = {"flip": [], "keep": [], "unknown": []}
    shared = {}      # block of option bits -> [(material name, verdict, [(byte, bit, value)])]: materials may share one block; it is turned only when all agree
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    for m in _materials(d):
        so = {hn.get(k, hex(k)): v for k, v in bfres.shader_options(d, m).items()}
        v, sets = turn(t, so)
        if v == "probe": continue
        nm = bfres._str(d, struct.unpack_from("<Q", d, m + 8)[0])
        bits = []
        for o, val in (sets or {}).items():
            at = _bit(d, m, by_name.get(o))
            if at is None: v = "unknown"; break
            bits.append((at[0], at[1], val))
        block = q(q(m + 0x10) + 0x28)
        if not block: res["unknown" if v == "flip" else v].append(nm)
        else: shared.setdefault(block, []).append((nm, v, tuple(sorted(bits)) if v == "flip" else None))
    for block, ms in shared.items():
        if all(v == "flip" for _, v, _ in ms) and len({b for _, _, b in ms}) == 1:
            for byte, bit, val in ms[0][2]:
                if val == "0": out[byte] &= ~(1 << bit) & 0xFF
                else: out[byte] |= 1 << bit
            res["flip"] += [nm for nm, _, _ in ms]
        else:      # (one of them cannot take it, or they would need different bits: the block stays)
            for nm, v, _ in ms: res["keep" if v == "flip" else v].append(nm)
    return bytes(out), res


def _file():
    try:
        with open(CACHE, encoding="utf-8") as f: r = json.load(f)
        return r if r.get("v") == VERSION else {}
    except (OSError, ValueError):
        return {}


def _load():
    global _seen
    if _seen is None: _seen = _file().get("models") or {}
    return _seen


def _load_names():
    n = _file().get("names")
    return {int(k, 16): v for k, v in n.items()} if isinstance(n, dict) else None


def _save_names(learned):
    global _names_saved
    _names_saved = {"%x" % k: v for k, v in learned.items()}
    _save()


_names_saved = None


def _save():
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        r = {"v": VERSION, "models": _load()}
        if _names_saved is not None: r["names"] = _names_saved
        elif _learned is not None: r["names"] = {"%x" % k: v for k, v in _learned.items()}
        with open(CACHE + ".tmp", "w", encoding="utf-8") as f: json.dump(r, f)
        os.replace(CACHE + ".tmp", CACHE)
    except OSError:
        pass


def verdicts(game, path, save=True):
    """{"flip", "keep", "unknown"} for the model file `path` (cached)"""
    seen = _load()
    if path not in seen:
        _, seen[path] = flip(game, game.read(path)[0])
        if save: _save()
    return seen[path]


def covers(game, cat, t, save=True):
    """for type `t`: None when its model has no baked-lit material (nothing to fix), True when the rule turns every one, False when one stays dark"""
    path = cat.model.get(t) if t else None
    if not path: return None
    try: v = verdicts(game, path, save)
    except (OSError, ValueError, KeyError, struct.error): return None
    if not (v["flip"] or v["keep"] or v["unknown"]): return None
    return not (v["keep"] or v["unknown"])


def catalog(game):
    """the actor database's type -> model (level.catalog: read once per game folder)"""
    from . import level
    return level.catalog(game)


def added_types(b, layouts):
    """the types the document adds (a solid copy as its base: it draws the base's model)"""
    out = set()
    for lay in layouts.values():
        for h, what in (getattr(b, "touched_all", {}) or {}).get(lay.id, {}).items():
            if what != "add": continue
            a = lay.find(h)[1]
            if a is None: continue
            out.add(getattr(b, "clones", {}).get((lay.id, h)) or str(a.get("Gyaml", "")))
    return out


def files(game, types, cat):
    """the turned model files for the added `types` -> ([{path, data, dict_id, original_size}], {"types": {type: {"model", "lit", "dark"}}})"""
    out, rep, done = [], {}, set()
    for t in sorted(set(types)):
        path = cat.model.get(t)
        if not path: continue
        d, did = game.read(path)
        new, res = flip(game, d)
        _load()[path] = res
        if not (res["flip"] or res["keep"] or res["unknown"]): continue
        rep[t] = {"model": path, "lit": res["flip"], "dark": res["keep"] + res["unknown"]}
        if res["flip"] and path not in done:
            done.add(path)
            out.append({"path": path, "data": new, "dict_id": did, "original_size": len(d)})
    _save()
    return out, {"types": rep}

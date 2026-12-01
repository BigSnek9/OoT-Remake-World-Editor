"""Recolour a placed enemy, per part (MAKER 35 item 3; research of 2026-11-13). UNTESTED in the game (files only).

WHAT IS COLOURED BY A VALUE. Every model material carries 129 shader parameters. Among them `ns_param_color0` ... `ns_param_color5` (float4, type 15; names read from the game's own table,
Shader/ExternalBinaryString.bfres.zs, oot.bfres.hash_names) are real colours: the Tektite's red and blue crystals differ in exactly `ns_param_color0` and `ns_param_color1` of the
material `Mt_Crystal` (0.54, 0.9, 1.0 against 0.0, 0.79, 0.79) and nothing else in the model; the Stalfos' flame hair is orange in its own `ns_param_color0/1/3` (0.60, 0.11, 0.01 ...) while
its six other materials hold neutral white (1, 1, 1, 1). 57 of the kit's enemies have at least one part with a colour that is not neutral: eyes, crystals, flames, gems, some bodies (the
Floormaster's, the Freezard's, the Bubble's). **A part whose colours are neutral gets its colour from its albedo picture** (`ns_albedo_select` = texture) and a neutral colour parameter is
not known to tint it: those need the picture re-encoded (the decoder is in oot/bntx.py, an encoder is not). So: per part for the parts that hold a colour, now.

HOW IT IS BUILT. A placed enemy with a colour is a variant actor (as for hit points, oot/enemyset.py): a copy of its pack whose ModelInfo points at a copy of its model, in which the
chosen float4 parameters are patched in place (`patch_model`): `Model/<variant>.<variant>.bfres.zs`. The animations are separate files (`..._Animation`) and are not copied. The game
loading a model under a name of ours is not known; the whole thing is marked untested until one is seen in the game."""
import os
import re
import struct

from . import asb, bfres, enemyset

ENABLED = os.environ.get("ZMAKER_RECOLOUR") == "1"        # (game test batch 16: a recoloured enemy CRASHED the game at area load (0xc0000005, write to guest 0x8, right after the variant model is taken; Tektite and Stalfos). OFF until a pen shows the fix works; the recheck pen is built with ZMAKER_RECOLOUR=1)
WHY_OFF = "Recolouring crashed the game, so it is switched off."
NEUTRAL = (1.0, 1.0, 1.0, 1.0)
PARAMS = tuple(f"ns_param_color{i}" for i in range(6))
WORDS = {"Eye": "Eyes", "Crystal": "Crystals", "Lens": "Lens", "Flame": "Flames", "Fire": "Fire", "Hair": "Hair", "Body": "Body", "Cloth": "Cloth", "Armor": "Armour"}
NO_PARTS = "This enemy has no glowing part to recolour: its colours come from its pictures, which can't be changed here yet."
_cache = {}


def model_project(game, t):
    """the model file stem of the enemy type `t` (its ModelInfo's ModelProjectName), or None"""
    files = enemyset._files(game, t)
    if not files: return None
    try:
        ap = asb._resolved(game, files, "Actor/%s.engine__actor__ActorParam.bgyml" % t)
        mi = asb._resolved(game, files, asb._bgyml_name(ap["Components"]["ModelInfoRef"]))
        return mi.get("ModelProjectName")
    except Exception:
        return None


def model_path(stem, fmdb=None): return f"Model/{stem}.{fmdb or stem}.bfres.zs"      # (the game names a model file <ModelProjectName>.<FmdbName>.bfres.zs: Enemy_Poe_BigCantera.Enemy_Poe_BigCantera_fracture.bfres.zs)


def fmdb_name(game, t):
    """the FmdbName of the enemy `t` (its ModelInfo): the second part of its model file's name and the name of the model inside it; None when unknown"""
    files = enemyset._files(game, t)
    if not files: return None
    try:
        ap = asb._resolved(game, files, "Actor/%s.engine__actor__ActorParam.bgyml" % t)
        return asb._resolved(game, files, asb._bgyml_name(ap["Components"]["ModelInfoRef"])).get("FmdbName")
    except Exception:
        return None


def _materials(game, d):
    names = bfres.hash_names(game)
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    mdl = q(0x28)
    mats, n = q(mdl + 0x38), struct.unpack_from("<H", d, mdl + 0x6C)[0]
    out = []
    for k, nm in enumerate(bfres.material_names(d)[:n]):
        m = mats + k * 0xB0
        found = {}
        for h, typ, at in bfres.material_params(d, m):
            pn = names.get(h)
            if pn in PARAMS and typ == 15 and at + 16 <= len(d): found[pn] = (at, struct.unpack_from("<4f", d, at))
        emissive = bfres.shader_options(d, m).get(next((h for h, v in names.items() if v == "ns_enable_emission"), 0)) == "1"
        out.append((nm, m, found, emissive))
    return out


def parts(game, t):
    """the parts of the enemy `t` that a colour value can recolour: [{"part": material, "label", "params": {name: [r, g, b, a]}, "emissive", "colour": [r, g, b]}]; [] when none"""
    t = enemyset.base_of(t) or t
    if t in _cache: return _cache[t]
    out = []
    stem = model_project(game, t)
    if stem:
        try:
            d = game.read(model_path(stem, fmdb_name(game, t) or stem))[0]
            for nm, m, found, emissive in _materials(game, d):
                used = {k: [round(x, 4) for x in v] for k, (_, v) in found.items() if tuple(round(x, 4) for x in v) != NEUTRAL}
                if not used: continue
                base = max(used.values(), key=lambda c: max(c[:3]))
                label = next((w for k, w in WORDS.items() if k.lower() in nm.lower()), re.sub(r"^Mt_", "", nm))
                out.append({"part": nm, "label": label, "params": used, "emissive": emissive, "colour": [round(x, 3) for x in base[:3]]})
        except Exception:
            out = []
    _cache[t] = out
    return out


def settings(game, t):
    """the card's data: {"available", "parts": [...], "proven": "no", "why"?}"""
    p = parts(game, t)
    out = {"available": bool(p) and ENABLED, "parts": p, "proven": "no", "label": "Colour",
           "hint": "Change the colour of its glowing parts (eyes, crystals, flames). Not tried in the game yet."}
    if not ENABLED: out["why"] = WHY_OFF
    elif not p: out["why"] = NO_PARTS
    return out


def colours(game, t, chosen):
    """{material: {param: [r, g, b, a]}} for the colours the maker chose {part: [r, g, b]}: each param keeps its own brightness and takes the chosen hue. ValueError in plain words"""
    have = {x["part"]: x for x in parts(game, t)}
    out = {}
    for part, c in (chosen or {}).items():
        if part not in have: raise ValueError(f"{part} is not a part of this enemy that can be recoloured")
        if not (isinstance(c, (list, tuple)) and len(c) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in c)):
            raise ValueError("a colour is [red, green, blue], each from 0 to 1")
        top = max(c) or 1.0
        out[part] = {k: [round(top and (v / top) * max(orig[:3]), 5) for v in c] + [orig[3]] for k, orig in have[part]["params"].items()}
    return out


def patch_model(game, d, edits):
    """the model file bytes `d` (decompressed) with each material's float4 parameters set: edits {material: {param: [r, g, b, a]}}"""
    d = bytearray(d)
    for nm, m, found, _ in _materials(game, bytes(d)):
        for k, val in (edits.get(nm) or {}).items():
            if k not in found: raise ValueError(f"{nm} has no {k}")
            struct.pack_into("<4f", d, found[k][0], *[float(x) for x in val])
    return bytes(d)


def model_file(game, t, edits, new):
    """(path, compressed bytes, dict id) of the recoloured copy of the enemy's model, named for the variant actor `new`"""
    base = enemyset.base_of(t) or t
    stem = model_project(game, base)
    fmdb = fmdb_name(game, base) or stem
    raw, did = game.read(model_path(stem, fmdb))
    data = patch_model(game, raw, edits)
    return model_path(new), data, did       # (<new>.<new>: batch 19/20's naming, which LOADS (the Bubble showed green); <new>.<original FmdbName> (0ca4a36) crashed every variant at area load. The variant's ModelInfo keeps the original FmdbName)


def companions(game, t, new):
    """[(path, bytes, dict id)] the files that sit beside the model under its stem (`Model/<stem>.anim.bfres.zs`: the colour animations a ModelInfo's ModelVariationAnims names; a
    `.<Other>.bfres.zs` second model), copied under the variant's name `new`. The `<stem>_Animation...` files are named by the enemy's AnimationParam, not by the model: not copied."""
    stem = model_project(game, enemyset.base_of(t) or t)
    main = os.path.basename(model_path(stem, fmdb_name(game, enemyset.base_of(t) or t) or stem))
    folder = os.path.join(game.folder, "romfs", "Model")
    out = []
    for fn in sorted(os.listdir(folder)):
        if not fn.startswith(stem + ".") or fn == main: continue
        raw, did = game.read("Model/" + fn)
        out.append((f"Model/{new}.{fn[len(stem) + 1:]}", raw, did))
    return out

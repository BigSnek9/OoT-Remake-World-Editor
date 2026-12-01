"""The LOOK of a kind (a design decision, 2026-11-14). Files only.

Many kinds share one model: a White Wolfos is the Wolfos model, a Black Iron Knuckle the silver one's, every Bubble the same skull. What makes the kind is in its
actor pack: `ModelInfo.ModelVariationAnims`, a material clip (`.fmab`: an FMAA clip of the model's anim file) held at ONE frame:

    Enemy_Wolfos_White        Enemy_Wolfos_Color              Frame 1      the body, eye and hair pictures swap to the `_White_` ones
    Enemy_IronKnuckle_Black   Enemy_IronKnuckle_Silver_Color  Frame 2      the armour's picture `.2`
    Enemy_Dekubaba_Withered   Enemy_Dekubaba_Color            Frame 1      the `_Withered_` pictures
    Enemy_Bubble_Red / Green / White / (Blue: no frame = 0)   Enemy_Bubble_Color   Frame 2 / 1 / 3 / 0    no picture swaps: three colour values change

`look(game, actor)` -> {"tex": {material name: colour picture}, "tint": {material name: "rrggbb"}, "eye": {material name: {"shift": (h, s, v), "scale": n}}} (each may be
empty), read from those files:
  tex   the picture the clip shows on that material at the kind's frame (sampler `_a0`, the colour picture), when the game has that picture;
  tint  for a clip that swaps NO picture (the Bubble): the first colour value it sets on the material (`COLOUR`: the one parameter all of these clips move as r, g, b;
        its name is a hash the files do not spell out, so "it is the colour" is read off its values: blue 0 0.5 1, green 0 0.9 0, red 0.84 0.07 0.18). The viewer
        multiplies the picture by it: a stand-in for the game's shader, not its exact look.
  eye   an eyeball's colour shift and sizes when the clip sets them (the same numbers bfres.eye_look reads from the model: the model holds ONE kind's eyes, the
        clip the others'). Checked 2026-11-14 against a game picture of a Kokiri girl: four Kokiri girls share one model; the clip gives 009 and 010 a shift of
        0.297 (green), 012 the model's own 0.52, 013 0.55. The clip also sets hair colours (two colour values on Mt_Hair, mixed by a picture the shader reads) and a second
        clip (`.fvbb`) says which hair parts show: neither is read yet.
A Keese lists THREE frames (0, 1, 2) on every kind and the game's code picks one by the bat's element; which is which is not in the files. PICK says it, as the
viewer already drew them (web/js/models.js ELEMENT): the fire bat's picture `.1` is the red one, the ice bat's `.2` the blue one.
Not here: flames, glows and frost. Those are effects the game plays on the actor, not part of its model."""
import os

from . import anim, bfres, byml
from .files import sarc_read

COLOUR = "e647277d46e8c1d8"
PICK = {"Enemy_Keese_Fire": 1, "Enemy_Keese_Ice": 2}      # (see the module doc)
_cache = {}


def _key(work_path):
    w = str(work_path).lstrip("?")
    if w.startswith("Work/"): w = w[len("Work/"):]
    return w[:-len(".gyml")] + ".bgyml" if w.endswith(".gyml") else w


def model_info(game, actor):
    """the actor's ModelInfo, its own keys over its parents' (in its pack), or {}"""
    try: files = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % actor)[0]))
    except (OSError, KeyError, ValueError): return {}
    name, seen, ref = "Actor/%s.engine__actor__ActorParam.bgyml" % actor, set(), None
    while name in files and name not in seen and ref is None:
        seen.add(name)
        ap = byml.read(files[name])[1]
        ref = (ap.get("Components") or {}).get("ModelInfoRef")
        name = _key(ap.get("$parent") or "")
    out, name, seen = {}, _key(ref or ""), set()
    chain = []
    while name in files and name not in seen:
        seen.add(name)
        d = byml.read(files[name])[1]
        chain.append(d)
        name = _key(d.get("$parent") or "")
    for d in reversed(chain): out.update({k: v for k, v in d.items() if k != "$parent"})
    return out


def _clip(game, actor, fmdb, name):
    for rel in anim.material_files(game, actor) + [f"Model/{fmdb}.anim.bfres.zs", f"Model/{fmdb}_Animation.anim.bfres.zs"]:
        try: d = game.read(rel)[0]
        except (OSError, KeyError, ValueError): continue
        if d[:4] == b"FRES" and any(c["name"] == name for c in anim.material_clips(d)): return anim.read_material_clip(d, name)
    return None


def look(game, actor):
    key = (game.romfs, actor)
    if key in _cache: return _cache[key]
    out = {"tex": {}, "tint": {}, "eye": {}}
    _cache[key] = out
    mi = model_info(game, actor)
    entries = [e for e in (mi.get("ModelVariationAnims") or []) if isinstance(e, dict) and e.get("Fmab")]
    if not entries: return out
    e = entries[min(PICK.get(actor, 0), len(entries) - 1)]
    frame = float(e.get("Frame") or 0.0)
    try: clip = _clip(game, actor, str(mi.get("FmdbName") or actor), os.path.basename(str(e["Fmab"]))[:-len(".fmab")])
    except Exception: clip = None
    if not clip: return out
    names = clip["textures"]
    swaps = False
    for m in clip["materials"]:
        for pt in m["patterns"]:
            if pt["sampler"] != "_a0": continue
            v = anim._meval(pt["curve"], frame) if pt["curve"] is not None else pt["constant"]
            if v is None: continue
            swaps = True
            i = int(round(v))
            if 0 <= i < len(names) and bfres.HAVE(names[i]): out["tex"][m["name"]] = names[i]
    val = lambda p, o: anim._meval(p["curves"][o], frame) if o in p["curves"] else p["constants"].get(o)
    for m in clip["materials"]:
        eye = {}
        for p in m["params"]:
            try: h = int(str(p["hash"]), 16)
            except ValueError: continue
            if h == bfres.EYE_IRIS_SHIFT:
                v = [val(p, o) for o in (0, 4, 8, 12)]
                if v[3] is None: v = v[:3]      # (the fourth number, the white's scale, when the clip sets it too)
                if all(x is not None for x in v): eye["shift"] = tuple(float(x) for x in v)
            elif h == bfres.EYE_IRIS_SCALE and val(p, 0) is not None:
                eye["scale"] = float(val(p, 0))
            elif h == bfres.EYE_IRIS_PICTURE and val(p, 0) is not None:
                eye["picture"] = float(val(p, 0))
        if eye: out["eye"][m["name"]] = eye
    if not swaps:
        for m in clip["materials"]:
            p = next((p for p in m["params"] if p["hash"] == COLOUR), None)
            if p is None: continue
            rgb = [anim._meval(p["curves"][o], frame) if o in p["curves"] else p["constants"].get(o) for o in (0, 4, 8)]
            if any(v is None for v in rgb): continue
            hi = max(max(rgb), 1e-6)
            rgb = [min(1.0, max(0.0, 0.35 + 0.65 * v / hi)) for v in rgb]      # (the colour's hue, kept light: the picture under it is the bone-white skull)
            out["tint"][m["name"]] = "%02x%02x%02x" % tuple(int(round(v * 255)) for v in rgb)
    return out

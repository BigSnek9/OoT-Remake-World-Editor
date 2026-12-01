"""BAKED LIGHT FOR NEW PIECES: an entry in the area's bake table (a design decision, 2026-11-16: a new piece gets
its own baked light). For the materials the probe-lit rule (oot/probelit.py) cannot turn: the game has no probe-lit shader for them, so they keep sampling the
area's baked light pictures, and a piece the game does not list there gets none (black indoors and in the Lost Woods).

THE TABLE (oot/bake.py; read from all 2,037 cells of the game, 2026-11-16): Bake/Scene/<set>_G[1]_<x>_<y>.bkres.zs is a SARC with bkdat.byaml; two data
elements (DataType 3: the ambient-occlusion picture; 5: the light pictures), each listing the same entries ("ModelElements"):
  {Guid "<the placed piece's Hash, decimal>_0", ModelName <its model's Fmdb name>, OriginalMaterialCount <the model's material count>,
   MaterialElements [{MaterialName, OriginalMaterialIndex, TexcoordOffset {X, Y}, TexcoordScale {X, Y}, TextureIndex, TextureIndex1}]}
one material element per baked-lit material, in material order (350 of 350 game entries rebuilt exactly from their models that way). A material's light
is read at uv = its `bake` vertex coordinates x TexcoordScale + TexcoordOffset in the cell's pictures. Every Guid is in one cell per level of detail
(G_ level 0, G1_ level 1); the entries are in text order except in level-1 cells made of several sorted runs (so the game does not search them in order).

THE RULE, for every piece the level adds whose model (as this build ships it) still has a baked-lit material, in each level of detail of its set:
  - the cell: the one holding the nearest game piece listed there (the game's own pieces are in their nearest listed neighbour's cell 97% of the time;
    the rest sit on cell borders);
  - the light: the rectangles of a piece of the same model in that cell when there is one (the same light pattern); else one well-lit spot (the 75th
    percentile of ambient occlusion) inside the nearest listed piece's own rectangle, with scale 0: the whole piece takes that spot's light, even.
  Cells whose pictures are not in the game are left alone (the game has no picture there to point at).
BAKEABLE. A piece given an entry is placed with Bakeable true. Seen in the game (2026-11-16, Hyrule Field): solid copies (Bakeable false) of two
Zora cliffs, their entries pointing at well-lit spots (ambient occlusion 234-253 of 255, the outdoor mask full), were near-black in full sun: the game did
not light them from their entries. The game's own files: every one of its 61,923 placements of a baked-lit type has Bakeable true (56,897 of them in Dynamic
layouts), and so does every piece listed in a bake table. That includes pieces on the moving body set the solid copies use (Obj_DodongoCave_HugeBone_A_02,
Ptm_ObjKinematicLarge_01, listed in its cell) and moving pieces with no body in the area's collision (a Bottom of the Well and a Lizalfos-room shutter), so
Bakeable true does not stand in the way of a piece's own body. The solid recipe's Bakeable false was never needed by a test: it was copied from an
experiment (FINDINGS test 2: Bakeable false did not give a moved scenery piece collision of its own). A copy whose every material the probes light keeps it false.
Nothing else changes: the model, the rest of the piece. NOT SEEN IN THE GAME: that a piece so placed is lit, and that a solid copy so placed still blocks
Link. Off with ZMAKER_BAKEENTRY=0 (no entries, Bakeable as before)."""
import bisect
import copy
import os
import re
import struct

from . import bfres, byml, probelit
from .files import sarc_read, sarc_write

CELL = re.compile(r"^(.*)_G(1?)_(\d+)_(\d+)\.bkres\.zs$")
DIR = "Bake/Scene"
_cells, _members, _ao = {}, {}, {}


def enabled():
    return os.environ.get("ZMAKER_BAKEENTRY", "1") != "0"


def cells(game, sname):
    """{lod "0"/"1": [cell file paths]} of a set"""
    key = (game.romfs, sname)
    if key not in _cells:
        out = {}
        folder = game.path(DIR)
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            m = CELL.match(f)
            if m and m.group(1) == sname: out.setdefault(m.group(2) or "0", []).append(f"{DIR}/{f}")
        _cells[key] = out
    return _cells[key]


def _read(game, rel):
    arc = sarc_read(game.read(rel)[0])
    return arc, byml.read(arc["bkdat.byaml"])


def members(game, rel, positions):
    """[(position, Guid)] of the game's own pieces listed in a cell, from the set's original layout (`positions`: {hash: [x, y, z]})"""
    key = (game.romfs, rel)
    if key not in _members:
        d = _read(game, rel)[1][1]
        out = []
        for i, me in enumerate(d["DataElements"][0]["ModelElements"]):
            p = positions.get(int(str(me["Guid"]).rsplit("_", 1)[0]))
            if isinstance(p, list) and len(p) == 3: out.append(([float(v) for v in p], str(me["Guid"])))
        _members[key] = out
    return _members[key]


def ao(game, name):
    """the ambient-occlusion picture (R of the BC5 d0 texture) as rows of 0-255, or None when the game does not have it"""
    key = (game.romfs, name)
    if key not in _ao:
        rel = f"Tex/{name}.bntx.zs"
        if not os.path.exists(game.path(rel)): _ao[key] = None
        else:
            import numpy as np
            from . import bntx
            w, h, px = bntx.decode(game.read(rel)[0], max_dim=1 << 15)
            _ao[key] = np.frombuffer(px, np.uint8).reshape(h, w, 4)[..., 0]
    return _ao[key]


def _spot(pic, off, sc):
    """(u, v) within [0, 1] of the rectangle: its texel at the 75th percentile of ambient occlusion (its centre if the picture is missing)"""
    if pic is None: return 0.5, 0.5
    import numpy as np
    h, w = pic.shape
    x0, x1 = int(off["X"] * w), int(np.ceil((off["X"] + sc["X"]) * w))
    y0, y1 = int(off["Y"] * h), int(np.ceil((off["Y"] + sc["Y"]) * h))
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, max(x1, x0 + 1)), min(h, max(y1, y0 + 1))
    block = pic[y0:y1, x0:x1].astype(np.float64)
    if block.size == 0: return 0.5, 0.5
    want = np.percentile(block, 75)
    yy, xx = np.unravel_index(np.abs(block - want).argmin(), block.shape)
    fu = ((x0 + xx + 0.5) / w - off["X"]) / sc["X"] if sc["X"] else 0.5
    fv = ((y0 + yy + 0.5) / h - off["Y"]) / sc["Y"] if sc["Y"] else 0.5
    return min(max(fu, 0.0), 1.0), min(max(fv, 0.0), 1.0)


def baked_materials(game, d):
    """[(index, name)] of a model's materials still lit from the baked pictures, and its material count"""
    hn = probelit.names(game)
    ms = probelit._materials(d)
    out = []
    for i, m in enumerate(ms):
        so = {hn.get(k, hex(k)): v for k, v in bfres.shader_options(d, m).items()}
        if so.get(probelit.OPTION) == "1": out.append((i, bfres._str(d, struct.unpack_from("<Q", d, m + 8)[0])))
    return out, len(ms)


def _fl(template, x):
    return type(template)(x) if isinstance(template, float) else x


def entry(cell_d, guid, model_name, mats, count, near_guid):
    """one entry per data element of the cell (same Guid, same materials): borrowed from a piece of the same model in the cell, else from the nearest
    listed piece's well-lit spot. -> ([entry per data element], how)"""
    des = cell_d["DataElements"]
    near_i = next(i for i, me in enumerate(des[0]["ModelElements"]) if str(me["Guid"]) == near_guid)
    want = set(mats)      # (the game's entry lists every baked material of the model; the build may have turned some to the probes: those are left out)
    same = next((i for i, me in enumerate(des[0]["ModelElements"]) if me.get("ModelName") == model_name
                 and want <= {(e["OriginalMaterialIndex"], e["MaterialName"]) for e in me["MaterialElements"]}), None)
    out = []
    for de in des:
        src = de["ModelElements"][same if same is not None else near_i]
        me = copy.deepcopy(src)
        me["Guid"] = guid
        if same is not None:
            me["MaterialElements"] = [e for e in me["MaterialElements"] if (e["OriginalMaterialIndex"], e["MaterialName"]) in want]
        else:
            me["ModelName"] = model_name
            me["OriginalMaterialCount"] = type(src["OriginalMaterialCount"])(count)
            tmpl = src["MaterialElements"][0]
            els = []
            for i, n in mats:
                e = copy.deepcopy(tmpl)
                e["MaterialName"], e["OriginalMaterialIndex"] = n, type(tmpl["OriginalMaterialIndex"])(i)
                els.append(e)
            me["MaterialElements"] = els
        out.append(me)
    return out, ("same model" if same is not None else "nearest piece"), near_i


def files(game, b, layouts, wanted):
    """the bake cells the added pieces need an entry in -> ([{path, data, dict_id, original_size}], {"pieces": [...]})"""
    cat = probelit.catalog(game)
    edits, report, relaid = {}, [], set()      # rel -> [arc, (version, root, big_endian), dict_id, original size]; the sets whose layout changed (BAKEABLE)
    models = {}
    for lay in layouts.values():
        adds = [h for h, what in (getattr(b, "touched_all", {}) or {}).get(lay.id, {}).items() if what == "add"]
        if not adds: continue
        cs = cells(game, lay.name)
        if not cs: continue
        orig = {}
        for w in lay.rel:
            for a in byml.read(lay.orig[w])[1].get("Actors") or []:
                if "Hash" in a: orig[int(a["Hash"])] = a.get("Translate")
        for h in adds:
            if (lay.id, h) in (getattr(b, "room_lit", None) or {}): continue      # (a placed room's piece with its own room's light: oot/roomlight.py)
            if (lay.id, h) in (getattr(b, "light_plan", None) or {}).get("no_entry", ()): continue      # (its Light set to None: oot/objlight.py)
            a = lay.find(h)[1]
            if a is None or not isinstance(a.get("Translate"), list): continue
            t = getattr(b, "clones", {}).get((lay.id, h)) or (getattr(b, "cuts", {}).get((lay.id, h)) or [None])[0] or str(a.get("Gyaml", ""))      # (a cut copy draws its base's model, cut: oot/cut.py)
            path = cat.model.get(t)
            if not path: continue
            if path not in models:
                d = wanted[path][0] if path in wanted else game.read(path)[0]
                models[path] = baked_materials(game, d)
            mats, count = models[path]
            if not mats: continue
            model_name = path.split("/")[-1].split(".")[1]
            p = [float(v) for v in a["Translate"]]
            done = []
            for lod, rels in sorted(cs.items()):
                best = None
                for rel in rels:
                    for q, gd in members(game, rel, orig):
                        dd = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (q[2] - p[2]) ** 2
                        if best is None or dd < best[0]: best = (dd, rel, gd)
                if best is None: continue
                _, rel, near_guid = best
                if rel not in edits:
                    raw, did = game.read(rel)
                    arc = sarc_read(raw)
                    edits[rel] = [arc, byml.read(arc["bkdat.byaml"]), did, len(raw)]
                arc, (v, d, be), did, size = edits[rel]
                des = d["DataElements"]
                if not all(os.path.exists(game.path(f"Tex/{n}.bntx.zs")) for de in des for n in de.get("TextureNames") or []): continue
                guid = f"{h}_0"
                if any(str(me["Guid"]) == guid for me in des[0]["ModelElements"]): continue
                new, how, near_i = entry(d, guid, model_name, mats, count, near_guid)
                if how == "nearest piece":
                    src = des[0]["ModelElements"][near_i]["MaterialElements"][0]
                    fu, fv = _spot(ao(game, des[0]["TextureNames"][0]), src["TexcoordOffset"], src["TexcoordScale"])
                    for de, me in zip(des, new):
                        s = de["ModelElements"][near_i]["MaterialElements"][0]
                        for e in me["MaterialElements"]:
                            for ax, f in (("X", fu), ("Y", fv)):
                                e["TexcoordOffset"][ax] = _fl(s["TexcoordOffset"][ax], s["TexcoordOffset"][ax] + f * s["TexcoordScale"][ax])
                                e["TexcoordScale"][ax] = _fl(s["TexcoordScale"][ax], 0.0)
                at = bisect.bisect([str(me["Guid"]) for me in des[0]["ModelElements"]], guid)      # (text order, as the game keeps them)
                for de, me in zip(des, new): de["ModelElements"].insert(at, me)
                done.append({"lod": lod, "cell": rel.split("/")[-1][:-9], "how": how})
            if not done: continue
            report.append({"set": lay.id, "hash": "0x%016x" % h, "type": t, "materials": [n for _, n in mats], "cells": done})
            if a.get("Bakeable") is not True:      # (a solid copy (false), or a Solid piece baked as still scenery (no key, oot/stillbake.py): see BAKEABLE)
                a["Bakeable"] = True
                report[-1]["bakeable"] = True
                relaid.add(lay.id)
    out = []
    for rel, (arc, (v, d, be), did, _) in edits.items():
        arc = dict(arc)
        arc["bkdat.byaml"] = byml.write(d, v, be)
        data = sarc_write(arc)
        out.append({"path": rel, "data": data, "dict_id": did, "original_size": len(game.read(rel)[0])})
    return out, {"pieces": report, "relaid": sorted(relaid)}

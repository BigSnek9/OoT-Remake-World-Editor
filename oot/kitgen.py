"""Kit pieces from the game's data (MAKER.md 11): a piece's size, bounds and magnets are measured from its model, the
placement counts come from the layouts, nothing is typed by hand except the name. Used by `python -m oot.kitgen`
(run from map_editor with -X utf8 -I) to append candidate pieces to kit/kit.json; the maker reviews their thumbnails.

  piece(game, cat, idx, type, id, name, category, **extra) -> kit piece dict (kit.problems-clean for that type)
  pick_rocks(game, cat, idx)  -> boulder / rock-formation types (data-driven: scenery rocks with a Physical shape, placed
                                 often, a few sizes per region)
  co_placed(game, ...)        -> parts the game always places together (identical relative offsets, repeated)
"""
import collections
import json
import math
import os
import re

from . import bfres, build, kit, level, solid
from .files import Game

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(HERE, "kit", "kit.json")
REGIONS = {"HrlField": "Hyrule Field", "Kokiri": "Kokiri Forest", "Kakariko": "Kakariko", "GerudoValley": "Gerudo Valley",
           "Gerudo": "Gerudo", "DeathMtTrail": "Death Mountain", "DeathMtCrater": "Death Mountain Crater",
           "ZoraFountain": "Zora's Fountain", "ZoraRiver": "Zora's River", "Zora": "Zora's Domain",
           "Graveyard": "Graveyard", "GanonCastle": "Ganon's Castle", "HrlCastle": "Hyrule Castle",
           "RoyalFamilyTomb": "Royal Tomb", "LonLon": "Lon Lon Ranch", "LakeHrl": "Lake Hylia", "SacredForest": "Sacred Forest"}
MAX_ROCK = 14.0   # (m: bigger formations are whole hills, not pieces)


def measure(game, cat, typ):
    """the model's [min, max] box, rounded to the millimetre (None when it has no decodable model)"""
    if typ.startswith("Enemy_") and typ in cat.bounds:   # (skinned meshes: the catalogue box, as the kit test expects for enemies)
        lo, hi = cat.bounds[typ]
        return [round(v, 3) for v in lo], [round(v, 3) for v in hi]
    rel = cat.model.get(typ)
    if not rel: return None
    shapes = bfres.read(game.read(rel)[0])
    shapes = [s for s in shapes if not any(h in s["name"] for h in HIDDEN)] or shapes      # (the box of what is seen: tests/test_kit_solid.py, the same list)
    ps = [p for s in shapes for p in s["positions"]]
    if not ps: return None
    lo = [round(min(p[i] for p in ps), 3) for i in range(3)]
    hi = [round(max(p[i] for p in ps), 3) for i in range(3)]
    return lo, hi


HIDDEN = ("Probe", "shadowProxy", "ShadowProxy", "billboard", "trunk_lod")   # (shapes nobody sees up close: light probes, shadow stand-ins, far-away cards)


def region(typ):
    body = typ.split("_", 1)[1] if "_" in typ else typ
    for k in sorted(REGIONS, key=len, reverse=True):
        if body.startswith(k): return REGIONS[k]
    return None


def piece(game, cat, idx, typ, pid, name, category, turn=45, grid=0.5, dynamic=None, note=None, **extra):
    box = measure(game, cat, typ)
    if box is None: raise ValueError(f"{typ} has no model to measure")
    lo, hi = box
    size = [round(hi[i] - lo[i], 3) for i in range(3)]
    n = sum(idx.count.get(typ, {}).values())
    areas = len(idx.areas.get(typ, {}))
    scenery = typ.startswith("Land_")
    recipe = scenery and solid.problem(game, typ) is None
    p = {"id": pid, "type": typ, "name": name, "category": category, "dynamic": dynamic or {}, "size": size,
         "bounds": [lo, hi], "pivot": "bottom", "grid": grid, "turn": turn,
         "solid": "recipe" if recipe else "unknown", "proven": "files"}
    if category in kit.LARGE_CATS and (max(size[0], size[2]) > 4 or size[1] > 4):
        p["large"] = f"{max(size[0], size[2]):.1f} x {size[1]:.1f} m: one {name.lower().split(' (')[0]}"
    if lo[1] < -0.02 < hi[1]:   # (a base magnet only where the model sinks below its box: the ground is the origin)
        clamp = lambda v, l, h: round(min(max(v, l), h), 3)
        p["magnets"] = [{"p": [clamp(0.0, lo[0], hi[0]), 0.0, clamp(0.0, lo[2], hi[2])], "n": [0, -1, 0], "kind": "base",
                         "special": True}]
    p["note"] = note or (f"{n} placements in {areas} area{'s' if areas != 1 else ''}"
                         + ("; scenery, made solid by the solid-clone recipe (collision of a baked area piece is not a "
                            "new piece's)" if recipe else ""))
    p.update(extra)
    return p


ROCK = re.compile(r"^Land_(\w+?)_(Rock|Stone|MediumRock|RockMossy)(_|$)")
NOT_ROCK = re.compile(r"Paving|Flag|Pillar|Arch|LimeStone|Wall|Ceiling|Cliff|Small|Obstacles|Rolling|Bridge|Step|Rubble")


def pick_rocks(game, cat, idx, per_region=4, min_count=12):
    """[(type, region)]: scenery rocks with a Physical shape, placed often, 1.2 to MAX_ROCK m across and at least 0.6 m
    high, evenly spaced sizes, smallest to largest, per region (so every region offers a few sizes)"""
    byreg = collections.defaultdict(list)
    for t, c in idx.count.items():
        if not ROCK.match(t) or NOT_ROCK.search(t) or t not in cat.bounds: continue
        if sum(c.values()) < min_count or solid.problem(game, t): continue
        lo, hi = cat.bounds[t]
        s = [hi[i] - lo[i] for i in range(3)]
        if not (1.2 <= max(s[0], s[2]) <= MAX_ROCK) or s[1] < 0.6 or s[1] > 10: continue
        reg = region(t)
        if reg: byreg[reg].append((s[0] * s[1] * s[2], t))
    out = []
    for reg, rows in sorted(byreg.items()):
        rows.sort()
        if len(rows) <= per_region: chosen = rows
        else: chosen = [rows[round(i * (len(rows) - 1) / (per_region - 1))] for i in range(per_region)]
        out += [(t, reg) for _, t in chosen]
    return out


def co_placed(game, radius=6.0, min_count=6):
    """{(typeA, typeB, dx, dy, dz, dyaw): [(set, hash of A)]}: the pairs of Land_/Obj_ placements the game puts at the same
    relative offset (in A's frame, to 0.1 m and 0.1 rad) at least `min_count` times"""
    cnt, ex = collections.Counter(), collections.defaultdict(list)
    for a in level.areas(game):
        for s in a["sets"]:
            acts = []
            for rel in s["files"]:
                from . import byml
                for x in byml.read(game.read(rel)[0])[1].get("Actors", []):
                    t = x["Gyaml"]
                    if "Translate" not in x or not t.startswith(("Land_", "Obj_")): continue
                    r = x.get("Rotate", [0, 0, 0])
                    if abs(r[0]) > 0.02 and abs(abs(r[0]) - math.pi) > 0.02: continue
                    acts.append((t, x["Translate"], r[1] if len(r) > 1 else 0.0, int(x["Hash"])))
            grid = collections.defaultdict(list)
            for i, q in enumerate(acts): grid[(int(q[1][0] // radius), int(q[1][2] // radius))].append(i)
            for i, (ta, pa, ya, ha) in enumerate(acts):
                cx, cz = int(pa[0] // radius), int(pa[2] // radius)
                for dx in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for j in grid.get((cx + dx, cz + dz), []):
                            if j == i: continue
                            tb, pb, yb, hb = acts[j]
                            if tb == ta: continue
                            d = [pb[k] - pa[k] for k in range(3)]
                            if math.hypot(d[0], d[2]) > radius or abs(d[1]) > radius: continue
                            c, sn = math.cos(-ya), math.sin(-ya)
                            lx, lz = d[0] * c + d[2] * sn, -d[0] * sn + d[2] * c
                            dyaw = (yb - ya + math.pi) % (2 * math.pi) - math.pi
                            key = (ta, tb, round(lx, 1), round(d[1], 1), round(lz, 1), round(dyaw, 1))
                            cnt[key] += 1
                            ex[key].append((f"{a['name']}/{s['name']}", ha))
    return {k: ex[k] for k, n in cnt.items() if n >= min_count}


def add_to_kit(pieces, path=KIT):
    """append `pieces` to kit.json (one line each, as the file is written), skipping ids already there"""
    with open(path, encoding="utf-8", newline="") as f: s = f.read()
    nl = "\r\n" if "\r\n" in s else "\n"
    kit = json.loads(s)
    have = {p["id"] for p in kit["pieces"]}
    new = [p for p in pieces if p["id"] not in have]
    if not new: return 0
    lines = s.split(nl)
    end = max(i for i, l in enumerate(lines) if l.strip() in ("]", "]}", "]}"))   # (the line that closes "pieces")
    last = max(i for i in range(end) if lines[i].lstrip().startswith("{"))
    if not lines[last].rstrip().endswith(","): lines[last] = lines[last].rstrip() + ","
    body = [("  " + json.dumps(p, ensure_ascii=False) + ",") for p in new]
    body[-1] = body[-1].rstrip(",")
    lines[end:end] = body
    out = nl.join(lines)
    json.loads(out)
    with open(path, "w", encoding="utf-8", newline="") as f: f.write(out)
    return len(new)


# ------------------------------------------------------------------------------------------------ merged pieces
def _yaw(r):
    return r[1] if isinstance(r, (list, tuple)) and len(r) > 1 else 0.0


def clusters(co, min_count=14, max_parts=6):
    """From `co_placed`'s pairs: the sets of parts one anchor placement always has beside it, with how many times the game
    does it. -> [{"anchor": type, "keys": [pair keys], "count": n, "sample": (set id, hash of the anchor)}], the most
    repeated first, one per set of types"""
    per = collections.defaultdict(set)
    for k, lst in co.items():
        for sid, h in lst: per[(sid, h, k[0])].add(k)
    sig = collections.defaultdict(list)
    for (sid, h, ta), keys in per.items(): sig[(ta, tuple(sorted(keys)))].append((sid, h))
    rows = sorted(((len(v), ta, keys, v[0]) for (ta, keys), v in sig.items()), key=lambda r: -r[0])
    seen, out = set(), []
    for n, ta, keys, sample in rows:
        types = frozenset({ta} | {k[1] for k in keys})
        if n < min_count or len(keys) + 1 > max_parts or len(types) < 2 or types in seen: continue
        seen.add(types)
        out.append({"anchor": ta, "keys": list(keys), "count": n, "sample": sample})
    return out


def exact_parts(game, cluster):
    """the sample's real relative transforms: [(type, [x, y, z] in the anchor's frame, yaw relative to it)] (the keys are
    rounded to 0.1 m; the piece keeps the game's exact numbers)"""
    sid, h = cluster["sample"]
    lay = build.Layout(game, *sid.split("/"))
    _, a = lay.find(h)
    pa, ya = a["Translate"], _yaw(a.get("Rotate", [0, 0, 0]))
    out = []
    for key in cluster["keys"]:
        want = key[1]
        best = None
        for _, b in lay.actors():
            if b["Gyaml"] != want or "Translate" not in b: continue
            d = [b["Translate"][i] - pa[i] for i in range(3)]
            c, sn = math.cos(-ya), math.sin(-ya)
            lx, lz = d[0] * c + d[2] * sn, -d[0] * sn + d[2] * c
            dyaw = (_yaw(b.get("Rotate", [0, 0, 0])) - ya + math.pi) % (2 * math.pi) - math.pi
            if (round(lx, 1), round(d[1], 1), round(lz, 1), round(dyaw, 1)) == key[2:]:
                best = (want, [round(lx, 4), round(d[1], 4), round(lz, 4)], round(dyaw, 4))
                break
        if best is None: return None
        out.append(best)
    return out


def merged_piece(game, cat, idx, cluster, pid, name, category="Nature"):
    """one kit piece that places the anchor and all its parts at their exact relative positions (kit `parts`)"""
    parts = exact_parts(game, cluster)
    if not parts: return None
    boxes = []
    for typ, p, yaw in [(cluster["anchor"], [0.0, 0.0, 0.0], 0.0)] + parts:
        b = measure(game, cat, typ)
        if b is None: return None
        lo, hi = b
        c, s = math.cos(yaw), math.sin(yaw)
        pts = []
        for x in (lo[0], hi[0]):
            for z in (lo[2], hi[2]):
                pts.append((x * c + z * s + p[0], z * c - x * s + p[2]))   # (yaw about y: x' = x cos + z sin)
        boxes.append((min(q[0] for q in pts), lo[1] + p[1], min(q[1] for q in pts),
                      max(q[0] for q in pts), hi[1] + p[1], max(q[1] for q in pts)))
    lo = [round(min(b[i] for b in boxes), 3) for i in (0, 1, 2)]
    hi = [round(max(b[i] for b in boxes), 3) for i in (3, 4, 5)]
    base = piece(game, cat, idx, cluster["anchor"], pid, name, category, note="x")
    size = [round(hi[i] - lo[i], 3) for i in range(3)]
    base.update(size=size, bounds=[lo, hi])
    base.pop("large", None)
    if category in kit.LARGE_CATS and (max(size[0], size[2]) > 4 or size[1] > 4):
        base["large"] = f"{max(size[0], size[2]):.1f} x {size[1]:.1f} m: {len(parts) + 1} parts of one object"
    base.pop("magnets", None)
    if lo[1] < -0.02 < hi[1]:
        clamp = lambda v, l, h: round(min(max(v, l), h), 3)
        base["magnets"] = [{"p": [clamp(0.0, lo[0], hi[0]), 0.0, clamp(0.0, lo[2], hi[2])], "n": [0, -1, 0], "kind": "base",
                            "special": True}]
    base["parts"] = []
    for typ, p, yaw in parts:
        d = {"type": typ, "p": p, "yaw": yaw}
        if typ.startswith("Land_") and solid.problem(game, typ) is None: d["solid"] = True
        base["parts"].append(d)
    areas = len({s.split("/")[0] for s, _ in [cluster["sample"]]})
    base["note"] = (f"merged piece: the game places these {len(parts) + 1} parts together {cluster['count']} times, at exactly "
                    "these offsets; each part is its own object (scenery parts are made solid by the recipe). Not run in game")
    base["proven"] = "files"
    return base

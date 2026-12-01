"""The pen generator for the in-game proving ground (MAKER 31 A1; spec: tasks/specs/proving_ground.md). UNTESTED in the game (files only).

An emptied copy of Desert Colossus (child) with up to 12 walled pens along a corridor. Each pen holds one test (one piece or a small group) and its pieces appear only when
Link steps to the pen's doorway (the "comes near" zone), so a batch of ten tests is one boot and the trigger is proved on every run.

    pens.build(spec)    -> {"changes": [...], "scene": {...}, "warnings": [...]}
    pens.document(spec) -> a whole mod document (name, modId, changes) ready for Builder.build / Store

Coordinates (all of them from the arrival, `StartPos` DesertColossus_FromHountedWasteland): (side, d) = metres to the right of and ahead of the arrival along its heading, y = the
ground there (oot.terrain). Pen k covers d = 8 + 12k .. 16 + 12k, side +2 .. +10; its doorway is the whole left side (side +2) facing the corridor (side 0). Inside a pen,
(x, z) = metres in from the doorway side and along the pen from its start (0..8, 0..8). `yaw` of a piece is radians added to the corridor's heading (0 = facing along d),
or "toward_door" / "away"; `rotate` [rx, ry, rz] (absolute, radians) is for a piece that must be turned over (the hanging Skulltula [3.14159, 0, 3.14159]).
"""
import math

from . import kit as kit_mod
from . import terrain

AREA = "DesertColossus/DesertColossus_Child"
SET_NAME = "DesertColossus_Child"
ARRIVAL = "DesertColossus_FromHountedWasteland"
WALL_KIT = "st_wall"                 # (a recipe solid clone: stops Link and enemies; 8 m long, 7.5 m tall)
WALL_LEN = 8.0
MAX_PENS = 12
PEN_FIRST, PEN_STEP, PEN_DEPTH = 8.0, 12.0, 8.0     # (d of the first pen; one every 12 m; 8 m deep along d)
SIDE_NEAR, SIDE_FAR = 2.0, 10.0                      # (the doorway side; the far wall)
ZONE = {"side": 2.5, "along": 6.0, "high": 4.0, "deep": 3.0, "lift": 2.0}      # (the "comes near" box on the doorway: 6 m along d, 4 m high, 3 m deep; centre at pen start + 4)
DOORWAY = {"side": 1.0, "ahead": 4.0}
SAFE_D = 130.0
WALL_MARGIN = 1.5                    # (a piece stands at least this far inside the walls)
KEEP = ["StartPos"]
YAW_WORDS = ("toward_door", "away")
APPEARS = ("near", "always")


class Ground:
    """the arrival and the terrain height of the proving ground's set"""

    def __init__(self, game, area=AREA, arrival=ARRIVAL):
        """the ground of the proving ground, or (area "Area/Set", arrival StartPos name) of another set: the same arrival frame and terrain heights (MAKER 36: the overworld control)"""
        self.game = game
        self.area, self.set_name = area, area.rsplit("/", 1)[-1]
        a = None
        for w, o in _layout(game, area).actors():
            if o.get("Gyaml") == "StartPos" and o.get("Name") == arrival: a = o
        if a is None: raise ValueError(f"{area} has no arrival point named {arrival}")
        self.pos = [float(v) for v in a["Translate"]]
        rx, ry, rz = (a.get("Rotate") or [0, 0, 0])
        fx = math.cos(rz) * math.sin(ry) * math.cos(rx) + math.sin(rz) * math.sin(rx)
        fz = math.cos(ry) * math.cos(rx)
        self.yaw = math.atan2(fx, fz)
        self._scene, self._tiles = None, {}

    def height(self, x, z):
        """the terrain height at (x, z): the finest tile with data (the arrival's own y when the map has none)"""
        if self._scene is None:
            name = terrain.scene_name(self.game, self.set_name)
            self._scene = (name,) + terrain.scene(self.game, name) if name else (None, 1.0, [], [])
        name, hs, _, tl = self._scene
        best = None
        for tn, x0, z0, size in tl:
            if x0 <= x < x0 + size and z0 <= z < z0 + size and (best is None or size < best[0]):
                if tn not in self._tiles: self._tiles[tn] = terrain._tile_maps(self.game, name, tn, hs)[0]
                v = float(self._tiles[tn][int(round((z - z0) / size * 256)), int(round((x - x0) / size * 256))])
                if v > 0: best = (size, v)
        return best[1] if best else self.pos[1]

    def at(self, d, side=0.0, up=0.0):
        """the world point d metres ahead and `side` metres right of the arrival, on the ground (+up)"""
        fx, fz = math.sin(self.yaw), math.cos(self.yaw)
        x, z = self.pos[0] + d * fx - side * fz, self.pos[2] + d * fz + side * fx
        return [round(x, 3), round(self.height(x, z) + up, 3), round(z, 3)]


def _layout(game, area=AREA):
    from . import build
    return build.Layout(game, *area.split("/"))


def pen_start(k): return PEN_FIRST + PEN_STEP * k


def _w(level, code, message, **kw): return dict({"level": level, "code": code, "message": message}, **kw)


def _kit_by_id():
    return {p["id"]: p for p in kit_mod.load()["pieces"]}


def _num(v, name, warnings, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        warnings.append(_w("refused", "bad-number", f"{where}: {name} is not a number"))
        return None
    return float(v)


def _pt(v, warnings, where):
    if not isinstance(v, (list, tuple)) or len(v) != 2: warnings.append(_w("refused", "bad-point", f"{where}: a point is [x, z]")); return None
    x, z = _num(v[0], "x", warnings, where), _num(v[1], "z", warnings, where)
    return None if x is None or z is None else (x, z)


def _game_area(game, hash_text):
    """the game's own Area placement of the proving ground's set with this Hash (hex text), or None"""
    want = int(hash_text, 0)
    for _, a in _layout(game).actors():
        if str(a.get("Gyaml")) == "Area" and int(a["Hash"]) == want: return a
    return None


def _game_group(game, ground, pen, pid, k, cid, pc, gg, where, warnings, p, changes, out_pieces):
    """a piece that is a whole group of the game, copied as it is (oot.build copy_group): {"game_group": {"set", "group": <text of the module's name>, "n"?}, "at": [x, z]} puts the
    group's first Area at the point; the other objects of the group keep their distance from it, so they may stand outside the pen (their places go to the scene). True when added"""
    from . import build
    if not isinstance(gg, dict) or not isinstance(gg.get("set"), str) or not isinstance(gg.get("group"), str):
        warnings.append(_w("refused", "bad-game-group", f"{where}: game_group is {{set: 'Area/Set', group: <part of the module name>}}; left out")); return False
    at = _pt(pc.get("at"), warnings, where)
    if at is None: return False
    x, z = at
    if not (0.0 <= x <= PEN_DEPTH and 0.0 <= z <= PEN_DEPTH): warnings.append(_w("refused", "outside-pen", f"{where}: ({x:g}, {z:g}) is outside the pen; left out", pen=pid, piece=cid)); return False
    up = _num(pc.get("up", 0.0), "up", warnings, where) or 0.0
    world = ground.at(pen_start(k) + z, SIDE_NEAR + x, up)
    area, _, name = gg["set"].rpartition("/")
    try: src, ag = build.game_group(game, area, name, gg["group"], int(gg.get("n", 0)))
    except Exception as e: warnings.append(_w("refused", "bad-game-group", f"{where}: {gg['set']}: {e}; left out")); return False
    if ag is None: warnings.append(_w("refused", "bad-game-group", f"{where}: {gg['set']} has no group whose module name has {gg['group']!r}; left out")); return False
    refs = [(r["Id"], src.find(int(r["Reference"]))[1]) for r in ag.get("References", []) if "Reference" in r and r.get("Id") != "AiGroup"]
    anchor = next((a for _, a in refs if a and str(a["Gyaml"]) == "Area"), refs[0][1])
    delta = [world[i] - float(anchor["Translate"][i]) for i in range(3)]
    ch = {"id": p + cid, "set": AREA, "op": "copy_group", "from": {"set": gg["set"], "group": gg["group"], "n": int(gg.get("n", 0))}, "translate": world}
    place, pts = gg.get("place"), {}
    if isinstance(place, dict):      # ({"<reference Id>": [x, z] or [x, z, up]}: that object stands at its own point of the pen, the rest of the group keeps its offset)
        for rid, pt in place.items():
            q = _pt(list(pt)[:2], warnings, where) if isinstance(pt, (list, tuple)) and len(pt) in (2, 3) else None
            if q is None or not (0.0 <= q[0] <= PEN_DEPTH and 0.0 <= q[1] <= PEN_DEPTH) or rid not in [r_ for r_, _ in refs]:
                warnings.append(_w("refused", "bad-game-group", f"{where}: place {rid!r} needs a Reference Id of the group and a point inside the pen; left out")); return False
            pts[rid] = ground.at(pen_start(k) + q[1], SIDE_NEAR + q[0], float(pt[2]) if len(pt) == 3 else up)
        ch["place"] = pts
    changes.append(ch)
    for rid, a in refs:
        out_pieces.append({"id": f"{cid}.{rid}", "type": str(a["Gyaml"]), "world": pts.get(rid) or [round(float(a["Translate"][i]) + delta[i], 3) for i in range(3)]})
    return True


def build(spec, game=None, ground=None):
    from .files import Game
    game = game or Game()
    ground = ground or Ground(game)
    warnings, changes, scene_pens = [], [], []
    kits = _kit_by_id()
    if not isinstance(spec, dict): raise ValueError("the pen list is a JSON object")
    if spec.get("area", AREA) != AREA: warnings.append(_w("refused", "bad-area", f"only {AREA} can be the proving ground (the list says {spec.get('area')!r})"))
    pens = spec.get("pens")
    if not isinstance(pens, list) or not pens: raise ValueError("the pen list needs pens: [...]")
    if len(pens) > MAX_PENS:
        warnings.append(_w("refused", "too-many-pens", f"{len(pens)} pens: the ground has room for {MAX_PENS}; the rest are left out"))
        pens = pens[:MAX_PENS]
    wall = kits[WALL_KIT]
    keep = list(KEEP)
    extra = spec.get("keep")      # (a spec may keep more of the game's own objects than the arrival, by type: {"keep": ["LocationArea", "VolumeFogArea"]}; their groups and lists stay when made only of kept objects)
    if extra is not None:
        if isinstance(extra, list) and all(isinstance(x, str) and x for x in extra): keep += [x for x in extra if x not in keep]
        else: warnings.append(_w("refused", "bad-keep", "keep is a list of object types; left out"))
    changes.append({"id": "pen_empty", "set": AREA, "op": "empty", "keep": keep})
    seen_pens = set()
    for k, pen in enumerate(pens):
        pid = str(pen.get("id") or f"p{k + 1:02d}") if isinstance(pen, dict) else f"p{k + 1:02d}"
        if not isinstance(pen, dict) or pid in seen_pens or not all(c.isalnum() or c in "_-" for c in pid):
            warnings.append(_w("refused", "bad-pen", f"pen {k + 1}: needs a unique id of letters, digits, _ or - (got {pid!r}); left out"))
            continue
        seen_pens.add(pid)
        p = f"pen_{pid}_"
        d0 = pen_start(k)
        if d0 + PEN_DEPTH > SAFE_D + 18: warnings.append(_w("warning", "pen-far", f"pen {pid} ends {d0 + PEN_DEPTH:g} m ahead: past the 130 m the corridor was checked for", pen=pid))
        # walls: the far one along d, the two ends across; one 8 m piece each, turned so its length runs the right way
        for tag, (d, side, along_d) in (("far", (d0 + PEN_DEPTH / 2, SIDE_FAR, True)), ("a", (d0, (SIDE_NEAR + SIDE_FAR) / 2, False)), ("b", (d0 + PEN_DEPTH, (SIDE_NEAR + SIDE_FAR) / 2, False))):
            yaw = ground.yaw - math.pi / 2 if along_d else ground.yaw - math.pi        # (the rotation that turns a piece's local +X along the heading / to the right)
            changes.append({"id": f"{p}wall_{tag}", "set": AREA, "op": "add", "type": wall["type"], "translate": ground.at(d, side), "rotate": [0.0, round(yaw, 5), 0.0]})
        pieces = pen.get("pieces") or []
        if not isinstance(pieces, list): warnings.append(_w("refused", "bad-pieces", f"pen {pid}: pieces is a list")); pieces = []
        ids, own = [], {}
        out_pieces = []
        for i, pc in enumerate(pieces):
            where = f"pen {pid} piece {i + 1}"
            if not isinstance(pc, dict): warnings.append(_w("refused", "bad-piece", f"{where}: a piece is an object")); continue
            cid = str(pc.get("id") or f"piece{i + 1}")
            where = f"pen {pid} piece {cid}"
            if cid in ids or not all(c.isalnum() or c in "_-" for c in cid): warnings.append(_w("refused", "bad-piece-id", f"{where}: needs a unique id of letters, digits, _ or -; left out")); continue
            gg = pc.get("game_group")
            if gg is not None:      # (a group the game itself placed, copied as it is: the Area control, tasks/specs/near_control.json)
                made_ = _game_group(game, ground, pen, pid, k, cid, pc, gg, where, warnings, p, changes, out_pieces)
                if made_:
                    ids.append(cid)
                    own[cid] = {"appears": "always", "trigger": None}
                continue
            kp = kits.get(pc.get("kit")) if pc.get("kit") else None
            if pc.get("kit") and kp is None: warnings.append(_w("refused", "unknown-kit", f"{where}: there is no kit piece {pc.get('kit')!r}; left out")); continue
            typ = kp["type"] if kp else pc.get("type")
            if not isinstance(typ, str) or not typ: warnings.append(_w("refused", "no-type", f"{where}: needs a kit piece or a type; left out")); continue
            ident = pc.get("identity")
            if ident is not None:   # (an Area that takes a game Area's Hash and SRTHash: is the Area known by its identity? stay: also its place, size and turn)
                if typ != "Area" or not isinstance(ident, dict) or not ident.get("hash"):
                    warnings.append(_w("refused", "bad-identity", f"{where}: identity is {{hash: a game Area's Hash, stay?: true}} and only for the Area kit piece; left out")); continue
                g = _game_area(game, str(ident["hash"]))
                if g is None: warnings.append(_w("refused", "bad-identity", f"{where}: {AREA} has no Area {ident['hash']}; left out")); continue
                if ident.get("stay"):
                    changes.append({"id": p + cid, "set": AREA, "op": "add", "type": "Area", "hash": str(ident["hash"]), "srt": int(g["SRTHash"]), "translate": [float(v) for v in g["Translate"]],
                                    "rotate": [float(v) for v in (g.get("Rotate") or [0, 0, 0])], "scale": [float(v) for v in (g.get("Scale") or [1, 1, 1])]})
                    ids.append(cid)
                    own[cid] = {"appears": "always", "trigger": pc.get("trigger")}
                    out_pieces.append({"id": cid, "world": [float(v) for v in g["Translate"]], "stays_at_game_place": True})
                    continue
            at = _pt(pc.get("at"), warnings, where)
            if at is None: continue
            x, z = at
            if not (0.0 <= x <= PEN_DEPTH and 0.0 <= z <= PEN_DEPTH): warnings.append(_w("refused", "outside-pen", f"{where}: ({x:g}, {z:g}) is outside the pen (0 to {PEN_DEPTH:g} each way); left out", pen=pid, piece=cid)); continue
            if x > PEN_DEPTH - WALL_MARGIN or z < WALL_MARGIN or z > PEN_DEPTH - WALL_MARGIN:
                warnings.append(_w("warning", "near-wall", f"{where}: ({x:g}, {z:g}) is closer than {WALL_MARGIN:g} m to a wall", pen=pid, piece=cid))
            up = _num(pc.get("up", 0.0), "up", warnings, where) or 0.0
            yaw_in = pc.get("yaw", 0.0)
            if yaw_in == "toward_door": ry = ground.yaw + math.pi / 2          # (the doorway is on the left: -side)
            elif yaw_in == "away": ry = ground.yaw - math.pi / 2
            else: ry = ground.yaw + (_num(yaw_in, "yaw", warnings, where) or 0.0)
            rot = pc.get("rotate")
            if rot is not None:
                if not isinstance(rot, (list, tuple)) or len(rot) != 3 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in rot):
                    warnings.append(_w("refused", "bad-rotate", f"{where}: rotate is [rx, ry, rz]; left out")); continue
                rx, rz = float(rot[0]), float(rot[2])
                ry = ry + float(rot[1])
            else:
                rx = rz = 0.0
            world = ground.at(pen_start(k) + z, SIDE_NEAR + x, up)
            appears = pc.get("appears", "near")
            if appears not in APPEARS: warnings.append(_w("warning", "bad-appears", f"{where}: appears {appears!r} is not near or always: taken as near", pen=pid, piece=cid)); appears = "near"
            ch = {"id": p + cid, "set": AREA, "op": "add", "type": typ, "translate": world, "rotate": [round(rx, 5), round(ry, 5), round(rz, 5)]}
            dyn = dict((kp or {}).get("dynamic") or {})
            if isinstance(pc.get("dynamic"), dict): dyn.update(pc["dynamic"])
            if dyn: ch["dynamic"] = dyn
            sc = pc.get("scale")
            if sc is not None:      # (an invisible box: the Trigger Box piece's size [across the corridor-side, high, along d])
                if not isinstance(sc, (list, tuple)) or len(sc) != 3 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 100 for v in sc):
                    warnings.append(_w("refused", "bad-scale", f"{where}: scale is [x, y, z] in metres (0 to 100); left out", pen=pid, piece=cid)); continue
                ch["scale"] = [float(v) for v in sc]
            if ident is not None: ch["hash"], ch["srt"] = str(ident["hash"]), int(g["SRTHash"])
            changes.append(ch)
            vals = {}
            if isinstance(pc.get("settings"), dict): vals.update({k_: v for k_, v in pc["settings"].items() if k_ != "near" or appears == "always"})      # (the pen's own zone is the "near" of a piece that waits for it; "always" + near is the enemy's own zone, tested alone)
            if isinstance(pc.get("options"), dict) and pc["options"]: vals["options"] = pc["options"]
            if vals: changes.append({"id": p + cid + "_tune", "set": AREA, "op": "tune", "hash": "@" + p + cid, "values": vals})
            rail = pc.get("rail")
            if rail:
                pts, ok = [], isinstance(rail, list)
                for q in (rail if ok else []):
                    pt = _pt(q, warnings, where + " rail")
                    if pt is None or not (0.0 <= pt[0] <= PEN_DEPTH and 0.0 <= pt[1] <= PEN_DEPTH): ok = False; warnings.append(_w("refused", "rail-outside-pen", f"{where}: a rail point is outside the pen; the rail is left out", pen=pid, piece=cid)); break
                    pts.append(ground.at(pen_start(k) + pt[1], SIDE_NEAR + pt[0]))
                if ok and len(pts) >= 2: changes.append({"id": p + cid + "_rail", "set": AREA, "op": "rail", "hash": "@" + p + cid, "points": pts})
                elif ok: warnings.append(_w("refused", "rail-short", f"{where}: a rail needs two points or more; left out", pen=pid, piece=cid))
            ids.append(cid)
            own[cid] = {"appears": appears, "trigger": pc.get("trigger")}
            out_pieces.append({"id": cid, "world": world})
        # the zone: an invisible box on the doorway; pieces that appear "near" wait for it
        def _trigs(t): return [x for x in (t if isinstance(t, list) else [t]) if x]      # (a piece may have several triggers: one per slot it listens to, MAKER 36)
        zone_needed = any(o["appears"] == "near" and not o["trigger"] for o in own.values()) or any(isinstance(x, dict) and "zone" in (x.get("on") or []) for o in own.values() for x in _trigs(o["trigger"]))
        if zone_needed:
            z = ground.at(d0 + 4.0, ZONE["side"], ZONE["lift"])     # (centred on the doorway: pen start + 4; the box is 6 m long)
            changes.append({"id": p + "zone", "set": AREA, "op": "add", "type": "Area", "translate": z, "rotate": [0.0, round(ground.yaw, 5), 0.0], "scale": [ZONE["deep"], ZONE["high"], ZONE["along"]]})
        for cid, o in own.items():
            ts = _trigs(o["trigger"])
            if ts:
                for n_, t in enumerate(ts):
                    if not isinstance(t, dict) or t.get("when") not in ("enemies", "switch", "torch", "chest", "near") or not isinstance(t.get("on"), list) or not t["on"] or not all(x in ids or x == "zone" for x in t["on"]):
                        warnings.append(_w("refused", "bad-trigger", f"pen {pid} piece {cid}: a trigger is {{when, on: [piece ids of this pen, or \"zone\" for the pen's doorway box], then}}; left out", pen=pid, piece=cid))
                        continue
                    tr = {"id": f"{p}{cid}_trigger" + (str(n_) if n_ else ""), "set": AREA, "op": "trigger", "when": {"kind": t["when"], "on": ["@" + p + x for x in t["on"]]},
                          "then": {"kind": t.get("then", "enemy_appear"), "target": "@" + p + cid}}
                    if t.get("needs"): tr["when"]["needs"] = t["needs"]
                    for k_ in ("stays", "camera", "remember", "savemode", "lit", "mode", "how"):
                        if t.get(k_) is not None: tr["then"][k_] = t[k_]
                    if t.get("slot_needs") is not None: tr["then"]["needs"] = t["slot_needs"]         # (how the wires into one slot join: all / any)
                    if t.get("defeat") is not None: tr["when"]["defeat"] = t["defeat"]                # ("dead" / "alive" / "delay": how "enemies defeated" is read)
                    if t.get("nolists") is True: tr["nolists"] = True          # (this trigger's group is built without the Simultaneous/FarDelete entries, the way it was before MAKER 36: a side-by-side control)
                    if t.get("notices") is True: tr["when"]["notices"] = True          # (Plan B: the enemies' own "I see Link", not "defeated": experimental)
                    changes.append(tr)
            elif o["appears"] == "near":
                changes.append({"id": f"{p}{cid}_trigger", "set": AREA, "op": "trigger", "when": {"kind": "near", "on": ["@" + p + "zone"]}, "then": {"kind": "enemy_appear", "target": "@" + p + cid}})
        door = ground.at(d0 + DOORWAY["ahead"], DOORWAY["side"])
        scene_pens.append({"id": pid, "label": str(pen.get("label") or pid), "doorway": door, "start_d": d0, "pieces": out_pieces, "expect": list(pen.get("expect") or []),
                           "script": dict(pen.get("script") or {})})
    scene = {"area": AREA, "arrival": ground.pos, "yaw": round(ground.yaw, 5), "pens": scene_pens}
    return {"changes": changes, "scene": scene, "warnings": warnings}


def document(spec, name=None, game=None, ground=None, mod_id="9e0001"):
    """a whole mod document for the pens: {format, version, name, modId, changes}, plus the scene and the warnings as a second result"""
    r = build(spec, game, ground)
    nm = name or str(spec.get("name") or "ProvingGround")
    doc = {"format": "oot-mod-changes", "version": 2, "name": nm, "modId": mod_id, "base": {}, "characters": [], "changes": r["changes"]}
    return doc, r["scene"], r["warnings"]


def main(argv):
    """python -X utf8 -I experiments/pens_build.py <pen list.json> [<out folder>]: writes doc.json (the mod document), scene.json and warnings.json beside the list (or in the folder)"""
    import json
    import os
    if not argv: print(main.__doc__); return 2
    with open(argv[0], encoding="utf-8") as f: spec = json.load(f)
    out = argv[1] if len(argv) > 1 else os.path.dirname(os.path.abspath(argv[0]))
    os.makedirs(out, exist_ok=True)
    doc, scene, warn = document(spec)
    stem = os.path.splitext(os.path.basename(argv[0]))[0]
    for suffix, obj in (("doc", doc), ("scene", scene), ("warnings", warn)):
        with open(os.path.join(out, f"{stem}.{suffix}.json"), "w", encoding="utf-8") as f: json.dump(obj, f, indent=1)
    print(f"{len(doc['changes'])} changes, {len(scene['pens'])} pens, {len(warn)} warnings -> {out}")
    for w in warn: print(" ", w["level"], w["code"], w["message"])
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))

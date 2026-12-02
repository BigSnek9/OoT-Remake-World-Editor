"""Areas and their layouts, as the viewer shows them.

An area is a folder of Banc/; a set is a pair of layout files (<set>_Static and <set>_Dynamic), e.g.
KokiriForest_Child. Each object gets a role (design section 3), a label, and its type's model bounds from the actor
database (RSDB ActorInfo), so it can be drawn as a box of its real size.
"""
import os
import re
import threading

from . import byml, where

ROLES = ("Interactive", "Characters", "Exits", "Logic", "Scenery")
DUNGEONS = ("InsideTheDekuTree", "DodongoCavern", "InsideJabuJabuBelly", "ForestTemple", "FireTemple", "WaterTemple",
            "ShadowTemple", "SpiritTemple", "BottomOfTheWell", "IceCavern", "GerudoTrainingGround", "InsideGanonCastle")
OTHER = ("DreamWorld", "SageRoom")
NOT_AREAS = ("BancBasedResource", "GameBancParam")
SUFFIX = ".bcett.byml.zs"


def jsonable(v):
    """BYML values as JSON: 64-bit integers as hex strings (JSON numbers lose them), binary as hex."""
    if isinstance(v, dict): return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, list): return [jsonable(x) for x in v]
    if isinstance(v, (byml.U64, byml.I64)): return f"0x{int(v):016x}"
    if isinstance(v, byml.Binary): return bytes(v).hex()
    if isinstance(v, bytes): return v.hex()
    if isinstance(v, byml.F64): return float(v)
    if isinstance(v, bool) or v is None or isinstance(v, str): return v
    if isinstance(v, int): return int(v)
    if isinstance(v, float): return v
    return repr(v)


PLACEHOLDER_MODEL = "dammy_data"


class Catalog:
    """The actor database: per type, its model bounds (none: a logic object with no model)."""

    def __init__(self, game):
        _, rows, _ = byml.read(game.read("RSDB/ActorInfo.Product.111.rstbl.byml.zs")[0])
        # (the model files, listed once: one folder read instead of a file check per type, 7,227 of them: 36 s on a cold disk, 6.6 s warm, now
        # under 0.1 s. Lower case, as Windows finds a file whatever its case)
        folder = game.path("Model")
        models = {e.name.lower() for e in os.scandir(folder)} if os.path.isdir(folder) else set()
        self.bounds = {}
        self.model = {}   # type -> its model file (romfs-relative)
        self.auto_materials = {}   # type -> the material clips the game plays on it by itself (ActorInfo `ASInfoAutoPlayMaterials`: 177 types)
        for r in rows:
            auto = [x["FileName"] for x in r.get("ASInfoAutoPlayMaterials") or [] if isinstance(x, dict) and x.get("FileName")]
            if auto: self.auto_materials[r["__RowId"]] = auto
            if r.get("FmdbName") and r.get("ModelProjectName"):
                rel = f"Model/{r['ModelProjectName']}.{r['FmdbName']}.bfres.zs"
                # (not the game's stand-in model, `dammy_data.dammy_san`, a grey figure 1.8 m tall that 24 types name and the game never draws: an
                # interest spot stood in Kakariko as a giant grey man, an air wall lay over Death Mountain Trail as a grey slab, both
                # far too big (seen in testing, 2026-11-14). Those types have no model: the editor draws its marker)
                there = rel[len("Model/"):].lower() in models if "/" not in rel[len("Model/"):] else os.path.exists(game.path(rel))
                if there and r["ModelProjectName"] != PLACEHOLDER_MODEL: self.model[r["__RowId"]] = rel
            lo, hi = r.get("ModelAabbMin"), r.get("ModelAabbMax")
            if lo and hi:
                self.bounds[r["__RowId"]] = ([float(lo["X"]), float(lo["Y"]), float(lo["Z"])],
                                             [float(hi["X"]), float(hi["Y"]), float(hi["Z"])])


_catalogs = {}


def catalog(game):
    """the actor database, read once per game folder (nothing changes a Catalog after reading it; each read was ~1 s, and one Play read it ~19 times)"""
    key = getattr(game, "romfs", None) or id(game)
    if key not in _catalogs: _catalogs[key] = Catalog(game)
    return _catalogs[key]


def areas(game):
    out = []
    for name in sorted(os.listdir(game.path("Banc"))):
        folder = game.path(f"Banc/{name}")
        if name in NOT_AREAS or not os.path.isdir(folder): continue
        sets = {}
        for f in sorted(os.listdir(folder)):
            if not f.endswith(SUFFIX): continue
            stem = f[: -len(SUFFIX)]
            key = stem.rsplit("_", 1)[0] if stem.endswith(("_Static", "_Dynamic")) else stem
            sets.setdefault(key, []).append(f"Banc/{name}/{f}")
        if not sets: continue
        group = "Dungeons" if name in DUNGEONS else "Other" if name in OTHER else "Overworld"
        rows = []
        for k, v in sets.items():
            row = {"name": k, "kind": set_kind(name, k), "files": v}
            if row["kind"] == "Set":   # (a place of its own, not an age of the area: named, and listed beside the areas)
                title, note, cut = where.scene_title(name, k)
                row.update(title=title, place=not cut, **({"note": note} if note else {}))
            rows.append(row)
        out.append({"name": name, "title": where.info(name)[0], "group": group, "sets": rows})
    return out


def set_kind(area, key):
    if key.endswith("_Child"): return "Child"
    if key.endswith("_Adult"): return "Adult"
    if key == area or key.startswith(area): return "Shared"
    return "Set"


def role(actor, cat):
    t = actor["Gyaml"]
    dyn = actor.get("Dynamic", {})
    if any(k.startswith("NextBanc") for k in dyn): return "Exits"
    if t.startswith(("Land_", "Tree_")): return "Scenery"
    if t == "AtHitPerceiveAreaActor": return "Logic"      # (the Hit Box, oot/hitbox.py: an invisible helper box like the Trigger Box, though its pack has a shape)
    if t == "OcarinaPoint_Base": return "Logic"      # (the Song Spot, oot/ocarina.py: an invisible song listener, drawn as its box)
    if t not in cat.bounds:
        from . import markers
        if markers.drawn(t) or markers.effect(t): return "Interactive"     # (no model, but the game draws it with its effect: a fairy note's marking, fire, smoke. oot/markers.py)
        # (a character with no model is still a character: a voice in a scene, Npc_Invisible_*; the Enemy Museum's stand-in for an enemy not yet beaten,
        # *_Dictionary_Undefeated, whose ModelInfoRef is cleared [files]. Not hidden boxes: a design decision, 2026-11-23)
        if t.startswith(("Enemy_", "Npc_", "Animal_", "EnvironmentalAnimal_")): return "Characters"
        return "Logic"
    if t.startswith(("Enemy_", "Npc_", "Animal_", "EnvironmentalAnimal_")): return "Characters"
    return "Interactive"   # (Obj_, Shop_, Item_ and the other types with a model)


# Plain names for the common families, kept by hand: (pattern on the whole type ID, name; \1 ... take its groups).
# The game's own text wins where it names a type (friendly()); the first matching row wins, so specific rows go first.
FAMILY_NAMES = [
    (r"Obj_TBox_.*", "Chest"),
    (r"Obj_Pot_.*", "Pot"),
    (r"Obj_SignBoard.*|Obj_Sign_.*", "Sign"),
    (r"Obj_DoorChainLock.*", "Door chains"),
    (r"Obj_(\w+_)?Door(_.*)?", "Door"),
    (r"Obj_(\w+_)?SwitchShutter.*", "Shutter"),
    (r"Obj_(\w+_)?(Floor|Foot)?Switch.*", "Switch"),
    (r"Obj_RupeeToken_Silver.*", "Silver Rupee"),
    (r"Obj_OrnamentalRupee_(\w+?)_MiniGame", r"\1 Ornamental Rupee (mini-game)"),
    (r"Obj_Dungeon_SmallKey_.*", "Small Key"),
    (r"Item_GlassTruth", "Lens of Truth"),
    (r"Obj_LiftRock.*", "Liftable rock"),
    (r"Obj_(Common_Fragment_)?Broken(Iron)?Rock.*", "Breakable rock"),
    (r"Obj_BrokenBox.*", "Breakable crate"),
    (r"Obj_BrokenIcePillar.*", "Breakable ice pillar"),
    (r"Obj_BombFlower.*", "Bomb Flower"),
    (r"Obj_Plant_Grass.*|Obj_Kusa.*", "Grass"),
    (r"Obj_(\w+_)?HookShotTarget.*", "Hookshot target"),
    (r"Obj_(\w+_)?(CandleStick|CandleStand|Torch).*", "Torch"),
    (r"Obj_FallingIcicle.*", "Falling icicle"),
    (r"Obj_EnemyCounter.*", "Enemy counter"),
    (r"Obj_WaterPlane.*", "Water surface"),
    (r"Obj_Flag.*", "Flag"),
    (r"Obj_Tree.*|Tree_.*", "Tree"),
    (r"StartPos", "Arrival point"),
    (r"DestinationAnchor", "Event anchor"),
    (r"ChangeBancBeforehandAnchor", "Early-load spot"),
    (r"AnchorAction(\d+)", r"Character spot \1"),
    (r"AnchorSleep", "Character bed spot"),
    (r"FieldAndDungeonEntranceEventRequestActor", "Exit"),      # (the game's one exit piece: oot/loadzone.py; label() adds where it leads)
    (r"EventRequestActor|EventProxyRequestActor", "Event trigger"),
    (r"FldObj_AirWall.*|AirWall.*|PushAirWall.*", "Invisible wall"),
]
_FAMILY = [(re.compile(p), n) for p, n in FAMILY_NAMES]


def tidy(t):
    """a type ID made readable: Obj_Pot_A_01 -> Pot A 01"""
    head, _, rest = t.partition("_")
    s = rest if rest and head in ("Obj", "Land", "Npc", "Enemy", "Item", "FldObj", "Animal", "Weapon", "Armor", "TBox", "Tbox") else t
    return s.replace("_", " ")


def friendly(t, names=None):
    """(a plain name for a type, where it came from): "game" = the game's text for this ID, "table" = FAMILY_NAMES,
    "guess" = the game's text for a similar ID, "id" = the ID tidied. `names`: text_names(game), or None"""
    names = names or {}
    if t in names: return names[t], "game"
    if "Dm_" + t in names: return names["Dm_" + t], "game"
    for rx, n in _FAMILY:
        m = rx.fullmatch(t)
        if m: return m.expand(n).replace("_", " "), "table"
    head, _, rest = t.partition("_")
    stems = {rest} if head in ("TBox", "Tbox", "Item", "Obj", "Weapon", "Shop") and rest else set()
    for s in list(stems) + [t]:
        stems.add(re.sub(r"_MiniGame$|_\d+$", "", s))
    for s in sorted(stems):
        for p in ("Obj_", "Item_", "Weapon_", "Armor_Adult_", "Armor_Child_", ""):
            if p + s in names and p + s != t: return names[p + s], "guess"
    return tidy(t), "id"


_names_lock = threading.Lock()
_names = {}


def text_names(game):
    """the game's English names for types (oot.schema.text_names), read once per game folder"""
    with _names_lock:
        if game.romfs not in _names:
            from . import schema
            try:
                _names[game.romfs] = schema.text_names(game)
            except Exception:   # (no names: labels fall back to the table and the IDs)
                _names[game.romfs] = {}
        return _names[game.romfs]


def gives_word(t):
    """what an object does with its Drop__DropActor: a chest gives it, the rest drop it"""
    return "gives" if t.startswith(("Obj_TBox", "TBox", "Tbox")) else "drops"


def place(scene):
    """the map a NextBanc* value names, as a player knows it ("KakarikoVillage_Adult" -> "Kakariko Village"; a scene of its own by its
    title, oot/where.py); never the file name (the editor's rule: no actor names)"""
    return where.place_name(scene) or where.scene_title(None, str(scene).split("/")[-1].split(".")[0])[0]


def label(actor, names=None):
    """Plain name, then what distinguishes it: destination, event, item, Name (design section 3, Rows). The real type
    ID stays in the object's "type"."""
    t = actor["Gyaml"]
    short = friendly(t, names)[0]
    dyn = actor.get("Dynamic", {})
    for k in sorted(dyn):
        if k.startswith("NextBanc") and isinstance(dyn[k], str) and dyn[k]: return f"{short} · → {place(dyn[k])}"
    for k in ("RequestEventName", "EventName", "StartEventName"):
        if isinstance(dyn.get(k), str) and dyn[k]: return f"{short} · {dyn[k]}"
    drop = dyn.get("Drop__DropActor")
    if isinstance(drop, str) and drop:
        return f"{short} · {gives_word(t)} {friendly(drop, names)[0]}"
    if isinstance(actor.get("Name"), str) and actor["Name"] and actor["Name"].isascii(): return f"{short} · {actor['Name']}"      # (not the developers' Japanese notes)
    return short


def load_set(game, cat, area, key):
    files = next(s["files"] for a in areas(game) if a["name"] == area for s in a["sets"] if s["name"] == key)
    from . import breakable, climb, gamerooms, markers, ties
    actors, rails, types, marks, scenery, groups = [], [], {}, {}, set(), []
    room_ids = set()
    wall_who, wall_names = {}, {}
    names = text_names(game)
    for rel in files:
        _, root, _ = byml.read(game.read(rel)[0])
        which = "Static" if rel.endswith("_Static" + SUFFIX) else "Dynamic" if rel.endswith("_Dynamic" + SUFFIX) else "-"
        groups += ties.groups_of(root, which)      # (the game's logic groups: what ties an exit's walk-in box to the exit, oot/ties.py)
        room_ids |= gamerooms.used_in(root)        # (the room numbers its pieces and doorway groups carry: the game's rooms, oot/gamerooms.py)
        for a in root.get("Actors", []):
            t = a["Gyaml"]
            pres = a.get("Presence")
            actors.append({
                "i": len(actors), "file": which, "type": t, "hash": f"0x{int(a.get('Hash', 0)):016x}",
                "p": [float(v) for v in a.get("Translate", [0, 0, 0])],
                "r": [float(v) for v in a.get("Rotate", [0, 0, 0])],
                "s": [float(v) for v in a.get("Scale", [1, 1, 1])] if isinstance(a.get("Scale"), list)
                else [float(a["Scale"])] * 3 if "Scale" in a else [1.0, 1.0, 1.0],
                "hasScale": "Scale" in a,
                "role": role(a, cat), "label": label(a, names), "name": friendly(t, names)[0],
                "cond": {"flag": pres.get("FlagName", ""), "not": bool(pres.get("IsNegation", False))} if pres else None,
                "links": [{"to": f"0x{int(l.get('Dst', 0)):016x}", "name": l.get("Name", "")}
                          for l in a.get("Links", []) if isinstance(l, dict)],
                "raw": jsonable(a),
            })
            if actors[-1]["role"] == "Scenery" or a.get("Bakeable") is True: scenery.add(t)
            if t in cat.bounds: types[t] = cat.bounds[t]
            elif t not in types and markers.kind(t):      # (a piece with no model, drawn by the game as an effect: its own shape's box, so it can be seen and picked)
                b = markers.box(game, t)
                if b: types[t], marks[t] = b, markers.kind(t)
            if t not in wall_who and actors[-1]["role"] == "Logic" and markers.is_wall(t):      # (who it stops, read for every wall: Show invisible walls draws those that stop Link, the others apart; Hidden Boxes & Wires lists them by it. markers.stops)
                wall_who[t] = markers.stops(game, t)
                if wall_who[t] not in ("all", ""): wall_names[t] = markers.WHO_NAMES[wall_who[t]]
            if t in wall_names and actors[-1]["name"] == friendly(t, names)[0]:
                old = actors[-1]["name"]
                if actors[-1]["label"].startswith(old): actors[-1]["label"] = wall_names[t] + actors[-1]["label"][len(old):]
                actors[-1]["name"] = wall_names[t]
        for r in root.get("Rails", []):
            rails.append(jsonable(r))
    # (the game's own ties in words: each link says what it is for, a spot is named by its own Name. oot/ties.py)
    by = {a["hash"]: a for a in actors}
    for a in actors:
        if a["type"] == "DestinationAnchor":
            w = ties.anchor_name(a["raw"].get("Name"))
            if w: a["name"], a["label"] = w, w
        for l in a["links"]:
            b = by.get(l["to"])
            l["says"], l["sure"] = ties.link_words(a["type"], l["name"], b and b["type"], b and b["raw"].get("Name"))
    # (the scenery that is a ladder by its own collision: a click picks it, the scenery lock leaves it out. oot/climb.py)
    ladders = sorted(t for t in scenery if climb.is_ladder(game, t))
    # (and the scenery the game gives a life: a bomb cover over a hole, an archery target. oot/breakable.py)
    breakables = sorted(t for t in scenery if breakable.has_life(game, t))
    return {"area": area, "set": key, "files": files, "actors": actors, "bounds": types, "rails": rails, "markers": marks, "wallWho": wall_who, "ladders": ladders, "breakables": breakables, "groups": groups,
            "gameRooms": gamerooms.rooms(game, key, room_ids)}

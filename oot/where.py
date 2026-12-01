"""Where each kit piece comes from (the drawer grouped by dungeon and by room or province). Data-driven: the
counts are from the original layouts (`build.Index.areas`: type -> {area: placements}, `build.Index.rooms`: type ->
{(area, room index): placements}); the only hand-kept data is AREAS, the friendly name, dungeon and province of each of the
game's 33 area folders (the files name neither).

`decorate(kit, idx)` adds to every piece, in `GET /api/kit` (kit.json is not changed):
  dungeon  "Forest Temple" ... or null (overworld, boss stages): the dungeon of its main area
  area     friendly name of the area it mainly comes from ("Kokiri Forest"), null when no layout places the type
  areaId   that area's folder name ("KokiriForest")
  region   the province ("Kokiri", "Hyrule Field", "Kakariko", "Death Mountain", "Zora's", "Lake Hylia", "Gerudo",
           "Castle Town", "Ganon's Castle", "Boss stages", "Sages")
  areas    every area it is placed in, most first: [{id, name, dungeon, region, count}]
  common   true when the type is placed in COMMON or more areas (chests, pots...): group it under "everywhere", not under its main area
  room     only for a dungeon piece that mostly sits in one room: {index, name: "Room 6", count, share}
"""
import collections

# folder -> (friendly name, dungeon or None, province)
AREAS = {
    "BottomOfTheWell": ("Bottom of the Well", "Bottom of the Well", "Kakariko"),
    "DeathMountainCrater": ("Death Mountain Crater", None, "Death Mountain"),
    "DeathMountainTrail": ("Death Mountain Trail", None, "Death Mountain"),
    "DesertColossus": ("Desert Colossus", None, "Gerudo"),
    "DodongoCavern": ("Dodongo's Cavern", "Dodongo's Cavern", "Death Mountain"),
    "DreamWorld": ("Boss stages", None, "Boss stages"),
    "FireTemple": ("Fire Temple", "Fire Temple", "Death Mountain"),
    "ForestTemple": ("Forest Temple", "Forest Temple", "Kokiri"),
    "GanonCastle": ("Ganon's Castle (outside)", "Ganon's Castle", "Ganon's Castle"),
    "GerudoFortress": ("Gerudo Fortress", None, "Gerudo"),
    "GerudoTrainingGround": ("Gerudo Training Ground", "Gerudo Training Ground", "Gerudo"),
    "GerudoValley": ("Gerudo Valley", None, "Gerudo"),
    "GoronCity": ("Goron City", None, "Death Mountain"),
    "Graveyard": ("Graveyard", None, "Kakariko"),
    "HountedWasteland": ("Haunted Wasteland", None, "Gerudo"),
    "HyruleCastle": ("Hyrule Castle", None, "Castle Town"),
    "HyruleField": ("Hyrule Field", None, "Hyrule Field"),
    "IceCavern": ("Ice Cavern", "Ice Cavern", "Zora's"),
    "InsideGanonCastle": ("Inside Ganon's Castle", "Ganon's Castle", "Ganon's Castle"),
    "InsideJabuJabuBelly": ("Jabu-Jabu's Belly", "Jabu-Jabu's Belly", "Zora's"),
    "InsideTheDekuTree": ("Inside the Deku Tree", "Deku Tree", "Kokiri"),
    "KakarikoVillage": ("Kakariko Village", None, "Kakariko"),
    "KokiriForest": ("Kokiri Forest", None, "Kokiri"),
    "LostWood": ("Lost Woods", None, "Kokiri"),
    "Market": ("Market", None, "Castle Town"),
    "SacredForestMeadow": ("Sacred Forest Meadow", None, "Kokiri"),
    "SageRoom": ("Chamber of Sages", None, "Sages"),
    "ShadowTemple": ("Shadow Temple", "Shadow Temple", "Kakariko"),
    "SpiritTemple": ("Spirit Temple", "Spirit Temple", "Gerudo"),
    "WaterTemple": ("Water Temple", "Water Temple", "Lake Hylia"),
    "ZoraDomain": ("Zora's Domain", None, "Zora's"),
    "ZoraFountain": ("Zora's Fountain", None, "Zora's"),
    "ZoraRiver": ("Zora's River", None, "Zora's"),
}
COMMON = 8         # (areas: a type placed in this many is "common", its main area says little)
ROOM_SHARE = 0.5   # (a room is named when at least this share of the type's indexed placements in the area are in it)


def info(area):
    """(friendly name, dungeon, province) of an area folder; an unknown folder (a game update) is named as it is"""
    return AREAS.get(area, (area, None, None))


def where(idx, typ):
    """the where-from fields of one type (see the module doc)"""
    counts = idx.areas.get(typ) or {}
    areas = [{"id": a, "name": info(a)[0], "dungeon": info(a)[1], "region": info(a)[2], "count": n}
             for a, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    if not areas: return {"dungeon": None, "area": None, "areaId": None, "region": None, "areas": [], "common": False}
    top = areas[0]
    out = {"dungeon": top["dungeon"], "area": top["name"], "areaId": top["id"], "region": top["region"], "areas": areas,
           "common": len(areas) >= COMMON}
    if top["dungeon"]:
        rooms = {r: n for (a, r), n in (getattr(idx, "rooms", {}).get(typ) or {}).items() if a == top["id"]}
        total = sum(rooms.values())
        if total:
            r, n = max(rooms.items(), key=lambda kv: (kv[1], -kv[0]))
            if n / total >= ROOM_SHARE:
                out["room"] = {"index": r, "name": f"Room {r}", "count": n, "share": round(n / total, 2)}
    return out


def decorate(kit, idx):
    """the kit with the where-from fields added to every piece (a copy; kit.json stays as it is)"""
    # (`area` here is the PLACE name; a kit piece that has an `area` BLOCK of its own (the Trigger Box: {default, limits, floorAnchored, ...}) keeps it as `areaBox`: the editor reads it from there)
    return dict(kit, pieces=[dict(p, **where(idx, p.get("type")), **({"areaBox": p["area"]} if isinstance(p.get("area"), dict) else {})) for p in kit.get("pieces", [])])


# places an exit can lead to that are not an area folder: scene name -> the name a player knows (None: a cutscene place, no name)
OTHER_PLACES = {
    "EnemyMuseum": "Enemy Museum",
    "CrumblingGanonCastle": "Crumbling Ganon's Castle",
    "FinalBattleField": "Ganon's Final Battle",
    "Demo_ShootingLocation_Tapestry_ED": None,
}


# what a scene is, in a word or two, beside its name in the Area menu (hand-kept, like AREAS: the files do not say)
SCENE_NOTES = {
    "CrumblingGanonCastle": "the escape",
    "FinalBattleField": "the last fight",
}


def scene_title(area, scene):
    """(name, note, cutscene) of a layout set that is not an age of its area (a boss stage, the escape, a cutscene's
    set): the name a player knows where there is one, else its file name in words. Since 2026-11-14 the escape
    sequence's final room and the final boss's are listed too: they were only listed once their area was open."""
    import re
    s = str(scene or "")
    name = OTHER_PLACES.get(s)
    cut = s.startswith("Demo_")
    if not name:
        words = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\g<1> \g<2>", re.sub(r"([a-z])([A-Z])", r"\g<1> \g<2>", s.replace("_", " ")))
        name = re.sub(r" Stage$", " stage", words) if area == "DreamWorld" else words
    return name, SCENE_NOTES.get(s), cut


def place_name(scene):
    """the friendly name of the place an exit leads to: the Dynamic `NextBanc*` value's last part ("KokiriForest_Child",
    "EnemyMuseum", a path ending .bcett... is fine). None when it has no name a player would know (the editor then shows just
    "Exit")."""
    s = str(scene or "").split("/")[-1].split(".")[0]
    for suffix in ("_Child", "_Adult"):
        if s.endswith(suffix): s = s[: -len(suffix)]
    if s in AREAS: return AREAS[s][0]
    return OTHER_PLACES.get(s)


def _words(s):
    """a CamelCase file word in words: "BossRushIntervalRoom" -> "Boss Rush Interval Room" (as scene_title)"""
    import re
    return re.sub(r"([a-z])(\d)", r"\g<1> \g<2>", re.sub(r"([A-Z]+)([A-Z][a-z])", r"\g<1> \g<2>", re.sub(r"([a-z])([A-Z])", r"\g<1> \g<2>", s)))


# parts of the game's look file names that are not an area folder, with the name they stand for, and how it is known
LOOK_PARTS = {"Hole": "Grotto", "MainField": "Hyrule Field"}


def look_name(file):
    """the name a player knows for one of the game's looks (a WorldMgr palette file: "ForestTemple_Boss", "Hole_Fog", "MainField_Bluesky_3_Noon"),
    for the Light Zone's picker (oot/lightzone.py looks). Read from the file name by these rules only, so nothing is made up [files]:
      - a part that is an area folder (AREAS) or another place (OTHER_PLACES) is its name; a part that starts with one ("HountedWastelandBuilding")
        is that name and the rest in words ("Haunted Wasteland Building");
      - "Hole" is "Grotto" (the "Hole" palettes are the grottos', oot/lightzone.py); "MainField" is "Hyrule Field" (its world, oot/env.py area_env);
      - a place's own note in brackets ("Ganon's Castle (outside)") only when the name is that place alone;
      - "Dm_" (the game's cutscene looks) is dropped: the picker's group says Story scenes;
      - an hour's number before its word is dropped ("3_Noon" -> "Noon"); other numbers stay (a cutscene's own, "0030 C05");
      - anything else in words, as it is ("DanpeiGrave" -> "Danpei Grave": no name of ours over the files')."""
    parts = [p for p in str(file or "").split("_") if p]
    if parts and parts[0] == "Dm": parts = parts[1:]
    out = []
    for i, p in enumerate(parts):
        if p.isdigit() and len(p) == 1 and i + 1 < len(parts) and parts[i + 1][:1].isalpha(): continue      # (an hour's number)
        if p in LOOK_PARTS: out.append(LOOK_PARTS[p]); continue
        if p in AREAS: out.append(AREAS[p][0] if len(parts) == 1 else AREAS[p][0].split(" (")[0]); continue
        if OTHER_PLACES.get(p): out.append(OTHER_PLACES[p]); continue
        lead = max((k for k in AREAS if p.startswith(k) and p[len(k):][:1].isupper()), key=len, default=None)
        out.append(f"{AREAS[lead][0].split(' (')[0]} {_words(p[len(lead):])}" if lead else _words(p))
    return " ".join(" ".join(out).split()) or str(file or "")


def places():
    """{scene name: friendly name or None} for every scene an exit in the game leads to (and its Child / Adult forms)"""
    out = {}
    for k, v in AREAS.items(): out[k] = v[0]
    for k, v in OTHER_PLACES.items(): out[k] = v
    for k, v in AREAS.items():
        out[k + "_Child"] = out[k + "_Adult"] = v[0]
    return out


def routes(ApiError):
    """GET /api/places: the names exits lead to, for the exit chips (the destination is a scene name like KokiriForest_Child)"""
    def listing(q, body):
        if q.get("to"): return 200, {"to": q["to"], "name": place_name(q["to"])}
        return 200, {"places": places(), "note": "null: no name a player would know; show just 'Exit'"}
    return {("GET", "/api/places"): listing}

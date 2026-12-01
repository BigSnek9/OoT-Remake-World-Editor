"""THE LIGHT ZONE (a design decision, 2026-11-24: boxes that change the lighting while Link is inside, so rooms put in a dark box can look like
the Forest Temple; one box with presets the user can adjust, since the game's own looks differ only in their settings; and a zone can be kept out of
the sky light and the like, which fixes placed rooms that are too bright).

The game has one machine for this, in three kinds (tasks/atlas/look.md "Look zones: one machine, three kinds"; all from the files):
  - the zone is an invisible sphere actor (its ActorParam names the Sphere primitive, BancPrimitiveModelComponent/Sphere), uniform Scale = its
    radius, AI PaletteChangeArea, no Dynamic keys; placed in the Static layout with only Gyaml, Hash, Phive.Placement.ID, Rotate, SRTHash, Scale,
    Translate (all 13 placed in the game's area layouts, each with a module);
  - its look comes from a logic module element bound to it by an AiGroup {Hash, Logic, References: [{Id: InstanceName, Path: InstanceName,
    Reference: zone}]}: class ActorLogic<Kind>, property InstanceName, constant inputs Type (s32), Logic_Create true, Logic_Delete false,
    RespawnTrigger false, RadiusForFullPower (float, metres: 32 of 54.9 at the fairy fountains) and ResName (a Work/WorldMgr path);
  - the three kinds, by actor, class, Type and look file:
        FixedEnvPaletteChangeArea      Type 1  ResFixedEnvPalette (26)        indoor overrides on top of the area's look: exposure, chara light,
                                                                                hemi light, fog, white balance, bloom; it has NO sun field
        EnvPaletteTimeTableChangeArea  Type 4  ResEnvPaletteTimeTable (32)    a whole look by the hour: each entry names a full ResEnvPalette
                                                                                (87 fields, the sun BgDifIntensity among them)
        WeatherPaletteChangeArea       Type 0  ResWeatherInfluenceParam (12)  the weather's pull on the look
    and each has a game module made of that one element alone (GreatFairyFountain_..._ef3f, HyruleField_Common_5aa7, HyruleField_Adult_Prefab_35e2):
    those are the templates, copied with the element's values set (one module and one group per zone, as the fairy fountains have).

A whole look of one place (a dungeon, a grotto: the 64 palettes under Parent_Dungeon, the "Hole" ones the grottos', BgDifIntensity 0 = no sun)
is not a time table of its own in the game, but the game's tables can be one entry (GrumblingGanonCastle: {Name, TimeTableArray: [{EnvPalette,
Name: "Common"}]}). So a "place" look is the time table kind with a new one-entry table naming that palette: its sun, sky light, exposure and fog
replace the area's inside the zone, whatever the hour. Own tweaks are a new ResEnvPalette of the game's own form: "$parent" the picked palette and
only the changed fields (149 of the game's 191 palettes are written so). New look files go into Pack/EnvPalette.pack.zs, where all 274 of the
game's are; each of those has its own size-table row, so ours get one from a game file of the same kind (ZeldaMaker/size_inside.json, read by the
size table script).

The change: an add of the kit's Light Zone (type EnvPaletteTimeTableChangeArea) with the mark
    "lightZone": {"look": "<kind>/<file name>", "full": 0.05..1 (the share of the radius at full strength), "tweak": {field: value}}
kinds "place" (ResEnvPalette), "time", "fixed", "weather"; tweaks only on "place" looks, fields in TWEAKS, values inside the game's own range.
Not seen in the game yet.
"""
import hashlib
import os
import struct

from . import byml
from .build import ChangeError, W, hexh, mod_key

MARK = "lightZone"
PACK = "Pack/EnvPalette.pack.zs"
DIRS = {"place": ("ResEnvPalette", "game__wm__ResEnvPalette"), "time": ("ResEnvPaletteTimeTable", "game__wm__ResEnvPaletteTimeTable"),
        "fixed": ("ResFixedEnvPalette", "game__wm__ResFixedEnvPaletteParam"), "weather": ("ResWeatherInfluenceParam", "game__wm__ResWeatherInfluenceParam")}
# kind -> (actor, module class, Type, the game's one-element module)
ZONES = {"time": ("EnvPaletteTimeTableChangeArea", "ActorLogicEnvPaletteTimeTableChangeArea", 4, "HyruleField_Common_5aa7.logic.module.ainb"),
         "fixed": ("FixedEnvPaletteChangeArea", "ActorLogicFixedEnvPaletteChangeArea", 1, "GreatFairyFountain_Level_01_DeathMountainCrater_Prefab_ef3f.logic.module.ainb"),
         "weather": ("WeatherPaletteChangeArea", "ActorLogicWeatherPaletteChangeArea", 0, "HyruleField_Adult_Prefab_35e2.logic.module.ainb")}
ZONES["place"] = ZONES["time"]
KEYS = ("Gyaml", "Hash", "Phive", "Rotate", "SRTHash", "Scale", "Translate")      # (what the game's zones carry, and nothing else)
TABLE_LIKE = "WorldMgr/ResEnvPaletteTimeTable/GrumblingGanonCastle.game__wm__ResEnvPaletteTimeTable.bgyml"      # (the game's one-entry table, the form ours copy)
DEFAULT_LOOK = "place/Default"      # (the game's own plain dungeon look: the "Dungeon" world's DefaultEnvPalette)
DEFAULT_FULL = 0.6                  # (the game's zones: 32 of 54.9, 35 of 49.1, 40 of 55 m)
# the fields an own look may change on a "place" palette (each a number every palette has, after its $parent chain): what the editor's sliders show
TWEAKS = ("ExposureValue", "BgDifIntensity", "HemiLightIntensity", "AmbientIntensity", "WhiteBalanceTemperature", "FogStart", "FogEnd", "BloomIntensity")


def rel_of(kind, name):
    d, ext = DIRS[kind]
    return f"WorldMgr/{d}/{name}.{ext}.bgyml"


def work(rel):
    """a pack path as the game names it in a file: "Work/<path>.gyml\""""
    return "Work/" + rel[:-6] + ".gyml"


def kind(c):
    return isinstance(c, dict) and c.get("op") == "add" and isinstance(c.get(MARK), dict)


def parse(mark, pack, lk=None):
    """the mark -> (kind, name, full, tweak), checked; ChangeError when it can't be built. `lk`: looks(game), for the tweaks' fields and ranges"""
    look = str(mark.get("look") or DEFAULT_LOOK)
    k, _, name = look.partition("/")
    if k not in DIRS or not name: raise ChangeError(f"Light Zone: \"{look}\" is not a look (kind/name)")
    if rel_of(k, name) not in pack: raise ChangeError(f"Light Zone: the game has no look {name}")
    try: full = float(mark.get("full", DEFAULT_FULL))
    except (TypeError, ValueError): raise ChangeError("Light Zone: its full-strength share is not a number")
    if not 0.05 <= full <= 1.0: raise ChangeError("Light Zone: its full-strength share must be 0.05 to 1")
    tweak = {}
    for f, v in (mark.get("tweak") or {}).items():
        if f not in TWEAKS: raise ChangeError(f"Light Zone: {f} is not a setting it can change")
        if k != "place": raise ChangeError("Light Zone: only a place's look can be changed (a dungeon, a cave, an hour)")
        try: tweak[f] = float(v)
        except (TypeError, ValueError): raise ChangeError(f"Light Zone: {f} is not a number")
        if lk is not None:      # (only a field the look has, after its $parent chain (no value of ours where the game has none), inside the game's own range)
            if f not in lk["defaults"].get(look, {}): raise ChangeError(f"Light Zone: the look {name} has no {f}")
            r = lk["tweak"][f]
            if not r["min"] <= tweak[f] <= r["max"]: raise ChangeError(f"Light Zone: {f} {tweak[f]:g} is outside the game's own {r['min']:g} to {r['max']:g}")
    return k, name, full, tweak


def _pack(b):
    """the look pack as this build has it: the game's, plus what earlier zones added"""
    if getattr(b, "look_pack", None) is None:
        from .files import sarc_read
        raw, did = b.game.read(PACK)
        b.look_pack = (sarc_read(raw), did, len(raw), {})      # (files, dict id, game size, our new files)
    return b.look_pack


def _add_file(b, rel, data, like):
    """a new look file into the pack, with its size-table row from `like` (a game file of the same kind) and what it is bigger"""
    from .files import sarc_write
    files, did, size, mine = _pack(b)
    if rel in files and rel not in mine: raise ChangeError(f"Light Zone: {rel} is the game's")
    files[rel] = mine[rel] = data
    b.extra_files[PACK] = (sarc_write(files), did, size)
    r32 = lambda n: (n + 31) & ~31
    b.size_inside[rel] = [like, max(0, r32(len(data)) - r32(len(files[like])))]


def _name(b, lay, cid, what):
    return f"MkLook{what}_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{cid}".encode(), digest_size=4).hexdigest()


def _module(b, k, inst, resname, radius_full, name):
    """the game's one-element module of that kind, with this zone's values"""
    from . import ainb, ainb_edit as ed
    from .ainb import U32
    actor, cls, typ, tmpl = ZONES[k]
    a = ainb.parse(b.game.read("Logic/" + tmpl)[0])
    specs = ed.decompose(a)
    if len(specs) != 1 or ed.element_name(a, specs[0]) != cls: raise ChangeError(f"Light Zone: the game's module {tmpl} is not one {cls}")
    s = specs[0]
    ed.set_prop_string(a, s, "InstanceName", inst)
    ed.set_input_string(a, s, "ResName", resname)
    for nm, kk, v in (("Type", 0, typ), ("RadiusForFullPower", 2, radius_full)):
        ent = s.ins[kk][ed.input_index(a, s, nm, kk)]
        if struct.unpack_from("<h", ent, 4)[0] != -1: raise ChangeError(f"Light Zone: {tmpl} {nm} is not a constant")
        struct.pack_into("<i" if kk == 0 else "<f", ent, 12, v)
    ed.compose(a, specs)
    a.words[1] = a.add_string("%s.logic.module" % name)
    return a.build(), "Logic/%s.logic.module.ainb" % name


def build_all(b, lay, touched, made, warn):
    """after all changes: every Light Zone the document placed in this set becomes the game's look zone of its kind, with its module, its group and any
    new look file. The log lines"""
    from . import logic_general as lg
    out = []
    if not hasattr(b, "size_inside"): b.size_inside = {}
    for cid, c in list(getattr(b, "change_index", {}).items()):
        if not kind(c) or cid not in made: continue
        try:
            if "/".join(b.set_id(c.get("set"))) != lay.id: continue
            files = _pack(b)[0]
            k, name, full, tweak = parse(c[MARK], files, looks(b.game))
            h = made[cid]
            w, a = lay.find(h)
            if a is None: raise ChangeError("Light Zone: its object was not placed")
            if "Static" not in lay.root: raise ChangeError(f"Light Zone: {lay.id} has no Static layout to hold its group")
            actor = ZONES[k][0]
            s = a.get("Scale", [1.0, 1.0, 1.0])
            s = [s, s, s] if isinstance(s, (int, float)) else s
            r = max(abs(float(v)) for v in s)
            if not r > 0: raise ChangeError("Light Zone: it has no size")
            a["Gyaml"] = actor
            a["Scale"] = [r, r, r]
            a.setdefault("Phive", {"Placement": {"ID": byml.U64(h)}})
            for key in [x for x in a if x not in KEYS]: del a[key]
            moved = lg._to_static(lay, [(h, w, a)], touched)
            res = rel_of(k, name)
            if k == "place":      # (a whole place's look: a one-entry time table naming it, or an own palette over it)
                if tweak:
                    pal = rel_of("place", _name(b, lay, cid, "Pal"))
                    _add_file(b, pal, byml.write(dict({"$parent": work(res), "Name": "MkLook"}, **tweak), 7, False), res)
                    res = pal
                table = rel_of("time", _name(b, lay, cid, "Time"))
                _add_file(b, table, byml.write({"Name": "MkLook", "TimeTableArray": [{"EnvPalette": work(res), "Name": "Common"}]}, 7, False), TABLE_LIKE)
                res = table
            inst = f"{actor}_{hexh(h)[-4:]}"
            mod = _name(b, lay, cid, "")
            data, rel = _module(b, k, inst, work(res), round(full * r, 3), mod)
            b.extra_files[rel] = (data, None, None)
            group = b.fresh_hash(lay, f"{cid}#lookgroup", made)
            made[f"{cid}#lookgroup"] = group
            lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mod, mod),
                                                                  "References": [{"Id": inst, "Path": inst, "Reference": byml.U64(h)}]})
            warn.append(W("info", "lightzone-untested", "A Light Zone is the game's own look zone (its sphere, a module of the game's one-element form "
                          "and a group). Nobody has seen one of ours in the game yet.", change=cid, set=lay.id))
            out.append(f"light zone {hexh(h)}: {actor}, {k} look {name}{' with ' + ', '.join(sorted(tweak)) + ' changed' if tweak else ''}, "
                       f"radius {r:.1f} m, full strength inside {full * r:.1f} m (module {mod})" + (f"; moved to Static: {', '.join(moved)}" if moved else ""))
        except ChangeError as e:
            warn.append(W("error", "bad-change", f"{e}", change=cid, set=lay.id))
    return out


# ---------------------------------------------------------------------------------------------------------------- the looks the editor offers
_looks = {}


def looks(game):
    """every look a zone can take, grouped as the game uses them, with the game's own range of every tweak field (kept per game folder):
    {"groups": [{"id", "name", "looks": [{"id": "kind/name", "name", "kind", "sun": bool | None}]}], "tweak": {field: {"min", "max"}}, "defaults": {look id: {field: v}}}"""
    key = getattr(game, "romfs", None) or id(game)
    if key in _looks: return _looks[key]
    from . import env
    pack = env._pack_files(game)
    names = lambda d: sorted(os.path.basename(k).split(".")[0] for k in pack if k.startswith(f"WorldMgr/{d}/"))
    def chain_root(n):
        seen = 0
        while n and seen < 8:
            d = byml.read(pack[rel_of("place", n)])[1] if rel_of("place", n) in pack else {}
            p = d.get("$parent")
            if not p: return n
            n, seen = os.path.basename(p).split(".")[0], seen + 1
        return n
    from .where import look_name as nice      # (the name a player knows: its places by their names, read from the file name, oot/where.py)
    full = {n: env.read(game, rel_of("place", n)) or {} for n in names("ResEnvPalette")}
    dungeon, hour, story = [], [], []
    for n in full:
        if n.startswith("Parent_"): continue      # (the bases the others are made from)
        if n.startswith("Dm_"): story.append(n)
        elif chain_root(n) == "Parent_Dungeon" or n in ("Default", "Inside_DarkRoom", "HyruleCastle", "SageRoom", "EnemyMuseum", "BossRushIntervalRoom"): dungeon.append(n)
        else: hour.append(n)
    def item(k, n):
        sun = None
        if k == "place": sun = float(full[n].get("BgDifIntensity", 0) or 0) > 0
        return {"id": f"{k}/{n}", "name": nice(n), "kind": k, "sun": sun}
    groups = [{"id": "dungeon", "name": "Dungeons & caves", "looks": [item("place", n) for n in sorted(dungeon)]},
              {"id": "indoor", "name": "Indoor", "looks": [item("fixed", n) for n in names("ResFixedEnvPalette")]},
              {"id": "time", "name": "Outdoor by hour", "looks": [item("time", n) for n in names("ResEnvPaletteTimeTable")]},
              {"id": "hour", "name": "One hour", "looks": [item("place", n) for n in sorted(hour)]},
              {"id": "story", "name": "Story scenes", "looks": [item("place", n) for n in sorted(story)]},
              {"id": "weather", "name": "Weather", "looks": [item("weather", n) for n in names("ResWeatherInfluenceParam")]}]
    rng, defaults = {}, {}
    for n, d in full.items():
        if n.startswith("Parent_"): continue
        defaults[f"place/{n}"] = {}
        for f in TWEAKS:
            v = d.get(f)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                v = float(v)
                defaults[f"place/{n}"][f] = round(v, 4)
                r = rng.setdefault(f, {"min": v, "max": v})
                r["min"], r["max"] = min(r["min"], v), max(r["max"], v)
    out = {"groups": groups, "tweak": {f: {k: round(v, 4) for k, v in rng[f].items()} for f in TWEAKS if f in rng}, "defaults": defaults,
           "default": DEFAULT_LOOK, "full": DEFAULT_FULL}
    _looks[key] = out
    return out


# ---------------------------------------------------------------------------------------------------------------- placed rooms' own looks
# THE LOOK OF A PLACED ROOM'S HOME (a design decision, 2026-11-24: a placed room gets its lighting automatically, with no box to make
# by hand). Each placed Full Room (oot/roomlight.py match: its box, where it stands and how it is turned)
# gets the look its home set's world gives it (files: Banc/GameBancParam/<set> WorldMgrName -> WorldParam; oot/env.py):
#   - a DefaultEnvPalette (every dungeon world: ForestTemple's EV 3.25, no sun) -> a "place" zone of that palette;
#   - else an IndoorFixedEnvPalette (houses: overrides on top of the area's) -> a "fixed" zone of it;
#   - else its BasePalette_Bluesky time table (outdoors) -> a "time" zone of it.
# The world's IndoorFixedEnvPalette next to a DefaultEnvPalette (ForestTemple_UndergroundCanal) is not added: one zone has one kind, and what part of
# the dungeon the game applies it to is not known.
# HOW, the game's own way for rooms under an outdoor set (program and files: tasks/atlas/look.md "How the game picks the look"). Not sphere zones:
# a time-table zone writes one slot of the world manager every frame and the last writer wins, so two of them overlapping, or one with one of
# the area's own look boxes, switch the look back and forth (seen in a test level, 2026-11-24: the whole room's colour, brightness or fog
# kept switching back and forth). The Graveyard's own grottos (Graveyard_Common_95b0) do it so: an `Area` box per room (Layer Player) watched
# by `HoldActorObserverBySensorHitInfo` (Player), the boxes ORed into one `HoldWmSetEnvPalette` {EnvPaletteResName: the palette itself,
# ChangeSpeed 5 (instant), Priority 0}, which the world manager settles by Priority, not by thread order. So each placed room gets an `Area` box
# that is its box (rising from the middle of its bottom face, Scale = half its size, turned with it, ROOM_BOX_DOWN m more under it), and the
# rooms of one look in a set share one module of that pattern with ChangeSpeed ROOM_SPEED and Priority ROOM_PRIORITY (over the grottos' 0, so a room over one of them wins
# by rule). A "fixed" look (houses) uses the game's `HoldWmSetIndoorFixedEnvPalette` the same way (Graveyard_Common_02f5, Dampe's hut). Two
# rooms of different looks whose boxes overlap are said in a warning (equal priorities settle by a MurmurHash3 of the look name plus ChangeSpeed: the same
# winner every frame, program 0x3452520 and 0x3451700). A room whose middle is
# inside one of the level's own Light Zones keeps that zone. Off with ZMAKER_ROOMLOOK=0.
ROOM_PRIORITY = 1      # (the game's own rooms walked between: Ganon's Castle's ten room looks are Priority 1 (files); over the Graveyard grottos' 0)
ROOM_SPEED = 4         # (ChangeSpeed 4: a 0.5 s blend (program 0x3f182ec), as the game's rooms walked into through doors: Ganon's Castle's rooms,
#                        Shadow Temple's halls, Forest Temple room 14 (files, all 4). 5 (instant) is for grottos dropped into. So going through a door
#                        from one room into the next, or out to the area, blends (a design decision, 2026-11-24))
ROOM_BOX_DOWN = 0.5    # m under the room's lowest point
# THE AREA BOX RISES FROM ITS TRANSLATE: x and z reach Scale either side, y goes from Translate up to Translate + 2 Scale (in its own turn). Files: every
# game look box sits with its Translate on the floor (Temple of Time 101.9, its floor 102.3, 2 Scale up 157.3 against the building's top 154.2;
# Dampe's hut 99.2 under its floor 100.7, up to 107.8 against 106.3; Dodongo's hall 95.6 with its ledges' own boxes at 100); a box centred there
# would hang 28 m under the Temple's floor. Tests: game test batch 45 (a box fired only with Link at or over its Translate y: tasks/NOW_D.md), and
# a test in the game, 2026-11-24 (a room box centred at y 79.5: the look held on the floor at 80 and went the moment Link jumped down to 75).
# The program's shape code (0x282abb0 -> 0xb15440) is not read.
LOOK_FROM = "Graveyard_Common_95b0.logic.module.ainb"      # the grottos' module: Area, observer, OR and HoldWmSetEnvPalette
LOOK_NODE = {"place": (LOOK_FROM, "HoldWmSetEnvPalette", "EnvPaletteResName"),
             "fixed": ("Graveyard_Common_02f5.logic.module.ainb", "HoldWmSetIndoorFixedEnvPalette", "FiexdEnvPaletteResName")}      # (the game's own spelling)
ROOM_LOOK_ENV = "ZMAKER_ROOMLOOK"


def room_look(game, home_set):
    """(kind, look name) of a set's own look as its world gives it (above), or None"""
    from . import env
    banc = env.read(game, f"Banc/GameBancParam/{home_set}.game__banc__GameBancParam.bgyml") or {}
    world = env.read(game, banc.get("WorldMgrName")) or {}
    pack = env._pack_files(game)
    for key, k in (("DefaultEnvPalette", "place"), ("IndoorFixedEnvPalette", "fixed"), ("BasePalette_Bluesky", "time")):
        p = world.get(key)
        n = os.path.basename(env._ref(p) or "").split(".")[0] if p else None
        if n and rel_of(k, n) in pack: return k, n
    return None


def room_box(pl):
    """(world centre, half size, turn matrix) of the volume a placed room's `Area` box covers: the room's box, ROOM_BOX_DOWN more under it"""
    import numpy as np
    lo, hi = np.asarray(pl["box"][0], np.float64).copy(), np.asarray(pl["box"][1], np.float64)
    lo[1] -= ROOM_BOX_DOWN
    M = np.asarray(pl["M"], np.float64)
    return pl["T"] + M @ ((lo + hi) / 2), (hi - lo) / 2, M


def area_place(box):
    """(Translate, Scale) of the `Area` actor that covers `box` (centre, half, M): it rises from its Translate (above), so the Translate is the
    middle of the box's bottom face and the Scale its half size"""
    import numpy as np
    c, half, M = box
    return c - M @ np.array([0.0, half[1], 0.0]), half


def boxes_overlap(a, b):
    """whether two turned boxes (centre, half, M) overlap (the separating axis test, 15 axes)"""
    import numpy as np
    (ca, ha, A), (cb, hb, B) = a, b
    d = cb - ca
    axes = [A[:, i] for i in range(3)] + [B[:, i] for i in range(3)]
    axes += [np.cross(A[:, i], B[:, j]) for i in range(3) for j in range(3)]
    for ax in axes:
        n = np.linalg.norm(ax)
        if n < 1e-9: continue
        ax = ax / n
        ra = sum(ha[i] * abs(float(A[:, i] @ ax)) for i in range(3))
        rb = sum(hb[i] * abs(float(B[:, i] @ ax)) for i in range(3))
        if abs(float(d @ ax)) > ra + rb - 1e-6: return False
    return True


def look_module(game, k, insts, resname, name):
    """the grottos' module (LOOK_FROM) for these `Area` instance names: an Area slot and its Player observer each, ORed (one: itself) into the
    kind's look node {resname, ChangeSpeed ROOM_SPEED, Priority ROOM_PRIORITY} -> (bytes, rel)"""
    from . import ainb, ainb_edit as ed
    from .ainb_gen import import_spec, _strip, BASE_FROM
    if not insts: raise ChangeError("room look: no rooms")
    src = ainb.parse(game.read("Logic/" + LOOK_FROM)[0])
    sp = ed.decompose(src)
    first = lambda a, specs, cls: next(x for x in specs if ed.element_name(a, x) == cls)
    new = ainb.parse(game.read("Logic/" + BASE_FROM)[0])
    specs, hits = [], []
    for inst in insts:
        area = import_spec(new, src, first(src, sp, "ActorLogicAreaActor"))
        _strip(new, area)
        ed.set_prop_string(new, area, "InstanceName", inst)
        specs.append(area)
        obs = import_spec(new, src, first(src, sp, "HoldActorObserverBySensorHitInfo"))
        obs.q, obs.multi, obs.plugs[0], obs.qrank, obs.mrank = [], [], [], None, None
        specs.append(obs)
        ed.connect(new, specs, len(specs) - 1, "SensorHitInfoMulti", len(specs) - 2, "SensorHitInfo", 5, 5)
        area.plugs[0] = [struct.pack("<II", len(specs) - 1, new.add_string("SensorHitInfo"))]      # (the game keeps the pointer's link on the Area too: its observer, "SensorHitInfo" (files: 95b0, 02f5, the Poe pop-up))
        hits.append((len(specs) - 1, "IsHit"))
    on = hits[0]
    if len(hits) > 1:
        orr = import_spec(new, src, first(src, sp, "OperateOR"))
        orr.qrank = orr.mrank = None
        specs.append(orr)
        ed.set_multi(new, specs, len(specs) - 1, "BoolMulti", hits)
        on = (len(specs) - 1, "True")
    fn, cls, res_in = LOOK_NODE[k]
    hs = ainb.parse(game.read("Logic/" + fn)[0])
    hold = import_spec(new, hs, first(hs, ed.decompose(hs), cls))
    _strip(new, hold)
    for nm, v in (("ChangeSpeed", ROOM_SPEED), ("Priority", ROOM_PRIORITY)):
        if any(new.s(int.from_bytes(e[:4], "little")) == nm for e in hold.ins[0]): ed.set_const(new, hold, nm, v, 0)
    ed.set_input_string(new, hold, res_in, resname)
    specs.append(hold)
    ed.connect(new, specs, len(specs) - 1, "BootUp", on[0], on[1])
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def room_zones(b, layouts, made, warn):
    """after all changes: an `Area` box on each placed Full Room, set to its home's look by the grottos' module (above) -> log lines"""
    import numpy as np
    if os.environ.get(ROOM_LOOK_ENV, "1") == "0": return []
    b.room_match(layouts, warn)
    places = getattr(b, "room_places", None) or []
    if not places: return []
    if not hasattr(b, "size_inside"): b.size_inside = {}
    own = {}      # set id -> [(centre, radius)] of the level's own Light Zones
    for cid, c in getattr(b, "change_index", {}).items():
        if not (kind(c) and cid in made): continue
        try: sid = "/".join(b.set_id(c.get("set")))
        except Exception: continue
        a = layouts[sid].find(made[cid])[1] if sid in layouts else None
        if a is None or "Translate" not in a: continue
        s = a.get("Scale", [1.0, 1.0, 1.0])
        own.setdefault(sid, []).append((np.array([float(v) for v in a["Translate"]]), max(abs(float(v)) for v in (s if isinstance(s, list) else [s]))))
    out, looks_, by_set = [], {}, {}
    for pl in places:
        lay = layouts[pl["set"]]
        mid = pl["T"] + pl["M"] @ ((np.asarray(pl["box"][0], np.float64) + np.asarray(pl["box"][1], np.float64)) / 2)
        if any(np.linalg.norm(mid - c) <= r for c, r in own.get(pl["set"], ())):
            out.append(f"{lay.id}: the room from {pl['home']} keeps the Light Zone it stands in")
            continue
        if pl["home"] not in looks_: looks_[pl["home"]] = room_look(b.game, pl["home"])
        lk = looks_[pl["home"]]
        if lk is None or lk[0] not in LOOK_NODE or "Static" not in lay.root:
            warn.append(W("info", "room-look", f"A room from {pl['home']} keeps the area's look: "
                          + ("its home's look was not found." if lk is None else "its home's look is an outdoor time of day, which no room box sets yet."), set=lay.id))
            continue
        by_set.setdefault(pl["set"], []).append((lk, room_box(pl), pl["home"]))
    for sid, rooms in by_set.items():
        lay = layouts[sid]
        groups = {}
        for i, (lk, _bx, _h) in enumerate(rooms): groups.setdefault(lk, []).append(i)
        for n_g, ((k, name), ids) in enumerate(sorted(groups.items())):
            key = f"roomlook{n_g}"
            insts = []
            for i in ids:
                c, half, M = rooms[i][1]
                c, half = area_place(rooms[i][1])
                cid = f"{key}#box{i}"
                h = b.fresh_hash(lay, cid, made)
                made[cid] = h
                act = {"Gyaml": "Area", "Hash": byml.U64(h), "Phive": {"Placement": {"ID": byml.U64(h)}},
                       "SRTHash": byml.U32(int.from_bytes(hashlib.blake2b(h.to_bytes(8, "little"), digest_size=4).digest(), "little")),
                       "Scale": [round(float(v), 4) for v in half], "Translate": [float(v) for v in c]}
                rot_ = _euler(M)
                if any(abs(v) > 1e-6 for v in rot_): act["Rotate"] = [float(v) for v in rot_]
                lay.root["Static"].setdefault("Actors", []).append(act)
                insts.append((f"Area_{hexh(h)[-4:]}", h))
            mod = _name(b, lay, key, "")
            data, rel = look_module(b.game, k, [x for x, _ in insts], work(rel_of(k, name)), mod)
            b.extra_files[rel] = (data, None, None)
            group = b.fresh_hash(lay, f"{key}#lookgroup", made)
            made[f"{key}#lookgroup"] = group
            lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mod, mod),
                                                                  "References": [{"Id": x, "Path": x, "Reference": byml.U64(h)} for x, h in insts]})
            homes = ", ".join(sorted({rooms[i][2] for i in ids}))
            out.append(f"{sid}: {len(ids)} room{'' if len(ids) == 1 else 's'} from {homes}: their home's look ({k} {name}), a box each")
        said = set()
        for i in range(len(rooms)):
            for j in range(i + 1, len(rooms)):
                pair = tuple(sorted((rooms[i][0][1], rooms[j][0][1])))
                if rooms[i][0] != rooms[j][0] and pair not in said and boxes_overlap(rooms[i][1], rooms[j][1]):
                    said.add(pair)
                    warn.append(W("info", "room-look", f"Rooms from {rooms[i][2]} and {rooms[j][2]} overlap and have different looks: where they meet, "
                                  "one of the two looks shows, always the same one. Move them apart to keep each room's own up to its wall.", set=sid))
    return out


# THE FOG OF A PLACED ROOM'S HOME (2026-11-24: the fog around the floor the real Forest Temple has, for its placed rooms too).
# A dungeon's fog is the game's VolumeFogArea boxes placed in its layout (files: 17 in the Forest Temple), each only Gyaml, Hash, Phive, SRTHash,
# Rotate?, Scale (the box) and Translate, with Dynamic {FogParams: a preset of System/GameGraphics/VolumeFogAreaParam}: no module, no group.
# So a placed Full Room takes its home set's fog in the room's box (FOG_REACH more each side), moved and turned with the room, each box with its
# own preset. OFF unless ZMAKER_ROOMFOG=1 (a design decision, 2026-11-27: the fog boxes were never seen to show their fog
# around the ground in the game; room_fog). Not seen in the game.
# TRIMMED TO ITS ROOM (2026-11-27): a home fog box is sized for the dungeon, not the one room (Gerudo Training Ground's Room 06 brought a
# 28 x 24 x 54 m box that reached over a test level's next rooms). So a room takes the part of each home fog box that lies in its own box
# (FOG_REACH more each side, in the home's frame), and every home box that reaches into it, not only those whose middle is in it: what the
# room had at home, and nothing of it outside. THE BOX [files, scratch fog_rule.py over the 214 home fog boxes whose Translate lies in a kit
# room]: Translate is the box's MIDDLE and Scale its WHOLE size along its own axes (read so, 147 of 207 upright ones lie inside their room's
# box with 1 m slack, x and z 116; read as middle + half size 31 and 19, as rising from Translate 49; the boxes' middles sit 0.85 m under the
# rooms' middles, median); all 524 have a list Scale, none negative. The program's own reading is not read. A home box turned against the
# home's axes (by a non-right angle) keeps its own turn and is cut along its own axes to the reach of its common part with the room's box
# (fog_part, _common): it holds all of the room's part and none of the home box outside it, but a corner may stand past the room's box (kit
# rooms: 52 of 380 parts, the most 18 m at Inside Ganon's Castle, whose rooms stand at 30 degrees in their home). A part thinner than FOG_MIN on any
# side inside the room's own box is left out: thinner than the game's thinnest fog box (0.95 m, KakarikoVillage_WellHole; files, all 524).
# The Hash stays room<n>#fog<i>, i the box's place in its home's list.
FOG_REACH = 1.0
FOG_MIN = 0.95
ROOM_FOG_ENV = "ZMAKER_ROOMFOG"
FOG_TYPE = "VolumeFogArea"


def _euler(R):
    """the game's Rotate (radians x, y, z) of a matrix Rz . Ry . Rx (oot/foliage.py rot)"""
    import math
    y = math.asin(max(-1.0, min(1.0, -float(R[2, 0]))))
    return [math.atan2(float(R[2, 1]), float(R[2, 2])), y, math.atan2(float(R[1, 0]), float(R[0, 0]))]


def fog_size(f):
    """a VolumeFogArea's whole size along its own axes (its Scale: above)"""
    import numpy as np
    s = f.get("Scale", [1.0, 1.0, 1.0])
    return np.abs(np.array([float(v) for v in (s if isinstance(s, list) else [s] * 3)], np.float64))


def fog_part(c, size, R, lo, hi, reach=FOG_REACH):
    """the part of a fog box (middle c, whole size `size` along its own axes, turn R: all in the room's home frame, from its origin) in the
    room's box lo..hi grown by `reach` -> (middle, whole size along its own axes), or None when it does not reach FOG_MIN into the room's own
    box on every side. Unturned or turned by right angles: the exact common box; else cut along its own axes (above)"""
    import numpy as np
    lo, hi = np.asarray(lo, np.float64), np.asarray(hi, np.float64)
    c, size, R = np.asarray(c, np.float64), np.asarray(size, np.float64), np.asarray(R, np.float64)
    fog = (c, size / 2, R)
    inner = _common(fog, ((lo + hi) / 2, (hi - lo) / 2, np.eye(3)))
    if inner is None: return None
    a = (R.T @ (inner - c).T).T      # (the part in the room's own box, along the fog box's own axes)
    if (a.max(axis=0) - a.min(axis=0) < FOG_MIN).any(): return None
    v = _common(fog, ((lo + hi) / 2, (hi - lo) / 2 + reach, np.eye(3)))
    a = (R.T @ (v - c).T).T
    k0, k1 = np.maximum(a.min(axis=0), -size / 2), np.minimum(a.max(axis=0), size / 2)
    return c + R @ ((k0 + k1) / 2), k1 - k0


def _common(p, q):
    """the corners of the common part of two turned boxes (middle, half size, turn), or None: every edge of each clipped to the other (a corner
    of the common part is a box's corner inside the other or where an edge of one crosses a face of the other)"""
    import itertools
    import numpy as np
    out = []
    for (ca, ha, A), (cb, hb, B) in ((p, q), (q, p)):
        corners = {s: ca + A @ (np.array(s) * ha) for s in itertools.product((-1, 1), repeat=3)}
        for s in corners:
            for k in range(3):
                if s[k] > 0: continue
                t = list(s); t[k] = 1
                a, b = corners[s], corners[tuple(t)]
                t0, t1 = 0.0, 1.0
                pa, d = B.T @ (a - cb), B.T @ (b - a)      # (the edge in the other box's frame)
                for j in range(3):
                    if abs(d[j]) < 1e-12:
                        if abs(pa[j]) > hb[j] + 1e-9: t0, t1 = 1.0, 0.0
                        continue
                    u0, u1 = sorted(((-hb[j] - pa[j]) / d[j], (hb[j] - pa[j]) / d[j]))
                    t0, t1 = max(t0, u0), min(t1, u1)
                if t0 <= t1 + 1e-12: out += [a + t0 * (b - a), a + t1 * (b - a)]
    return np.array(out) if out else None


def room_fog(b, layouts, made, warn):
    """after all changes: each placed Full Room's home fog, trimmed to the room and moved with it (above) -> log lines"""
    import copy
    import numpy as np
    from .foliage import rot
    from .lightbake import layout_actors
    # (OFF unless ZMAKER_ROOMFOG=1: a design decision, 2026-11-27, the fog boxes were never seen to show their fog around
    # the ground. A home's fog box is sized for its dungeon, not for the one room placed: in a test level, before the trim below, 20 % of
    # Gerudo Training Room 06's box (its lava pit) lay under Inside Ganon's Castle's CentralTower_5F box, read as the game's boxes are (Translate
    # the middle, Scale the whole size; read as half sizes, as first checked, three rooms' boxes reached it); now 0.6 %, where the rooms' own
    # boxes meet. Not seen in the game, trimmed or not)
    if os.environ.get(ROOM_FOG_ENV, "0") != "1": return []
    b.room_match(layouts, warn)
    out, homes = [], {}
    for n_room, pl in enumerate(getattr(b, "room_places", None) or []):
        lay = layouts[pl["set"]]
        key = (pl.get("area") or pl["home"], pl["home"])
        if key not in homes:
            try: homes[key] = [a for a in layout_actors(b.game, *key) if a.get("Gyaml") == FOG_TYPE and "Translate" in a]
            except Exception as e:
                homes[key] = []
                warn.append(W("warning", "room-fog", f"A room from {pl['home']} has no fog of its own: {type(e).__name__}: {e}.", set=lay.id))
        lo, hi = np.asarray(pl["box"][0], np.float64), np.asarray(pl["box"][1], np.float64)
        n = 0
        for i, f in enumerate(homes[key]):
            Rh = rot(f.get("Rotate"))
            part = fog_part(np.array([float(v) for v in f["Translate"]]) - pl["origin"], fog_size(f), Rh, lo, hi)
            if part is None: continue
            L, whole = part
            cid = f"room{n_room}#fog{i}"
            h = b.fresh_hash(lay, cid, made)
            made[cid] = h
            a = copy.deepcopy(f)
            a["Hash"] = byml.U64(h)
            a["Phive"] = {"Placement": {"ID": byml.U64(h)}}
            a["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(h.to_bytes(8, "little"), digest_size=4).digest(), "little"))
            a["Translate"] = [float(v) for v in pl["T"] + pl["M"] @ L]
            a["Scale"] = [round(float(v), 4) for v in whole]
            R = pl["M"] @ Rh
            if not np.allclose(R, np.eye(3), atol=1e-6): a["Rotate"] = _euler(R)
            else: a.pop("Rotate", None)
            lay.root["Static" if "Static" in lay.root else "Dynamic"].setdefault("Actors", []).append(a)
            n += 1
        if n: out.append(f"{lay.id}: the room from {pl['home']} brings its {n} fog box{'' if n == 1 else 'es'}")
    return out

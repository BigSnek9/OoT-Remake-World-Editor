"""An area's sky, light and fog, as the game sets them (worked out from the files, 2026-11-11; FINDINGS.md "Sky and light").

The chain, from an area set:
  Banc/GameBancParam/<set>  WorldMgrName -> WorldMgr/WorldParam/<w> (with "$parent")
      sun: MainLightAzimuth / MainLightElevation (degrees), IsExistSunMoon, sunrise/sunset hours, SunRiseAzimuth
      BasePalette_Bluesky / BasePalette_Cloudy -> a ResEnvPaletteTimeTable: palettes by hour, blended over BlendTime
      DefaultEnvPalette (dungeons: one palette), IndoorFixedEnvPalette (houses: overrides on top)
  Banc/GameBancParam/<set>  EnvSetName -> gsys/EnvSetParam/<e> (with "$parent")
      Sky -> agl/SkyParam (the atmosphere: Rayleigh and Mie scattering), ColorCorrect, Bloom
The WorldMgr/Res* files sit in Pack/EnvPalette.pack.zs; the rest are loose. A "Work/<path>.gyml" reference is the file
"<path>.bgyml".
"""
import os

from . import byml
from .files import sarc_read

_pack = {}


def _pack_files(game):
    if not _pack:
        _pack.update(sarc_read(game.read("Pack/EnvPalette.pack.zs")[0]))
    return _pack


def _ref(path):
    """a "Work/....gyml" reference -> the romfs path of its .bgyml"""
    if not path: return None
    if path.startswith("Work/"): path = path[5:]
    return path[:-5] + ".bgyml" if path.endswith(".gyml") else path


def _merge(base, over):
    for k, v in over.items():
        base[k] = _merge(dict(base[k]), v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return base


def read(game, path, depth=0):
    """a bgyml as a dict, its "$parent" chain merged under it (nested groups key by key); None when missing"""
    path = _ref(path)
    if not path: return None
    if os.path.exists(game.path(path)):
        d = game.read(path)[0]
    elif path in _pack_files(game):
        d = _pack_files(game)[path]
    else:
        return None
    out = dict(byml.read(d)[1])
    parent = out.pop("$parent", None)
    if parent and depth < 8:
        out = _merge(read(game, parent, depth + 1) or {}, out)
    return out


def _timetable(game, path):
    t = read(game, path)
    if not t: return None
    entries = []
    for e in t.get("TimeTableArray", []):
        entries.append({"name": e.get("Name"), "hour": e.get("Hour", 0), "min": e.get("Min", 0),
                        "blend": e.get("BlendTime", 0), "palette": read(game, e.get("EnvPalette")),
                        "file": os.path.basename(_ref(e.get("EnvPalette")) or "").split(".")[0]})
    keep = {k: v for k, v in t.items() if k != "TimeTableArray"}
    return dict(keep, entries=entries, file=os.path.basename(_ref(path)).split(".")[0])


def area_env(game, set_name):
    """everything the viewer needs to light a set like the game, or None when the set has no world settings"""
    banc = read(game, f"Banc/GameBancParam/{set_name}.game__banc__GameBancParam.bgyml")
    if not banc: return None
    world = read(game, banc.get("WorldMgrName")) or {}
    envset = read(game, f"gsys/EnvSetParam/{banc['EnvSetName']}.gsys__EnvSetParam.bgyml") if banc.get("EnvSetName") else None
    envset = envset or read(game, "gsys/EnvSetParam/MainField.gsys__EnvSetParam.bgyml") or {}
    if not world.get("BasePalette_Bluesky"):   # (Hyrule Field: its parent, MainField, is not in the files; its one
        for c in world.get("ConditionEnvTimePalette") or []:   # conditional palette, else the field's default)
            world = dict(world, BasePalette_Bluesky=c.get("BasePalette_Bluesky"), BasePalette_Cloudy=c.get("BasePalette_Cloudy"))
            break
        else:
            if not world.get("DefaultEnvPalette"):
                world = dict(world, BasePalette_Bluesky="WorldMgr/ResEnvPaletteTimeTable/MainField_Bluesky.game__wm__ResEnvPaletteTimeTable.bgyml")
    keys = ("MainLightAzimuth", "MainLightElevation", "MainLightMinElevation", "IsExistSunMoon", "IsSolarMotion",
            "SunriseHoure", "SunriseMin", "SunsetHoure", "SunsetMin", "SunRiseAzimuth", "SunElevation", "SunSize",
            "MoonSize", "MoonElevation", "SunMoonDist", "Name", "WorldType")
    return {
        "world": {k: world[k] for k in keys if k in world},
        "worldFile": os.path.basename(_ref(banc.get("WorldMgrName")) or "").split(".")[0],
        "envSet": envset.get("Name"),
        "bluesky": _timetable(game, world.get("BasePalette_Bluesky")),
        "cloudy": _timetable(game, world.get("BasePalette_Cloudy")),
        "default": read(game, world.get("DefaultEnvPalette")),
        "indoor": read(game, world.get("IndoorFixedEnvPalette")),
        "areaUnique": read(game, world.get("AreaUniquePalette")),
        "sky": read(game, envset.get("Sky")),
        "colorCorrect": read(game, envset.get("ColorCorrect")),
        "bloom": read(game, envset.get("Bloom")),
    }

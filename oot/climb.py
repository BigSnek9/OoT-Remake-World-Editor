"""Ladders, from the game's own collision: which pieces Link climbs like a ladder.

A piece's collision is its pack's `Phive/ShapeParam/<type>__*.bgyml` -> `PhshMesh` -> `Work/Phive/Shape/Dcc/<name>.phsh`, in the game's files
`Phive/Shape/Dcc/<name>.Nin_Ounce_NVN2.bphsh.zs`. That file ("Phive", found from the files):
  +0x10 u32 offset of the material table, +0x14 u32 offset of the filter table, +0x18 u32 end, +0x1C u32 the Havok data's size,
  +0x20 u32 the material table's size (16 bytes a material: u32 surface kind (7 stone, 10 metal, 14 wood ...), u32 sub-kind, u64 flags)
In the flags, three bits mark the parts of a ladder: 1, 2 and 8 (its bottom, rungs and top: each ladder has one material with each). Every one of
the game's 33 collision files that has them is a ladder or holds one: the ladders of Kakariko, the Well, Dodongo's Cavern, the Gerudo fortress,
the desert, the Forest Temple, Kokiri Forest's wooden ladder, and the Sacred Forest Meadow's stone ladder (`Land_Kokiri_RollingRockArea_A_07`,
stone). A piece is a LADDER when those parts are at least a third of its collision's materials: on the ladders they are 3 of 4 to 3 of 7 (43 % and
up); on the rooms and walls that hold a ladder (a Forest Temple room, the castle moat, the Lake Hylia house) 3 of 12 to 5 of 18 (28 % and down).

The editor uses it for the scenery lock (web/js/scene.js lockedObj, web/js/edit/tools.js worked): a ladder is something you work with, so a click
picks it (a design decision for Kokiri Forest's ladder, 2026-11-14, and the meadow's stone ladder, 2026-11-15). Rocks, ground and walls stay locked.

VINES are the same kind of fact: a vine's faces have the surface kind 2, sub-kind 43 (experiments/props_ivy_1116.py), and of the game's collision files only the
climbable vines and a few things that carry vines have it. `kind(game, t)` says which a piece IS ("ladder", "vine" or None): its ladder parts, or its vine faces,
more than a third of its collision's materials (the Toolbox's Climbing tab, oot/toolbox.py; experiments/climbing_1124.py). More than, not at least: Kokiri Forest's
cliff F_19 has one vine material in three and is a cliff that carries ivy, as the Lon Lon ruins (3 of 13) and the Forest Temple's entrance tree (3 of 10) are;
the ladders are 3 of 8 (Kakariko's A_09) and up, the vines 3 of 4 (the Lake Hylia tree) and up [files, 2026-11-24]."""
import struct

from . import byml
from .files import sarc_read

LADDER_BITS = 0b1011      # (1 bottom, 2 rungs, 8 top)
VINE = (2, 43)            # (surface kind, sub-kind: a climbable vine's faces)
SHARE = 1 / 3
_seen = {}
_mats = {}


def materials(data):
    """[(surface kind, sub-kind, flags)] of a .bphsh file's bytes, or [] (not one)"""
    if data[:5] != b"Phive" or len(data) < 0x24: return []
    mo, _fo, end, _ts, ms = struct.unpack_from("<5I", data, 0x10)
    if not (0 < mo and mo + ms <= len(data) and ms % 16 == 0): return []
    return [struct.unpack_from("<IIQ", data, mo + i) for i in range(0, ms, 16)]


def is_ladder_shape(mats):
    """do ladder parts make up at least a third of these materials?"""
    return bool(mats) and sum(1 for _, _, fl in mats if fl & LADDER_BITS) >= SHARE * len(mats)


def shape_kind(mats):
    """"ladder", "vine" or None: which climbing parts make up more than a third of these materials"""
    if not mats: return None
    if sum(1 for _, _, fl in mats if fl & LADDER_BITS) > SHARE * len(mats): return "ladder"
    if sum(1 for k, sk, _ in mats if (k, sk) == VINE) > SHARE * len(mats): return "vine"
    return None


def kind(game, t):
    """"ladder", "vine" or None for this type, by its own collision (cached)"""
    return shape_kind(_materials_of(game, t))


def is_ladder(game, t):
    """is this type a ladder by its own collision (cached; False without a pack or a collision file)"""
    base = t[:-4] if t.endswith("_MkS") else t
    if base not in _seen: _seen[base] = is_ladder_shape(_materials_of(game, base))
    return _seen[base]


def _materials_of(game, t):
    """every material of this type's collision files, [] without a pack or a collision file (cached)"""
    base = t[:-4] if t.endswith("_MkS") else t
    if base in _mats: return _mats[base]
    mats = []
    try:
        for n, d in sarc_read(game.read(f"Pack/Actor/{base}.pack.zs")[0]).items():
            if not n.startswith("Phive/ShapeParam/"): continue
            for m in byml.read(d)[1].get("PhshMesh") or []:
                p = str(m.get("PhshMeshPath", ""))
                if not p.endswith(".phsh"): continue
                name = p.rsplit("/", 1)[-1][:-len(".phsh")]
                try: mats += materials(game.read(f"Phive/Shape/Dcc/{name}.Nin_Ounce_NVN2.bphsh.zs")[0])
                except OSError: pass
    except (OSError, ValueError, KeyError, struct.error):
        mats = []
    _mats[base] = mats
    return mats

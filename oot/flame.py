"""THE FIRE TEMPLE'S FIRE WALL AS THE GAME DRAWS ITS FLAME (a design decision, 2026-11-24: the real flame effect, not a box;
animated when the wall is on, still when it is off).

A segment (Obj_FireTemple_FireWallTrap_A_01) has no model: its effect (ELink user of the same name) draws it. Its burning set's emitter
FirePillar_FireWall is the sheet of flame: FIVE cards (particles) per segment that never move or die; all of their motion is the GPU program
0x83b713f03b989ce7's, from the effect clock and each card's own randoms (tasks/atlas/areas/tiles.md "THE PARTICLES"). The editor draws the
same five cards with a port of that program (web/js/flame.js), so this module gives the page the cards and what the program needs:

  look(game, t) -> {"mesh": {pos, uv, nrm, idx}, "tex": "@flame:..."} | None
     mesh: the emitter's own particle mesh (its renderer's "ParticleMesh", oot/vfxmesh.py emitter(): Fire_Circle_Mesh_00, a 1 m disc in X / Y
           facing +Z, 17 points) once per card, each at the card's place on the segment (the emitter's line turned by its own turn): the
           program reads each point's own place (pos minus the card's place) and grows it by the card's size itself.
     tex:  "@flame:<picture 0>,<picture 1>,<picture 2>:<line>:<cards>:<turn y>:<size x>,<size y>,<size z>:<size random y %>:<points>"

THE NUMBERS (FirePillar_FireWall's settings; their names are not in the game, so each is known by its key and how it was checked):
  LINE 2.8 m, CARDS 5   the emitter's shape EmitterShapeLineEvenlyDivided: five places evenly along 2.8 m, ends included (-1.4 ... 1.4)
                        [files: record 1dfd05a1b7cb3e06, f32 inline; test against vanilla 2026-11-25: the five particle records' places are
                        0, 0, -1.4 / -0.7 / 0 / 0.7 / 1.4. The count: two int settings hold 5 (108cc9a74d0a618c, 8aff64bd0ac37be9), not told apart]
  TURN_Y 90             the emitter's own turn (0, 90, 0) degrees, so the line runs along the segment's X [live value 240a395632bb619b, an
                        indexed record in the file; test: the program's block holds the segment's matrix times a 90 degree turn about Y]
  SIZE (1.5, 3, 1.5)    each card's size [files: record d0b57e6026dc3bf0, vec4 inline; test: the records' size (1.5, 2.40 .. 2.93, 1.5)]
  SIZE_RANDOM_Y 20      percent the height is cut at random, per card [live value af052e3b5c23638a (0, 20, 0), indexed in the file]
tests/test_flame.py reads the inline ones from the file and the others from tasks/refs/fire_wall_live_values_1125.json.
The pictures are read from the file every time: the renderer's sampler slots name each picture's guid, the file's Textures list its name."""
from . import byml, markers, vfxmesh

EMITTER = "FirePillar_FireWall"
TYPES = ("Obj_FireTemple_FireWallTrap_A_01",)
LINE, CARDS, TURN_Y = 2.8, 5, 90.0
SIZE, SIZE_RANDOM_Y = (1.5, 3.0, 1.5), 20.0
_cache = {}


def _base(t):
    t = str(t or "")
    return t[:-4] if t.endswith("_MkS") else t


def places():
    """[(x, y, z)] each card's place in the segment's space: the emitter's line (along its own Z) turned by TURN_Y about Y"""
    import math
    a = math.radians(TURN_Y)
    out = []
    for i in range(CARDS):
        z = -LINE / 2 + (LINE * i / (CARDS - 1) if CARDS > 1 else LINE / 2)
        out.append((round(z * math.sin(a), 6), 0.0, round(z * math.cos(a), 6)))
    return out


def look(game, t):
    """the fire wall segment's flame (see the module text), or None: another type, or its effect file lacks the emitter, mesh or pictures"""
    base = _base(t)
    if base not in TYPES: return None
    if base in _cache: return _cache[base]
    out = None
    user = markers.elink_user(game, base)
    try:
        raw = game.read(vfxmesh.effect_path(user))[0] if user else None
    except (OSError, KeyError, ValueError):
        raw = None
    if raw:
        pb = vfxmesh.ptcl(raw)
        em = vfxmesh.emitter(pb, EMITTER)
        mesh = vfxmesh.meshes(game, user).get(em["mesh"]) if em and em["mesh"] else None
        try:
            names = {int(x["guid"]): x["name"] for x in byml.read(raw)[1].get("Textures") or []}
        except (byml.BymlError, KeyError, TypeError, ValueError):
            names = {}
        pics = [names.get(g) for g in (em or {}).get("pictures", [])]
        if mesh and len(pics) == 3 and all(pics) and len(mesh.get("uv") or []) == len(mesh["pos"]) == len(mesh.get("nrm") or []):
            n = len(mesh["pos"])
            pos, uv, nrm, idx = [], [], [], []
            for k, (px, py, pz) in enumerate(places()):
                pos += [(px + p[0], py + p[1], pz + p[2]) for p in mesh["pos"]]
                uv += mesh["uv"]
                nrm += mesh["nrm"]
                idx += [i + k * n for i in mesh["idx"]]
            num = lambda v: ("%g" % v)
            tex = "@flame:%s:%s:%d:%s:%s:%s:%d" % (",".join(pics), num(LINE), CARDS, num(TURN_Y), ",".join(num(v) for v in SIZE), num(SIZE_RANDOM_Y), n)
            out = {"mesh": {"pos": pos, "uv": uv, "nrm": nrm, "idx": idx}, "tex": tex}
    _cache[base] = out
    return out

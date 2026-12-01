r"""Young Dark Link: Dark Link (Enemy_MiddleBoss_DarkLink) in the young hero's body, made from the game's own files the way the makers made
Dark Link from the adult hero. Built as an enemy variant (oot/enemyset.py, key "young"); its model, skeleton file and weapons are written here.
SEEN IN THE GAME: not yet (2026-11-25: built and read back from files only).

HOW THE MAKERS MADE DARK LINK [files: Enemy_MiddleBoss_DarkLink vs Player_Adult]. His pack is the adult hero's actor with an enemy's brain: the
same animation sets (plus Player_Dark_Animation), the hero's whole animation graph copied, and in his physics (ControllerSetParam) each entry is
either the adult hero's own file or one of his own (a wider body capsule, a sweep-out capsule, a counter-attack sphere). His model is the adult
hero's model re-dressed in the "dark" shader setup (oot/matgraft.py).

THE YOUNG ONE, BY THE SAME RULES:
- Model `Player_Child_Dark`: the young hero's model re-dressed part by part (BODY: each part takes the dark material of its kind, at a skin count
  the shader archive has: oot/matgraft.py), named inside and out. Weapons the same way (WEAPONS).
- Pack: where Dark Link uses the adult hero's file (the same file the adult hero's actor names for that component, physics entry or parameter
  table entry), the young one uses the young hero's file for it (`swaps`); a Dark Link file that inherits ($parent) from a hero file the young
  hero overrides inherits from the young hero's file instead. Physics entries whose whole value is the adult hero's take the young hero's whole
  value (cloth, ragdoll, helper bones, IK).
- His own body shapes: the body capsule takes the young hero's capsule with Dark Link's own widening (0.45 / 0.35 of the hero's radius); his
  other own shapes, and the adult hero's punch and elbow shapes the young hero has none of, are scaled by K (below), their mass figures as a
  solid scales (volume K^3, inertia K^2).
- His fighting distances (DarkLinkParam, MovementControlSequnceParameters) and his own look-at heights (ActorPositionCalculatorParam) are scaled
  by K: he reaches as far as his body is tall [derived: a design decision, 2026-11-25: his distances shrink with his size].
  Kept: when the fight starts, how far he sees, his room's sizes, his speeds (the makers' young Stalfos, Enemy_Stalfos_ForChild, keeps its
  speeds too [files]).
- Animations: the young hero's six sets, plus Player_Dark_Animation played on his body by retargeting (IsRetarget), as young Epona plays adult
  Epona's set [files: Animal_Epona_Child]. A retargeted set needs `Model/<set>.Skeleton.bfres.zs` (every one of the game's 55 has one); the
  dark set has none, so it is written: the adult hero's skeleton (Player_Adult_Demo_Animation.Skeleton, same 327 bones as Player_Adult) under
  the dark set's name. RetargetScale scales each clip's root motion: young Epona's is ~0.62 per clip = her root height ratio 0.623 [files];
  the young hero's root height ratio is RETARGET.

K = young hero's head height / adult hero's (their body capsules' HeightHead, 1.17 / 1.68 [files]) = 0.696."""
import re
import struct

from . import bfres, byml, matgraft
from .build import to_byml

BASE = "Enemy_MiddleBoss_DarkLink"
ADULT, CHILD = "Player_Adult", "Player_Child"
DARK = "Player_Adult_Dark"
MODEL = "Player_Child_Dark"
DARK_SET = "Player_Dark_Animation"
SKELETON_FROM = "Player_Adult_Demo_Animation"
K = 1.17 / 1.68
RETARGET = 0.584 / 0.906     # (the young / adult hero's Skl_Root height in their models [files]; young Epona's own scale is her ratio, 0.62 for 0.623)
DARK_MTL = "Body_Player_Adult_Dark_Mtl"
WEAPON_SWORD, WEAPON_SHIELD, WEAPON_SHEATH = "Weapon_Sword_DarkLinkSword", "Weapon_Shield_DarkLinkShield", "Weapon_Sheath_DarkLinkSword"

# the dark programs in Shader/...bfsha: each option set and the skin counts it was compiled at [files: the archive's 153 dark-graph programs]
_NO_AO, _AO = (3, 5, 8), (4, 7, 8)
SETS = {(DARK, m): _NO_AO for m in ("Mt_Angin", "Mt_Boots_Far", "Mt_Boots_Metal", "Mt_Glove_Metal", "Mt_Leather_Upper_Metal")}
SETS.update({(DARK, m): _AO for m in ("Mt_Vest", "Mt_Inner", "Mt_Glove", "Mt_Boots", "Mt_Angin_Acs", "Mt_Leater_Upper")})
SETS.update({(DARK, "Mt_Angin_Acs_AlphaMask"): (6,), (DARK, "Mt_Hairs"): (4, 5), (DARK, "Mt_Eyebrow"): (4, 5), (DARK, "Mt_Eyelashes"): (4,),
             (DARK, "Mt_Face"): (4,), (DARK, "Mt_Face_SoftEdge"): (2, 4), (DARK, "Mt_Teeth"): (2, 4), (DARK, "Mt_Feather"): (2,),
             (DARK, "Mt_Hand"): (3,), (DARK, "Mt_Eye_Inner"): (1,),
             ("Weapon_Sword_Master_Dark", "Mt_Weapon_Sword_Master_Dark"): (1,), ("Weapon_Sword_Master_Dark", "Mt_Weapon_Sword_Master_Metal_Dark"): (1,),
             ("Weapon_Shield_Hylian_Dark", "Mt_Weapon_Shield_Hylian_Dark"): (2,)})

# the young hero's parts: (material, source model, source material, takes the source's pictures whole). Each part takes the dark material of its
# kind [files: the young and adult heroes' materials, samplers and render states]. Kept as they are: Mt_EyeShadow_test, Mt_Eye_Outer (as Dark
# Link keeps the adult's eye shadow and outer eye)
BODY = [
    ("Mt_Band", "Weapon_Sword_Master_Dark", "Mt_Weapon_Sword_Master_Dark", False),   # (1 weight: only the sword set has 1)
    ("Mt_Cloth", DARK, "Mt_Vest", False),
    ("Mt_Cloth_Pants", DARK, "Mt_Inner", False),
    ("Mt_Cloth_Parts", DARK, "Mt_Angin_Acs", False),
    ("Mt_Cloth_Parts_AlphaMask", DARK, "Mt_Angin_Acs_AlphaMask", False),
    ("Mt_Eye_Inner", DARK, "Mt_Eye_Inner", True),                                     # (the red eyes, pictures and all)
    ("Mt_Eyebrow", DARK, "Mt_Eyebrow", False),
    ("Mt_Eyelashes_01", DARK, "Mt_Eyelashes", False),
    ("Mt_Eyelashes_02", DARK, "Mt_Eyelashes", False),
    ("Mt_Eyelashes_03", DARK, "Mt_Eyelashes", False),
    ("Mt_Face", DARK, "Mt_Angin_Acs_AlphaMask", False),          # (6 weights: only the alpha-mask set has 6; the face's colour alpha is 255 everywhere, so
    ("Mt_Face_Eyelid", DARK, "Mt_Angin_Acs_AlphaMask", False),   #   its alpha test cuts nothing [files])
    ("Mt_Feather", DARK, "Mt_Feather", False),
    ("Mt_Fur_Boots", DARK, "Mt_Hairs", False),                   # (alpha-tested fur: the hair set; 3 weights widened to 4, exact)
    ("Mt_Fur_Boots_AlphaMask", DARK, "Mt_Hairs", False),
    ("Mt_Hairs", DARK, "Mt_Hairs", False),
    ("Mt_Leather", DARK, "Mt_Boots_Far", False),
    ("Mt_Metal", DARK, "Mt_Glove_Metal", False),
    ("Mt_PantsParts", DARK, "Mt_Angin_Acs_AlphaMask", False),    # (alpha-tested: 7 weights to 6, 4 vertices change by at most 0.8%)
    ("Mt_ShoulderBelt", DARK, "Mt_Boots_Far", False),
    ("Mt_Skin", DARK, "Mt_Inner", False),
    ("Mt_Teeth", DARK, "Mt_Teeth", False),
    ("Mt_Vest", DARK, "Mt_Vest", False),
]
# the weapons: model -> (its dark copy, [(material, source model, source material)])
WEAPONS = {
    "Weapon_Sword_Kokiri": ("Weapon_Sword_Kokiri_Dark", [("Mt_Weapon_Sword_Kokiri", "Weapon_Sword_Master_Dark", "Mt_Weapon_Sword_Master_Metal_Dark")]),
    "Weapon_Shield_Deku": ("Weapon_Shield_Deku_Dark", [("Mt_Body", "Weapon_Shield_Hylian_Dark", "Mt_Weapon_Shield_Hylian_Dark")]),
    "Weapon_Sheath_Kokiri": ("Weapon_Sheath_Kokiri_Dark", [("Mt_Weapon_Sheath_Kokiri", DARK, "Mt_Glove_Metal")]),   # (3 weights: the no-AO set)
}


class YoungError(ValueError):
    pass


def _model_path(project, fmdb=None):
    return "Model/%s.%s.bfres.zs" % (project, fmdb or project)


def _q(d, o): return matgraft._q(d, o)


def material_pictures(d):
    """{material: [(sampler, picture)]} of a model file"""
    import struct
    mdl = _q(d, 0x28)
    base, n = _q(d, mdl + 0x38), struct.unpack_from("<H", d, mdl + 0x6C)[0]
    out = {}
    for k in range(n):
        m = base + k * 0xB0
        samp = [x[3] for x in matgraft.read_dict(d, _q(d, m + 0x38))[1:]] if _q(d, m + 0x38) else []
        tex = [bfres._str(d, _q(d, _q(d, m + 0x20) + 8 * i)) for i in range(d[m + 0xA3])] if _q(d, m + 0x20) else []
        out[bfres._str(d, _q(d, m + 8))] = list(zip(samp, tex))
    return out


def pictures(own, src, whole):
    """the pictures a part takes, one per source sampler: its own colour, normal and AO; the source's emission look-up and shared metal map; its
    own metal map where the source used its part's own (the Kokiri sword's, as the dark Master sword's metal blade uses the Master sword's)"""
    if whole: return [t for _s, t in src]
    mine = dict(own)
    out = []
    for s, t in src:
        if s in ("_a0", "_n0", "_ao0"):
            if s not in mine: raise YoungError(f"no {s} picture for the part")
            out.append(mine[s])
        elif s == "_mt0":
            out.append(mine["_mt0"] if t != DARK_MTL and "_mt0" in mine else DARK_MTL)
        else:
            out.append(t)
    return out


def _skins(g, plan_sets):
    """each re-dressed shape at a skin count its program was compiled at: widened where exact, else its smallest weights let go. -> notes"""
    import struct
    d = g.d
    mdl = _q(d, 0x28)
    shps, n = _q(d, mdl + 0x28), struct.unpack_from("<H", d, mdl + 0x6A)[0]
    names = bfres.material_names(d)
    notes = []
    for s in range(n):
        so = shps + s * 0x60
        mat = names[struct.unpack_from("<H", d, so + 0x52)[0]]
        if mat not in plan_sets: continue
        have, counts = d[so + 0x5A], plan_sets[mat]
        if have in counts: continue
        up = [c for c in counts if c > have]
        if up:
            try:
                g.widen(s, min(up))
                notes.append(f"{mat}: {have} weights drawn as {min(up)} (exact)")
                continue
            except matgraft.GraftError:
                pass
        down = [c for c in counts if c < have]
        if not down: raise YoungError(f"{mat}: no dark program at {have} weights")
        changed, most = g.reweigh(s, max(down))
        notes.append(f"{mat}: {have} weights to {max(down)} ({changed} vertices, at most {most:.1%} moved)")
    return notes


def dressed(game, name, plan, new, room=0x40000):
    """(file bytes, notes): model `name` re-dressed by `plan` [(material, source model, source material, whole)] and renamed `new`"""
    raw = game.read(_model_path(name))[0]
    opt_names = matgraft.option_names(game)
    srcs = {}
    for _m, sm, _sk, _w in plan:
        if sm not in srcs: srcs[sm] = game.read(_model_path(sm))[0]

    def build(room):
        g = matgraft.Graft(raw, room, opt_names)
        _mats, _n, names = g.materials()
        mine = material_pictures(raw)
        sets = {}
        for m, sm, sk, whole in plan:
            if m not in names: raise YoungError(f"{name} has no {m}")
            sn = bfres.material_names(srcs[sm])
            if sk not in sn: raise YoungError(f"{sm} has no {sk}")
            g.dress(names.index(m), srcs[sm], sn.index(sk), pictures(mine[m], material_pictures(srcs[sm])[sk], whole))
            sets[m] = SETS[(sm, sk)]
        notes = _skins(g, sets)
        g.rename(new, new)
        return g, notes

    g, notes = build(room)
    g.bytes()                       # (the shader assign is rebuilt there, in the room too)
    need = g.used - g.data_at       # (built again with the room it took, so the file carries no spare room)
    g, notes = build(need)
    return g.bytes(), notes


def skeleton_file(game):
    """the skeleton file a retargeted Player_Dark_Animation needs: the adult hero's (Player_Adult_Demo_Animation.Skeleton) under its name"""
    raw = game.read("Model/%s.Skeleton.bfres.zs" % SKELETON_FROM)[0]
    g = matgraft.Graft(raw, 0)
    g.rename(DARK_SET, "Skeleton")
    return g.bytes()


def model_files(game):
    """[(path, bytes, dict id, notes)]: the young dark hero, his weapons and the dark set's skeleton file"""
    out = []
    data, notes = dressed(game, CHILD, BODY, MODEL)
    out.append((_model_path(MODEL), data, game.read(_model_path(CHILD))[1], notes))
    for w, (new, plan) in WEAPONS.items():
        data, notes = dressed(game, w, [(m, sm, sk, False) for m, sm, sk in plan], new)
        out.append((_model_path(new), data, game.read(_model_path(w))[1], notes))
    out.append(("Model/%s.Skeleton.bfres.zs" % DARK_SET, skeleton_file(game), game.read("Model/%s.Skeleton.bfres.zs" % SKELETON_FROM)[1], []))
    return out


# ---------------------------------------------------------------------------------------------------------------- the pack
def size_like():
    """{new file's size-table key: the game file it is made from}: each new file's size-table entry is that file's, raised by what it grew
    (mods\\zz_SizeTable\\size_table.py, ZeldaMaker/size_hints.json). A model's entry is its bytes AND what the game builds from them: the
    young hero's model is listed at its size + 318,864, the adult Dark Link's at + 313,952 [files]; size + 1 KB, what an unlisted model is
    given, left the young dark model unloadable: his pack and model were read and no Dark Link was made (2026-11-26, runs/logic/young_dark)."""
    out = {_model_path(MODEL)[:-3]: _model_path(CHILD)[:-3],
           "Model/%s.Skeleton.bfres" % DARK_SET: "Model/%s.Skeleton.bfres" % SKELETON_FROM}
    for w, (new, _plan) in WEAPONS.items(): out[_model_path(new)[:-3]] = _model_path(w)[:-3]
    for dl, _hero, young, _model in WEAPON_ACTORS: out["Pack/Actor/%s.pack" % young_weapon(dl)] = "Pack/Actor/%s.pack" % young
    return out


def _bg(ref):
    p = str(ref or "").lstrip("?")
    if p.startswith("Work/"): p = p[5:]
    if p.endswith(".gyml"): p = p[:-5] + ".bgyml"
    return p


def _as_ref(path, like):
    """a pack path written as `like` was ("?X.bgyml" or "Work/X.gyml")"""
    if str(like).startswith("Work/"): return "Work/" + (path[:-6] + ".gyml" if path.endswith(".bgyml") else path)
    return "?" + path


def _is_ref(v):
    return isinstance(v, str) and (v.startswith("?") or v.startswith("Work/"))


def _ai_file(p):
    """the pack file an AI graph path names: "AI/Root/<folders>/X.ain" (after _bg) is the pack's "AI/X.ainb" [files: Dark Link's BSAParam
    BrainAinPath and his sword's AIInfo RootAIRef, each beside its .ainb in the same pack]; None for any other path"""
    if p.startswith("AI/Root/") and p.endswith(".ain"): return "AI/" + p.rsplit("/", 1)[1] + "b"
    return None


def _refs(root, out=None):
    """every pack path a parameter file names, an AI graph's file included (2026-11-27: the young sword named Dark Link's sword brain,
    AIInfo -> RootAIRef, and its graph was never brought, as this walk did not know the AI path's form)"""
    out = set() if out is None else out
    if isinstance(root, dict):
        for v in root.values(): _refs(v, out)
    elif isinstance(root, list):
        for v in root: _refs(v, out)
    elif _is_ref(root):
        p = _bg(root)
        out.add(p)
        ai = _ai_file(p)
        if ai: out.add(ai)
    return out


def _map_refs(root, fn, key=None):
    """each reference string r in root replaced, in place, by fn(r, key) where that is not None (key: the dictionary key it sits under; the
    containers keep their kinds: a hash dictionary stays one). -> whether any was"""
    hit = False
    items = list(root.items()) if isinstance(root, dict) else list(enumerate(root)) if isinstance(root, list) else []
    for k, v in items:
        if isinstance(v, (dict, list)):
            hit |= _map_refs(v, fn, k if isinstance(root, dict) else key)
        elif _is_ref(v):
            got = fn(v, k if isinstance(root, dict) else key)
            if got is not None and got != v:
                root[k] = got
                hit = True
    return hit


class _Files:
    """a pack's files, parsed once, edited in place and written back"""

    def __init__(self, files):
        self.files = files
        self.parsed = {}
        self.edited = set()

    def has(self, p): return p in self.files

    def get(self, p):
        if p not in self.parsed:
            if p not in self.files: raise YoungError(f"{p} is not in the pack")
            self.parsed[p] = byml.read(self.files[p])
        return self.parsed[p][1]

    def put(self, p, root, like=None):
        v, _r, be = self.parsed.get(like or p) or (7, None, False)
        self.parsed[p] = (v, root, be)
        self.edited.add(p)

    def edit(self, p):
        r = self.get(p)
        self.edited.add(p)
        return r

    def flush(self):
        for p in self.edited:
            v, r, be = self.parsed[p]
            self.files[p] = byml.write(r, v, be)


def _pack(game, t):
    from .files import sarc_read
    return dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % t)[0]))


def _resolved(F, p):
    """a gyml with its parents' keys under its own, for the parents in the pack (a dictionary's keys merged, the rest replaced)"""
    import copy
    r = copy.deepcopy(F.get(p))
    par = r.pop("$parent", None)
    if par and F.has(_bg(par)):
        up = _resolved(F, _bg(par))
        for k, v in r.items():
            if isinstance(up.get(k), dict) and isinstance(v, dict): up[k].update(v)
            else: up[k] = v
        return up
    return r


def _scale_vec(v, f):
    if isinstance(v, dict):
        for k, x in list(v.items()): v[k] = to_byml(x * f, x)
        return v
    return to_byml(v * f, v)


_SHAPE_LEN = {"Center", "CenterA", "CenterB", "Max", "Min", "OffsetTranslation", "Radius", "HeightHead", "HeightShoulder", "HeightStep"}
_SHAPE_KEEP = {"Axis", "OffsetRotation", "MaterialPresets", "NameHash", "MassDistributionFactor", "$parent"}


def scale_shape(r, f):
    """a physics shape scaled by f as a solid, in place: lengths x f, volume x f^3, inertia x f^2 (any other number refuses, so none is left
    unscaled). -> r"""
    if isinstance(r, list):
        for x in r: scale_shape(x, f)
        return r
    if not isinstance(r, dict): raise YoungError("a shape value that is not a table")
    for k, v in list(r.items()):
        if k in _SHAPE_LEN: r[k] = _scale_vec(v, f)
        elif k == "Vertices": r[k] = [_scale_vec(x, f) for x in v]
        elif k == "Volume": r[k] = to_byml(v * f ** 3, v)
        elif k == "Tensor": r[k] = _scale_vec(v, f * f)
        elif k in _SHAPE_KEEP: pass
        elif isinstance(v, (dict, list)): scale_shape(v, f)
        else: raise YoungError(f"a shape's {k}: not known how it scales")
    return r


def prism(head, shoulder, step, radius, presets):
    """a body capsule (Prism) and its AutoCalc as the game's tools fill it [files: Dark Link's, the adult and young heroes' agree to float precision]:
    a solid cylinder of the radius and head height (inertia X = (3r^2 + h^2)/12, Y = r^2/2), volume of its square box (2r)^2 h, centre h/2"""
    r, h = radius, head
    return {"AutoCalc": {"Axis": {"X": 0.0, "Y": 0.0, "Z": 0.0}, "Center": {"X": 0.0, "Y": h / 2, "Z": 0.0},
                         "Max": {"X": r, "Y": h, "Z": r}, "Min": {"X": -r, "Y": 0.0, "Z": -r},
                         "Tensor": {"X": (3 * r * r + h * h) / 12, "Y": r * r / 2, "Z": (3 * r * r + h * h) / 12}, "Volume": (2 * r) ** 2 * h},
            "Prism": [{"HeightHead": head, "HeightShoulder": shoulder, "HeightStep": step, "MaterialPresets": list(presets), "Radius": radius}]}


def _young_path(p, new):
    d, _, f = p.rpartition("/")
    stem, ext = f.split(".", 1)
    stem = stem.replace(BASE, new) if BASE in stem else f"{new}_{stem}"
    return f"{d}/{stem}.{ext}"


def swaps(game):
    """({adult hero's file: young hero's file}, {adult file: young file} for $parent only, {ControllerSet key: young value}) [files]: the files the
    two heroes' actors name for the same component, parameter table entry and physics entry; a young file that inherits from a hero file it
    overrides; and the physics keys whose whole value differs"""
    A, C = _Files(_pack(game, ADULT)), _Files(_pack(game, CHILD))
    from .enemyset import _components
    ac, cc = _components(A.files, ADULT)[0] or {}, _components(C.files, CHILD)[0] or {}
    M, P = {}, {}

    def pair(a, c):
        if _is_ref(a) and _is_ref(c) and _bg(a) != _bg(c): M.setdefault(_bg(a), _bg(c))

    for k in set(ac) & set(cc): pair(ac[k], cc[k])
    ag = _resolved(A, _bg(ac["GameParameterTableRef"])).get("Components", {})
    cg = {**_resolved(A, _bg(ac["GameParameterTableRef"])).get("Components", {}), **(C.get(_bg(cc["GameParameterTableRef"])).get("Components") or {})}
    for k in set(ag) & set(cg): pair(ag[k], cg[k])
    acs, ccs = _controller_sets(A, C)
    whole = {}
    for k in set(acs) | set(ccs):
        a, c = acs.get(k), ccs.get(k)
        if a == c: continue
        whole[k] = (a, c)
        if isinstance(a, list) and isinstance(c, list):
            byname = {x.get("Name"): x for x in c if isinstance(x, dict)}
            for x in a:
                if not isinstance(x, dict) or x.get("Name") not in byname: continue
                y = byname[x["Name"]]
                for f in ("FilePath", "Path"): pair(x.get(f), y.get(f))
        else:
            pair(a, c)
    ys = set(M.values())
    for y in ys:       # (a young file that inherits from a hero file: what inherits from that file inherits from the young one)
        if C.has(y):
            par = C.get(y).get("$parent")
            if par and _bg(par) != y and _bg(par) not in M and A.has(_bg(par)) and _bg(par) not in ys: P[_bg(par)] = y
    return M, P, whole


def _controller_sets(A, C):
    a = _resolved(A, "Phive/ControllerSetParam/Player.phive__ControllerSetParam.bgyml")
    c = dict(a)
    c.update({k: v for k, v in C.get("Phive/ControllerSetParam/Player_Child.phive__ControllerSetParam.bgyml").items() if k != "$parent"})
    return a, c


def _reachable(F, starts):
    seen, todo = set(), [p for p in starts if F.has(p)]
    while todo:
        p = todo.pop()
        if p in seen: continue
        seen.add(p)
        if not p.endswith(".bgyml"): continue
        for q in _refs(F.get(p)):
            if F.has(q) and q not in seen: todo.append(q)
    return seen


def _one(F, reach, folder):
    got = [p for p in reach if p.startswith(folder + "/")]
    if len(got) != 1: raise YoungError(f"{len(got)} files in {folder}")
    return got[0]


def _scale_keys(r, keys, f):
    for k in keys:
        if k not in r: raise YoungError(f"no {k}")
        r[k] = _scale_vec(r[k], f)


def edit(files, comps, game, new):
    """the variant pack `files` ({path: bytes}, the Dark Link copy's) and its ActorParam `comps` made the young one. -> notes"""
    F = _Files(files)
    M, P, whole = swaps(game)
    C = _Files(_pack(game, CHILD))
    notes = []
    starts = {_bg(v) for v in comps.values() if _is_ref(v)}
    reach = _reachable(F, starts)

    # (1) Dark Link's physics: whole values he shares with the adult hero become the young hero's
    cs = _bg(F.get(_bg(comps["PhysicsRef"]))["ControllerSetPath"])
    r = F.edit(cs)
    for k, (a, c) in sorted(whole.items()):
        if k in r and r[k] == a:
            if c is None: r.pop(k)
            else: r[k] = c
            notes.append(f"physics {k}: the young hero's")

    # (2) every file Dark Link names that the adult hero names for the same thing: the young hero's
    def swap(ref, key):
        p = _bg(ref)
        if key == "$parent" and p in P: return _as_ref(P[p], ref)
        if p in M: return _as_ref(M[p], ref)
        return None

    for p in sorted(reach):
        if not p.endswith(".bgyml"): continue
        if _map_refs(F.get(p), swap):
            F.edited.add(p)
            notes.append(f"{p.rsplit('.', 2)[0]}: names the young hero's files")
    _map_refs(comps, swap)

    # (3) the young hero's files these now name, brought from his pack (and what they name)
    todo = set()
    for p in list(F.edited) + [p for p in reach]:
        if p.endswith(".bgyml"): todo |= _refs(F.get(p))
    todo |= {_bg(v) for v in comps.values() if _is_ref(v)}
    brought = 0
    while todo:
        p = todo.pop()
        if F.has(p) or not C.has(p): continue
        F.files[p] = C.files[p]
        brought += 1
        if p.endswith(".bgyml"): todo |= _refs(C.get(p))
    notes.append(f"{brought} of the young hero's files brought in")
    reach = _reachable(F, {_bg(v) for v in comps.values() if _is_ref(v)})

    # (4) his own body: the capsule (the young hero's, Dark Link's widening kept) and his other shapes scaled by K
    acs, ccs = _controller_sets(_Files(_pack(game, ADULT)), C)
    r = F.get(cs)
    shapes = {x["Name"]: x for x in r.get("ShapeNamePathAry", [])}
    hero = {x["Name"]: x for x in acs.get("ShapeNamePathAry", [])}
    young = {x["Name"]: x for x in ccs.get("ShapeNamePathAry", [])}
    cct = _bg(shapes["Player_cct"]["FilePath"])
    a_cct, c_cct = _resolved(F if F.has(_bg(hero["Player_cct"]["FilePath"])) else C, _bg(hero["Player_cct"]["FilePath"])), _resolved(C, _bg(young["Player_cct"]["FilePath"]))
    own = F.get(cct)["Prism"][0]
    wide = own["Radius"] / a_cct["Prism"][0]["Radius"]
    yp = c_cct["Prism"][0]
    F.put(cct, prism(yp["HeightHead"], yp["HeightShoulder"], yp["HeightStep"], yp["Radius"] * wide, own["MaterialPresets"]))
    notes.append(f"body capsule: {yp['HeightHead']:.2f} m tall, radius {yp['Radius'] * wide:.3f} (the young hero's x {wide:.3f}, as Dark Link's is the hero's)")
    for name, x in sorted(shapes.items()):
        p = _bg(x["FilePath"])
        if name == "Player_cct" or name in young and _bg(young[name]["FilePath"]) == p: continue
        if name in hero and _bg(hero[name]["FilePath"]) == p and name in young: raise YoungError(f"shape {name}: still the adult hero's")
        if not F.has(p): raise YoungError(f"shape {name}: {p} not in the pack")
        F.put(p, scale_shape(_resolved(F, p), K), like=p)
        notes.append(f"shape {name}: x{K:.3f}")

    # (5) his fighting distances and look-at heights, x K
    gpt = _bg(comps["GameParameterTableRef"])
    g = _resolved(F, gpt).get("Components", {})
    dl = _bg(g["DarkLinkParam"])
    # (NOT DesiredBackFlipHeight, nor OnSwordTargetPosOffset: they are the PLAYER's sizes, not his. [files + program] Only his RideJump reads
    # them (action.ridejump.module): the jump's target is Link's place + Link's turn x OnSwordTargetPosOffset (0, 0.75, 1.75), and
    # ExecuteDarkLinkJumpOnSword (program 0x267a3e0) jumps to max(Link's height above him + DesiredBackFlipHeight, the target's height above
    # Link): a height over the player's feet. Scaled by his K, 2026-11-25 to 11-27, it was 0.574, under the 0.75 the target sits at)
    # The distances he SWINGS from (attack start, charge keep, melee XZ) are his body's part x K plus the Kokiri Sword's reach, not the whole x K:
    # the adult's are the Master Sword's reach (WeaponParam Range 1.6) plus his body's part, and the Kokiri Sword's Range is 0.9 [files], 0.56 of
    # the Master's where his body is 0.70 of the hero's (seen in testing, 2026-11-27: his reach looked a little too wide; x0.70 had him
    # start his swings 1.39 m from Link with a reach of 1.18 m: `swing_reach`)
    d = F.edit(dl)
    adult_r, young_r = sword_ranges(game)
    for k in SWING_KEYS: d[k] = to_byml(swing_reach(d[k], adult_r, young_r), d[k])
    _scale_keys(d, ("RangeLockOnWaitDist", "RangeRunDist", "RangeWithDrawDist", "HideOffsetDist"), K)
    keep = int(round(float(_resolved(F, dl)["ReactionNotGuardContinueFrame"])))      # (7: the guard counter's gap, the young one's own utility copy)
    mc = _one(F, reach, "BSA/MovementControlSequnceParameters")
    r = F.edit(mc)
    for v in r["MeleeAttackRanges"].values():      # (only <None> has a range; the four weapon kinds he never holds are 0 and stay 0 [files])
        if v["MeleeAttackRangeXZ"]: v["MeleeAttackRangeXZ"] = to_byml(swing_reach(v["MeleeAttackRangeXZ"], adult_r, young_r), v["MeleeAttackRangeXZ"])
        _scale_keys(v, ("MeleeAttackRangeYMax", "MeleeAttackRangeYMin"), K)
    _scale_keys(r, ("UseTargetPosForNowArriveDist",), K)
    apc = _bg(comps["ActorPositionCalculatorRef"])
    r = F.edit(apc)
    _scale_keys(r, [k for k, v in r.items() if k.endswith("Offset") or k.endswith("Depth")], K)
    notes.append(f"swings from his body x{K:.3f} + the Kokiri Sword's reach; other distances and look-at heights x{K:.3f}")

    # (6) model and animations
    mi = _bg(comps["ModelInfoRef"])
    r = F.edit(mi)
    r["ModelProjectName"], r["FmdbName"] = MODEL, MODEL
    an = _bg(comps["AnimationRef"])
    r = F.edit(an)
    res = [x for x in r["AnimationResources"] if x.get("ModelProjectName") != DARK_SET]
    res.append({"IsRetarget": True, "ModelProjectName": DARK_SET})
    r["AnimationResources"] = res
    rs = "Component/RetargetScale/%s.engine__component__RetargetScale.bgyml" % new
    F.put(rs, {"Animations": {c: {"Scale": [RETARGET] * 3} for c in dark_clips(game)}}, like=mi)
    comps["RetargetScaleRef"] = "?" + rs

    # (6b) his brain says he is young: his animation graph then picks the young hero's clips (young_brain), under his own file name
    bsa = _bg(comps["BSARef"])
    r = F.edit(bsa)
    folder, _s, ain = str(r["BrainAinPath"]).rpartition("/")
    src = "AI/" + ain + "b"
    if not F.has(src): raise YoungError(f"Dark Link's brain {src} is not in the pack")
    stem = f"{new}.brain.root"
    files[f"AI/{stem}.ainb"] = young_brain(F.files[src], stem)
    r["BrainAinPath"] = f"{folder}/{stem}.ain"
    notes.append("brain: young (IsChild), the young hero's clips")

    # (6c) the young one has no jump onto the player's sword (the young hero has no forward thrust to stand on; a design decision, 2026-11-27): his
    # own copy of the action root runs the WHIRLWIND (young_action_root) where Dark Link's runs RideJump, so every place the game asks for
    # RideJump (the mirror's answer when IsAllowRideJump: Berserk, and Link's third blow after the guard counter) gets the whirlwind. Its spins
    # are his own copy of the chargeattack module (young_spin). Both named for him; Dark Link's files are untouched
    folder, _s, ain = str(r["ActionSlotMainAin"]).rpartition("/")
    src, ca = "AI/" + ain + "b", f"AI/{CHARGEATTACK}.ainb"
    if not F.has(src) or not F.has(ca): raise YoungError(f"Dark Link's action graph {src} or {ca} is not in the pack")
    stem, sstem = f"{new}.action.root", f"{new}.action.whirlspin.module"
    files[f"AI/{sstem}.ainb"] = young_spin(F.files[ca], sstem)
    files[f"AI/{stem}.ainb"] = young_action_root(F.files[src], stem, sstem)
    r["ActionSlotMainAin"] = f"{folder}/{stem}.ain"
    notes.append(f"whirlwind ({WHIRL_SPINS} spins toward Link) where Dark Link jumps onto the sword")

    # (6d) the guard counter that lets him answer a run of blows (his utility graph) forgives a gap between Link's blows as his DarkLinkParam's
    # ReactionNotGuardContinueFrame says (young_utility), under his own name
    folder, _s, ain = str(r["UtilityAinPath"]).rpartition("/")
    src = "AI/" + ain + "b"
    if not F.has(src): raise YoungError(f"Dark Link's utility graph {src} is not in the pack")
    stem = f"{new}.utility.root"
    files[f"AI/{stem}.ainb"] = young_utility(F.files[src], stem, keep)
    r["UtilityAinPath"] = f"{folder}/{stem}.ain"
    notes.append(f"answers a run of blows: a gap of up to {keep} frames between them keeps his guard count")

    # (6d2) a thrown thing in reach gets a slash (a design decision, 2026-11-27: a Deku Nut
    # shot at him is deflected at once): his own copy of the fight loop both battle containers run (young_fight_loop), from the shared AI pack, under his name
    conts = [p for p in sorted(F.files) if p.startswith("Game/BSA/ActionSeqContainer/") and p.endswith(".bgyml")]
    seqs = [(p, x) for p in conts for x in F.get(p).get("ActionSeqs", []) if str(x.get("AinPath", "")).endswith(f"/{LANDBATTLE}.ain")]
    if not seqs: raise YoungError(f"no battle container of Dark Link's runs {LANDBATTLE}")
    from .enemyreport import _global
    shared = _global(game)
    src = f"AI/{LANDBATTLE}.ainb"
    if src not in shared: raise YoungError(f"Dark Link's fight loop {src} is not in the shared AI pack")
    stem = f"{new}_LandBattle.actionseq.root"
    files[f"AI/{stem}.ainb"] = young_stick_answer(young_fight_loop(shared[src], stem), stem, _pack(game, POE[0])[POE[1]])
    for p in sorted({p for p, _x in seqs}):
        for x in F.edit(p)["ActionSeqs"]:
            if str(x.get("AinPath", "")).endswith(f"/{LANDBATTLE}.ain"):
                x["AinPath"] = str(x["AinPath"]).rpartition("/")[0] + f"/{stem}.ain"
    notes.append(f"slashes at a thrown thing (a Deku Nut) within {NUT_SLASH[0]:g} m: {len(seqs)} of his fight loops")
    notes.append(f"backflips from a Deku Stick within {STICK_DODGE[0]:g} m and jumps back in with a strike")

    # (6d3) his own pace and move lists (fight_style): longer chains, a gap closer and an answer to a run of blows of his own
    notes += fight_style(F)

    # (6e) his voice: his own sound user (oot/slink.py young_voice: Dark Link's user with the young voice's clips), named in his SLinkParam
    sl = _bg(comps["SLinkRef"])
    r = F.edit(sl)
    if r.get("UserName") != BASE: raise YoungError(f"Dark Link's sound user is {r.get('UserName')!r}, not his own")
    r["UserName"] = new
    notes.append("voice: his own sound user, the young voice")

    # (7) his weapons: the young ones
    eu = [p for p in reach if p.startswith("Component/Blackboard/BlackboardParamTable/") and "EquipmentUser" in p and BASE in p]
    for p in eu:
        r = F.edit(p)
        for x in r.get("BlackboardParamStringArray", []):
            if x.get("InitValConverted") in (WEAPON_SWORD, WEAPON_SHIELD):
                x["InitValConverted"] = young_weapon(x["InitValConverted"])

    # (8) every edited file under its own name (a pack path shared with Dark Link's pack but holding other data is not safe to load), and what
    # names it renamed in turn, up to the ActorParam
    rename = {p: _young_path(p, new) for p in F.edited if p != rs}
    reach = _reachable(F, {_bg(v) for v in comps.values() if _is_ref(v)} | {rs})
    grew = True
    while grew:
        grew = False
        for p in reach:
            if p in rename or not p.endswith(".bgyml"): continue
            if _refs(F.get(p)) & set(rename):
                rename[p] = _young_path(p, new)
                grew = True

    def moved(ref, key):
        p = _bg(ref)
        return _as_ref(rename[p], ref) if p in rename else None

    out = {}
    for p in set(rename) | {rs}:
        v, root, be = F.parsed.get(p) or byml.read(F.files[p])
        _map_refs(root, moved)
        out[rename.get(p, p)] = byml.write(root, v, be)
    files.update(out)
    _map_refs(comps, moved)
    notes.append(f"{len(rename)} files under the young one's own names")
    return notes


def young_brain(raw, name):
    """Dark Link's brain file `raw` for the young one, named `name` (the file's own name, header word 1): the one thing it says of his age, its
    `ExecuteBlackboardSetBool` IsChild (set false as the brain starts), set true. His animation graph (AS/Enemy_MiddleBoss_DarkLink.root.asb, the
    hero's graph with his own commands) picks between the young and the adult hero's clips by that key at 180 places [files]; the young hero plays it
    with IsChild true (his PlayerGameParam `IsChild`) [files]. Everything else byte for byte."""
    from . import ainb, ainb_edit as ed
    a = ainb.parse(raw)
    sp = ed.decompose(ainb.parse(raw))      # (only to find the element: a second parse, so `a` is built as read)
    key = [i for i, s in enumerate(sp) if ed.element_name(a, s) == "ExecuteBlackboardSetBool"
           and any(a.s(struct.unpack_from("<I", e, 0)[0]) == "BlackboardKey" and a.s(struct.unpack_from("<I", e, 8)[0]) == "IsChild" for e in s.props[3])]
    if len(key) != 1: raise YoungError(f"Dark Link's brain: {len(key)} places set IsChild, not one")
    base, count = a.elements[key[0]].io[1][:2]
    ins = [j for j in range(base, base + count) if a.s(struct.unpack_from("<I", a.inputs[1][j], 0)[0] & 0x3FFFFF) == "Bool"]
    if len(ins) != 1: raise YoungError("Dark Link's brain: the IsChild setter has no one Bool input")
    e = bytearray(a.inputs[1][ins[0]])
    src, flags, value = struct.unpack_from("<hxxII", e, 4)
    if (src, value) != (-1, 0): raise YoungError("Dark Link's brain: IsChild is not set false by a constant")
    struct.pack_into("<I", e, 12, 1)
    a.inputs[1][ins[0]] = bytes(e)
    a.words[1] = a.add_string(name)
    out = a.build()
    ainb.parse(out)      # (it reads back)
    return out


CHARGEATTACK = f"{BASE}.action.chargeattack.module"
SWORDS = ("Weapon_Sword_Master", "Weapon_Sword_Kokiri")       # (Dark Link's sword is the Master Sword's, the young one's the Kokiri Sword's)
SWING_KEYS = ("RangeAttackActionStartDist", "ChargeKeepDist")   # (DarkLinkParam: the distances he swings or charges from; MeleeAttackRangeXZ too)
WHIRL_SPINS = 4        # (spins after the charge: several full turns in a row, for a few seconds)
WHIRL_PAUSE = 20       # (frames held at full charge before the first spin: a short pause)
LANDBATTLE = f"{BASE}_LandBattle.actionseq.root"     # (his fight loop: the shared AI pack's, named by both his battle containers [files])
SHOT_SLOT = 5          # (the target slot his brain keeps the nearest flying shootable in: Common.PerceptionShootableTargetSearchAndSet, TargetSlot 5 [files])
NUT_SLASH = (3.0, 3.5)  # (m: a flying shootable this near starts his slash, one this far ends the wait; [guess] tried in the game, youngdark_ingame young_nuts)


def sword_ranges(game):
    """(the Master Sword's, the Kokiri Sword's) WeaponParam Range: 1.6 and 0.9 [files]"""
    out = []
    for t in SWORDS:
        F = _Files(_pack(game, t))
        out.append(float(_resolved(F, "Component/WeaponParam/%s.game__component__WeaponParam.bgyml" % t)["Range"]))
    return tuple(out)


def swing_reach(v, adult_r, young_r):
    """a distance the adult swings from (his body's part + the Master Sword's Range) for the young one: his body's part x K + the Kokiri Sword's
    Range. [derivation]: the game gives only the adult's numbers; every one of them is more than the sword's Range (2, 2.5 vs 1.6)"""
    body = float(v) - adult_r
    if body < 0: raise YoungError(f"a swing distance {v} shorter than the sword's reach {adult_r}")
    return body * K + young_r


def _guid(text):
    import hashlib
    return hashlib.md5(text.encode("utf-8")).digest()      # (each node's own 16 byte id; made from the file and node, so a build is the same each time)


def _find(a, sp, node):
    from . import ainb_edit as ed
    got = [i for i, s in enumerate(sp) if ed.element_name(a, s) == node]
    if len(got) != 1: raise YoungError(f"{len(got)} {node} nodes, not one")
    return got[0]


def young_spin(raw, name):
    """Dark Link's chargeattack module (one spin of the charged spin attack, `ExecuteDarkLinkChargeAttack`) for the whirlwind, named `name`:
    - `IsChargeAttackDirect` set true: Dark Link's reads it as "the verb before was Charge" (QueryLastFrameActionVerb == 67 on Enter
      [files]); in the whirlwind every spin follows the full charge, inside one verb, so it is said outright;
    - the stick (ExecuteDarkLinkCalcStick.StickInput) (0, 0, 1) instead of (0, 0, 0): toward Link, as his jump attack's (action root
      `JumpAttack`: StickInput (0, 0, 1), IsConsiderSelfForwardDir false [files]), so he moves on Link while he spins.
    Everything else byte for byte."""
    from . import ainb, ainb_edit as ed
    a = ainb.parse(raw)
    mc = a.raw["modcaller"]
    sp = ed.decompose(a)
    atk = sp[_find(a, sp, "ExecuteDarkLinkChargeAttack")]
    j = ed.input_index(a, atk, "IsChargeAttackDirect", 1)
    nm, src = struct.unpack_from("<Ih", atk.ins[1][j], 0)
    if src < 0: raise YoungError("Dark Link's chargeattack: IsChargeAttackDirect is not read from a query")
    atk.ins[1][j] = bytearray(struct.pack("<IhhII", nm, -1, 0, 0x00800000, 1))      # (a set bool, as the action root's ExecuteBSAOverwriteActionVerbAttribute IsEnable)
    atk.plugs[0] = [p for p in atk.plugs[0] if struct.unpack_from("<II", p) != (src, nm)]
    atk.q = []
    st = sp[_find(a, sp, "ExecuteDarkLinkCalcStick")]
    k = ed.input_index(a, st, "StickInput", 4)
    e = st.ins[4][k]
    if struct.unpack_from("<h", e, 4)[0] != -1 or struct.unpack_from("<3f", e, 12) != (0.0, 0.0, 0.0):
        raise YoungError("Dark Link's chargeattack: the stick is not held still by a constant")
    struct.pack_into("<3f", e, 12, 0.0, 0.0, 1.0)
    ed.compose(a, sp)
    a.raw["modcaller"] = mc      # (as the game's file has it)
    a.words[1] = a.add_string(name)
    out = a.build()
    ainb.parse(out)
    return out


def _command(a, name):
    got = [k for k, c in enumerate(a.commands) if a.s(struct.unpack_from("<I", c, 0)[0]) == name]
    if len(got) != 1: raise YoungError(f"{len(got)} commands {name}, not one")
    return got[0]


def young_action_root(raw, name, spin):
    """Dark Link's action root for the young one, named `name`: its `RideJump` command runs the whirlwind W instead of the ridejump module.
    W = Sequential [T, L], built from his own nodes the way his file builds his charged spin (`Charge:ChargeAttack`, then `ChargeAttack`):
      T: SplitTiming as `Charge:ChargeAttack`'s (Enter / Leave its own IsDarkLinkChargeAttackCharge setters), Update: Simultaneous as its
         (ResultPolicy 1: done when one child is; its Charge module, its two verb attribute nodes) with its counter (BaseFrameTime =
         blackboard ChargeFrameForChargeAttacl, 120) followed by a WHIRL_PAUSE counter (Sequential): the charge, full, then the pause;
      L: Sequential NumLoop WHIRL_SPINS of one node calling `spin` (young_spin: one spin, moving on Link).
    New nodes copy the head, settings and plug layout of the game's own of their kind in this file (SplitTiming, Simultaneous, Sequential,
    ExecuteGenericCounter, a module call); shared children as the file already shares them (e.g. BasicAttack and BasicAttack:Mirror share
    one Simultaneous [files]). Head flag 4: in this file it marks exactly the command roots [files], so W has it and the ridejump node, no
    longer a root, loses it. The module-caller table is the game's, plus `spin` once (in his file every called module is listed once,
    however many nodes call it: Charge.module, 8 callers, 1 [files]). Everything else byte for byte."""
    from . import ainb, ainb_edit as ed
    from .enemyai import mm3
    a = ainb.parse(raw)
    mc = a.raw["modcaller"]
    sp = ed.decompose(a)
    S = a.add_string
    rj_cmd, ca_cmd = _command(a, "RideJump"), _command(a, "Charge:ChargeAttack")
    rj = struct.unpack_from("<I", a.commands[rj_cmd], 0x14)[0]
    ca = struct.unpack_from("<I", a.commands[ca_cmd], 0x14)[0]
    tim = sp[ca]

    def kids(s):
        return [struct.unpack_from("<I", p, 0)[0] for p in s.plugs[2]]

    def kind(i): return struct.unpack_from("<H", sp[i].head, 0)[0]
    if kind(ca) != 500 or len(tim.plugs[2]) != 3: raise YoungError("Charge:ChargeAttack is not a SplitTiming")
    enter, upd, leave = kids(tim)
    if kind(upd) != 3: raise YoungError("Charge:ChargeAttack's Update is not a Simultaneous")
    cnt = [i for i in kids(sp[upd]) if ed.element_name(a, sp[i]) == "ExecuteGenericCounter"]
    if len(cnt) != 1: raise YoungError("Charge:ChargeAttack: not one counter")
    cnt = cnt[0]
    seq = next(i for i, s in enumerate(sp) if kind(i) == 2 and s.plugs[2] and not any(
        struct.unpack_from("<i", p, 4)[0] for p in s.props[0][:2]) and not any(struct.unpack_from("<i", p, 4)[0] for p in s.props[1]))
    empty = struct.unpack_from("<I", sp[seq].plugs[2][0], 4)[0]        # (a Sequential / Simultaneous child plug's name: "")

    def plug(i, nm=empty): return struct.pack("<II", i, nm)

    def node(like, tag, root=False):
        s = sp[like].copy()
        s.head[0x2c:0x3c] = _guid(name + "#" + tag)
        s.head[6] = (s.head[6] | 4) if root else (s.head[6] & ~4)
        s.qrank = s.mrank = None
        return s

    def setprop(s, k, prop, value, fmt):
        for x, p in enumerate(s.props[k]):
            if a.s(struct.unpack_from("<I", p, 0)[0] & 0x3FFFFF) == prop:
                s.props[k][x] = struct.pack("<II" + fmt, struct.unpack_from("<I", p, 0)[0], 0, value)
                return
        raise YoungError(f"no {prop}")

    n = len(sp)
    P, Q, C, T, M, L, W = range(n, n + 7)
    p = node(cnt, "pause")
    setprop(p, 2, "BaseFrameTime", float(WHIRL_PAUSE), "f")
    q = node(seq, "charge_then_pause")
    q.plugs[2] = [plug(cnt), plug(P)]
    c = node(upd, "charge")
    c.plugs[2] = [plug(Q)] + [x for x in sp[upd].plugs[2] if struct.unpack_from("<I", x, 0)[0] != cnt]
    t = node(ca, "charge_split")
    t.plugs[2] = [plug(enter, struct.unpack_from("<I", tim.plugs[2][0], 4)[0]), plug(C, struct.unpack_from("<I", tim.plugs[2][1], 4)[0]),
                  plug(leave, struct.unpack_from("<I", tim.plugs[2][2], 4)[0])]
    m = node(rj, "spin")
    struct.pack_into("<II", m.head, 8, S(spin), mm3(spin))
    loop = node(seq, "spins")
    setprop(loop, 0, "NumLoop", WHIRL_SPINS, "i")
    setprop(loop, 1, "IsLoop", 1, "i")      # (NumLoop counts only with IsLoop on: every game Sequential with a NumLoop has IsLoop true, e.g.
    #                                          Ganondorf chargeattack 5, Tentacle BasicAttack 3, Gohma 3 [files]; off, the spins ran once [seen 2026-11-27])
    loop.plugs[2] = [plug(M)]
    w = node(seq, "whirlwind", root=True)
    w.plugs[2] = [plug(T), plug(L)]
    sp += [p, q, c, t, m, loop, w]
    sp[rj].head[6] &= ~4
    cmd = bytearray(a.commands[rj_cmd])
    struct.pack_into("<I", cmd, 0x14, W)
    a.commands[rj_cmd] = bytes(cmd)
    ed.compose(a, sp)
    n0 = struct.unpack_from("<I", mc, 0)[0]
    word = struct.unpack_from("<I", mc, 8)[0] if n0 else a.words[23]
    a.raw["modcaller"] = struct.pack("<I", n0 + 1) + mc[4:4 + 12 * n0] + struct.pack("<III", S(spin + ".ainb"), word, 1) + mc[4 + 12 * n0:]
    a.words[1] = S(name)
    out = a.build()
    ainb.parse(out)
    return out


def young_utility(raw, name, keep):
    """Dark Link's utility graph for the young one, named `name`: the guard counter (ExecuteGenericCounter, BaseFrameTime = blackboard
    ReactionGuardContinueFrame, 180 in DarkLinkParam) runs while `QueryInputBoolKeep` says he has been guarding within 3 m of Link; its KeepTime
    (how many frames a gap in his guarding is forgiven) reads the blackboard's s32 entry 1, Enemy_MiddleBoss_DarkLink_PlayerCurrentAttackCombo
    (0 to 2) [files], so the count starts again between nearly any two of Link's blows: against a run of blows it rarely reaches 180 and he
    rarely answers (seen in testing: he rarely strikes back at a steady attack). The file's blackboard also names
    ReactionNotGuardContinueFrame (45 in DarkLinkParam) and no node of it reads that [files]: [guess] the gap the makers meant. The young one's
    KeepTime is that number (`keep`), set in his own copy. Everything else byte for byte."""
    from . import ainb
    a = ainb.parse(raw)
    hit = [e for e in a.elements if e.type == 0 and a.s(e.name_off) == "QueryInputBoolKeep"]
    if len(hit) != 1: raise YoungError(f"Dark Link's utility: {len(hit)} QueryInputBoolKeep nodes, not one")
    base, count = hit[0].io[0][:2]
    ins = [j for j in range(base, base + count) if a.s(struct.unpack_from("<I", a.inputs[0][j], 0)[0] & 0x3FFFFF) == "KeepTime"]
    if len(ins) != 1: raise YoungError("Dark Link's utility: no one KeepTime")
    e = a.inputs[0][ins[0]]
    nm, src, _plug, flags = struct.unpack_from("<IhhI", e, 0)
    if src != -1 or not flags & 0x80000000: raise YoungError("Dark Link's utility: KeepTime is not read from the blackboard")
    a.inputs[0][ins[0]] = struct.pack("<IhhIi", nm, -1, 0, 0x00800000, int(keep)) + bytes(e[16:])
    a.words[1] = a.add_string(name)
    out = a.build()
    ainb.parse(out)
    return out

def young_fight_loop(raw, name, near=NUT_SLASH):
    """Dark Link's fight loop (the shared AI pack's LandBattle action sequence, run by both his battle containers) for the young one, named
    `name`: a slash at a thrown thing. His brain already keeps the nearest shootable in flight (a Deku Nut, a seed, an arrow: anything whose
    perception emitter is a PerceptionShootable and that is in its shoot state) in target slot 5 every frame [files: his brain's three
    Common.PerceptionShootableTargetSearchAndSet calls, TargetSlot 5; Item_DekuNut's emitter ShootableCommon, SubLayerSensor PerceptionShootable].
    The game's loop never reads that slot. The new root B reads it the way the loop reads Link (slot 0):
      A  QueryTargetGetTargetInfoActor (a copy of the loop's own, TargetSlot 5): IsTargetInfoUpToDate, LastUpdatedPos;
      D  QueryMathCalcDirAndDistToTarget (a copy of the loop's own, from him to A's place): TargetDistance;
      B  Bool selector (a copy of the loop's own): A up to date -> X, else the game's root;
      X  SelectorTwoRange (a copy of the loop's own): D under near[0] -> S, over near[1] -> the game's root;
      S  ExecuteBSASetActionVerb (a copy of the loop's Triggered one) with ActionVerb 112, BasicAttack: his own slash, the verb the loop's
         mirror answers with.
    B takes the root's place in the file's one command; the game's root keeps its flag (the file's own Sequential #38 has it and is no root
    [files]). New queries go last, so the old query ranks stand; each new node's lists are made as the game's are (relink, and a query's plug 0
    naming the consumers of its vector outputs, as the loop's #2 names #1). Everything else byte for byte."""
    from . import ainb, ainb_edit as ed
    a = ainb.parse(raw)
    mc = a.raw["modcaller"]
    sp = ed.decompose(a)
    if len(a.commands) != 1: raise YoungError("Dark Link's fight loop: not one command")
    root = struct.unpack_from("<I", a.commands[0], 0x14)[0]

    def kind(i): return struct.unpack_from("<H", sp[i].head, 0)[0]

    def slot(i):
        s = sp[i]
        j = ed.input_index(a, s, "TargetSlot", 0)
        e = s.ins[0][j]
        return struct.unpack_from("<i", e, 12)[0] if struct.unpack_from("<h", e, 4)[0] == -1 else None

    info = [i for i, s in enumerate(sp) if ed.element_name(a, s) == "QueryTargetGetTargetInfoActor" and slot(i) == 0]
    dist = [i for i, s in enumerate(sp) if ed.element_name(a, s) == "QueryMathCalcDirAndDistToTarget" and info and
            struct.unpack_from("<h", s.ins[4][ed.input_index(a, s, "TargetPosition", 4)], 4)[0] == info[0]]
    rng = [i for i, s in enumerate(sp) if ed.element_name(a, s) == "SelectorTwoRange" and all(
        struct.unpack_from("<hhI", s.ins[2][ed.input_index(a, s, n, 2)], 4)[::2] == (-1, 0x00800000) for n in ("InThreshold ", "OutThreshold "))]
    # (plain constants: the loop's other two ranges read his DarkLinkParam distances from the blackboard (flags 0x80000000 | entry) [files])
    boo = [i for i, s in enumerate(sp) if kind(i) == 7 and len(s.plugs[0]) == 1]
    verb = [i for i, s in enumerate(sp) if ed.element_name(a, s) == "ExecuteBSASetActionVerb" and
            struct.unpack_from("<h", s.ins[0][ed.input_index(a, s, "ActionVerb", 0)], 4)[0] == -1]
    if len(info) != 1 or not dist or not rng or not boo or not verb or ed.element_name(a, sp[root]) != "SelectorBoolTrigger":
        raise YoungError("Dark Link's fight loop is not the one this was made from")
    n = len(sp)
    A, D, B, X, S = range(n, n + 5)

    def node(like, tag, root_flag=False):
        s = sp[like].copy()
        s.head[0x2c:0x3c] = _guid(name + "#" + tag)
        s.head[6] = (s.head[6] | 4) if root_flag else (s.head[6] & ~4)
        s.qrank = s.mrank = None
        return s

    def used(s, k, out, on):
        j = ed.output_index(a, s, out, k)
        v = struct.unpack_from("<I", s.outs[k][j], 0)[0]
        struct.pack_into("<I", s.outs[k][j], 0, (v | 0x80000000) if on else (v & 0x7fffffff))

    def const(s, k, nm, fmt, value):
        e = s.ins[k][ed.input_index(a, s, nm, k)]
        if struct.unpack_from("<h", e, 4)[0] != -1: raise YoungError(f"{nm}: not a constant")
        struct.pack_into(fmt, e, 12, value)

    def plug2(s, kids):
        s.plugs[2] = [struct.pack("<II", k, struct.unpack_from("<I", p, 4)[0]) + bytes(p[8:]) for k, p in zip(kids, s.plugs[2])]

    a_ = node(info[0], "shot_info")
    const(a_, 0, "TargetSlot", "<i", SHOT_SLOT)
    for k in range(6):
        for j in range(len(a_.outs[k])): struct.pack_into("<I", a_.outs[k][j], 0, struct.unpack_from("<I", a_.outs[k][j], 0)[0] & 0x7fffffff)
    used(a_, 1, "IsTargetInfoUpToDate", True)
    used(a_, 4, "LastUpdatedPos", True)
    d_ = node(dist[0], "shot_dist")
    for k in range(6):
        for j in range(len(d_.outs[k])): struct.pack_into("<I", d_.outs[k][j], 0, struct.unpack_from("<I", d_.outs[k][j], 0)[0] & 0x7fffffff)
    used(d_, 2, "TargetDistance", True)
    b_ = node(boo[0], "shot_near", root_flag=True)
    plug2(b_, [X, root])
    x_ = node(rng[0], "shot_reach")
    const(x_, 2, "InThreshold ", "<f", float(near[0]))
    const(x_, 2, "OutThreshold ", "<f", float(near[1]))
    plug2(x_, [S, root])
    s_ = node(verb[0], "shot_slash")
    const(s_, 0, "ActionVerb", "<i", 112)
    sp += [a_, d_, b_, x_, s_]
    ed.connect(a, sp, D, "TargetPosition", A, "LastUpdatedPos", 4, 4)
    ed.connect(a, sp, B, "Input", A, "IsTargetInfoUpToDate", 1, 1)
    ed.connect(a, sp, X, "Distance", D, "TargetDistance", 2, 2)
    for i in (A, D, B, X, S): ed.relink(a, sp, i)
    lp = ed.output_index(a, sp[A], "LastUpdatedPos", 4)
    sp[A].plugs[0] = [struct.pack("<II", D, struct.unpack_from("<I", sp[A].outs[4][lp], 0)[0] & 0x7fffffff)]
    cmd = bytearray(a.commands[0])
    struct.pack_into("<I", cmd, 0x14, B)
    a.commands[0] = bytes(cmd)
    ed.compose(a, sp)
    a.raw["modcaller"] = mc      # (as the game's file has it)
    a.words[1] = a.add_string(name)
    out = a.build()
    ainb.parse(out)
    return out


LISTS = "Game/BSA/ActionVerbContainerSelector/%s_LandBattle%s.game__bsa__ActionVerbContainerSelector.bgyml"
PACE = "GameBalance/AttackInterval/%s%s.game__gamebalance__AttackInterval.bgyml"
STUN = "Game/DarkLinkParam/%s.game__enemy__DarkLinkParam.bgyml"
# his own move lists (a design decision, 2026-11-27): plans of his
# own moves (action root commands [files]), each (weight, added weight when passed over, [verb or verb:variation ...]). Several are the makers'
# own Berserk plans' openings; the long slash chain runs the hero's combo further (CutS1..CutS5, CutSF: the hero's AS [files])
MAIN_PLANS = [
    (0.25, 0.25, ["Charge", "BasicAttack:EarlyCancel", "BasicAttack:EarlyCancel", "BasicAttack:EarlyCancel", "BasicAttack:EarlyCancel", "BasicAttack"]),
    (0.2, 0.25, ["Charge:SideCutLeft", "BasicAttack:EarlyCancel", "BasicAttack:EarlyCancel", "BasicAttack"]),
    (0.2, 0.25, ["Charge:SideCutRight", "BasicAttack:EarlyCancel", "BasicAttack:EarlyCancel", "BasicAttack"]),
    (0.2, 0.25, ["Charge:Stab", "BasicAttack:EarlyCancel", "BasicAttack", "JumpAttack"]),
    (0.15, 0.1, ["SideStep:Left", "JumpAttack", "BasicAttack:EarlyCancel", "BasicAttack"]),
]
MIDDLE_PLANS = [      # (outside his swing reach when his turn comes: close in and strike)
    (0.4, 0.25, ["Dash", "BasicAttack:EarlyCancel", "BasicAttack:EarlyCancel", "BasicAttack"]),
    (0.35, 0.25, ["JumpAttack:FrontStep", "BasicAttack:EarlyCancel", "BasicAttack"]),
    (0.25, 0.1, ["Rolling", "BasicAttack:EarlyCancel", "BasicAttack:EarlyCancel", "BasicAttack"]),
]
GUARD_PLANS = [       # (his answer to a run of Link's blows: out of the run and back in)
    (0.5, 0.25, ["BackFlip", "JumpAttack", "BasicAttack:EarlyCancel", "BasicAttack"]),
    (0.5, 0.25, ["SideStep:Right", "JumpAttack:FrontStep", "BasicAttack:EarlyCancel", "BasicAttack"]),
]


def fight_style(F):
    """his own pace and move lists, in place in the pack F (renamed for him with the rest of his edited files):
    - pace: his normal form's AttackInterval takes the makers' Berserk numbers (60-175 frames between turns, not 240-360) [files: his two
      AttackInterval files]; the Berserk file is kept;
    - stun: his DarkLinkParam's DamageReactionLoopFrame (the chance-time stun, 100) takes DamageReactionFrameAtBerserk (50) [files];
    - lists: MAIN_PLANS, MIDDLE_PLANS, GUARD_PLANS (GuardContinue had none of its own: `$parent` the main list [files]). Each entry is a copy of the
      game's own entry for that verb and variation in his lists (else of the main list's BasicAttack), its verb and variation set; each plan's
      settings a copy of the Berserk list's (IsNoChain, ChainPermissionNum 1), weights as given. -> notes"""
    import copy
    from .enemyai import mm3
    lists = {k: LISTS % (BASE, k) for k in ("", "_Berserk", "_MiddleRange", "_GuardContinue")}
    for p in lists.values():
        if not F.has(p): raise YoungError(f"{p} is not in his pack")
    pace = F.edit(PACE % (BASE, ""))
    fast = _resolved(F, PACE % (BASE, "_Berserk"))
    for k in [k for k in fast if k.endswith(("IntervalMax", "IntervalMin"))]: pace[k] = fast[k]
    # (his stun after a blow: the chance-time counter's BaseFrameTime is bound to DamageReactionLoopFrame, 100, and in Berserk to
    #  DamageReactionFrameAtBerserk, 50 (action.chancetime.module [files]); the young one takes the makers' Berserk length, so a run of blows
    #  can't hold him in a loop of stuns)
    dl = STUN % BASE
    if not F.has(dl): raise YoungError(f"{dl} is not in his pack")
    d = F.edit(dl)
    d["DamageReactionLoopFrame"] = to_byml(float(_resolved(F, dl)["DamageReactionFrameAtBerserk"]), d.get("DamageReactionLoopFrame", 0.0))
    entries = {}
    for p in lists.values():
        for c in F.get(p).get("ActionVerbContainers", []):
            for e in c.get("ActionList", []):
                entries.setdefault((int(e["ActionVerb"]), e.get("ActionVerbVariation", "")), e)
    base = entries[(mm3("BasicAttack"), "")]
    plan = F.get(lists["_Berserk"])["ActionVerbContainers"][1]

    def entry(word):
        verb, _s, var = word.partition(":")
        e = copy.deepcopy(entries.get((mm3(verb), var)) or base)
        e["ActionVerb"] = type(base["ActionVerb"])(mm3(verb))
        e["ActionVerbVariation"] = var
        e["StartCondition"], e["EndCondition"] = [], []
        return e

    def write(p, plans):
        r = F.edit(p)
        r.pop("$parent", None)
        out = []
        for w, add, words in plans:
            c = copy.deepcopy(plan)
            c["RandomWeight"], c["AddWeightOnNotPicked"] = float(w), float(add)
            c["IsFirstPick"] = not out
            c["ActionList"] = [entry(x) for x in words]
            out.append(c)
        r["ActionVerbContainers"] = out

    write(lists[""], MAIN_PLANS)
    write(lists["_MiddleRange"], MIDDLE_PLANS)
    write(lists["_GuardContinue"], GUARD_PLANS)
    return [f"pace: {int(fast['ShortIntervalMin'])}-{int(fast['LongIntervalMax'])} frames between attack turns (the makers' Berserk pace)",
            f"stun after a blow: {int(d['DamageReactionLoopFrame'])} frames (the makers' Berserk length)",
            f"move lists: {len(MAIN_PLANS)} close plans, {len(MIDDLE_PLANS)} gap closers, {len(GUARD_PLANS)} answers to a run of blows"]


STICK_TYPE = 2         # (WeaponType LargeSword: the Deku Stick's [files: its WeaponParam]; the program's WeaponType order None, SmallSword, LargeSword,
                        #  Spear, Bow ... [program: the hash array at 0x3ef2e18 and the name table at 0x3ef2e30]; the AS picks the DekuStick clips by 2 [files])
STICK_DODGE = (2.6, 3.0)        # (m: Link with a stick this near starts his dodge, this far ends it. The stick's swings step in on a target up to
                                #  2.4 m away (the hero's AS: CutS1-5 DekuStick_*_Advance blend 1.2..2.4 by DistanceToAttackTarget [files]); 0.2 m more)
STICK_ANSWER = ((10, "", 1), (114, "FrontStep", 0))     # (BackFlip, then JumpAttack:FrontStep [files: his action root's commands; the verb table [program]])
POE = ("Obj_Spirit_Poe", "AI/Obj_Spirit_Poe.root.ainb", 94)      # (the game's one QueryGetTargetWeaponType: the Poe's, EquipmentSlot 1, TargetSlot 0 [files])


def young_stick_answer(raw, name, poe, near=STICK_DODGE, answer=STICK_ANSWER):
    """his fight loop (young_fight_loop's) with an answer to the Deku Stick (a design decision, 2026-11-27): a new
    root S takes Link's weapon type the way the Poe's graph does (QueryGetTargetWeaponType EquipmentSlot 1, TargetSlot 0, its node copied
    from `poe`, the Poe's root graph) and, when it is the stick's (STICK_TYPE) and Link is within near[0] (out at near[1]), runs `answer`
    (a Sequential of verb invokes: a back flip out of the stick's reach, then the jump attack in), else the loop's root as before.
      Q  QueryGetTargetWeaponType (the Poe's #94);  E  QueryMathEqualS32 (a copy of the loop's own #18) WeaponType == STICK_TYPE;
      S  BoolSelector (a copy of the loop's own #23, which keeps a busy child): E -> R, else the old root;
      R  SelectorTwoRange (a copy of the loop's own constant one) on the loop's own distance to Link (#1): inside -> A, outside -> the old root;
      A  Sequential (a copy of the loop's #45) of copies of its #46 / #47 (ExecuteBSAInvokeActionVerbWithArgs), verbs and variations `answer`.
    Everything else byte for byte."""
    from . import ainb, ainb_edit as ed
    from .ainb_gen import import_spec
    a = ainb.parse(raw)
    mc = a.raw["modcaller"]
    sp = ed.decompose(a)
    root = struct.unpack_from("<I", a.commands[0], 0x14)[0]
    pa = ainb.parse(poe)
    psp = ed.decompose(pa)
    if ed.element_name(pa, psp[POE[2]]) != "QueryGetTargetWeaponType": raise YoungError("the Poe's graph has no weapon type query where it was")

    def named(n): return [i for i, s in enumerate(sp) if ed.element_name(a, s) == n]

    def kind(i): return struct.unpack_from("<H", sp[i].head, 0)[0]

    def plain_const(s, k, nm):
        e = s.ins[k][ed.input_index(a, s, nm, k)]
        return struct.unpack_from("<h", e, 4)[0] == -1 and not struct.unpack_from("<I", e, 8)[0] & 0x80000000

    eq = [i for i in named("QueryMathEqualS32") if plain_const(sp[i], 0, "S32Base")]
    boo = [i for i, s in enumerate(sp) if kind(i) == 7 and len(s.props[1]) >= 3 and any(
        a.s(struct.unpack_from("<I", p, 0)[0] & 0x3FFFFF) == "IsNoSelectWhenChildBusy" and struct.unpack_from("<i", p, 8)[0] == 1 for p in s.props[1])]
    rng = [i for i in named("SelectorTwoRange") if all(plain_const(sp[i], 2, n) for n in ("InThreshold ", "OutThreshold "))]
    inv = [i for i in named("ExecuteBSAInvokeActionVerbWithArgs") if struct.unpack_from("<h", sp[i].ins[4][ed.input_index(a, sp[i], "TargetPos", 4)], 4)[0] >= 0]
    seqs = [i for i, s in enumerate(sp) if kind(i) == 2 and len(s.plugs[2]) == 2 and all(
        ed.element_name(a, sp[struct.unpack_from("<I", p, 0)[0]]) == "ExecuteBSAInvokeActionVerbWithArgs" for p in s.plugs[2])]
    info = [i for i in named("QueryTargetGetTargetInfoActor")
            if struct.unpack_from("<i", sp[i].ins[0][ed.input_index(a, sp[i], "TargetSlot", 0)], 12)[0] == 0]
    dist = [i for i in named("QueryMathCalcDirAndDistToTarget") if info and
            struct.unpack_from("<h", sp[i].ins[4][ed.input_index(a, sp[i], "TargetPosition", 4)], 4)[0] == info[0]]
    if not (eq and boo and rng and inv and seqs and dist): raise YoungError("Dark Link's fight loop is not the one this was made from")
    n = len(sp)
    Q, E, S, R, A = range(n, n + 5)

    def node(like, tag, root_flag=False):
        s = sp[like].copy()
        s.head[0x2c:0x3c] = _guid(name + "#" + tag)
        s.head[6] = (s.head[6] | 4) if root_flag else (s.head[6] & ~4)
        s.qrank = s.mrank = None
        return s

    def const(s, k, nm, fmt, value):
        e = s.ins[k][ed.input_index(a, s, nm, k)]
        struct.pack_into(fmt, e, 12, value)

    def plug2(s, kids):
        s.plugs[2] = [struct.pack("<I", k) + bytes(p[4:]) for k, p in zip(kids, s.plugs[2])]

    q = import_spec(a, pa, psp[POE[2]])
    q.plugs = [[] for _ in range(10)]
    q.head[0x2c:0x3c] = _guid(name + "#stick_weapon")
    q.head[6] &= ~4
    q.qrank = q.mrank = None
    e_ = node(eq[0], "stick_is")
    const(e_, 0, "S32Base", "<i", STICK_TYPE)
    s_ = node(boo[0], "stick_held", root_flag=True)
    plug2(s_, [R, root])
    r_ = node(rng[0], "stick_near")
    const(r_, 2, "InThreshold ", "<f", float(near[0]))
    const(r_, 2, "OutThreshold ", "<f", float(near[1]))
    plug2(r_, [A, root])
    a_ = node(seqs[0], "stick_answer")
    steps = []
    for j, (verb, var, rp) in enumerate(answer):
        st = node(inv[0], "stick_answer_%d" % j)
        const(st, 0, "ActionVerb", "<i", verb)
        ed.set_input_string(a, st, "ActionVerbVariation", var)
        for x, p in enumerate(st.props[0]):
            if a.s(struct.unpack_from("<I", p, 0)[0] & 0x3FFFFF) == "ResultPolicy": st.props[0][x] = p[:8] + struct.pack("<i", rp) + p[12:]
        steps.append(st)
    plug2(a_, [A + 1 + j for j in range(len(steps))])
    sp += [q, e_, s_, r_, a_] + steps
    ed.connect(a, sp, E, "S32", Q, "WeaponType", 0, 0)
    ed.connect(a, sp, S, "Input", E, "Bool", 1, 1)
    ed.connect(a, sp, R, "Distance", dist[0], "TargetDistance", 2, 2)
    for i in range(n, len(sp)): ed.relink(a, sp, i)
    cmd = bytearray(a.commands[0])
    struct.pack_into("<I", cmd, 0x14, S)
    a.commands[0] = bytes(cmd)
    ed.compose(a, sp)
    a.raw["modcaller"] = mc
    a.words[1] = a.add_string(name)
    out = a.build()
    ainb.parse(out)
    return out


def dark_clips(game):
    from . import asb
    d = game.read("Model/%s.anim.bfres.zs" % DARK_SET)[0]
    return sorted(n for n, kind, _f, _l in asb.anim_clips(d) if kind == "skeletal")


def young_weapon(t):
    return t + "_Young"


# ---------------------------------------------------------------------------------------------------------------- the weapons
# (Dark Link's weapon, the hero's weapon the makers made it from, the young hero's own, its dark model) [files: each Dark Link weapon actor is the
# hero's with a few components of its own: its model; the sword its own brain, blackboard, effect and sound users and a weapon file that
# inherits the Master sword's and names its own sheath; neither can be picked up or put in the pouch (Capture, PouchContent "")]
WEAPON_ACTORS = [(WEAPON_SWORD, "Weapon_Sword_Master", "Weapon_Sword_Kokiri", "Weapon_Sword_Kokiri_Dark"),
                 (WEAPON_SHIELD, "Weapon_Shield_Hylian", "Weapon_Shield_Deku", "Weapon_Shield_Deku_Dark"),
                 (WEAPON_SHEATH, "Weapon_Sheath_070", "Weapon_Sheath_Kokiri", "Weapon_Sheath_Kokiri_Dark")]


def _actor_ref(t):
    return "Actor/%s.engine__actor__ActorParam.bgyml" % t


def weapon_pack(game, dl, hero, young, model):
    """{path: bytes}: the young hero's weapon `young` made Dark Link's as the makers made `dl` from `hero`: each component where Dark Link's
    differs from the hero's takes Dark Link's (left out where he has none, "" where he blanked it); a file of his that inherits the hero's file
    inherits the young hero's instead; the model is the young dark one"""
    import copy
    from .enemyset import _components
    D, H, Yp = _pack(game, dl), _pack(game, hero), _pack(game, young)
    dc, hc, yc = (_components(D, dl)[0] or {}), (_components(H, hero)[0] or {}), (_components(Yp, young)[0] or {})
    new = young_weapon(dl)
    files = dict(Yp)
    v, ap, be = byml.read(files.pop(_actor_ref(young)))
    comps = ap.setdefault("Components", {})
    for k, val in yc.items(): comps.setdefault(k, val)
    DF = _Files(D)
    others = {_actor_ref(a): _actor_ref(young_weapon(a)) for a, *_r in WEAPON_ACTORS}

    def to_young(ref, key):
        p = _bg(ref)
        return _as_ref(others[p], ref) if p in others else None

    need = set()
    for k in sorted(set(dc) | set(hc)):
        a, h = dc.get(k), hc.get(k)
        if a == h: continue
        if a is None:
            comps.pop(k, None)
        elif not a:
            comps[k] = a
        else:
            p = _bg(a)
            if not DF.has(p):       # (a file outside the packs, as his ActorName: named as he names it)
                comps[k] = a
                continue
            r = copy.deepcopy(DF.get(p))
            par = r.get("$parent")
            if k == "ModelInfoRef":
                r["ModelProjectName"], r["FmdbName"] = model, model
            elif par and h and _bg(par) == _bg(h) and k in yc:
                r["$parent"] = _as_ref(_bg(yc[k]), par)
            elif not _map_refs(r, to_young):
                comps[k] = a
                need.add(p)
                continue
            _map_refs(r, to_young)
            d, _, f = p.rpartition("/")
            q = f"{d}/{f.replace(dl, new) if dl in f else new + '_' + f}"
            pv, _r, pbe = DF.parsed[p]
            files[q] = byml.write(r, pv, pbe)
            comps[k] = _as_ref(q, a)
    while need:
        p = need.pop()
        if p in files or p not in D: continue
        files[p] = D[p]
        if p.endswith(".bgyml"): need |= _refs(DF.get(p))
    files[_actor_ref(new)] = byml.write(ap, v, be)
    return files


def weapon_files(game):
    """[(path, bytes)] of the young weapons' packs (written as the Pack/Actor files, sarc'd)"""
    from .files import sarc_write
    return [("Pack/Actor/%s.pack.zs" % young_weapon(dl), sarc_write(weapon_pack(game, dl, hero, young, model)), game.read("Pack/Actor/%s.pack.zs" % young)[1])
            for dl, hero, young, model in WEAPON_ACTORS]


def _delta_row(dl, hero, young, new, **force):
    """a table row for `new` as the makers made `dl`'s from `hero`'s, on `young`'s: what Dark Link's row changed, changed; the rest the young one's"""
    from .npc_pack import _copy
    ch = {k: v for k, v in dl.items() if k != "__RowId" and hero.get(k) != v}
    for k in [k for k in hero if k not in dl and k != "__RowId"]: ch[k] = None
    out = _copy(young, new, **{k: v for k, v in ch.items() if v is not None})
    for k, v in ch.items():
        if v is None: out.pop(k, None)
    if out.get("ActorName") == dl.get("ActorName") == dl.get("__RowId"): out["ActorName"] = new
    out.update(force)
    return out


def rows(game, new, ai_rows, gai_rows):
    """{name: (ActorInfo row, GameActorInfo row, base for the Tag table)}: the young Dark Link `new` and the young weapons"""
    from .npc_pack import find_row
    A = {r: find_row(ai_rows, r) for r in (BASE, ADULT, CHILD)}
    G = {r: find_row(gai_rows, r) for r in (BASE, ADULT, CHILD)}
    child = A[CHILD]

    def heaps(*rs):
        return {k: max(r[k] for r in rs if k in r) for k in ("InstanceHeapSize", "PreActorRenderInfoHeapSize") if any(k in r for r in rs)}

    anims = [dict(x) for x in child.get("AnimationResources", [])] + [{"IsRetarget": True, "ModelProjectName": DARK_SET}]
    # (SLinkUserName: his own sound user, the young voice (oot/slink.py young_voice), as Dark Link's row names his own [files])
    out = {new: (_delta_row(A[BASE], A[ADULT], child, new, ModelProjectName=MODEL, FmdbName=MODEL, AnimationResources=anims, SLinkUserName=new,
                            ModelAabbMin=child["ModelAabbMin"], ModelAabbMax=child["ModelAabbMax"], **heaps(A[BASE], child)),
                 _delta_row(G[BASE], G[ADULT], G[CHILD], new), BASE)}
    for dl, hero, young, model in WEAPON_ACTORS:
        a = {r: find_row(ai_rows, r) for r in (dl, hero, young)}
        g = {r: find_row(gai_rows, r) for r in (dl, hero, young)}
        w = young_weapon(dl)
        out[w] = (_delta_row(a[dl], a[hero], a[young], w, ModelProjectName=model, FmdbName=model,
                             ModelAabbMin=a[young]["ModelAabbMin"], ModelAabbMax=a[young]["ModelAabbMax"], **heaps(a[dl], a[young])),
                  _delta_row(g[dl], g[hero], g[young], w) if g[dl] and g[hero] and g[young] else None, dl)
    return out


NOTE = ("A young Dark Link is built from the game's own files (the young hero's body, physics and animations, a dark Kokiri Sword and Deku Shield, "
        "Dark Link's fight at the young hero's reach) but has not been seen in the game yet.")

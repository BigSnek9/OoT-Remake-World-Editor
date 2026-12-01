"""The type the game reads each object setting (a placement's Dynamic value) in, from the object's own files.

Why (a design decision, 2026-11-24): the build wrote what the page sent as it came. The Path tab's Down, [0, -1, 0], went into the
level as three whole numbers (BYML int nodes). The game declares the lift's MoveDirection a Vec3f, and its BYML float readers take only a float node (0xD2) or a
double (0xD6) [program: the reads that compare the node type with 0xD2], so it never read our Down and kept its own (0, 1, 0): the lift went 22.1 m up, out of view.

WHERE THE TYPES COME FROM [files]. An object's settings are its blackboard's instance params: its ActorParam (and the `$parent`s inside its pack) names a
Components.BlackboardRef; that BlackboardInfo (and its parents) lists BlackboardParamTables; each table (and its parents, a parent's entries first) has arrays
BlackboardParam<Type>Array of {BBKey, InitVal, IsInstanceParam}. A key with IsInstanceParam is one a placement may set, in that <Type>.

PROVEN against the game's own levels [files, tests/test_dyntypes.py]: all 19,802 Dynamic values in every area and set: each of the 14,333 declared ones is written
in its declared type (Bool as bool, F32 as float, S32 as int, String as text, Vec3f as three floats), with no exception. The 16 keys no table declares (the drop
table, the dungeon room and so on, read by other parts) are each written in one kind only: UNDECLARED.

The other declared types (U32, S8, U8, Quatf, F64, U64, Ptr, CustomType, the matrices) are never set by a placement in the game, so how the game reads one is not
known: their values pass as they came, as before [guess kept out]."""
import re
import threading

from . import byml
from .files import sarc_read

KINDS = {      # (a declared array: the kind the game writes its values in, every placement of it in the game)
    "BlackboardParamBoolArray": "bool", "BlackboardParamF32Array": "float", "BlackboardParamS32Array": "int",
    "BlackboardParamStringArray": "str", "BlackboardParamVec3fArray": "vec3",
}
UNDECLARED = {      # (keys no blackboard table declares, and the one kind the game writes each in: 5,469 values [files])
    "AttentionSender_AttentionOffHintStep": "int", "BattlePresentation_OverriteBattlePresentation": "str", "ChaseArrivalTargetDistance": "float",
    "DefaultDungeonRoomIndex": "int", "Drop__CheckActor": "str", "Drop__DropActor": "str", "Drop__DropActor_Substitute": "str", "Drop__DropTable": "str",
    "DuplicatedModel_OverwriteModelNum": "int", "InValidLODByActorBB": "bool", "IsCheckAirWallForLOD": "bool", "IsInDarkArea": "bool",
    "OverwriteColorType": "int", "PlayerDiscoveredEventName": "str", "RoomID": "int", "isIndoor": "bool",
}
CLONE = re.compile(r"_Mk(?:[SCAW]|[0-9a-f]{8}|C[0-9a-f]{8})$")      # (the editor's copies of a game object: solid _MkS, cut _MkC<8>, plate _MkA, water _MkW, enemy _Mk<8>)

_cache, _lock = {}, threading.Lock()


class TypeProblem(ValueError):
    """a value the game can't read as its key's type"""


def _bg(p):
    """a "Work/X.gyml" or "?X.bgyml" reference as the pack's file name"""
    p = str(p or "").lstrip("?")
    if p.startswith("Work/"): p = p[5:]
    return p[:-5] + ".bgyml" if p.endswith(".gyml") else p


def _chain(files, name):
    """the file `name` and its $parent files inside the pack, the file first"""
    out, seen = [], set()
    while name and name in files and name not in seen:
        seen.add(name)
        r = byml.read(files[name])[1]
        out.append(r)
        name = _bg(r.get("$parent"))
    return out


def read_declared(files, t):
    """{key: array name} of the instance params the pack `files` declares for the actor `t` ({} when it has no blackboard)"""
    ref = None
    for ap in _chain(files, "Actor/%s.engine__actor__ActorParam.bgyml" % t):
        ref = (ap.get("Components") or {}).get("BlackboardRef")
        if ref: break
    if not ref: return {}
    tables = []
    for bi in _chain(files, _bg(ref)):
        if bi.get("BlackboardParamTables"):
            tables = bi["BlackboardParamTables"]; break
    out = {}
    for tp in tables:
        for tb in reversed(_chain(files, _bg(tp))):      # (a parent table's entries first, the child's over them)
            for arr, ents in tb.items():
                if not arr.startswith("BlackboardParam") or not isinstance(ents, list): continue
                for e in ents:
                    if isinstance(e, dict) and e.get("IsInstanceParam"): out[str(e.get("BBKey"))] = arr
    return out


def _pack(game, t):
    """(the actor name, its pack's files) of `t` or the game object an editor copy of it is made from; (None, None) without one"""
    seen = set()
    while t and t not in seen:
        seen.add(t)
        try: return t, dict(sarc_read(game.read(f"Pack/Actor/{t}.pack.zs")[0]))
        except (OSError, ValueError, KeyError): pass
        m = CLONE.search(t)
        t = t[:m.start()] if m else None
    return None, None


def declared(game, t):
    """{key: array name} for the type `t` (an editor copy reads its game object's), once per game folder and type"""
    key = (getattr(game, "romfs", None), str(t))
    with _lock:
        if key in _cache: return _cache[key]
    name, files = _pack(game, str(t))
    d = read_declared(files, name) if files else {}
    with _lock: _cache[key] = d
    return d


def kind_of(game, t, key):
    """the kind ("bool", "float", "int", "str", "vec3") the game reads `key` of a `t` in, or None when the game never sets it in a known kind"""
    arr = declared(game, t).get(key)
    if arr is not None: return KINDS.get(arr)
    return UNDECLARED.get(key)


def _num(v, key):
    if isinstance(v, bool): raise TypeProblem(f"{key}: the game wants a number here, not {'on' if v else 'off'}")
    if isinstance(v, (int, float)): return v
    if isinstance(v, str):
        try: return float(v)
        except ValueError: pass
    raise TypeProblem(f"{key}: the game wants a number here, not {v!r}")


def typed(kind, key, v):
    """`v` as the game reads a `kind` value; raises TypeProblem for one it can't read"""
    if kind is None or v is None: return v
    if kind == "float":
        x = float(_num(v, key))
        if x != x or x in (float("inf"), float("-inf")): raise TypeProblem(f"{key}: not a number")
        return x
    if kind == "int":
        x = _num(v, key)
        if isinstance(x, float):
            if x != x or abs(x - round(x)) > 1e-6: raise TypeProblem(f"{key}: the game wants a whole number here, not {v!r}")
            x = int(round(x))
        return x
    if kind == "bool":
        if isinstance(v, bool): return v
        if isinstance(v, (int, float)) and v in (0, 1): return bool(v)
        raise TypeProblem(f"{key}: the game wants on or off here, not {v!r}")
    if kind == "str":
        if isinstance(v, str): return v
        raise TypeProblem(f"{key}: the game wants text here, not {v!r}")
    if kind == "vec3":
        if isinstance(v, (list, tuple)) and len(v) == 3:
            return [typed("float", key, x) for x in v]
        raise TypeProblem(f"{key}: the game wants three numbers (x, y, z) here, not {v!r}")
    return v

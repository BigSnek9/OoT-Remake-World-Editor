"""THE SAFE BOX AND THE KILL BOX (a design decision, 2026-11-19, after a test level where Link voided out on ground shaped past the map's edge, jump
or not: turning out-of-bounds deaths off everywhere would risk breaking the base game, so a box of our own switches those rules off only while Link is
in it, and a kill box adds an out-of-bounds spot where one is wanted).

The game voids Link out by two rules read from its voxel cubes at his feet every frame (tasks/GROUND.md 10): no cube under him and none within
8 m sideways, or a cube that says "outside the play area" and far enough out. Both are in the area's own files, so a box of ours can switch
them off where it stands without touching Link or the rest of the game.

SAFE BOX: the Toolbox's box (the game's `Area`) with the mark `"oob": "safe"`. Never placed. Its outline, from the sky to under the ground,
becomes part of the play area: the game's cubes in it say "inside", and every column of ground in it with no cube lying on it gets cubes,
made on the ground (oot/voxels.py PlayArea, settle `safe`). Since 2026-11-24 the box is also filled, to its size, with the set's own
floor cubes, spaced as the game's ground search needs (a layer every 4 m, every other column: oot/voxels.py `_fill`; a reported bug, a room
built in the air where the box did not save Link), so Link is safe anywhere inside it, ground under it or not. The fill keeps out of every liquid box's space (lava, water, poison bog) and
lays nothing under it, so lava under a Safe Box still burns (oot/voxels.py `_dry`; seen in the game 2026-11-27, in a test room). Ground you shape is in the play area on its own, box or not (oot/ground.py voxels).

KILL BOX: the same box with `"oob": "kill"`. Placed as the game's own void-out box: an `Area` in a group of the game's shared module
Gimmick_AreaContact_FallDown_0a27 (118 of the game's void-out boxes use it: the grottos' shafts, the hole by the Lost Woods; tasks/RESEARCH.md
13). Link touching it falls out as into a pit: the fade, back on the last safe ground. No new logic file. Its box is where the editor
draws it (the build does not put it on the floor, as it does a Trigger Box's). Not seen in the game yet.
"""
import math

from . import byml
from .build import ChangeError, W, hexh

MARK = "oob"
SAFE, KILL = "safe", "kill"
MODULE = "Logic/Module/Gimmick_AreaContact_FallDown/Gimmick_AreaContact_FallDown_0a27.logic.module.ain"      # (named as the game's 118 groups name it)
MEMBER = "Area_ed22"      # (the module's one member, by the name its groups give it)
LIMIT = 2000.0            # (m: a Safe Box's half size at most, either way)


def kind(c):
    """SAFE, KILL or None: what a change is"""
    return c.get(MARK) if isinstance(c, dict) and c.get("op") == "add" and c.get(MARK) in (SAFE, KILL) else None


def _num(v, what):
    try: f = float(v)
    except (TypeError, ValueError): raise ChangeError(f"its {what} is not a number")
    if not math.isfinite(f): raise ChangeError(f"its {what} is not a number")
    return f


def outline(c):
    """a Safe Box change as (x, z, yaw, half width, half length, y, half height), world m: its place, its turn about the vertical (the others
    are left out: it turns on Y only) and its size (the box is 2 m at scale 1 about its middle, so its Scale is its half size; the game's Area,
    as oot/cut.py reads a box). Its height: the box is filled whole with cubes (oot/voxels.py `_fill`)"""
    t = c.get("translate")
    if not isinstance(t, (list, tuple)) or len(t) != 3: raise ChangeError("its place is not three numbers")
    x, y, z = (_num(v, "place") for v in t)
    r = c.get("rotate") or [0, 0, 0]
    yaw = _num(r[1], "turn") if isinstance(r, (list, tuple)) and len(r) == 3 else 0.0
    s = c.get("scale", 1.0)
    s = [s, s, s] if isinstance(s, (int, float)) and not isinstance(s, bool) else s
    if not isinstance(s, (list, tuple)) or len(s) != 3: raise ChangeError("its size is not three numbers")
    hw, hh, hl = (min(abs(_num(v, "size")), LIMIT) for v in s)
    if hw <= 0 or hl <= 0 or hh <= 0: raise ChangeError("it has no size")
    return (x, z, yaw, hw, hl, y, hh)


def build_all(b, lay, touched, made, warn):
    """after all changes: every Kill Box the document placed in this set gets the game's void-out module. The log lines"""
    from . import logic_general as lg
    out = []
    for cid, c in list(getattr(b, "change_index", {}).items()):
        if kind(c) != KILL or cid not in made: continue
        try:
            if "/".join(b.set_id(c.get("set"))) != lay.id: continue
            h = made[cid]
            w, a = lay.find(h)
            if a is None or str(a.get("Gyaml")) != "Area": raise ChangeError("Kill Box: the object must be the game's invisible box (an Area)")
            if "Static" not in lay.root: raise ChangeError(f"Kill Box: {lay.id} has no Static layout to hold its group")
            moved = lg._to_static(lay, [(h, w, a)], touched)      # (the game keeps a whole group in the Static file)
            group = b.fresh_hash(lay, f"{cid}#killgroup", made)
            made[f"{cid}#killgroup"] = group
            lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": MODULE,
                                                                  "References": [{"Id": MEMBER, "Path": MEMBER, "Reference": byml.U64(h)}]})
            warn.append(W("info", "killbox-untested", "A Kill Box is the game's own void-out box (its invisible box and its shared module): Link touching it "
                          "falls out as into a pit. Nobody has seen one of ours work in the game yet.", change=cid, set=lay.id))
            out.append(f"kill box {hexh(h)}: the game's void-out module {MODULE.rsplit('/', 1)[-1]}" + (f"; moved to Static: {', '.join(moved)}" if moved else ""))
        except ChangeError as e:
            warn.append(W("error", "bad-change", f"{e}", change=cid, set=lay.id))
    return out

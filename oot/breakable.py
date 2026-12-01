"""Scenery the game gives a life: pieces named like ground (Land_) that a bomb, a sword or a song acts on, read from the game's own actor files.

Hyrule Field's bombable holes in the ground (2026-11-15): are they in the
terrain or objects? They are objects. The ground has a real hole there (oot/terrain.py reads the HOLE mark in the field's terrain), a stone cover lies over it
(`Land_HrlField_HidingHoleCover_A_02`), and a dirt ring hides the seam (`Land_HrlField_HidingHoleJoint_A_04`). The cover is an actor of `Land_HidingHoleCover_BrokenBomb_Base`
(a `LifeRef` "WallCrack" and a `DestructionRef`: a bomb breaks it), though its name starts with Land_ like the ground.

THE RULE: a Land_ / Tree_ piece is something you work with when its ActorParam chain (`$parent` by `$parent`, inside its own pack) sets a `LifeRef`. In the whole game that
is 15 types: the 5 bomb covers, the 4 covers the Song of Storms takes away (life Obj_Invincible), the 3 horseback archery targets and 3 plants you cut. The editor leaves them
out of the scenery lock (web/js/scene.js lockedObj, web/js/edit/tools.js worked), as it does ladders (oot/climb.py)."""
import re

from . import byml
from .files import sarc_read

_seen = {}


def life_ref(files, actor):
    """the first Components.LifeRef along the actor's ActorParam and its $parent chain inside the pack, or None"""
    seen = set()
    while actor and actor not in seen:
        seen.add(actor)
        p = "Actor/%s.engine__actor__ActorParam.bgyml" % actor
        if p not in files: return None
        root = byml.read(files[p])[1]
        ref = (root.get("Components") or {}).get("LifeRef")
        if ref: return ref
        par = root.get("$parent")
        actor = re.sub(r"\.engine__actor__ActorParam\.gyml$", "", str(par or "").split("/")[-1]) if par else None
    return None


def has_life(game, t):
    """does this type have a life of its own (cached; False without a pack)"""
    base = t[:-4] if t.endswith("_MkS") else t
    if base not in _seen:
        try: _seen[base] = life_ref(sarc_read(game.read(f"Pack/Actor/{base}.pack.zs")[0]), base) is not None
        except (OSError, ValueError, KeyError): _seen[base] = False
    return _seen[base]

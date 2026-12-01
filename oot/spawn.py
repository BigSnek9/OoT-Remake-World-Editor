"""The simple spawn (MAKER 35 item 2): an enemy appears when Link comes within X metres, and plays its own appear animation. UNTESTED in the game (files only).

THE DISTANCE. The game has no distance node in any logic module (1,822 modules read: nothing like "distance to Link"); every "Link is within" in the game is a sensor: an `Area` actor
watched by `HoldActorObserverBySensorHitInfo` (1,581 uses). So the distance is the `near` zone of oot/area.py: an Area round the enemy. Today a box 2 X on each side; the editor draws the
circle of radius X (`appears.circle` below). The game's own pop-up (Hyrule Field's Poe, `Enemy_Poe_Hyrule_PopupSet_Prefab`) uses the same zone with `RigidBodyShapeType` 3 (a round one);
we keep the plain box until the near_isolation game test shows the Area works at all (tasks/specs/near_isolation.json). If the sensor fails there is no other distance check in the game's
logic; the enemies' own perception ranges (DiscoverRange ...) only wake an enemy that already exists.

THE APPEAR ANIMATION. Four ways the game's enemies play one, found in their packs:
  battle    the enemy is created straight into its fight (`IsEnterLandBattleOnInitialization` true) and the fight's first step is its own appear action:
            Stalfos (`Enemy_Stalfos_LandBattle_Appear`: fades in, `Graphics_EnableAlphaFadein`), Big Poe, Gold Skulltula, Torch Slug, Leever
  springout `IsSpringOutAppear` true: the enemy springs out (Wolfos, the Lizalfos chief have the action sequence `*_SpringOutAppear`)
  input     a logic input of its slot that starts it: Bubbles `IsAppearAction`, Guay `IsAppear`, Keese `IsSpJumpOut` (the controller drives it when the enemy is created)
  own       the animation state graph has an `Appear` (or Fall / Rise / Hide) command and the enemy's brain plays it when it is created near Link, the way it does in the game
            (Wallmaster, Floormaster, Baby Dodongo, Dead Hand, Freezard, Gibdo, Stinger, Tailpasaran, Peahat, Octorok, Dekubaba...)
  none      no appear animation: it just shows up. The card says so.
Which way an enemy has is read from its own files (`appear_info`); what the build does is `apply_style`: the Dynamic keys (and, for the `input` way, the slot input) are set on an
enemy that is made to appear by a zone or a wire (unless the maker chose "plain")."""
import re

from . import byml, enemyset

KEYS = {"battle": {"IsEnterLandBattleOnInitialization": True}, "springout": {"IsSpringOutAppear": True}}
INPUTS = ("IsAppearAction", "IsAppear", "IsSpJumpOut")
CMD = re.compile(r"^(?:Demo_|Event_|Pre|UnderWater_)?(Appear|SpringOut|PopUp|Emerge|FadeIn|Fall_St)(?!.*(?:Disappear))", re.I)      # (a command that makes it appear; Disappear, Hide and Dive do not)
_cache = {}
NONE_WHY = "This enemy has no appear animation of its own: it just shows up."


def appear_info(game, t):
    """{"way": battle | springout | input | own | none, "clip"?, "keys"?, "input"?, "available", "why"?, "proven": "no"} for the enemy type `t`"""
    t = enemyset.base_of(t) or t
    if t in _cache: return _cache[t]
    files = enemyset._files(game, t)
    out = {"way": "none", "available": False, "why": NONE_WHY, "proven": "no"}
    if files:
        names = " ".join(files)
        slot_inputs = _slot_inputs(game, t)
        clips = []
        try:
            from . import asb
            clips = [c["name"] for c in asb.actor_animations(game, t)["commands"] if CMD.search(c["name"]) and "disappear" not in c["name"].lower()]
        except Exception:
            pass
        if re.search(r"LandBattle_Appear", names):
            out.update(way="battle", keys=dict(KEYS["battle"]))
        elif re.search(r"SpringOutAppear", names):
            out.update(way="springout", keys=dict(KEYS["springout"]))
        elif any(i in slot_inputs for i in INPUTS):
            out.update(way="input", input=next(i for i in INPUTS if i in slot_inputs))
        elif clips:
            out.update(way="own")
        if out["way"] != "none":
            out.pop("why", None)
            out["available"] = True
            out["clip"] = next((c for c in clips if c.lower().startswith(("appear", "springout"))), clips[0] if clips else None)
            if out["way"] == "own": out["note"] = "Its animations have an appear step and its brain plays it when it is created near Link; this was read from its files and has not been tried in the game yet."
    _cache[t] = out
    return out


def _slot_inputs(game, t):
    """the input names of the enemy's own logic slot (the class its controller module uses)"""
    try:
        import os
        import struct
        from . import ainb, ainb_edit as ed, brain
        from .ainb import U32
        fn, idx = brain.CLASS_PROTOS[brain.logic_class(game, t)]
        a = ainb.parse(open(os.path.join(game.folder, "romfs", "Logic", fn), "rb").read())
        s = ed.decompose(a)[idx]
        return {a.s(U32.unpack_from(e, 0)[0]) for k in range(6) for e in s.ins[k]}
    except Exception:
        return set()


def circle(near):
    """what the editor draws round the enemy: the radius of the range (the `near` slider's value) on the ground"""
    from . import area
    round_ = area.ROUND_NEAR
    return {"radius": near["default"], "min": near["min"], "max": near["max"], "step": near["step"], "unit": "m", "centre": "the enemy", "handle": True,
            "floor": {"param": "floor", "raisedOver": area.RAISED, "reach": area.FLOOR_REACH, "endpoint": "POST /api/area/ring",
                      "explain": "For an enemy above the floor the ring is drawn on the floor below it, with a dashed line up to the enemy."},
            "proven": "game", "shapes": {"round": "game", "square": "game"},      # (seen in the game test near_reach: both shapes fire, the round one at X + 0.5 m all round, the box at X + 0.5 m on its sides)
            "shape": "round" if round_ else "square",       # (what the build makes: "square" = a box of half side X (reach X on an axis, 1.41 X on the diagonal); "round" = a cylinder of radius X)
            "explain": ("The enemy appears when Link steps inside this circle. Drag the handle to change it." if round_ else
                        "The enemy appears when Link steps inside this square (its half side is the distance: it reaches the distance straight ahead and a bit more on the corners). Drag the handle to change it.")}


def apply_style(b, lay, h, a, game=None):
    """an enemy made to appear (by a zone or a wire) gets the Dynamic keys of its own appear animation, unless the maker chose "plain" (ON by default again: a design decision to keep the enemy's own
    entry animation, and game test batches 34-36 saw a near zone make a Wolfos appear with IsSpringOutAppear (k4) and without (k3); the earlier suspicion, that the keys stopped the
    creation, was wrong: the latch's missing module-caller entry was the cause) -> a log text or None"""
    if getattr(b, "piece_state", {}).get((lay.id, h), {}).get("appear") == "plain": return None
    info = appear_info(game or b.game, str(a["Gyaml"]))
    if not info["available"]: return None
    text = f"appear animation: {info['way']}" + (f" ({info['clip']})" if info.get("clip") else "")
    if info.get("keys"):
        from .build import to_byml
        d = a.setdefault("Dynamic", {})
        for k, v in info["keys"].items(): d[k] = to_byml(v, d.get(k))
    if info.get("input"):
        getattr(b, "extra_drives", None) is None and setattr(b, "extra_drives", {})
        b.extra_drives[(lay.id, h)] = {info["input"]: 1}
    return text

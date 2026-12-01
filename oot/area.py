"""The "Link comes near" zone: an invisible box that is "on" while Link is inside it. NOT run in game.

The game's own pattern (`Enemy_Poe_Hyrule_PopupSet_Prefab`, and thousands of rooms): an `Area` actor (a box with no picture, `Scale` = its full size, placed in the layout) whose
logic slot `ActorLogicAreaActor` (Layer Player) feeds a `HoldActorObserverBySensorHitInfo` watching 'Player'; its `IsHit` output is on while Link is inside. `ainb_gen.add_source`
builds exactly that as a "Link comes near" source (kind `area`), so the zone is a When for every Then like a switch, and an enemy's "When Link comes near" is the same zone placed
around it by the build (`near` in the `tune` change, oot/enemyset.py).

`POST /api/area {width, length, height, centre: [x, z], ground, distance?}` -> {change: the add change, plain}: one box of `width` x `height` x `length` metres whose bottom sits on
`ground`. With `distance` instead of the sizes: a box 2 x distance wide and tall centred on the point (Link within `distance` metres, as a square). The kit piece `trigger_area` carries the
same numbers (`area` block) for the editor's stretch handles.

Not known: whether the box must be rotated like the game's (its own are turned to the room), the exact meaning of the placement's `RigidBodyShapeType` values (the game's boxes have none; the
rounder zones use 0, 2 and 3), and whether the sensor reacts in the editor's own areas the way it does in a dungeon room. Untested until a game test has walked into one.
"""
import math

TYPE = "Area"
import os

ROUND_TYPE = 3      # (the Area's `Dynamic.RigidBodyShapeType`: absent = 1 = the box (the pack's InitVal; 3,842 placements); 3 = a CYLINDER (920 placements, 817 with Scale x = z: the Poe pop-up of Hyrule Field, the bean leaf, the gossip stone, AFK area...);
#                     0 = a SPHERE (55, Scale all equal), 2 = 3 placements, all equal. The enumeration is read from the scale patterns, not from a name: the game test near_reach.json tests it.)
ROUND_NEAR = os.environ.get("ZMAKER_NEAR_ROUND") != "0"      # (ON: `near X` is a cylinder, radius X all round, as round as the circle the editor draws; the game test near_reach (a8d0a29): the cylinder (type 3) is truly round with the box's flat-side reach (X + 0.5 m), type 0 is half size. ZMAKER_NEAR_ROUND=0 turns it off: a box)
UNIT = 2.0       # (the Area's box at Scale 1: 2 m on a side, so its Scale is the HALF extent. MAKER 36: a game test measured a `near 4` zone (Scale 8 as we built it then) firing with Link 7.5 m from the enemy on the axis,
#                  i.e. a half extent of 8 less Link's own body: the old 'the box is 1 m at scale 1' was wrong by a factor of two)
LIMITS = {"width": (0.2, 200.0), "length": (0.2, 200.0), "height": (1.0, 60.0)}      # (0.2 m: thin enough for a pane across a doorway; a design decision, 2026-11-15)
DEFAULT = {"width": 1.5, "length": 0.3, "height": 1.5}      # (a design decision, 2026-11-15, after the 1.5 m cube: a window pane's size, 1.5 m wide, 1.5 m tall, 0.3 m thick. A 1.5 m cube was seen firing in testing (four of them, 2026-11-15); a pane this thin has not been)
OLDER_DEFAULT = {"width": 1.5, "length": 1.5, "height": 2.0}      # (a design decision, 2026-11-15: a much smaller default, about Link's size. It was 10 x 4 x 10 m. A 3 m box on the floor was seen firing (game tests, batch 45); this size has not been seen)
FLOOR_REACH = 0.3   # (the game test box_ft2, batch 45: a Trigger Box fires only when its CENTRE is within about 0.5 m of the floor Link stands on, whatever its size (centre 0 - 0.5 m up: fires; 1.5 m or more up: never). So a box the editor draws from the floor up (`floorBox`) is BUILT with its Translate y this high over the floor, its bottom under the floor)
NEAR = {"min": 2.0, "max": 100.0, "step": 1.0, "default": 15.0}   # (the distance of an enemy's "When Link comes near", m)
BLOCK = {
    "floorAnchored": True, "turnAxes": "y",       # (the Trigger Box piece, MAKER 33: its bottom sits on the floor, it turns on Y only)
    "type": TYPE, "unit": UNIT, "default": DEFAULT, "limits": {k: list(v) for k, v in LIMITS.items()},
    "scale": "scale = [width / 2, height / 2, length / 2]: the box is 2 m at scale 1 (its Scale is the HALF extent) and has no picture; size = scale x unit",
    "origin": "the box's centre is its origin: the bottom sits `height / 2` under it. Draw it from the floor up; the build moves the centre down to the floor (the game's rule: the box fires when Link is on the floor inside it)",
    "fires": "it fires when Link is on the floor inside it",
    "proven": "game", "provenNote": "the game places 4,820 of these; a Trigger Box built with its centre on the floor was seen firing in the game (game tests, batch 45)",
}


class AreaError(ValueError):
    pass


def _num(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v): raise AreaError(f"{name} must be a number")
    return float(v)


def change(width, length, height, centre, ground_y):
    """the `add` change of one zone (the caller adds "id" and "set")"""
    vals = {"width": _num(width, "width"), "length": _num(length, "length"), "height": _num(height, "height")}
    for k, (lo, hi) in LIMITS.items():
        if not lo <= vals[k] <= hi: raise AreaError(f"the zone's {k} must be between {lo:g} and {hi:g} m")
    if not (isinstance(centre, (list, tuple)) and len(centre) == 2): raise AreaError("centre must be [x, z]")
    x, z = _num(centre[0], "centre x"), _num(centre[1], "centre z")
    y = _num(ground_y, "ground") + vals["height"] / 2
    return {"op": "add", "type": TYPE, "translate": [x, y, z], "scale": [vals["width"] / UNIT, vals["height"] / UNIT, vals["length"] / UNIT], "floorBox": True}


def build_y(y, scale_y):
    """the Translate y a floor-anchored box is built with: the editor draws the box from the floor up (centre y = floor + height / 2 = y; the half extent is Scale y), the game wants the CENTRE at the floor (+ FLOOR_REACH)"""
    return float(y) - float(scale_y) + FLOOR_REACH


def around(point, distance):
    """the zone of an enemy's "When Link comes near": a box centred on `point` whose HALF extent is the distance (Scale = distance: the box is 2 x distance each way) -> (translate, scale).
    Link is inside when he is within `distance` m of the enemy along an axis, up to distance x 1.41 on a flat diagonal (and 1.73 in 3D); his own body adds about 0.5 m"""
    d = _num(distance, "distance")
    if not NEAR["min"] <= d <= NEAR["max"]: raise AreaError(f"the distance must be between {NEAR['min']:g} and {NEAR['max']:g} m")
    return [float(v) for v in point], [d, d, d]


RAISED = 0.5        # (m: an enemy this far over the floor is "raised": its ring is centred on the floor below it)


def ring_centre(point, floor=None):
    """where the zone of "within X m" is centred: on the enemy when it stands on the floor, else (an enemy higher than RAISED over `floor`: a ceiling Skulltula, a hanging Keese) on the floor
    BELOW it, FLOOR_REACH over it (a Trigger Box and a zone fire only for Link near their centre's height). -> (centre, raised)"""
    p = [float(v) for v in point]
    if floor is None: return p, False
    f = _num(floor, "floor")
    if p[1] - f > RAISED: return [p[0], f + FLOOR_REACH, p[2]], True
    return p, False


def ring(game, body):
    """POST /api/area/ring {point: [x, y, z] (the enemy), distance, floor? (the viewer's own floor under it), set? ("Area/Set": the terrain answers when there is no `floor`)}:
    the ring's centre, the floor point it stands on and the line up to the enemy"""
    b = body if isinstance(body, dict) else {}
    pt = b.get("point")
    if not (isinstance(pt, (list, tuple)) and len(pt) == 3): raise AreaError("point must be [x, y, z]")
    d = _num(b.get("distance", NEAR["default"]), "distance")
    if not NEAR["min"] <= d <= NEAR["max"]: raise AreaError(f"the distance must be between {NEAR['min']:g} and {NEAR['max']:g} m")
    floor, source, trust = b.get("floor"), "viewer", "measured"
    if floor is None and isinstance(b.get("set"), str) and game is not None:
        from . import terrain
        floor = terrain.height_at(game, b["set"].rsplit("/", 1)[-1], float(pt[0]), float(pt[2]))
        source, trust = "terrain", "rough"
    if floor is None: source, trust = "none", "unknown"
    centre, raised = ring_centre(pt, floor)
    out = {"centre": centre, "radius": d, "raised": raised, "floor": None if floor is None else float(floor), "source": source, "trust": trust,
           "shape": "round" if ROUND_NEAR else "square"}
    if raised: out["line"] = [[float(pt[0]), float(floor), float(pt[2])], [float(pt[0]), float(pt[1]), float(pt[2])]]      # (the dashed line from the ring's floor up to the enemy)
    if floor is None: out["note"] = "No floor is known under this spot (a room has no heightmap): send `floor` from the viewer's own raycast. The ring stays on the enemy's own height."
    elif raised: out["note"] = "The enemy is above the floor: the ring is on the floor below it, with a line up to the enemy."
    return out


def near_dynamic():
    """the Dynamic keys of an enemy's near zone: the round shape when it is switched on, else none (a box)"""
    return {"RigidBodyShapeType": ROUND_TYPE} if ROUND_NEAR else {}


def plain(width, length, height):
    return f"an invisible zone {width:g} x {length:g} m and {height:g} m high"


def routes(ApiError, game=None):
    def post_ring(q, body):
        try:
            return 200, ring(game, body)
        except AreaError as e:
            raise ApiError(400, "bad-area", str(e))

    def post(q, body):
        b = body if isinstance(body, dict) else {}
        try:
            if "distance" in b:
                d = _num(b["distance"], "distance")
                if not NEAR["min"] <= d <= NEAR["max"]: raise AreaError(f"the distance must be between {NEAR['min']:g} and {NEAR['max']:g} m")
                w = l = 2 * d
                h = 2 * d
                ch = change(w, l, h, b.get("centre"), _num(b.get("ground", 0.0), "ground"))
            else:
                w, l, h = (b.get(k, DEFAULT[k]) for k in ("width", "length", "height"))
                ch = change(w, l, h, b.get("centre"), b.get("ground", 0.0))
        except AreaError as e:
            raise ApiError(400, "bad-area", str(e))
        return 200, {"change": ch, "plain": plain(float(w), float(l), float(h))}
    return {("POST", "/api/area"): post, ("POST", "/api/area/ring"): post_ring}

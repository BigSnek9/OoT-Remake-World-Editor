"""The game's moving spike traps (Obj_MoveSpike_A_01 / _A_02 / _A_03, the "Spike Disc"): what decides their path, and the `orbit`
change that puts a circling one (_A_02) round a centre. The sliding ones (_A_01, _A_03) take the `rail` change (oot/rail.py).

How each fact is known: [program] the game's code (tasks/atlas/program.md), [files] the game's files, [guess] not proven.
Full notes: tasks/atlas/movespike.md.

THE THREE TYPES [files: Pack/Actor/Obj_MoveSpike_A_0*.pack]
  _A_01  the slider: model Obj_MoveSpike_A (1.51 x 0.65 x 1.51 m), AI Obj_MoveSpike_A_01.root (ExecuteRailMove). 18 placements, 5 dungeons.
  _A_03  the same actor ($parent _A_01) with its own effects (ELink Obj_MoveSpike_A_03: a water splash while it moves, Obj_MoveSpikeA03_WaterSplash_00,
         and _01 while frozen). 3 placements, all in the Water Temple. Same AI, sound, damage and rail as _A_01.
  _A_02  the circler: _A_01's actor with its own AI (Obj_MoveSpike_A_02.root): it goes round the object its "Reference" link names (a
         DestinationAnchor in all 6 of the game's placements), at the radius it stands from it. 6 placements: Shadow 2 (one centre shared), Spirit 2,
         Ice Cavern 1, Gerudo Training Ground 1. It has no sound user of its own [files: SLink2 has no Obj_MoveSpike_A_02 user].
Shared by all three [files]: AttackParam Obj_MovingObstacle_A_01 (BaseAttackPower 2, DamageType Spike, KnockbackIntensity Normal, DamageIntensity
  Moderate, Impulse 1000, from the Body sensor); ConditionParam IsEnableFrozen (720 frames frozen by ice), IsEnableBurn false; fire melts the ice
  (QueryChemicalIsContactFire); sounds SE_MoveSpike_Move_00 while moving, SE_MoveSpike_Stop_00/01, the frozen sounds [files: SLink2 user _A_01].
  So a placed spike is the game's own actor: its damage, knockback, sounds, effects and collision come with it; the editor only gives it a path.

WHAT DECIDES THE PATH
  _A_01 / _A_03 [files: every placement has one `Rails` reference to a 2-point open rail; program: ExecuteRailMove]:
    - it moves toward the rail's next point at MoveSpeed m/s (the Expression node: Normalize(target - Actor.Pos) * MoveSpeed, then
      ExecutePhysicsRigidBodySetVelocityMps) [files: AI EXB];
    - at load it starts from the rail point nearest to where it stands (fn 0xabf470: the nearest point by distance) [program], going forward
      (isRailBack starts false) [files: BlackboardParamTable]; at an end of an open rail it turns back (IsNotSetReverse false) [files];
    - it ALSO turns back early when it bumps into something ahead (QueryActorMovingSpikeIsRefrect, RangeAngle 75: a contact whose normal is
      within 45 degrees of level (|n.y| <= 0.7071) and lies within 75 degrees of the way it is going; a bomb does not count) [program: fn 0x29b1060,
      0x29b15a0]. So two spikes on one corridor bounce off each other (the Ice Cavern's pairs), and a wall across its rail turns it there;
    - MoveSpeed: 5.0 when not set [files: BlackboardParamTable InitVal]; the game sets 1.0 to 11.0 (10 of 18 _A_01, all 3 _A_03);
    - IsReverseMove is copied into TempReverse and never read by _A_01's AI [files: AI]: it does nothing on a slider (no slider sets it);
    - UseMovableBoxBlockArea (7 of 18) adds the MovableBoxBlockWall body, which stops pushed blocks [files: AI node 78 -> 80];
    - no rail: it heads for its home position, i.e. stays still [files: AI QuerySelectVector3fByBool IsValidRail ? rail : HomePos];
    - its own turn (Rotate) does not steer it [files: no node reads it for the move].
  _A_02 [files: AI _A_02.root; program: QueryMathRotateAroundAxisY fn 0x835550]:
    - its centre: the actor its "Reference" link points at (QueryActorGetReferenceLinkDstActorInfo); none: its home position;
    - radius: its distance from the centre across (CalcOnXZPlane) when it starts;
    - each frame it aims at its offset turned by MoveSpeed / radius / 60 radians round +Y and moves there at MoveSpeed m/s;
    - which way: isRailBack (set from IsReverseMove on start) picks +angle, else -angle; +angle turns x toward -z, i.e. ANTICLOCKWISE seen from
      above [program: x' = x cos + z sin, z' = z cos - x sin]. So IsReverseMove false (the default, 1 of 6) = clockwise seen from above,
      true (5 of 6) = anticlockwise [program + files; that the Select node gives A for true is read from _A_01's own wiring, guess-strong];
    - it turns back on a bump too (the same IsRefrect node).

THE `orbit` CHANGE (this module)
  {"op": "orbit", "set", "hash": <an Obj_MoveSpike_A_02>, "center": [x, y, z], "reverse"?: bool, "speed"?: m/s 0.5..12}
  - a DestinationAnchor at `center` in the spike's layout file (one per centre: spikes of one set round the same point share it, as the
    Shadow Temple's two do); the spike's "Reference" link names it (its other links stay);
  - Dynamic.IsReverseMove true when `reverse` (left out when false, as the game does), Dynamic.MoveSpeed when `speed` is given (left out: 5.0);
  - the centre must be 0.2 m or more from the spike across. Not run in game.

A GAME SPIKE'S OWN PATH FOLLOWS IT (follow(), after every change of a set)
  The game's rail and centre stay where the game put them, but a spike always heads for its own rail (or circles its own centre) wherever it
  stands, so a game spike that was moved, or copied (an add "from" it), would fly back to the old place. Unless a `rail` / `orbit` change gives it
  its own, it takes its game path along: a copy of the game's rail (new hashes, the same fields) or a new centre, moved by how far the spike stands
  from where the game placed the spike it is (or was copied from). The spike itself stays where it is: anywhere along its rail, as 19 of the
  game's 21 sliders stand [files].
"""
import copy
import hashlib
import math

from . import byml
from .build import ChangeError, W, hexh, parse_hash, to_byml

SLIDERS = ("Obj_MoveSpike_A_01", "Obj_MoveSpike_A_03")      # (on a rail: oot/rail.py)
CIRCLER = "Obj_MoveSpike_A_02"
TYPES = SLIDERS + (CIRCLER,)
DEFAULT_SPEED = 5.0      # [files: BlackboardParamTable MoveSpeed InitVal]
SPEED = (0.5, 12.0)      # (m/s the editor offers: the game uses 1.0 to 11.0)
MIN_RADIUS = 0.2
ANCHOR = "DestinationAnchor"
LINK = "Reference"
GAME_SHAPE = ("The game's own sliding spikes all run back and forth between 2 points, with no pause. This path has {what}: "
              "built as drawn, but no spike in the game uses one like it")


def is_slider(t): return str(t) in SLIDERS


def speed_of(v, default=None):
    """m/s from a change's `speed` (a number), or `default`"""
    if v is None: return default
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (SPEED[0] <= v <= SPEED[1]):
        raise ChangeError(f"spike speed must be {SPEED[0]:g} to {SPEED[1]:g} m/s")
    return float(v)


def shape_warning(pts, closed, waits):
    """the info line for a slider's path that is not the game's shape (2 points, open, no pause), or None"""
    what = []
    if len(pts) != 2: what.append(f"{len(pts)} points")
    if closed: what.append("a loop")
    if any(waits): what.append("a pause")
    return GAME_SHAPE.format(what=" and ".join(what)) if what else None


def _vec(p, what):
    if not (isinstance(p, (list, tuple)) and len(p) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in p)):
        raise ChangeError(f"orbit: {what} must be three numbers")
    return [float(v) for v in p]


def _anchor(b, lay, w, center, cid, made):
    """the DestinationAnchor at `center` in layout file `w` that this build made already (shared), else a new one, as the game writes it:
    {Gyaml, Hash, Phive.Placement.ID, SRTHash, Translate} [files: the Shadow Temple's 0x7dbe3add13f62f47]"""
    key = (lay.id, w, tuple(round(v, 4) for v in center))
    shared = b.__dict__.setdefault("orbit_centres", {})
    if key in shared: return shared[key], True
    h = b.fresh_hash(lay, f"{cid}#centre", made)
    made[f"{cid}#centre"] = h
    a = {"Gyaml": ANCHOR, "Hash": byml.U64(h), "Phive": {"Placement": {"ID": byml.U64(h)}},
         "SRTHash": byml.U32(int.from_bytes(hashlib.blake2b(h.to_bytes(8, "little"), digest_size=4).digest(), "little")),
         "Translate": [float(v) for v in center]}
    lay.root[w].setdefault("Actors", []).append(a)
    shared[key] = h
    return h, False


def apply(b, lay, c, cid, made, warn, touched):
    """one `orbit` change on layout `lay` (Builder `b`): the log line"""
    h = parse_hash(c.get("hash"), made) if "hash" in c else None
    if h is None: raise ChangeError("orbit: no 'hash' (the spike)")
    w, a = lay.find(h)
    if a is None: raise ChangeError(f"orbit: no object {hexh(h)} in {lay.id}")
    if str(a["Gyaml"]) != CIRCLER:
        raise ChangeError(f"orbit: only the circling spike ({CIRCLER}) goes round a centre, not a {a['Gyaml']}")
    center = _vec(c.get("center"), "center")
    here = [float(v) for v in a.get("Translate", [0.0, 0.0, 0.0])]
    radius = math.hypot(here[0] - center[0], here[2] - center[2])
    if radius < MIN_RADIUS: raise ChangeError(f"orbit: the centre is {radius:.2f} m from the spike across; it must be {MIN_RADIUS} m or more")
    rev = c.get("reverse", False)
    if not isinstance(rev, bool): raise ChangeError("orbit: reverse must be true or false")
    speed = speed_of(c.get("speed"))
    used = b.appears
    if (lay.id, "orbit", h) in used: raise ChangeError(f"orbit: this spike already goes round a centre (change {used[(lay.id, 'orbit', h)]})")
    used[(lay.id, "orbit", h)] = cid

    ah, shared = _anchor(b, lay, w, center, cid, made)
    links = [l for l in (a.get("Links") or []) if str(l.get("Name")) != LINK]      # (the old centre's link goes: one centre at a time)
    links.append(type(a)({"Dst": byml.U64(ah), "Gyaml": LINK, "Name": LINK, "Src": byml.U64(h)}) if isinstance(a, dict) else
                 {"Dst": byml.U64(ah), "Gyaml": LINK, "Name": LINK, "Src": byml.U64(h)})
    a["Links"] = links
    d = a.setdefault("Dynamic", {})
    if rev: d["IsReverseMove"] = True
    else: d.pop("IsReverseMove", None)
    if speed is not None: d["MoveSpeed"] = to_byml(speed, d.get("MoveSpeed"))
    if not d: a.pop("Dynamic", None)
    touched.setdefault(h, "set")
    # (one of ours circling its own centre is seen in the game, both ways, hitting Link on its circle and missing him off it [seen 2026-11-28,
    #  tasks/atlas/movespike.md]; two of ours round ONE centre, as the Shadow Temple's pair, was not run: only that is still said)
    if shared:
        warn.append(W("info", "spike-orbit", "This circling spike shares its centre with another, as two of the game's own do. One of ours circling "
                      "its own centre works in the game; two sharing one have not been seen in the game yet.", change=cid, set=lay.id, hash=h))
    way = "anticlockwise" if rev else "clockwise"
    return (f"{CIRCLER} {hexh(h)} circles {'the shared' if shared else 'a new'} centre {hexh(ah)} {way} (seen from above), radius {radius:.2f} m, "
            f"{(speed if speed is not None else DEFAULT_SPEED):g} m/s")


def _moved(a, o):
    d = [float(x) - float(y) for x, y in zip(a.get("Translate", [0, 0, 0]), o.get("Translate", [0, 0, 0]))]
    return d if any(abs(x) > 1e-4 for x in d) else None


def follow(b, lay, touched, made, layouts=None):
    """A game spike moved or copied takes its game path along (the module's notes); so does a spike that is a part of a placed Full Room
    (oot/roomlight.py match: its home piece), its rail or centre turned and moved with the room. Only the spikes this build added or moved are
    read, and each home layout once. -> log lines"""
    out = []
    mine = [(w, a) for w, a in lay.actors() if str(a.get("Gyaml")) in TYPES and int(a["Hash"]) in touched]
    if not mine: return out
    from .build import Layout
    homes = {}

    def home(area, name):      # (a set's own layout as the game has it: its pieces and rails, read once)
        if (area, name) not in homes:
            g = Layout(b.game, area, name)
            homes[(area, name)] = ({int(x["Hash"]): x for _, x in g.actors()}, {int(r["Hash"]): r for r in g.root.get("Static", {}).get("Rails", [])})
        return homes[(area, name)]
    area, name = lay.id.split("/", 1)
    copied = b.__dict__.get("spike_from", {})
    parts = {}
    if layouts is not None and any((lay.id, int(a["Hash"])) not in copied for _, a in mine):
        try: parts = b.room_match(layouts).get("parts", {}) or {}      # (found already by the rooms' look boxes: cached)
        except Exception: parts = {}
    for w, a in mine:
        h = int(a["Hash"])
        if (lay.id, "rail" if is_slider(a["Gyaml"]) else "orbit", h) in b.appears: continue      # (its own path: the rail / orbit change)
        gone, rails = home(area, name)
        x, seen = h, set()
        while x not in gone and (lay.id, x) in copied and x not in seen: seen.add(x); x = copied[(lay.id, x)]      # (a copy of a copy: back to the game's own)
        own, room = gone.get(x), None      # (the game spike it is, or the one it was copied from)
        if own is None and (lay.id, h) in parts:      # (a placed Full Room's part: its home piece)
            ha, hs, hp = parts[(lay.id, h)]
            gone, rails = home(ha, hs)
            own = gone.get(int(hp["Hash"]))
            room = f"{ha}/{hs}"
        if own is None or str(own.get("Gyaml")) != str(a["Gyaml"]): continue
        T, H = [float(v) for v in a.get("Translate", [0, 0, 0])], [float(v) for v in own.get("Translate", [0, 0, 0])]
        if room is None:
            d = _moved(a, own)
            if d is None: continue
            place = lambda p, d=d: [float(v) + d[k] for k, v in enumerate(p)]
            how = f"moved {math.hypot(*d):.2f} m"
        else:      # (turned with the room: its own turn from home's, the game's rotation order)
            from .roomlight import rot
            M = rot(a.get("Rotate")) @ rot(own.get("Rotate")).T
            place = lambda p, M=M, T=T, H=H: [T[k] + float(sum(M[k][j] * (float(p[j]) - H[j]) for j in range(3))) for k in range(3)]
            how = f"from its room at home, {room}"
        cid = f"spike-follow-{h:016x}"
        if is_slider(a["Gyaml"]):
            home_ref = (own.get("Rails") or [None])[0]
            r = rails.get(int(home_ref["Dst"])) if home_ref is not None else None
            if r is None: continue
            ref = (a.get("Rails") or [None])[0]
            if room is None and (ref is None or int(ref["Dst"]) != int(r["Hash"])): continue      # (a copy given another rail since)
            rh = b.fresh_hash(lay, f"{cid}#rail", made)
            new = copy.deepcopy(r)
            new["Hash"] = byml.U64(rh)
            for i, p in enumerate(new.get("Points", [])):
                p["Hash"] = byml.U64(b.fresh_hash(lay, f"{cid}#p{i}", made))
                p["Translate"] = place(p["Translate"])
            if "Static" not in lay.root: continue
            lay.root["Static"].setdefault("Rails", []).append(new)
            if w != "Static":      # (the game keeps its sliders and their rails in the Static layout: oot/rail.py write_rail)
                lay.root[w]["Actors"] = [y for y in lay.root[w]["Actors"] if y is not a]
                lay.root["Static"].setdefault("Actors", []).append(a)
            if ref is not None: ref["Dst"] = byml.U64(rh)
            else: a["Rails"] = [dict(copy.deepcopy(home_ref), Dst=byml.U64(rh))]      # (the home spike's own reference, to the copy)
            out.append(f"{a['Gyaml']} {hexh(h)}: the game's rail {hexh(int(r['Hash']))} goes with it ({how}, rail {hexh(rh)})")
        else:
            link = next((l for l in (own.get("Links") or []) if str(l.get("Name")) == LINK), None)
            if link is None: continue
            centre = ((lay.find(int(link["Dst"]))[1] if room is None else None) or gone.get(int(link["Dst"])))      # (the centre where it stands now: an anchor moved by a change too)
            if centre is None: continue
            at = place(centre["Translate"])
            ah, _shared = _anchor(b, lay, w, at, cid, made)
            links = [l for l in (a.get("Links") or []) if str(l.get("Name")) != LINK]
            links.append({"Dst": byml.U64(ah), "Gyaml": LINK, "Name": LINK, "Src": byml.U64(h)})
            a["Links"] = links
            out.append(f"{CIRCLER} {hexh(h)}: its centre goes with it ({how}, centre {hexh(ah)})")
    return out

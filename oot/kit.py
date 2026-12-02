"""Maker mode's kit (kit/kit.json) and the thumbnail store (cache/thumbs/). The server never renders: the browser
posts the pictures it made."""
import base64
import json
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(HERE, "kit", "kit.json")
THUMBS = os.path.join(HERE, "cache", "thumbs")
MAX_PNG = 200 << 10
PNG_SIG = b"\x89PNG\r\n\x1a\n"
TYPE_RX = re.compile(r"[A-Za-z0-9_.\-]{1,96}")
MAX_PARTS = 24    # (parts of a merged piece besides its anchor: Zora's Domain's shop arches stand on six pillars of three pieces each)
MAX_SIZE = 4.0   # (m: outside Rooms, a piece wider or taller is flagged; "tall": "<why>" excuses height only)
LARGE_CATS = ("Nature", "Paths", "Enemies")   # (a Peahat or a Moblin is big; "large": "<why>" excuses width and height, for a whole tree or boulder only)
MAX_LARGE = 25.0           # (m: even a large piece stays under this)
MAX_BOSS = 80.0            # (m: the biggest whole things: the dungeon bosses, the Temple of Time hall, 56 m long (experiments/props_hyrulefield_1116.py), and the whole Great Fairy Fountain, hall and corridor in one: 74.6 m)
WHOLE = ("boss", "building", "cliff")   # (kind: a boss, or a whole building from the game (experiments/props_buildings_1115.py: Lon Lon's house is 30 m), or a whole cliff (experiments/props_structures_1116.py: the Colossus rock is 34 m), may be up to MAX_BOSS)
MAGNETS = ("base", "top", "face", "socket", "plug")
SPECIAL = ("base", "socket", "plug")   # (what a piece's own magnets may be: the box says faces and tops)
OFFERS = ("text", "contents", "lock")   # (what a piece's right-click menu offers beyond rotate, duplicate, delete)
DROP_KEYS = ("Drop__DropActor", "Drop__DropTable")   # (what a chest or a drop holds: an actor, or a drop table)
WARP_SIDES = ("corridor", "door")      # (`warp` on a piece: the Warp Corridor and the Warp Door, web/js/edit/warp.js, oot/warp.py)
WARP_PARTS = ("box", "spot", "safe", "wall", "look")      # (what a warp piece's part is: an end's box or spot, its Safe Box, its walls and dressing, its look)
SUBPART = re.compile(r"Hinge|ChainLock|Lock_|_Lock|Frame|Joint|Parts|Fragment|AirWall|Airwall|_Airwall")


class Png(bytes):
    ctype = "image/png"


def load(path=KIT):
    with open(path, encoding="utf-8") as f: return json.load(f)


# THE GAME SCENE (a design decision, 2026-11-17): every other piece the game places, in its own
# file (experiments/scene_sweep_1117.py writes it), so kit.json stays the pieces chosen one by one. GET /api/kit adds them, each with `scene`: its group's id
SCENE = os.path.join(HERE, "kit", "scene.json")
_scene = {}


def load_scene(path=SCENE):
    """kit/scene.json ({groups: [{id, label, count}], pieces}), read again when it changes; empty when there is none"""
    try: m = os.path.getmtime(path)
    except OSError: return {"groups": [], "pieces": []}
    if _scene.get(path, (None,))[0] != m:
        try:
            with open(path, encoding="utf-8") as f: d = json.load(f)
            d = {"groups": list(d.get("groups") or []), "pieces": list(d.get("pieces") or [])}
        except (OSError, ValueError, AttributeError):
            d = {"groups": [], "pieces": []}
        _scene[path] = (m, d)
    return _scene[path][1]


def with_scene(kit, path=SCENE):
    """the kit with the Game Scene's pieces after its own (a piece already in the kit, by id or type, is not added again) and `sceneGroups`"""
    sc = load_scene(path)
    have = {p.get("id") for p in kit.get("pieces", [])} | {p.get("type") for p in kit.get("pieces", [])}
    extra = [p for p in sc["pieces"] if p.get("id") not in have and p.get("type") not in have]
    return dict(kit, pieces=list(kit.get("pieces", [])) + extra, sceneGroups=sc["groups"])


def visible(kit):
    """the kit as the editor offers it: pieces marked "hidden": "<why>" left out (they stay in kit.json), and the
    categories and themes only they used"""
    pieces = [p for p in kit.get("pieces", []) if not p.get("hidden")]
    cats = {p.get("category") for p in pieces}
    themes = {p.get("theme") for p in pieces}
    return dict(kit, pieces=pieces, categories=[c for c in kit.get("categories", []) if c in cats],
                themes={k: v for k, v in (kit.get("themes") or {}).items() if k in themes})


def problems(kit, types=None):
    """the kit checker: ids unique, types known (when `types` is given), sizes sane, fields valid"""
    out, seen = [], set()
    cats = set(kit.get("categories", []))
    for p in kit.get("pieces", []):
        pid = p.get("id")
        if pid in seen: out.append(f"{pid}: id used twice")
        seen.add(pid)
        if types is not None and p.get("type") not in types: out.append(f"{pid}: {p.get('type')} is not a game type")
        if p.get("category") not in cats: out.append(f"{pid}: unknown category {p.get('category')}")
        if "hidden" in p and (not isinstance(p["hidden"], str) or not p["hidden"].strip()):
            out.append(f"{pid}: hidden must say why")
        s = p.get("size")
        if not (isinstance(s, list) and len(s) == 3 and all(isinstance(v, (int, float)) and 0 <= v <= 100 for v in s)):
            out.append(f"{pid}: bad size {s}")
        if p.get("solid") not in ("yes", "recipe", "trunk", "clone", "no", "unknown"): out.append(f"{pid}: bad solid")
        if p.get("proven") not in ("game", "files", "no"): out.append(f"{pid}: bad proven")
        if not isinstance(p.get("dynamic", {}), dict): out.append(f"{pid}: dynamic must be an object")
        from .build import story_key
        for k, v in list((p.get("dynamic") or {}).items()) + [(k, c2) for c in p.get("companions", []) or []
                                                              for k, c2 in (c.get("dynamic") or {}).items()]:
            if story_key(k, v): out.append(f"{pid}: its Dynamic block runs the story event {v} ({k})")
        out += [f"{pid}: {x}" for x in magnet_problems(p)]
        out += [f"{pid}: {x}" for x in offer_problems(p)]
        out += [f"{pid}: {x}" for x in parts_problems(p, types)]
        if p.get("warp") is not None and p.get("warp") not in WARP_SIDES: out.append(f"{pid}: warp must be one of {', '.join(WARP_SIDES)}")
        large = p.get("large")
        if large is not None and (not isinstance(large, str) or not large.strip()):
            out.append(f"{pid}: large must say why")
        if large and p.get("category") not in LARGE_CATS:
            out.append(f"{pid}: only {', '.join(LARGE_CATS)} objects may be large")
        if isinstance(s, list) and len(s) == 3 and p.get("category") != "Rooms":
            if large and p.get("category") in LARGE_CATS:
                dims = (s[0], s[2]) if p.get("tall") else s      # ("tall" excuses height here too: the Chain Floor is 10 m across under 40 m of chain)
                if max(dims) > (MAX_BOSS if p.get("kind") in WHOLE else MAX_LARGE): out.append(f"{pid}: {max(dims)} m is too big even for a large object")
            else:
                if max(s[0], s[2]) > MAX_SIZE: out.append(f"{pid}: {max(s[0], s[2])} m across is not plausible outside Rooms")
                if s[1] > MAX_SIZE and not p.get("tall"): out.append(f"{pid}: {s[1]} m tall is not plausible outside Rooms")
        t = p.get("type", "")
        # ("standalone": "<why>" excuses a name that sounds like a part: the Fire Temple's brick doorways are Wall_Frame, a mossy stair side is StairsParts,
        # and the game's invisible wall is an AirWall, each placed on its own by the game. experiments/props_structures_1116.py)
        sa = p.get("standalone")
        if sa is not None and (not isinstance(sa, str) or not sa.strip()): out.append(f"{pid}: standalone must say why")
        if SUBPART.search(t) and not sa and not (p.get("category") == "Rooms" and "DoorFrame" in t
                                      and any(m.get("kind") == "socket" for m in p.get("magnets", []) or [])):
            out.append(f"{pid}: {t} is a sub-part (hinge, lock, frame...), not an object")
        if p.get("category") == "Rooms" and not p.get("theme"): out.append(f"{pid}: a Rooms object needs its theme")
        if p.get("theme") and p["theme"] not in kit.get("themes", {}): out.append(f"{pid}: unknown theme {p['theme']}")
    return out


# What an enemy can drop where it dies (MAKER.md 16). The game's own enemies carry `Drop__DropActor` in 16 of 3,006 placements (the rest
# `Drop__DropTable`: "None"): these are the actors seen there, and the same kind of item the kit already has (seen: True = a game
# enemy drops it). Where it appears is the game's own death drop; whether a new enemy does it was not seen in game.
ENEMY_DROPS = (("Obj_Rupee_Green", True), ("Obj_Rupee_Blue", True), ("Obj_Rupee_Red", False), ("Obj_Rupee_Purple", False),
               ("Obj_Heart", True), ("Obj_Fairy", False), ("Obj_Dungeon_SmallKey", False))   # (the key: the dungeon's own small key, as it lies about in the game)


def decorate_drops(kit):
    """the kit with `offers.contents.values` on every enemy: [{"type", "name", "seen"}] (a copy; names are the kit's own)"""
    names = {}
    for p in kit.get("pieces", []): names.setdefault(p["type"], p["name"])
    names["Obj_Dungeon_SmallKey"] = "Small Key"
    vals = [{"type": t, "name": names.get(t) or t, "seen": seen} for t, seen in ENEMY_DROPS]
    out = []
    for p in kit.get("pieces", []):
        o = p.get("offers") or {}
        if p.get("category") == "Enemies" and "contents" in o:
            p = dict(p, offers=dict(o, contents=dict(o["contents"], values=vals,
                                                      note="the item drops where the enemy dies (the game's own drop); not seen in game for a new enemy")))
        out.append(p)
    return dict(kit, pieces=out)


def offering(kit, name):
    """the types of the kit's pieces that offer `name` ("text" or "contents")"""
    return {p.get("type") for p in kit.get("pieces", []) if isinstance(p.get("offers"), dict) and name in p["offers"]}


def offer_problems(p):
    """`offers` (optional): {"text": {"proven"}, "contents": {"keys": [Dynamic keys], "proven"}}. text: the sign's own
    text (the document's `text` change). contents: what it holds, a `set` change of one of `keys` (Drop__DropActor: an
    actor; Drop__DropTable: a drop table; setting one removes the other). proven: as a piece's."""
    o = p.get("offers")
    if o is None: return []
    if not isinstance(o, dict): return ["offers must be an object"]
    out = []
    for k, v in o.items():
        if k not in OFFERS: out.append(f"unknown offer {k!r} (one of {', '.join(OFFERS)})"); continue
        if not isinstance(v, dict) or v.get("proven") not in ("game", "files", "no"):
            out.append(f"offers.{k} needs proven: game, files or no")
            continue
        if k == "lock":   # (a door that can be locked: {"available": bool, "why": the plain reason when not, "proven"})
            if not isinstance(v.get("available"), bool): out.append("offers.lock needs available: true or false")
            elif not v["available"] and not (isinstance(v.get("why"), str) and v["why"].strip()): out.append("offers.lock: say why it is not available")
        if k == "contents":
            keys = v.get("keys")
            if not (isinstance(keys, list) and keys and all(x in DROP_KEYS for x in keys)):
                out.append(f"offers.contents.keys: some of {', '.join(DROP_KEYS)}")
    return out


def box3(b):
    """[[lo], [hi]] with three numbers each and lo <= hi, or None"""
    ok = (isinstance(b, list) and len(b) == 2 and all(isinstance(v, list) and len(v) == 3 and all(
        isinstance(x, (int, float)) and not isinstance(x, bool) for x in v) for v in b) and all(b[0][i] <= b[1][i] for i in range(3)))
    return b if ok else None


def parts_problems(p, types=None):
    """`parts` (optional): a merged piece, the anchor (`type`, at the piece's origin) plus these, placed with it at exactly
    the offsets the game uses: [{"type", "p": [x, y, z] in the anchor's frame, "yaw": radians relative to it, "solid"?: true
    (a scenery part made solid by the recipe), "scale"?: [x, y, z] (the game's own size of it), "dynamic"?: {...}}], at most MAX_PARTS"""
    ps = p.get("parts")
    if ps is None: return []
    if not isinstance(ps, list) or not ps or len(ps) > MAX_PARTS: return [f"parts: a list of 1 to {MAX_PARTS} parts"]
    out = []
    for i, q in enumerate(ps):
        if not isinstance(q, dict) or not TYPE_RX.fullmatch(str(q.get("type", ""))):
            out.append(f"part {i}: needs a type"); continue
        if types is not None and q["type"] not in types: out.append(f"part {i}: {q['type']} is not a game type")
        pp = q.get("p")
        if not (isinstance(pp, list) and len(pp) == 3 and all(isinstance(v, (int, float)) for v in pp)): out.append(f"part {i}: p must be three numbers")
        if not isinstance(q.get("yaw", 0), (int, float)): out.append(f"part {i}: yaw must be a number (radians)")
        if "solid" in q and not isinstance(q["solid"], bool): out.append(f"part {i}: solid must be true or false")
        sc = q.get("scale")
        if sc is not None and not (isinstance(sc, list) and len(sc) == 3 and all(isinstance(v, (int, float)) and 0 < v <= 100 for v in sc)):
            out.append(f"part {i}: scale must be three numbers over 0")
        if "dynamic" in q and not isinstance(q["dynamic"], dict): out.append(f"part {i}: dynamic must be an object")
        # (a part that is one of the Logic Boxes, marked as the editor places that tile: a Trigger Box (floorBox), a Teleport Spot (spot), a Safe Box (oob),
        # a Light Zone (lightZone, its look); and a warp member's own mark, web/js/edit/warp.js)
        if "floorBox" in q and q["floorBox"] is not True: out.append(f"part {i}: floorBox must be true")
        if "spot" in q and not (isinstance(q["spot"], str) and q["spot"]): out.append(f"part {i}: spot must be a name (\"link\": a Teleport Spot)")      # (the Time Block pair names its spots "a", "b", "scene")
        if "oob" in q and q["oob"] not in ("safe", "kill"): out.append(f"part {i}: oob must be \"safe\" or \"kill\"")
        if "lightZone" in q and not (isinstance(q["lightZone"], dict) and isinstance(q["lightZone"].get("look"), str) and "/" in q["lightZone"]["look"]):
            out.append(f"part {i}: lightZone must be {{\"look\": \"kind/name\"}}")
        if "warp" in q:
            w = q["warp"]
            if p.get("warp") not in WARP_SIDES: out.append(f"part {i}: a warp mark only on a part of a warp piece")
            elif not (isinstance(w, dict) and w.get("part") in WARP_PARTS and w.get("end", 1) in (1, 2) and set(w) <= {"part", "end"}):
                out.append(f"part {i}: warp must be {{\"part\": {' | '.join(WARP_PARTS)}, \"end\"?: 1 | 2}}")
            elif w["part"] == "box" and not (q["type"] == "Area" and q.get("floorBox") is True): out.append(f"part {i}: a warp box is a Trigger Box (an Area with floorBox)")
            elif w["part"] == "spot" and not (q["type"] == "DestinationAnchor" and q.get("spot") == "link"): out.append(f"part {i}: a warp spot is a Teleport Spot (spot \"link\")")
    return out


def snap_box(p):
    """the box the editor snaps a piece with: its snapBox when given, else its bounds"""
    return box3(p.get("snapBox")) or box3(p.get("bounds"))


def magnet_problems(p):
    """the box-first contract with the editor's snapping (web/js/edit/snap): the editor derives a piece's snap points from its box
    (snapBox, else bounds: corners, edge middles and centre of every face, joined flush). `bounds` is the true box of what
    you see; `snapBox` (optional, inside bounds) is the box to snap with where that box says the wrong thing. `magnets`
    holds only what a box cannot say, each marked "special": true: a door's plug and a doorway's socket (at the sill), a
    base where the model sinks below its box (the ground contact), and the plug of a wall-mounted piece."""
    out = []
    b = box3(p.get("bounds"))
    if "snapBox" in p:
        sb = box3(p["snapBox"])
        if not sb: out.append("snapBox must be [[lo], [hi]], three numbers each, lo <= hi")
        elif b and any(not (b[0][i] - 0.01 <= sb[k][i] <= b[1][i] + 0.01) for k in (0, 1) for i in range(3)):
            out.append("its snapBox reaches outside its bounds")
    box = snap_box(p)
    ms = p.get("magnets")
    if ms is None: ms = []
    if not isinstance(ms, list): return out + ["magnets must be a list"]
    if any(not (isinstance(m, dict) and isinstance(m.get("p"), list) and len(m["p"]) == 3 and isinstance(m.get("n"), list)
                and len(m["n"]) == 3) for m in ms):
        return out + ["a magnet needs a point p and a normal n (three numbers each)"]
    for m in ms:
        if m.get("kind") not in MAGNETS: out.append(f"unknown magnet kind {m.get('kind')}")
        elif m.get("kind") not in SPECIAL: out.append(f"a {m['kind']} magnet: the box says that (keep only plugs, sockets and sinking bases)")
        if m.get("special") is not True: out.append("a magnet of its own must be marked \"special\": true")
        for dim in ("width", "height"):   # (a doorway's opening, in metres)
            if dim in m and not (isinstance(m[dim], (int, float)) and not isinstance(m[dim], bool) and m[dim] > 0):
                out.append(f"a magnet's {dim} must be a positive number")
        if b and any(not (b[0][i] - 0.01 <= m["p"][i] <= b[1][i] + 0.01) for i in range(3)):
            out.append("a magnet lies outside the object's bounds")
    bases = [m for m in ms if m.get("kind") == "base"]
    if len(bases) > 1: out.append("more than one base magnet")
    for m in bases:
        if m["n"] != [0, -1, 0]: out.append("the base magnet must face straight down")
        if box and m["p"][1] < box[0][1] + 0.02:   # (a base at the box's bottom is what the box says already)
            out.append("a base magnet only where the model sinks below its box (this one is at the box's bottom)")
    for m in ms:
        if m.get("kind") == "socket" or (m.get("kind") == "plug" and p.get("category") == "Doors"):
            if abs(m["n"][1]) > 0.3: out.append(f"a door's {m['kind']} must face sideways")
            if box and abs(m["p"][1] - box[0][1]) > 0.001:   # (a door and its doorway meet at the sill)
                out.append(f"the {m['kind']} is at y {m['p'][1]}, not at the sill (the box's bottom {box[0][1]})")
    g = p.get("grid")
    if box and p.get("category") == "Rooms" and isinstance(g, (int, float)) and g >= 1:
        dx, dz = box[1][0] - box[0][0], box[1][2] - box[0][2]
        if dx >= 4 * dz and (abs(dx / g - round(dx / g)) * g > 0.001 or round(dx / g) < 1):   # (a wall: end to end)
            out.append(f"a wall {round(dx, 3)} m long is not a whole number of its {g} m module")
    return out


def routes(ApiError, folder=THUMBS, kit_path=KIT, decorate=None):
    def need_type(q):
        t = q.get("type", "")
        if not TYPE_RX.fullmatch(t): raise ApiError(400, "bad-type", "type= must be a game type name")
        return t

    def kit_get(q, body):
        try:
            kit = load(kit_path)
            if kit_path == KIT: kit = with_scene(kit)   # (the Game Scene's pieces: a test's own kit file has none)
            kit = kit if q.get("hidden") == "1" else visible(kit)   # (?hidden=1: every piece, for checks)
            return 200, decorate(kit) if decorate else kit   # (decorate: the where-from fields, oot.where)
        except (OSError, ValueError) as e:
            raise ApiError(500, "no-kit", f"kit/kit.json can't be read: {e}")

    def thumb_get(q, body):
        t = need_type(q)
        path = os.path.join(folder, t + ".png")
        if t.startswith("mine_"):      # (a tile made in the Studio: its picture is kept with it, kit/mine/<id>.png; oot/capture.py)
            from . import capture
            path = capture.picture_path(t) or path
        if not os.path.isfile(path): raise ApiError(404, "no-thumb", "no picture stored for this type yet")
        with open(path, "rb") as f: return 200, Png(f.read())

    def thumb_post(q, body):
        t = need_type(q)
        if not isinstance(body, dict) or not isinstance(body.get("png"), str):
            raise ApiError(400, "bad-body", 'the body must be {"png": "<base64>"}')
        try:
            data = base64.b64decode(body["png"], validate=True)
        except ValueError:
            raise ApiError(400, "bad-png", "png is not base64")
        if len(data) > MAX_PNG: raise ApiError(413, "too-large", "a picture may be 200 KB at most")
        if not data.startswith(PNG_SIG): raise ApiError(400, "bad-png", "not a PNG (signature)")
        os.makedirs(folder, exist_ok=True)
        tmp = os.path.join(folder, f".{t}.tmp")
        with open(tmp, "wb") as f: f.write(data)
        os.replace(tmp, os.path.join(folder, t + ".png"))
        return 200, {"type": t, "bytes": len(data), "stored": True}

    return {("GET", "/api/kit"): kit_get, ("GET", "/api/thumb"): thumb_get, ("POST", "/api/thumb"): thumb_post}

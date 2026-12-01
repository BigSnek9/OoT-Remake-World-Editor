"""SOLID SCENERY, ITS COLLISION BAKED AS THE GAME BAKES ITS OWN STILL SCENERY (2026-11-25, after a test level froze).

WHY. A scenery piece the game draws by a stand-in (ActorInfo IsNotTurnToActor: 80,843 of the game's Land_ placements) never becomes an actor; its
collision is baked into the area's cells (oot/baked.py). Until now a piece marked Solid was placed as `<base>_MkS` (oot/solid.py): a FULL ACTOR with a
moving body of its own. A test level (438 Solid pieces) put 887 full actors near one spot, more than the game ever does (Fire Temple 775),
and the game froze 2 to 17 s after Link arrived [in game, runs/logic/tp_bisect: solid off, no freeze; any ~10 pieces fewer, no freeze]. So a Solid
piece that stands still is now placed as the game places its own: the plain stand-in, drawn only, its collision baked into the cell under it.

PLACED AS THE GAME PLACES ITS STAND-INS (files: every set's layouts, 2026-11-25). Bakeable: true only when the piece is listed in the area's bake table
(oot/bakeentry.py gives the entry and sets it), no key otherwise. The game's stand-ins: 60,705 true, 36,124 no key, none false. The layout file: the one
the game places the type in most (`_layout_of_game`). Its 22 lava sheets are all in Static, its Land_ scenery mostly in Dynamic. The first version
(572cd4f) set Bakeable true on every baked piece and left each in Dynamic. Play then showed rooms without their baked light and a lava sheet
that did not draw (2026-11-25).

WHAT THE GAME'S BAKE HOLDS FOR ITS STILL SCENERY (read from all 1,772 cells, 2026-11-25; tests/test_stillbake.py proves each line):
- ONE STILL BATCH A LAYER. Part 0's table A lists (GroupID 0, group 0, layer, 0) for each layer the cell's still pieces use, before the group
  batches; never two for one layer (1,772 cells). The layers held: GroundHighRes 6 (244 cells), GroundHighResSmooth 7 and GroundHighResRough 8 (156
  each: the stairs' slope and step bodies), GroundObject 2 (138) (STILL_LAYERS). Each batch is one compound part (TAG0 hknpCompoundShape) holding
  an instance for every body of every piece of that layer in the cell (up to 2,573: the Fire Temple), and each shape ONCE however many pieces use it
  (a mesh is its .bphsh DATA byte for byte).
- A PIECE'S BODIES. Every rigid body of the type's controller set (its own order: Physical, StairSlope, StairStep) is an instance in its layer's batch,
  each with a link; the piece's row names its first and last link (17,502 rows of several links: (7, 8) 11,564, (6, 7, 8) 2,643, ...). Links run in
  row order and number from 0 (all cells).
- THE COMPOUND. DATA: the head (0xC0), the instances (64 bytes each), the SIMD tree's nodes (128 bytes each), then the shapes. Head fields as
  oot/groupbake.py reads them; numShapeKeyBits the instance count's bit length (694 of 694 still batches); estimatedNumShapeKeys the sum over the
  instances of 1 << the shape's numShapeKeyBits, a nested compound's own estimate (1,060 of 1,060 batches); boundingRadius: NOT the game's formula
  (it lies within about 1 % above the sphere about the box's middle through every corner of every mesh; unknown), so it is kept when a batch grows
  unless the batch's instance boxes reach further, then rounded up: never smaller than what the shapes reach (`_radius`).
- THE TREE (hkcdSimdTree, read from every node of the game): node 0 empty; the root node 1; four lanes a node, their boxes six rows of four floats
  (min x, max x, min y, max y, min z, max z), an empty lane Havok's 3.40282e38 / -3.40282e38; the lanes' data (a child node, or in a leaf the
  instance; an empty lane 0 in a branch, 0xFFFFFFFF in a leaf); then u32 0, u8 leaf, u8 height (a leaf 1), u16 0, u32 parent, u32 the instances
  under it. Each instance keeps its leaf node in leafIdAndFlags above its flags byte. The game's trees are its tool's; this builds its own over
  every instance of the batch (`tree`), any tree whose boxes hold their instances doing the same work.
- WHAT IS NOT CHANGED: the cell's other batches, groups, water boxes and parts; its rows, links and runs keep their numbers (the new ones come after).
- MEMORY: a new batch needs COMPOUND_MEMORY more than its bytes (oot/groupbake.py MEMORY); a batch that grows needs only its growth.

WHAT IT TAKES (`takes`): a stand-in type whose every body is one mesh (a ShapeParam with one PhshMesh), on a still layer, with no sub-layer, under one
controller. Other Solid pieces stay solid copies (oot/solid.py), and say why. A piece somebody's wire or group moves or hides stays a solid copy too:
a baked body cannot be switched off (oot/baked.py: the game switches it through the piece's own actor, which a stand-in never becomes)."""
import struct
import threading

import numpy as np

from . import groupbake as gb
from .groupbake import Unbakeable

STILL_LAYERS = (2, 6, 7, 8)     # (GroundObject, GroundHighRes, ...Smooth, ...Rough: the only layers the game's still batches hold, all 1,772 cells)
HEAD, INST, NODE = 0xC0, 64, 128
ACTOR = "the game makes it an actor of its own"      # (`takes`: a type with no stand-in, IsNotTurnToActor)
NO_LEAF = 0xFFFFFFFF
TREE_NODE = "hkcdSimdTreeNamespace::Node"

_lock = threading.Lock()
_bodies = {}


# ---------------------------------------------------------------------------------------------------------------- a type's bodies
def bodies(game, t):
    """[{type, body, mesh, layer, bbt, word, p5, p6}] of every body of type `t`, in its controller set's order (as the game's links run); once a game folder
    and type. Raises Unbakeable with the reason"""
    key = (game.romfs, t)
    with _lock:
        v = _bodies.get(key)
    if v is None:
        try: v = _bodies_of(game, t)
        except Unbakeable as e: v = e
        with _lock: _bodies[key] = v
    if isinstance(v, Unbakeable): raise v
    return v


def _bodies_of(game, t):
    cfg = gb._config(game)
    files = gb._pack(game, t)
    ap = gb._chain(game, files, f"Actor/{t}.engine__actor__ActorParam.bgyml")
    pref = (ap.get("Components") or {}).get("PhysicsRef")
    if not pref: raise Unbakeable("it has no collision")
    ph = gb._chain(game, files, gb._name(pref))
    cs = gb._chain(game, files, gb._name(ph.get("ControllerSetPath"))) if ph.get("ControllerSetPath") else {}
    ctl = [str(e.get("Name")) for e in cs.get("ControllerEntityNamePathAry") or [] if isinstance(e, dict) and e.get("Name")]
    if len(ctl) != 1 or ctl[0] not in cfg["bbt"]: raise Unbakeable("it has %d physics controllers; the bake takes one" % len(ctl))
    shapes = {str(e.get("Name")): e for e in cs.get("ShapeNamePathAry") or [] if isinstance(e, dict)}
    out = []
    for e in cs.get("RigidBodyEntityNamePathAry") or []:
        if not isinstance(e, dict): continue
        bname = str(e.get("Name") or "")
        ent = gb._chain(game, files, gb._name(e.get("FilePath")))
        name = str(ent.get("ShapeName") or bname or "Physical")
        if name not in shapes: raise Unbakeable("its %s body's shape %s is not found" % (bname, name))
        sp = gb._chain(game, files, gb._name(shapes[name].get("FilePath")))
        kinds = [k for k in ("Box", "Sphere", "Capsule", "Cylinder", "Polytope", "Prism", "HeightField", "Cone") if sp.get(k)]
        meshes = [x for x in sp.get("PhshMesh") or [] if isinstance(x, dict)]
        if kinds or len(meshes) != 1:
            raise Unbakeable("its %s body is %s, not one mesh" % (bname, " and ".join(k.lower() for k in kinds) or "%d meshes" % len(meshes)))
        path = gb._name(meshes[0].get("PhshMeshPath"))
        if not path.endswith(".phsh"): raise Unbakeable("its collision mesh is not named as the game names one")
        try: mesh = game.read(path[:-len(".phsh")] + ".Nin_Ounce_NVN2.bphsh.zs")[0]
        except OSError: raise Unbakeable("its collision mesh %s is not in the game" % path)
        lname = str(ent.get("LayerEntity") or "")
        if lname not in cfg["layers"]: raise Unbakeable("its %s body's layer %r is not one the game knows" % (bname, lname))
        layer = cfg["layers"].index(lname)
        if layer not in STILL_LAYERS: raise Unbakeable("its %s body is on the %s layer, which the game's still batches never hold" % (bname, lname))
        sname = str(ent.get("SubLayerEntity") or "Unspecified")
        if sname != "Unspecified": raise Unbakeable("its %s body's sub-layer is %s; the game's still batches hold none" % (bname, sname))
        hit = cfg["hit"].get(str(ent.get("EnableLayerHitMask") or "Default"))
        subhit = cfg["subhit"].get("Default")
        if hit is None or subhit is None: raise Unbakeable("its %s body's hit mask is not one the game knows" % bname)
        mt, ft, _end, _x, ms, fs = struct.unpack_from("<6I", mesh, 0x10)
        if ms != fs or ms % 16 or not ms: raise Unbakeable("its collision mesh's material tables are not as read")
        p6 = bytearray()
        for k in range(ms // 16):
            a, b = struct.unpack_from("<QQ", mesh, ft + 16 * k)
            p6 += struct.pack("<QQ", a & hit, b & subhit)
        bbt = cfg["bbt"][ctl[0]]
        top = gb._top(mesh, 0x30)
        items = gb._items(mesh, 0x30)
        if not items or items[0][0] != "hknpMeshShape": raise Unbakeable("its %s body's collision is not a mesh" % bname)
        out.append({"type": t, "body": bname, "mesh": bytes(mesh), "data": bytes(mesh[top[b"DATA"][0]:top[b"DATA"][1]]),
                    "items": [(n, o, c) for n, o, c, _f in items], "layer": layer, "bbt": bbt, "word": (layer << 8) | (bbt << 24),
                    "p5": bytes(mesh[mt:mt + ms]), "p6": bytes(p6)})
    if not out: raise Unbakeable("it has no body")
    return out


def takes(game, t):
    """None when a Solid piece of type `t` can stand as the game's own still scenery does (a stand-in, its bodies baked), else the reason in plain words"""
    from . import baked
    if not baked.standin(game, t): return ACTOR
    try: bodies(game, t)
    except Unbakeable as e: return str(e)
    except (OSError, ValueError, KeyError) as e: return "its collision does not read (%s)" % e
    return None


# ---------------------------------------------------------------------------------------------------------------- the tree
def _node(lo=(), hi=(), data=(), leaf=False, height=0, parent=0, count=0):
    e = np.empty((6, 4), np.float32)
    e[0::2], e[1::2] = gb.HK_REAL_MAX, -gb.HK_REAL_MAX
    dd = [NO_LEAF if leaf else 0] * 4
    for i, (l, h, x) in enumerate(zip(lo, hi, data)):
        e[0::2, i], e[1::2, i], dd[i] = l, h, x
    return e.astype("<f4").tobytes() + struct.pack("<4IIBBHII", *dd, 0, 1 if leaf else 0, height, 0, parent, count)


def read_tree(data, at, count):
    """[(lanes lo (4, 3), hi (4, 3), data (4,), leaf, height, parent, under)] of `count` nodes at `at` of a compound's DATA"""
    out = []
    for k in range(count):
        o = at + NODE * k
        e = np.frombuffer(data, "<f4", 24, o).reshape(6, 4)
        dd = struct.unpack_from("<4I", data, o + 0x60)
        _z, leaf, height, _z2, parent, under = struct.unpack_from("<IBBHII", data, o + 0x70)
        out.append((e[0::2].T.copy(), e[1::2].T.copy(), dd, leaf, height, parent, under))
    return out


def tree(boxes):
    """(the nodes' bytes, {instance: its leaf node}, (lo, hi) of all) of a tree over instance boxes {instance: (lo (3,), hi (3,))}: node 0 empty, the root 1,
    up to four lanes a node, split at the middle of the longest spread of the boxes' middles"""
    ids = sorted(boxes)
    if not ids: raise ValueError("a tree of no instance")
    lo = np.array([boxes[i][0] for i in ids], np.float32).reshape(-1, 3)
    hi = np.array([boxes[i][1] for i in ids], np.float32).reshape(-1, 3)
    mid = (lo.astype(np.float64) + hi) / 2
    nodes, leaf_of = [_node()], {}

    def halve(sel):
        c = mid[sel]
        ax = int(np.argmax(c.max(0) - c.min(0)))
        o = sel[np.argsort(c[:, ax], kind="stable")]
        return o[:len(o) // 2], o[len(o) // 2:]

    def build(sel, parent):
        at = len(nodes)
        nodes.append(None)
        if len(sel) <= 4:
            for s in sel: leaf_of[ids[s]] = at
            nodes[at] = _node(lo[sel], hi[sel], [ids[s] for s in sel], True, 1, parent, len(sel))
            return at, lo[sel].min(0), hi[sel].max(0), 1
        groups = []
        for h in halve(sel): groups += [g for g in (halve(h) if len(h) > 1 else (h,)) if len(g)]
        kids = [build(g, at) for g in groups]
        nodes[at] = _node([k[1] for k in kids], [k[2] for k in kids], [k[0] for k in kids], False, 1 + max(k[3] for k in kids), parent, len(sel))
        return at, np.min([k[1] for k in kids], 0), np.max([k[2] for k in kids], 0), 1 + max(k[3] for k in kids)

    _at, rlo, rhi, _h = build(np.arange(len(ids)), 0)
    return b"".join(nodes), leaf_of, (rlo, rhi)


# ---------------------------------------------------------------------------------------------------------------- the batch
def _half_up(x):
    """the smallest hkHalf16 not below x"""
    h = gb._half(x)
    while struct.unpack("<f", struct.pack("<I", h << 16))[0] < x: h += 1
    return h


def _half_value(h):
    return struct.unpack("<f", struct.pack("<I", (h & 0xFFFF) << 16))[0]


def instance_box(m, q, t, s):
    """(lo, hi) float32 of a mesh (its DATA) placed at rotation `q`, translation `t`, scale `s`: its box's corners turned, sized and placed (the game's
    own way, oot/groupbake.py compound)"""
    lo, hi = gb._mesh_box(m)
    R = gb._quat_rot(q)
    corners = np.array([[a, b, c] for a in (lo[0], hi[0]) for b in (lo[1], hi[1]) for c in (lo[2], hi[2])], np.float64) * np.asarray(s, np.float64)
    P = corners @ R.T + np.asarray(t, np.float64)
    return P.min(0).astype(np.float32), P.max(0).astype(np.float32)


def _flags(q, t, s):
    R = gb._quat_rot(q)
    return 0x60 | (2 if any(float(v) != 0 for v in t) else 0) | (4 if abs(R - np.eye(3)).max() > gb.TURNED else 0) | (8 if any(float(v) != 1 for v in s) else 0)


def _sections(c):
    """[(tag, body start, end, flag bits)] of a TAG0 at 0"""
    size = struct.unpack_from(">I", c, 0)[0] & 0x3FFFFFFF
    return [(t, s, e, struct.unpack_from(">I", c, s - 8)[0] & 0xC0000000) for t, s, e in gb._sections(c, 8, size)]


def batch(game, c, adds):
    """a still batch's compound part with instances added: `c` the cell's part (bytes, its TAG0 at 0) or None for a new batch; `adds` [(q, t, s, tag,
    body)] (body: one of `bodies`). -> (the part's bytes padded to 16, [for each add: the instance it shares its shape with, ("old", i) or ("new", j),
    or None])"""
    if c is None:
        ref = gb._reference(game)
        flags, element = ref["flag"], ref["element"]
        old_data, old_items, N, K, rest0, head = b"", [], 0, 0, 0, None
        secs, sect_bits = None, ref["bits"]
    else:
        secs = _sections(c)
        top = {t: (s, e) for t, s, e, _b in secs}
        if [t for t, _s, _e in gb._sections(c, *top[b"INDX"])] != [b"ITEM"]: raise ValueError("the batch's index holds more than its items")
        old_data = bytes(c[top[b"DATA"][0]:top[b"DATA"][1]])
        its = gb._items(c, 0)
        if len(its) < 3 or its[0][0] != "hknpCompoundShape" or its[0][1] != 0 or its[2][0] != TREE_NODE: raise ValueError("the batch is not a compound as read")
        element = its[1][0]
        N, K = its[1][2], its[2][2]
        if its[1][1] != HEAD or its[2][1] != HEAD + INST * N: raise ValueError("the batch's instances and tree are not where they are read")
        ip, n_ = struct.unpack_from("<qi", old_data, 0x38)
        tp, k_ = struct.unpack_from("<qi", old_data, 0x50)
        if 0x38 + ip != HEAD or n_ != N or 0x50 + tp != HEAD + INST * N or k_ != K: raise ValueError("the batch's head does not name its instances and tree as read")
        rest0 = HEAD + INST * N + NODE * K
        old_items = its[3:]
        if any(o < rest0 for _n, o, _c, _f in old_items): raise ValueError("a shape of the batch lies before its tree's end")
        flags = {}
        for n, _o, _c, f in its: flags.setdefault(n, f)
        head = bytearray(old_data[:HEAD])
    # the instances' boxes: the old ones as the batch's own leaves hold them, the new ones from their meshes
    boxes = {}
    if N:
        for lo, hi, dd, leaf, _h, _p, _u in read_tree(old_data, HEAD + INST * N, K):
            if not leaf: continue
            for l in range(4):
                if dd[l] != NO_LEAF: boxes[dd[l]] = (lo[l], hi[l])
        if sorted(boxes) != list(range(N)): raise ValueError("the batch's tree does not hold each of its instances once")
    # each add's shape: one already in the batch with the same bytes, one added before it, or its own
    old_shapes = {}
    for i in range(N):
        f = HEAD + INST * i + 0x30
        s_ = f + struct.unpack_from("<q", old_data, f)[0]
        if s_ < rest0 or s_ >= len(old_data): raise ValueError("an instance of the batch points out of its shapes")
        old_shapes.setdefault(s_, i)
    by_len = {}
    for s_, i in old_shapes.items():
        if old_data[s_ + 0x18] == 7: by_len.setdefault(old_data[s_:s_ + 0x40], []).append((s_, i))
    new_shapes, shares, place = [], [], []      # (new_shapes: [(DATA, items)]; place: per add ("old", offset in old DATA) or ("new", index))
    seen = {}
    for q, t, s, tag, b in adds:
        m = b["data"]
        hit = next(((s_, i) for s_, i in by_len.get(m[:0x40], ()) if old_data[s_:s_ + len(m)] == m), None)
        if hit is not None:
            place.append(("old", hit[0])); shares.append(("old", hit[1]))
            continue
        if m in seen:
            place.append(("new", seen[m][0])); shares.append(("new", seen[m][1]))
            continue
        missing = sorted({n for n, _o, _c in b["items"]} - set(flags))
        if missing: raise Unbakeable("the area's baked %s batch has no %s to hold its collision" % (b["layer"], ", ".join(missing)))
        seen[m] = (len(new_shapes), len(place))
        place.append(("new", len(new_shapes))); shares.append(None)
        new_shapes.append((m, b["items"]))
    M = len(adds)
    for j, (q, t, s, tag, b) in enumerate(adds):
        boxes[N + j] = instance_box(b["data"], q, t, s)
    nodes, leaf_of, (rlo, rhi) = tree(boxes)
    K2 = len(nodes) // NODE
    rest1 = HEAD + INST * (N + M) + NODE * K2
    delta = rest1 - rest0
    rest = bytearray(old_data[rest0:])
    rest += bytes(-len(rest) % 16)
    at_new = []
    for m, _items in new_shapes:
        at_new.append(rest1 + len(rest))
        rest += m + bytes(-len(m) % 16)
    inst = bytearray(old_data[HEAD:HEAD + INST * N])
    for i in range(N):      # (the old instances: their shapes moved by delta, their leaves the new tree's)
        f = INST * i + 0x30
        tgt = HEAD + f + struct.unpack_from("<q", inst, f)[0]
        struct.pack_into("<q", inst, f, tgt + delta - (HEAD + f))
        w = struct.unpack_from("<I", inst, INST * i + 0x1C)[0]
        struct.pack_into("<I", inst, INST * i + 0x1C, (w & 0xFF) | (leaf_of[i] << 8))
    est = 0
    for j, (q, t, s, tag, b) in enumerate(adds):
        kind, v = place[j]
        tgt = v + delta if kind == "old" else at_new[v]
        f = HEAD + INST * (N + j) + 0x30
        rec = struct.pack("<4f3fI3fHH", *[float(x) for x in q], *[float(x) for x in t], _flags(q, t, s) | (leaf_of[N + j] << 8), *[float(x) for x in s], tag, 0xFFFF)
        inst += rec + struct.pack("<q", tgt - f) + bytes(8)      # (the record's last 8 bytes: 0 in all 4,030 instances read)
        est += 1 << b["data"][0x1C]
    # the head
    if head is None:
        head = bytearray(HEAD)
        struct.pack_into("<BBH", head, 0x18, 9, 2, 0)                    # (hknpShape: type 9 (compound), dispatch 2, flags 0)
        head[0x74], head[0x75] = 1, 1                                    # (isMutable, enableSAH3)
        struct.pack_into("<I", head, 0xB0, 0xFFFFFFFF)                   # (shapeTagCodecInfo)
        head[0x6C] = 1                                                   # (the tree is compact)
        old_est, old_rad = 0, 0.0
        alo, ahi = rlo, rhi
    else:
        old_est = struct.unpack_from("<i", head, 0x70)[0]
        old_rad = _half_value(struct.unpack_from("<H", head, 0x76)[0])
        a = struct.unpack_from("<6f", head, 0x78)
        alo = np.minimum(np.array([a[4], a[5], a[3]], np.float32), rlo)
        ahi = np.maximum(np.array(a[:3], np.float32), rhi)
    head[0x1C] = (N + M).bit_length()
    struct.pack_into("<qii", head, 0x38, HEAD - 0x38, N + M, struct.unpack_from("<i", head, 0x44)[0])
    struct.pack_into("<iI", head, 0x48, -1, N + M)
    struct.pack_into("<qi", head, 0x50, HEAD + INST * (N + M) - 0x50, K2)
    struct.pack_into("<I", head, 0x60, 1)                                # (the root)
    struct.pack_into("<i", head, 0x70, old_est + est)
    struct.pack_into("<H", head, 0x76, _half_up(max(old_rad, _radius(boxes, alo, ahi))))
    struct.pack_into("<6f", head, 0x78, ahi[0], ahi[1], ahi[2], alo[2], alo[0], alo[1])
    data = bytes(head) + bytes(inst) + nodes + bytes(rest)
    # the items: the compound, its instances, its tree, the old shapes moved, the new ones
    R_ = [(0, 0, 0), (flags["hknpCompoundShape"], 0, 1), (flags[element], HEAD, N + M), (flags[TREE_NODE], HEAD + INST * (N + M), K2)]
    R_ += [(f, o + delta, c_) for _n, o, c_, f in old_items]
    for (m, items), base in zip(new_shapes, at_new):
        R_ += [(flags[n], base + o, c_) for n, o, c_ in items]
    sect = lambda tag_, body, bits: struct.pack(">I", bits | (len(body) + 8)) + tag_ + body
    if secs is None:
        bits = sect_bits
        indx = sect(b"ITEM", b"".join(struct.pack("<III", *r) for r in R_), bits["item"])
        body = ref["sdkv"] + sect(b"DATA", data, bits["data"]) + ref["type"] + sect(b"INDX", indx, bits["indx"])
        tag0_bits = bits["tag0"]
    else:
        top = {t: (s, e) for t, s, e, _b in secs}
        sub = [(t, s, e, struct.unpack_from(">I", c, s - 8)[0] & 0xC0000000) for t, s, e in gb._sections(c, *top[b"INDX"])]
        body = b""
        for t, s, e, bits in secs:
            if t == b"DATA": body += sect(b"DATA", data, bits)
            elif t == b"INDX": body += sect(b"INDX", sect(b"ITEM", b"".join(struct.pack("<III", *r) for r in R_), sub[0][3]), bits)
            else: body += bytes(c[s - 8:e])
        tag0_bits = struct.unpack_from(">I", c, 0)[0] & 0xC0000000
    out = struct.pack(">I", tag0_bits | (len(body) + 8)) + b"TAG0" + body
    return out + bytes(-len(out) % 16), shares


def _radius(boxes, lo, hi):
    """the farthest any instance box's corner lies from the middle of the batch's box (lo, hi)"""
    c = (np.asarray(lo, np.float64) + np.asarray(hi, np.float64)) / 2
    L = np.array([b[0] for b in boxes.values()], np.float64)
    H = np.array([b[1] for b in boxes.values()], np.float64)
    far = np.maximum(np.abs(L - c), np.abs(H - c))
    return float(np.sqrt((far ** 2).sum(1)).max())


# ---------------------------------------------------------------------------------------------------------------- the cell
def bake(game, d, pieces):
    """the cell `d` with still pieces baked into its still batches as the game bakes its own. `pieces` [(hash, srt hash, q, t, s, bodies)] (q x y z w, the
    piece's place, its size; bodies: `bodies` of its type). Each piece gets a row after the cell's own; each of its bodies an instance in the batch of its
    layer (made when the cell has none: table A after its still batches, its part at the same place), a link after the cell's own and its material run
    (the run of the same shape in the same batch when it has one with the same bytes). -> (the cell's bytes, batches added)"""
    from . import movegroup
    if not pieces: return d, 0
    first_row = len(movegroup.rows(d))
    d = movegroup.write(d, (), [(h, srt, 0, 0) for h, srt, *_r in pieces])
    ch = gb._chunks(d)
    p0 = bytearray(ch[0])
    cnt = list(struct.unpack_from("<18I", p0, gb.COUNTS))
    na, nb = cnt[2], cnt[3]
    A = [list(gb.ENTRY.unpack_from(p0, gb.TABLE_A + 6 * k)) for k in range(na)]
    comp = [i for i in range(gb.FIRST_COMPOUND, gb.NPARTS) if ch[i] is not None and ch[i][4:8] == b"TAG0"]
    if comp != list(range(gb.FIRST_COMPOUND, gb.FIRST_COMPOUND + na + nb)): raise ValueError("the cell's compounds are not as read")
    rows = [list(gb.ROW.unpack_from(ch[1], gb.ROW.size * j)) for j in range(len(ch[1]) // gb.ROW.size)]
    nl = cnt[5]
    if len(ch[4]) < gb.LINK.size * nl: raise ValueError("the cell's links are not as read")
    links = [list(gb.LINK.unpack_from(ch[4], gb.LINK.size * k)) for k in range(nl)]
    P5 = [bytes(ch[5][16 * j:16 * j + 16]) for j in range(len(ch[5]) // 16)]
    P6 = [bytes(ch[6][16 * j:16 * j + 16]) for j in range(len(ch[6]) // 16)]
    if len(P5) != len(P6) or len(P5) != cnt[6]: raise ValueError("the cell's material runs are not as read")
    still = {}
    for j, e in enumerate(A):
        if e[0] == 0 and e[1] == 0:
            if e[2] in still: raise ValueError("the cell has two still batches of one layer")
            still[e[2]] = j
    plan, made = {}, []      # (plan: batch key -> [(q, t, s, tag, body, link index)]; batch key: a table A index, or ("new", layer))
    count_of = {}
    for i, (h, srt, q, t, s, bs) in enumerate(pieces):
        row = first_row + i
        for b in bs:
            k = len(links)
            if k + 1 > gb.LINKS_MAX: raise Unbakeable("the cell holds the most shapes it can")
            key = still.get(b["layer"])
            if key is None:
                key = ("new", b["layer"])
                if key not in plan: made.append(b["layer"])
            if key not in count_of:
                count_of[key] = 0 if isinstance(key, tuple) else _count(ch[gb.FIRST_COMPOUND + key])
            idx = count_of[key]
            count_of[key] += 1
            plan.setdefault(key, []).append((q, t, s, k, b, len(links)))
            links.append([k, b["word"], row, idx, -1, len(b["p5"]) // 16])
            if rows[row][0] < 0: rows[row][0] = k
            rows[row][1] = k
    # the batches written, and each add's run: the one its shared shape's instance uses (same bytes), else its own after the cell's
    runs = {}
    new_parts = {}
    for key, adds in plan.items():
        old = ch[gb.FIRST_COMPOUND + key] if not isinstance(key, tuple) else None
        part, shares = batch(game, old, [a[:5] for a in adds])
        if old is not None: ch[gb.FIRST_COMPOUND + key] = part
        else: new_parts[key[1]] = part
        tags = _tags(old) if old is not None and any(x and x[0] == "old" for x in shares) else None
        for (q, t, s, k, b, li), sh in zip(adds, shares):
            start = None
            if sh is not None:
                if sh[0] == "old":
                    e = links[tags[sh[1]]]
                    cand = e[4]
                else:
                    cand = links[adds[sh[1]][5]][4]
                n = len(b["p5"]) // 16
                if cand >= 0 and b"".join(P5[cand:cand + n]) == b["p5"] and b"".join(P6[cand:cand + n]) == b["p6"]: start = cand
            if start is None:
                start = len(P5)
                P5 += [b["p5"][16 * j:16 * j + 16] for j in range(len(b["p5"]) // 16)]
                P6 += [b["p6"][16 * j:16 * j + 16] for j in range(len(b["p6"]) // 16)]
            links[li][4] = start
    # the new batches: table A after the still batches, their parts at the same place
    pos = 0
    while pos < len(A) and A[pos][1] == 0 and A[pos][0] == 0: pos += 1
    for layer in made:
        A.insert(pos, [0, 0, layer, 0])
        at = gb.FIRST_COMPOUND + pos
        if ch[gb.NPARTS - 1] is not None: raise Unbakeable("the cell has no room for another batch")
        ch = ch[:at] + [new_parts[layer]] + ch[at:gb.NPARTS - 1]
        pos += 1
    tab = b"".join(gb.ENTRY.pack(*e) for e in A)
    p0[gb.TABLE_A:gb.TABLE_A + gb.TABLE_LEN] = tab + gb.EMPTY_ENTRY * ((gb.TABLE_LEN - len(tab)) // 6)
    cnt[0] += sum(len(v) for v in plan.values())
    cnt[2] = len(A)
    cnt[5] = len(links)
    cnt[6] = cnt[7] = len(P5)
    struct.pack_into("<18I", p0, gb.COUNTS, *cnt)
    ch[0] = bytes(p0)
    ch[1] = b"".join(gb.ROW.pack(*r) for r in rows)
    l4 = b"".join(gb.LINK.pack(*e) for e in links)
    ch[4] = l4 + bytes(-len(l4) % 16)
    ch[5], ch[6] = b"".join(P5), b"".join(P6)
    return gb._assemble(d, ch), len(made)


def _count(c):
    """the instances of a compound part"""
    its = gb._items(c, 0)
    return its[1][2]


def _tags(c):
    """[the shapeTag (link) of each instance] of a compound part"""
    top = gb._top(c, 0)
    D = top[b"DATA"][0]
    n = _count(c)
    return [struct.unpack_from("<H", c, D + HEAD + INST * i + 0x2C)[0] for i in range(n)]


# ---------------------------------------------------------------------------------------------------------------- the build
def _referenced(lay):
    """the Hashes something in the set names: a logic group's references, a link's ends (a piece somebody's wire or group moves, hides or shows)"""
    out = set()
    for w in ("Static", "Dynamic"):
        root = lay.root.get(w) or {}
        for g in root.get("AiGroups") or []:
            for r in g.get("References") or []:
                if isinstance(r, dict) and r.get("Reference") is not None: out.add(int(r["Reference"]))
        for a in root.get("Actors") or []:
            for l in a.get("Links") or []:
                if not isinstance(l, dict): continue
                for k in ("Dst", "Src"):
                    if l.get(k) is not None: out.add(int(l[k]))
        for k in ("FarDeleteGroups", "SimultaneousGroups"):      # (the hash lists of a file: a member stays where its list is)
            for g in root.get(k) or []:
                for x in g if isinstance(g, list) else []:
                    try: out.add(int(x))
                    except (TypeError, ValueError): pass
    return out


def _cell_finder(names):
    """movegroup.cell_for over one set's cells, its grid read once (a call each piece read it again: 0.18 s for a test level's 438 pieces)"""
    from . import movegroup
    grid = {}
    for n in names:
        m = movegroup._CELL_NAME.search(n)
        if m: grid[(int(m.group(1)), int(m.group(2)))] = n
    if not grid: return lambda x, z: names[0] if len(names) == 1 else None
    nx, nz = max(k[0] for k in grid) + 1, max(k[1] for k in grid) + 1
    return lambda x, z: grid.get((movegroup._past(x, nx), movegroup._past(z, nz)))


def _piece(a, bs):
    """(hash, srt, q, t, s, bodies) of a placed piece"""
    q, t, s = gb.relative((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), a.get("Translate") or (0.0, 0.0, 0.0), a.get("Rotate") or (0.0, 0.0, 0.0), a.get("Scale"))
    return (int(a["Hash"]) & 0xFFFFFFFFFFFFFFFF, int(a.get("SRTHash", 0)) & 0xFFFFFFFF, q, t, s, bs)


def _layout_of_game(b, lay, h, a, base):
    """put the piece in the layout file the game places its type in (the most of its placements; Dynamic on a tie or none), as a plain add of the type
    is. The solid copy's recipe put it in Dynamic; the game's lava sheets, MinusObj_EldinHardLavaPlane_A_01, are all 22 in Static (and one placed in testing
    did not draw in Dynamic as a stand-in, 2026-11-25)"""
    n = (getattr(b.index, "count", None) or {}).get(base) or {}
    want = "Static" if n.get("Static", 0) > n.get("Dynamic", 0) else "Dynamic"
    w, _a = lay.find(h)
    if w == want or want not in lay.root or w not in lay.root: return
    src = lay.root[w].get("Actors") or []
    for i, x in enumerate(src):
        if x is a:
            del src[i]
            lay.root[want].setdefault("Actors", []).append(a)
            return


def place(b, lay, touched, warn):
    """the build's solid copies (oot/solid.py, `Builder.clones`) in the set that stand still, placed as the game places its own still scenery: the plain
    stand-in, its collision baked into the cell under it (`bake`; written by `cells` in the build's Collision stage). Each cell is baked here already on
    the game's own bytes, so a piece the cell cannot take stays a solid copy and says why. Kept a solid copy: a game piece's own (its row may be in
    another cell), one in a placement group, one with links, one a logic group or link names. (log lines)"""
    from . import movegroup, solid
    from .build import W, hexh
    from .project import piece_name
    mine = [(h, base) for (sid, h), base in b.clones.items() if sid == lay.id]
    if not mine: return []
    names = movegroup.set_cells(b.game, lay)
    if not names: return []
    refs = _referenced(lay)
    cell_of = _cell_finder(names)
    hashes = b.index.hashes
    by_cell, kept = {}, []
    for h, base in sorted(mine):
        _w, a = lay.find(h)
        if a is None or str(a.get("Gyaml")) != solid.clone_name(base): continue
        if h in hashes or h in refs or a.get("Links") or "Presence" in a or ((a.get("Phive") or {}).get("Placement") or {}).get("GroupGUID") is not None:
            continue
        why = takes(b.game, base)
        if why:
            kept.append((h, base, why))
            continue
        x, _y, z = [float(v) for v in a.get("Translate") or (0.0, 0.0, 0.0)]
        rel = cell_of(x, z)
        if rel is None:
            kept.append((h, base, "it stands outside the area's baked cells"))
            continue
        by_cell.setdefault(rel, []).append((h, base, a))
    out = []
    for rel, ps in sorted(by_cell.items()):
        d0 = b.game.read(rel)[0]
        todo = [(h, base, a) for h, base, a in ps]
        while todo:
            try:
                d1, nnew = bake(b.game, d0, [_piece(a, bodies(b.game, base)) for _h, base, a in todo])
                break
            except Unbakeable as e:      # (find the pieces the cell cannot take, one by one: kept solid copies)
                bad = []
                for h, base, a in todo:
                    try: bake(b.game, d0, [_piece(a, bodies(b.game, base))])
                    except Unbakeable as e1: bad.append((h, base, str(e1)))
                if not bad: bad = [(h, base, str(e)) for h, base, _a in todo]
                kept += bad
                gone = {h for h, _b, _w in bad}
                todo = [p for p in todo if p[0] not in gone]
        if not todo: continue
        for h, base, a in todo:
            a["Gyaml"] = base
            # (Bakeable as the game sets it on a stand-in: true only for a piece listed in the area's bake table, which oot/bakeentry.py gives when it lists
            # it (BAKEABLE); absent otherwise. The game's stand-ins: 60,705 Bakeable true, 36,124 with no key, none false. True on a piece with no entry made
            # the ground light bake take it for a light blocker (oot/lightbake.py bakes): rooms went dark in testing, 2026-11-25)
            a.pop("Bakeable", None)
            _layout_of_game(b, lay, h, a, base)
            del b.clones[(lay.id, h)]
            b.still[(lay.id, h)] = base
        b.still_cells.setdefault(lay.id, {})[rel] = ([h for h, _b, _a in todo], d1, nnew)
        twin_of = {h2: h0 for (s0, h0), h2 in (getattr(b, "twins", None) or {}).items() if s0 == lay.id}
        for h, base, _a in todo:      # (a moved game piece's copy: its note said "solid copy", now it is baked as the game bakes its own)
            if h not in twin_of: continue
            for w in warn:
                if w.get("code") == "moved-solid" and w.get("set") == lay.id and w.get("hash") == hexh(twin_of[h]):
                    w["message"] = ("%s is the game's own scenery: moved, its collision is baked into the area's collision where it now stands, as the "
                                    "game bakes its own (a copy, %s, draws it there). The object itself stays, shrunk out of sight, so the game "
                                    "switches its old baked collision off (as when an object is moved)" % (base, hexh(h)))
        out.append("%s: %d solid object%s baked into its collision (%d new batch%s), drawn as the game's own scenery" % (
            rel.rsplit("/", 1)[-1].split(".")[0], len(todo), "" if len(todo) == 1 else "s", nnew, "" if nnew == 1 else "es"))
    for h, base, why in kept:
        if why == ACTOR: text = "This %s is an actor in the game itself, so it stays solid by a body of its own." % piece_name(base)
        else: text = "This %s is solid as an actor of its own, not baked as the game's scenery is: %s." % (piece_name(base), why)
        warn.append(W("info", "solid-actor", text, set=lay.id, hash=h))
    return out


def cells(b, lay, have, memory=None):
    """the set's cells with its baked solid pieces (`place`): the bytes `place` baked on the game's own cell, or baked again on the build's own copy when an
    earlier step changed that cell (`have` {path: (data, dict id, original size)}). `memory`: {size table key: bytes} given each new batch's
    COMPOUND_MEMORY. -> {path: (data, dict id, original size)}"""
    out = {}
    for rel, (hs, d1, nnew) in sorted(((getattr(b, "still_cells", None) or {}).get(lay.id) or {}).items()):
        if rel in have:
            d, did, osz = have[rel]
            ps = []
            for h in hs:
                _w, a = lay.find(h)
                ps.append(_piece(a, bodies(b.game, b.still[(lay.id, h)])))
            d1, nnew = bake(b.game, d, ps)
        else:
            d, did = b.game.read(rel)
            osz = len(d)
        out[rel] = (d1, did, osz)
        if nnew and memory is not None:
            key = rel[:-3] if rel.endswith(".zs") else rel
            memory[key] = memory.get(key, 0) + gb.COMPOUND_MEMORY * nnew
    return out

"""WALK MAPS FOR ENEMIES (2026-11-17: seen in testing, Iron Knuckles stood still on a floor
built in the editor. Enemies must walk properly on new ground, with a resizable invisible floor, and the build must stay fast).

Read from the files (2026-11-17; tasks/RESEARCH.md "Enemies on new ground"):
- An enemy walks on a nav mesh. Each area has one, made ahead: `Phive/NavMesh/<area>.Nin_Ounce_NVN2.bphnm.zs` (its GameBancParam NavMeshMgrMode
  "Single"; Hyrule Field's "Terrain" ones are tiles under Phive/StitchedNavMesh). New ground is on none of them. The Iron Knuckle's moves carry
  `IsLimitMoveOnNavMesh: true` (46 enemy packs do), so off the map it does not move.
- ONE piece of the game brings its own: the Shadow Temple ferry (Obj_ShadowTemple_PaddleShip_A_01). Its ActorParam has `DynamicNavMeshRef` ->
  game__component__DynamicNavMeshParam {NavMeshSourceFileName: "ShadowTemple_PaddleShip_NavMesh", SourceRigidBody: "Sub"}: the program loads
  `Phive/NavMesh/ShadowTemple_PaddleShip_NavMesh.Nin_Ounce_NVN2.bphnm` and carries it on the body that alias names (in the boat's own frame: its points run
  -23 to 20 m along the boat). The alias "Sub" is the controller `BodyDisableCGOForNavMesh` on the rigid body Physical (a moving body).
THE FILE (this module writes it): "Phive\\0\\1\\0" + a 0x30-byte head, a Havok tagfile (TAG0: SDKV 20250200, DATA, TYPE, INDX/ITEM/PTCH; oot/phive.py reads the
same kind), and a 52-byte tail the game's files all share. Its objects: hkRootLevelContainer with three named variants (NavMesh: hkaiNavMesh, ClusterGraph:
hkaiClusterGraph, AnnotationLibrary: none). hkaiNavMesh (224 B): faces (12 B: start edge, start user edge -1, edge count, user edge count 0), edges (24 B: a, b,
opposite section -1, opposite edge, opposite face (-1 at a border), flags 4 "original", padding, cost 0), points (hkVector4, w 1), face data 2 ints a face
(0, 0), edge data 1 int an edge (0), its box (the points' box grown by 1 m), erosion radius 0.2, up (0, 1, 0), and a face iterator over a hkcdStaticAabbTree
of 6-byte nodes (xyz: each axis a byte, high nibble^2/226 of the parent's size in from the min, low nibble^2/226 in from the max; hiData bit 7: an inner node;
an inner node's data is how many faces its left half holds, its right child at i + 2 * data; a leaf's data is its face). hkaiClusterGraph (152 B): cluster
centres, nodes (start edge, edge count), edges, and each face's cluster. A pointer or array in DATA holds an item number; INDX/ITEM lists the items
(0x10000000 | type: one object, 0x20000000 | type: an array; offset in DATA; count); INDX/PTCH lists, by type, where the item numbers sit. The type table
(TYPE) is the ferry's, copied: every file of this kind uses the same types.
CHECKED: `write(**read(ferry))` gives the ferry's file back byte for byte (tests/test_navmesh.py).
Written whole for an area by oot/navbake.py (the ground the user builds, added to the area's map).
"""
import struct

HEAD = 0x30
_T = None


def _ferry_tag(game=None):
    """(the TYPE section's bytes, the tail) of the ferry's map: the type table every map of the game shares"""
    global _T
    if _T is None:
        from .files import Game
        g = game or Game()
        d = g.read("Phive/NavMesh/ShadowTemple_PaddleShip_NavMesh.Nin_Ounce_NVN2.bphnm.zs")[0]
        _T = _split(bytes(d))
    return _T


def _sections(d, start, end):
    out, o = [], start
    while o < end:
        h = struct.unpack_from(">I", d, o)[0]
        size = h & 0x3FFFFFFF
        if size < 8: break
        out.append((d[o + 4:o + 8], o, o + size))
        o += size
    return out


def _split(d):
    base = struct.unpack_from("<I", d, 0x0C)[0]
    size = struct.unpack_from(">I", d, base)[0] & 0x3FFFFFFF
    top = {t: (s, e) for t, s, e in _sections(d, base + 8, base + size)}
    s, e = top[b"TYPE"]
    return d[s:e], d[base + size:]


# the fixed start of DATA: the root container, its three named variants, their names and class names (items 1, 2 and 5-9; the map is item 3, the graph item 4)
_ROOT = bytes.fromhex(
    "0200000000000000000000000000000005000000000000000800000000000000030000000000000006000000000000000900000000000000"
    "0400000000000000070000000000000000000000000000000000000000000000") + b"NavMesh\0ClusterGraph\0\0AnnotationLibrary\0hkaiNavMesh\0hkaiClusterGraph\0\0\0\0"
_ROOT_ITEMS = [(0x10000001, 0, 1), (0x20000003, 16, 3), (0x1000000D, 160, 1), (0x1000002E, None, 1),
               (0x2000000C, 88, 8), (0x2000000C, 96, 13), (0x2000000C, 110, 18), (0x2000000C, 128, 12), (0x2000000C, 140, 17)]
_ROOT_PATCH = {2: [0], 8: [16, 24, 40, 48, 64], 9: [32, 56]}
# types (their numbers in the shared type table)
FACE, EDGE, VEC4, I32, ITER, CGNODE, CGEDGE, INDEX, TREE, IMPL, CODEC = 0x0F, 0x11, 0x13, 0x17, 0x1D, 0x30, 0x32, 0x26, 0x3E, 0x40, 0x43
# array and pointer kinds of the fields (the PTCH groups)
P_FACES, P_EDGES, P_VEC4, P_I32, P_ITER, P_CGNODES, P_CGEDGES, P_INDEX, P_TREE, P_IMPL = 14, 16, 18, 22, 28, 47, 49, 53, 61, 63


def _align(n, a):
    return (n + a - 1) // a * a


def write(faces, edges, vertices, face_data, edge_data, aabb, cg_pos, cg_nodes, cg_edges, f2n, domain, codec, erosion=0.2, extra=b"", game=None):
    """a whole .bphnm (not compressed). faces [(start edge, start user edge, n edges, n user edges)], edges [(a, b, opp section, opp edge, opp face, flags,
    pad, cost)], vertices [(x, y, z)], face_data / edge_data [int], aabb ((x, y, z), (x, y, z)), cg_pos [(x, y, z)], cg_nodes [(start, n)], cg_edges [raw 16 B],
    f2n [int], domain like aabb, codec [(x, y, z, hi, lo)], extra: the list some areas' maps carry after the tail (8 bytes an entry, at the tail's end
    rounded up to 16; its size at 0x20 of the head; what it lists is not known: kept as read)"""
    typ, tail = _ferry_tag(game)
    data = bytearray(_ROOT)
    items = [list(i) for i in _ROOT_ITEMS]
    patch = {k: list(v) for k, v in _ROOT_PATCH.items()}
    # item numbers in the game's order (the map's fields, the graph's, then the tree's), data in its own order (the map's arrays, the graph, its arrays,
    # the iterator, the tree, its body, its nodes): numbered first, placed after. An empty array is no item (its field stays 0, as the game's are)
    order = [("faces", faces), ("edges", edges), ("vertices", vertices), ("face_data", face_data), ("edge_data", edge_data), ("iter", [1]),
             ("cg_pos", cg_pos), ("cg_nodes", cg_nodes), ("cg_edges", cg_edges), ("f2n", f2n), ("tree", [1]), ("impl", [1]), ("codec", codec)]
    num = {}
    for k, v in order:
        if v:
            items.append([0, None, None])
            num[k] = len(items)

    def place(k, kind, typ_, blob, count, align=16):
        nonlocal data
        data += b"\0" * (_align(len(data), align) - len(data))
        off = len(data)
        data += blob
        items[num[k] - 1] = [kind | typ_, off, count]
        return off

    def arr(k, at, typ_, recs, fmt, kind_patch, align=16):
        if not recs: return
        blob = b"".join(r if isinstance(r, bytes) else struct.pack(fmt, *r) if isinstance(r, (tuple, list)) else struct.pack(fmt, r) for r in recs)
        place(k, 0x20000000, typ_, blob, len(recs), align)
        struct.pack_into("<QII", data, at, num[k], 0, 0)      # (the item number; its size is the item's count)
        patch.setdefault(kind_patch, []).append(at)

    def ptr(k, at, kind_patch):
        struct.pack_into("<Q", data, at, num[k])
        patch.setdefault(kind_patch, []).append(at)

    nav = 160
    data += b"\0" * (nav - len(data)) + b"\0" * 224
    struct.pack_into("<ii", data, nav + 120, 2, 1)      # (face data 2 ints a face, edge data 1)
    struct.pack_into("<4f4f", data, nav + 128, *aabb[0], -1.0, *aabb[1], 1.0)
    struct.pack_into("<f", data, nav + 160, erosion)
    struct.pack_into("<4f", data, nav + 176, 0.0, 1.0, 0.0, 0.0)
    arr("faces", nav + 24, FACE, faces, "<iihh", P_FACES)
    arr("edges", nav + 40, EDGE, edges, "<iiiiiBBh", P_EDGES)
    arr("vertices", nav + 56, VEC4, [tuple(v[:3]) + ((v[3] if len(v) > 3 else 1.0),) for v in vertices], "<4f", P_VEC4)   # (w 1, or as read)
    arr("face_data", nav + 88, I32, face_data, "<i", P_I32)
    arr("edge_data", nav + 104, I32, edge_data, "<i", P_I32)
    ptr("iter", nav + 200, P_ITER)
    data += b"\0" * (_align(len(data), 8) - len(data))
    cg = len(data)
    items[3][1] = cg
    data += b"\0" * 152
    arr("cg_pos", cg + 24, VEC4, [tuple(v[:3]) + ((v[3] if len(v) > 3 else 0.0),) for v in cg_pos], "<4f", P_VEC4)   # (w 0, or as read)
    arr("cg_nodes", cg + 40, CGNODE, cg_nodes, "<ii", P_CGNODES)
    arr("cg_edges", cg + 56, CGEDGE, cg_edges, None, P_CGEDGES)
    arr("f2n", cg + 104, INDEX, f2n, "<i", P_INDEX)
    it = place("iter", 0x10000000, ITER, b"\0" * 32, 1, 8)      # (the iterator and its tree on 8 bytes, the tree's body and arrays on 16: as the game's)
    ptr("tree", it + 24, P_TREE)
    tr = place("tree", 0x10000000, TREE, b"\0" * 32, 1, 8)
    ptr("impl", tr + 24, P_IMPL)
    im = place("impl", 0x10000000, IMPL, b"\0" * 80, 1, 16)
    struct.pack_into("<4f4f", data, im + 48, *domain[0], 1.0, *domain[1], 1.0)
    cd = place("codec", 0x20000000, CODEC, b"".join(struct.pack("<3BBH", *c) for c in codec), len(codec), 2)
    struct.pack_into("<qII", data, im + 32, cd - (im + 32), len(codec), 0)
    data += b"\0" * (_align(len(data), 16) - len(data))
    # the INDX section
    item_b = b"\0" * 12 + b"".join(struct.pack("<III", *i) for i in items)
    ptch_b = b"".join(struct.pack("<II", k, len(v)) + struct.pack("<%dI" % len(v), *v) for k, v in sorted(patch.items()))

    def sec(tag, body, leaf=True):
        return struct.pack(">I", (0x40000000 if leaf else 0) | (len(body) + 8)) + tag + body
    indx = sec(b"INDX", sec(b"ITEM", item_b) + sec(b"PTCH", ptch_b), leaf=False)
    tag0 = sec(b"TAG0", sec(b"SDKV", b"20250200") + sec(b"DATA", bytes(data)) + typ + indx, leaf=False)
    t_off = _align(HEAD + len(tag0), 8)
    total = t_off + len(tail)
    head = bytearray(HEAD)
    head[0:8] = b"Phive\0\1\0"
    head[8:12] = bytes.fromhex("fffe0103")
    struct.pack_into("<6I", head, 0x0C, HEAD, t_off, _align(total, 16), len(tag0), len(tail), len(extra))
    out = bytes(head) + tag0 + b"\0" * (t_off - HEAD - len(tag0)) + tail
    return out + b"\0" * (_align(total, 16) - total) + bytes(extra) if extra else out


def read(d):
    """the arrays of a .bphnm laid out as the ferry's is (one map, one graph, one tree): the keywords of `write`"""
    d = bytes(d)
    base = struct.unpack_from("<I", d, 0x0C)[0]
    size = struct.unpack_from(">I", d, base)[0] & 0x3FFFFFFF
    top = {t: (s, e) for t, s, e in _sections(d, base + 8, base + size)}
    D = top[b"DATA"][0] + 8
    idx = {t: (s, e) for t, s, e in _sections(d, top[b"INDX"][0] + 8, top[b"INDX"][1])}
    s, e = idx[b"ITEM"]
    items = [struct.unpack_from("<III", d, o) for o in range(s + 8, e, 12)]

    def item(n):
        return items[n] if n else None

    def arr(at, fmt):
        n, _size = struct.unpack_from("<QI", d, D + at)
        if not n: return []
        _, off, cnt = item(n)
        sz = struct.calcsize(fmt)
        return [struct.unpack_from(fmt, d, D + off + i * sz) for i in range(cnt)]
    nav = items[3][1]
    cg = items[4][1]
    one = lambda rows: [r[0] for r in rows]
    aabb = struct.unpack_from("<8f", d, D + nav + 128)
    it = item(struct.unpack_from("<Q", d, D + nav + 200)[0])[1]
    tr = item(struct.unpack_from("<Q", d, D + it + 24)[0])[1]
    im = item(struct.unpack_from("<Q", d, D + tr + 24)[0])[1]
    rel, cnt = struct.unpack_from("<qI", d, D + im + 32)
    dom = struct.unpack_from("<8f", d, D + im + 48)
    n_cge, _ = struct.unpack_from("<QI", d, D + cg + 56)
    cge = []
    if n_cge:
        _, off, c = item(n_cge)
        cge = [d[D + off + 16 * i:D + off + 16 * i + 16] for i in range(c)]
    return {
        "faces": arr(nav + 24, "<iihh"), "edges": arr(nav + 40, "<iiiiiBBh"), "vertices": [v[:3] if v[3] == 1.0 else v for v in arr(nav + 56, "<4f")],
        "face_data": one(arr(nav + 88, "<i")), "edge_data": one(arr(nav + 104, "<i")), "aabb": (aabb[0:3], aabb[4:7]),
        "erosion": struct.unpack_from("<f", d, D + nav + 160)[0],
        "cg_pos": [v if str(v[3]) != "0.0" else v[:3] for v in arr(cg + 24, "<4f")], "cg_nodes": arr(cg + 40, "<ii"), "cg_edges": cge, "f2n": one(arr(cg + 104, "<i")),
        "domain": (dom[0:3], dom[4:7]), "codec": [struct.unpack_from("<3BBH", d, D + im + 32 + rel + 6 * i) for i in range(cnt)],
        "extra": d[struct.unpack_from("<I", d, 0x14)[0]:][:struct.unpack_from("<I", d, 0x20)[0]],
    }

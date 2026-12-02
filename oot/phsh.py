r"""A piece's collision mesh, read from the game's own file (`Phive/Shape/Dcc/<name>.Nin_Ounce_NVN2.bphsh.zs`), and changed IN PLACE.

Worked out 2026-11-16 from the files themselves (a design decision: the format cracked, for a proper cut, not a workaround). Each file carries its own
Havok type table (TAG0 > TYPE: TST1 type names, TNA1 types and template arguments, FST1 field names, TBDY sizes and field offsets), so the layout
below is the file's own word, not a guess (experiments/phsh_types_1116.py prints it). Havok SDK 2025.02 (SDKV "20250200").

THE FILE ("Phive" header, oot/climb.py reads its material table):
  +0x0C u32 the header's size (0x30: the Havok tag file starts there)      +0x10 u32 material table      +0x14 u32 layer table      +0x18 u32 end
  TAG0 { SDKV, DATA, TYPE {...}, INDX { ITEM } }: section = u32 BE (flags << 30 | size, the 8-byte head included), 4 letters.
  ITEM: 12 bytes each, LE: u32 type index | kind << 28 (1 the object, 2 an array), u32 offset in DATA, u32 count.

DATA + 0: hknpMeshShape (160 bytes). An hkRelArrayView<T, int> is {i32 offset FROM ITS OWN ADDRESS, i32 count}.
  +0x18 u8 type (7 = mesh)   +0x1C u8 numShapeKeyBits   +0x40 bitScale16 (512, 512, 512)   +0x50 bitScale16Inv (1/512)
  +0x60 shapeTagTable: {u32 first primitive key, u16 tag}: the material of every key from there on (a key = primitive * 2 + which triangle;
        with more sections, the section number above those bits); the last entry is the end (tag 0xFFFF)
  +0x68 topLevelTree (hkcdSimdTree: 128-byte nodes of four float boxes; which section is where)
  +0x88 geometrySections: 64 bytes each:
        +0x00 sectionBvh: 28-byte nodes: six u32 = four boxes' lx hx ly hy lz hz as bytes (a box with lx > hx is unused), then 4 bytes of data.
              A node is a LEAF when data[2] > data[3]: its data are primitive numbers; else they are node numbers.
              A box byte b is (b + bitOffset) * bitScale8Inv metres.
        +0x08 primitives: 4 bytes each, the vertex numbers a b c d. c == d is a triangle; else two triangles, (a b c) and (a c d).
        +0x10 vertexBuffer: u16 x y z each. A position is (sectionOffset + v) * bitScale16Inv metres: steps of 1/512 m (about 2 mm).
        +0x18 interiorPrimitiveBitField (2 bits a primitive)
        +0x20 sectionOffset i32[3]      +0x2C bitScale8Inv f32[3]      +0x38 bitOffset i16[3]
  At most 256 vertices and 256 primitives a section (their numbers are bytes); a bigger mesh has more sections.

FULL-PRECISION SECTIONS (read from the files 2026-11-20; oot/phive.py reads the ground's .bphsc the same way): a section whose sectionOffset
is 0x7FFFFFFF three times holds its points as f32 x, y, z (12 bytes each) in metres from the shape, not u16; the vertexBuffer's count is still
bytes (16 points: 192). Its primitives, 8-bit tree, bitScale8Inv and bitOffset are as any section's. 122 sections in 15 of the 5,877 files
(the outer boundary air walls of Death Mountain Trail, Desert Colossus, Ganon's Castle, Gerudo Valley and Zora's River, Hyrule Field's inner
air walls, and big ground of Hyrule Castle Town, Gerudo Valley, Hyrule Field's far edge, Ganon's Castle): each spans 129 to 297 m, more than
the 128 m 16-bit points hold; every one of their points lies inside its section's own box and inside the shape's top tree box, and their
primitives name points up to n - 1, no further. No section has the mark on only one or two axes. Until 2026-11-20 this module read them as 16-bit
points 4,194 km out (0x7FFFFFFF / 512): oot/collision.py and oot/cut.py saw those pieces' walls and floors there.

CHANGING IT IN PLACE (no byte moves, so every offset, tree and table stays as it is):
  - MOVE a vertex: write its three u16 again (a full-precision section: its three f32). Kept inside the section's own box, the trees above
    stay true.
  - REMOVE a primitive: make its four vertex numbers the same one (a triangle of no size: nothing to hit).
Checked against the files only: every one of the game's collision meshes reads with these rules and lies in its own top box, and moving
every point of every file to where it already is gives each file back byte for byte (tests/test_phsh.py). NOT seen in the game: that the
game accepts a changed file.

WRITING A WHOLE FILE (new faces, any count): oot/phshwrite.py, with the rest of the layout (array order and padding, key bits, the tag
table, the 8-bit steps' rule, the top tree) and how each was proved against all 5,877 files."""
import struct

import numpy as np

SHAPE = 0x00
SECTION = 64
NODE = 28
FULL = 0x7FFFFFFF      # (a section's offset, three times: its points are f32: FULL-PRECISION SECTIONS)


class PhshError(ValueError):
    pass


def _tag(b):
    """(the DATA section's offset, its end) of a .bphsh file's Havok tag file"""
    if b[:5] != b"Phive": raise PhshError("not a Phive file")
    o = struct.unpack_from("<I", b, 0x0C)[0]
    if b[o + 4:o + 8] != b"TAG0": raise PhshError("no Havok tag file")
    end = o + (struct.unpack_from(">I", b, o)[0] & 0x3fffffff)
    o += 8
    while o < end:
        size = struct.unpack_from(">I", b, o)[0] & 0x3fffffff
        if size < 8: break
        if b[o + 4:o + 8] == b"DATA": return o + 8, o + size
        o += size
    raise PhshError("no DATA section")


def _view(b, at):
    off, n = struct.unpack_from("<ii", b, at)
    return at + off, n


class Mesh:
    """the sections of one collision mesh: for each, where its vertices and primitives lie in the file, and their values"""

    def __init__(self, data):
        self.b = bytearray(data)
        b = self.b
        self.data, self.data_end = _tag(b)
        s = self.data + SHAPE
        if b[s + 0x18] != 7: raise PhshError(f"shape type {b[s + 0x18]}, not a mesh")
        self.key_bits = b[s + 0x1C]
        self.inv = np.array(struct.unpack_from("<3f", b, s + 0x50), dtype=np.float64)
        at, n = _view(b, s + 0x88)
        self.sections = []
        for i in range(n):
            g = at + i * SECTION
            bvh, nb = _view(b, g + 0x00)
            pr, np_ = _view(b, g + 0x08)
            vb, nvb = _view(b, g + 0x10)
            off = np.array(struct.unpack_from("<3i", b, g + 0x20), dtype=np.int64)
            full = bool((off == FULL).all())      # (FULL-PRECISION SECTIONS: f32 points, 12 bytes each)
            self.sections.append({"at": g, "bvh": bvh, "nodes": nb, "prims": pr, "count": np_, "verts": vb, "nverts": nvb // (12 if full else 6),
                                  "full": full, "offset": off,
                                  "scale8": np.array(struct.unpack_from("<3f", b, g + 0x2C), dtype=np.float64),
                                  "off8": np.array(struct.unpack_from("<3h", b, g + 0x38), dtype=np.int64)})

    # ---------------------------------------------------------------------------------------------------------------- reading
    def raw(self, k):
        """section k's vertices as they are stored: (n, 3) u16 (as int64), or f32 (as float64) in a full-precision section"""
        s = self.sections[k]
        if s["full"]: return np.frombuffer(self.b, "<f4", s["nverts"] * 3, s["verts"]).reshape(-1, 3).astype(np.float64)
        return np.frombuffer(self.b, "<u2", s["nverts"] * 3, s["verts"]).reshape(-1, 3).astype(np.int64)

    def vertices(self, k):
        """section k's vertices in metres, the piece's own frame: (n, 3)"""
        if self.sections[k]["full"]: return self.raw(k)
        return (self.raw(k) + self.sections[k]["offset"]) * self.inv

    def prims(self, k):
        """section k's primitives: (n, 4) vertex numbers"""
        s = self.sections[k]
        return np.frombuffer(bytes(self.b[s["prims"]:s["prims"] + s["count"] * 4]), dtype=np.uint8).reshape(-1, 4).astype(np.int64)

    def box(self, k):
        """section k's own box in metres (lo, hi): what its 8-bit tree can hold"""
        s = self.sections[k]
        return s["off8"] * s["scale8"], (s["off8"] + 255) * s["scale8"]

    def leaves(self, k):
        """section k's tree walked from its root: [(primitive number, box lo bytes, box hi bytes)] of every leaf entry"""
        s, b, out, todo, seen = self.sections[k], self.b, [], [0], set()
        while todo:
            i = todo.pop()
            if i in seen or i >= s["nodes"]: raise PhshError("the section's tree loops or leaves its nodes")
            seen.add(i)
            n = b[s["bvh"] + i * NODE:s["bvh"] + i * NODE + NODE]
            leaf = n[26] > n[27]
            for c in range(4):
                lo, hi = (n[c], n[8 + c], n[16 + c]), (n[4 + c], n[12 + c], n[20 + c])
                if lo[0] > hi[0]: continue
                if leaf: out.append((n[24 + c], lo, hi))
                else: todo.append(n[24 + c])
        return out

    def triangles(self):
        """every triangle of the mesh in metres: (n, 3, 3), with (section, primitive, which) for each"""
        tris, who = [], []
        for k in range(len(self.sections)):
            v, p = self.vertices(k), self.prims(k)
            for i, (a, b_, c, d) in enumerate(p):
                if a == b_ or b_ == c or a == c: continue      # (no size: removed)
                tris.append(v[[a, b_, c]]); who.append((k, i, 0))
                if c != d and a != d: tris.append(v[[a, c, d]]); who.append((k, i, 1))
        return (np.array(tris) if tris else np.zeros((0, 3, 3))), who

    # --------------------------------------------------------------------------------------------------------------- changing
    def move(self, k, index, pos):
        """put section k's vertex `index` at `pos` (metres), kept inside the section's own box and the 16-bit range (a full-precision
        section: written as f32, inside its box). `index` may be an array of n numbers with `pos` (n, 3). → where it went"""
        s = self.sections[k]
        lo, hi = self.box(k)
        idx = np.asarray(index, dtype=np.int64).reshape(-1)
        if idx.size and (idx.min() < 0 or idx.max() >= s["nverts"]): raise PhshError(f"vertex {int(idx.max())} or {int(idx.min())}: section {k} has {s['nverts']}")
        p = np.minimum(np.maximum(np.asarray(pos, dtype=np.float64).reshape(-1, 3), lo), hi)
        if s["full"]:
            f = p.astype(np.float32)      # (f32 nearest: kept inside the box, so a point at its edge never rounds out of it)
            f = np.where(f > hi, np.nextafter(f, np.float32(-np.inf)), f)
            f = np.where(f < lo, np.nextafter(f, np.float32(np.inf)), f)
            vals, width, went = f.astype("<f4"), 12, f.astype(np.float64)
        else:
            raw = np.clip(np.rint(p / self.inv - s["offset"]), 0, 65535).astype(np.int64)
            vals, width, went = raw.astype("<u2"), 6, (raw + s["offset"]) * self.inv
        out = np.frombuffer(self.b, np.uint8)
        out[(s["verts"] + idx * width)[:, None] + np.arange(width)] = vals.view(np.uint8).reshape(-1, width)
        del out      # (the bytearray stays free to change size)
        return went[0] if np.ndim(index) == 0 else went

    def remove(self, k, prim):
        """take section k's primitive away: its four corners become one vertex, a triangle of no size"""
        s = self.sections[k]
        if not 0 <= prim < s["count"]: raise PhshError(f"primitive {prim}: section {k} has {s['count']}")
        a = self.b[s["prims"] + prim * 4]
        self.b[s["prims"] + prim * 4:s["prims"] + prim * 4 + 4] = bytes([a, a, a, a])

    def bytes(self):
        return bytes(self.b)


def read(data):
    return Mesh(data)

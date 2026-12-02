r"""A model file (.bfres) written again with more corners and more triangles than it had: what the true cut needs (oot/cut.py, oot/clip.py;
2026-11-16).

WHERE A MODEL KEEPS ITS CORNERS AND TRIANGLES (Switch BFRES v10; found from the files, the field names after BfresLibrary; oot/bfres.py has the rest):
  FRES +0x18 u32 the relocation table's place (_RLT), +0x1C u32 the file's size, +0xB0 -> {u32, u32 the data block's size, u64 its place}
  The DATA BLOCK holds every index list, then every vertex buffer, each at an offset FROM THE BLOCK'S START:
    mesh (0x38, one per level of detail): +0x00 -> its sub-meshes {u32 first index's byte, u32 index count} (15 to 32 a mesh: ranges of the index list
          the game culls one by one; a model's own box per range is kept elsewhere and is not changed here: a triangle's pieces stay in its range),
          +0x18 -> {u32 the index list's size in bytes}, +0x20 u32 the list's offset, +0x28 u32 format (0 u8, 1 u16, 2 u32), +0x2C u32 index count,
          +0x30 u32 first vertex, +0x34 u16 sub-mesh count
    FVTX: +0x30 -> its buffers' sizes (0x10 each: u32 size), +0x38 -> their strides, +0x48 u32 its first buffer's offset, +0x4D u8 buffers,
          +0x50 u32 vertex count. Its buffers follow one another, each on a multiple of 8.
    Seen in the game's files: every index list starts on a multiple of 0x100, the vertex buffers come after all the lists, and the block's size is a
    multiple of 0x1000; `plan` works the rule out again from each file and `same` proves it by writing the file again unchanged, byte for byte.
  After the block: a 0x120-byte memory pool record, then _RLT: {"_RLT", u32 its own place, u32 section count, u32 0}, sections of 0x18 {u64, u32 place,
  u32 size, u32 first entry, u32 entries}, entries of 8 {u32 place, u16 structures, u8 pointers each, u8 padding each}: where every pointer of the file
  is. The index lists are section 1, the vertex buffers section 2, what follows the block sections 3 on.

WRITING IT AGAIN (`rebuild`): the block is laid out afresh with the new lists and buffers by the same rule; the offsets, sizes and counts above are
written; everything after the block moves, so every pointer the table lists that points there, the table's own entries and sections there, the table's
place and the file's size move with it. Nothing before the block changes place.
Checked on the files: `same(d)` on every solid kit model (tests/test_bfresgrow.py). SEEN IN THE GAME: not yet (a grown model)."""
import struct

IDX = {0: ("B", 1), 1: ("H", 2), 2: ("I", 4)}


class GrowError(ValueError):
    pass


def _low(n, cap):
    return cap if n == 0 else min(cap, n & -n)


def plan(d):
    """how the file's data block is laid out: {data_at, size, pool, rlt, chunks: [{kind, off, size, ...}] in the block's order}"""
    if d[:4] != b"FRES": raise GrowError("not a BFRES")
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    bi = q(0xB0)
    _u, bsize, data_at = struct.unpack_from("<IIQ", d, bi)
    mdl = q(0x28)
    if d[mdl:mdl + 4] != b"FMDL": raise GrowError("no model")
    vbs, shps = q(mdl + 0x20), q(mdl + 0x28)
    n_vb, n_shp, _ = struct.unpack_from("<HHH", d, mdl + 0x68)
    chunks = []
    for i in range(n_vb):
        v = vbs + i * 0x58
        sizes_at, strides_at = q(v + 0x30), q(v + 0x38)
        off, nb, count = struct.unpack_from("<I", d, v + 0x48)[0], d[v + 0x4D], struct.unpack_from("<I", d, v + 0x50)[0]
        bufs, at = [], off
        for b in range(nb):
            size = struct.unpack_from("<I", d, sizes_at + b * 0x10)[0]
            stride = struct.unpack_from("<I", d, strides_at + b * 0x10)[0]
            bufs.append({"off": at, "size": size, "stride": stride})
            at += size + (-size % 8)
        end = bufs[-1]["off"] + bufs[-1]["size"] if bufs else off
        chunks.append({"kind": "vb", "vb": i, "at": v, "off": off, "size": end - off, "count": count, "sizes_at": sizes_at, "bufs": bufs})
    for s in range(n_shp):
        so = shps + s * 0x60
        meshes = q(so + 0x18)
        for li in range(d[so + 0x5B]):
            m = meshes + li * 0x38
            sub_at, bsz_at = q(m), q(m + 0x18)
            ioff, prim, ifmt, icount, first, nsub = struct.unpack_from("<IIIIIH", d, m + 0x20)
            if ifmt not in IDX: raise GrowError(f"index format {ifmt}")
            size = struct.unpack_from("<I", d, bsz_at)[0]
            subs = [struct.unpack_from("<II", d, sub_at + k * 8) for k in range(nsub)]
            chunks.append({"kind": "idx", "shape": s, "lod": li, "at": m, "off": ioff, "size": size, "fmt": ifmt, "count": icount, "first": first, "prim": prim,
                           "bsz_at": bsz_at, "sub_at": sub_at, "subs": subs, "vb": struct.unpack_from("<H", d, so + 0x56)[0]})
    chunks.sort(key=lambda c: c["off"])
    for a, b in zip(chunks, chunks[1:]):
        if a["off"] + a["size"] > b["off"]: raise GrowError("two buffers overlap")
    if chunks and chunks[-1]["off"] + chunks[-1]["size"] > bsize: raise GrowError("a buffer ends past the data block")
    return {"data_at": data_at, "size": bsize, "info": bi, "pool": data_at + bsize, "rlt": struct.unpack_from("<I", d, 0x18)[0], "chunks": chunks}


def _layout(chunks, sizes):
    """the offset of each chunk laid out afresh (index lists on 0x100, a vertex buffer set on 0x100, as the game's files), and the block's size"""
    out, cur = [], 0
    for c, size in zip(chunks, sizes):
        a = _low(c["off"], 0x100) if c["off"] else 0x100
        cur = (cur + a - 1) // a * a
        out.append(cur)
        cur += size
    return out, (cur + 0xFFF) // 0x1000 * 0x1000


def rebuild(d, vb=None, idx=None):
    """the file with new vertex buffers and index lists. vb: {vertex buffer number: (vertex count, [bytes of each of its buffers])};
    idx: {(shape, level of detail): (index bytes, index count, [(first byte, count)] sub-meshes[, the list's new format (2: 32-bit)])}. What is not named
    stays as it is."""
    vb, idx = vb or {}, idx or {}
    p = plan(d)
    data_at, pool0 = p["data_at"], p["pool"]
    out = bytearray(d[:data_at])
    parts, sizes = [], []
    for c in p["chunks"]:
        if c["kind"] == "vb":
            if c["vb"] in vb:
                count, bufs = vb[c["vb"]]
                if len(bufs) != len(c["bufs"]): raise GrowError("a vertex buffer set of another size")
            else:
                count, bufs = c["count"], [bytes(d[data_at + b["off"]:data_at + b["off"] + b["size"]]) for b in c["bufs"]]
            blob, rel = bytearray(), []
            for b in bufs:
                blob += b"\0" * (-len(blob) % 8)
                rel.append(len(blob))
                blob += b
            parts.append((c, count, bufs, rel, bytes(blob)))
        else:
            fmt = None
            if (c["shape"], c["lod"]) in idx:
                data, count, subs, *more = idx[(c["shape"], c["lod"])]
                fmt = more[0] if more else None      # (a list now in another number format: 32-bit, for more corners than 16 bits name)
            else: data, count, subs = bytes(d[data_at + c["off"]:data_at + c["off"] + c["size"]]), c["count"], c["subs"]
            if len(subs) != len(c["subs"]): raise GrowError("another number of sub-meshes")
            parts.append((c, count, subs, fmt, bytes(data)))
        sizes.append(len(parts[-1][4]))
    offs, bsize = _layout(p["chunks"], sizes)
    block = bytearray(bsize)
    for (c, count, extra, rel, blob), off in zip(parts, offs):
        block[off:off + len(blob)] = blob
        if c["kind"] == "vb":
            struct.pack_into("<I", out, c["at"] + 0x48, off)
            struct.pack_into("<I", out, c["at"] + 0x50, count)
            for k, b in enumerate(extra): struct.pack_into("<I", out, c["sizes_at"] + k * 0x10, len(b))
        else:
            struct.pack_into("<I", out, c["at"] + 0x20, off)
            if rel is not None: struct.pack_into("<I", out, c["at"] + 0x28, rel)
            struct.pack_into("<I", out, c["at"] + 0x2C, count)
            struct.pack_into("<I", out, c["bsz_at"], len(blob))
            for k, (so, sc) in enumerate(extra): struct.pack_into("<II", out, c["sub_at"] + k * 8, so, sc)
    struct.pack_into("<I", out, p["info"] + 4, bsize)
    delta = (data_at + bsize) - pool0
    tail = bytearray(d[pool0:])
    out += block + tail
    if delta:
        v_old = min((c["off"] for c in p["chunks"] if c["kind"] == "vb"), default=None)
        v_new = min((o for (c, *_r), o in zip(parts, offs) if c["kind"] == "vb"), default=None)
        rlt = p["rlt"] + delta
        if out[rlt:rlt + 4] != b"_RLT": raise GrowError("the relocation table is not where the file says")
        struct.pack_into("<I", out, 0x18, rlt)
        struct.pack_into("<I", out, 0x1C, len(out))
        struct.pack_into("<I", out, rlt + 4, rlt)
        nsec = struct.unpack_from("<I", out, rlt + 8)[0]
        entries_at, n_entries = rlt + 0x10 + nsec * 0x18, 0
        for k in range(nsec):
            o = rlt + 0x10 + k * 0x18
            _ptr, pos, size, first, cnt = struct.unpack_from("<QIIII", out, o)
            n_entries = max(n_entries, first + cnt)
            if pos >= pool0: struct.pack_into("<I", out, o + 8, pos + delta)
            elif pos == data_at and v_old is not None and v_new is not None:      # (the index lists: up to the vertex buffers)
                struct.pack_into("<I", out, o + 12, v_new)
            elif v_old is not None and pos == data_at + v_old:                     # (the vertex buffers: up to the block's end)
                struct.pack_into("<II", out, o + 8, data_at + v_new, bsize - v_new)
        for k in range(n_entries):
            o = entries_at + k * 8
            pos, structs, ptrs, pad = struct.unpack_from("<IHBB", out, o)
            if pos >= pool0:
                pos += delta
                struct.pack_into("<I", out, o, pos)
            for _s in range(structs):
                for j in range(ptrs):
                    at = pos + j * 8
                    v = struct.unpack_from("<Q", out, at)[0]
                    if v >= pool0: struct.pack_into("<Q", out, at, v + delta)
                pos += (ptrs + pad) * 8
    else:
        struct.pack_into("<I", out, 0x1C, len(out))
    return bytes(out)


def same(d):
    """does this reading lay the file out exactly as it is (the file written again unchanged, byte for byte)? The guard before any grown write."""
    try: return rebuild(d) == bytes(d)
    except (GrowError, struct.error, IndexError): return False

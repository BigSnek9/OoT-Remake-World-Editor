r"""MetaData calculator and flag appender for GameData/GameDataList.Product.110.byml.zs (2026-11-13).

INTERFACE (for the build's op)
------------------------------
    import gamedata_meta as gm
    root = gm.load(game)                       # the unmodified table: {"Data": {type: [rows]}, "MetaData": {...}} (oot.byml objects)
    gm.compute(root)                           # -> {"SaveDataOffsetPos": [4], "SaveDataSize": [4], "AllDataSaveSize": int, "AllDataSaveOffset": int}
    gm.check(root)                             # True when compute(root) equals root["MetaData"] (the unmodified table must pass)
    gm.murmur3_32(name)                        # a flag name's hash (seed 0)
    gm.add_bool(root, name, default=False, reset=8, save_file=0)    # appends a Bool row (the game's own list is NOT sorted: append), returns its hash
    gm.add_bool64(root, hash64, reset=24, save_file=0)              # inserts a Bool64bitKey row, keeping the list sorted ascending (unsigned)
    gm.recompute(root)                         # writes compute(root) into root["MetaData"]   (call after the adds; add_* do not)
    gm.write(root, game_path_out)              # byml + zstd with the game's dictionary -> the file to ship as mods\<mod>\romfs\GameData\GameDataList.Product.110.byml.zs
    gm.size_entry(game)                        # the size table's row for the file and the headroom the shipped size table gives it

The Revision (GameDataList.Product.110.revision.txt, 2982123) is NOT changed: a higher one makes the vanilla game refuse the save.

THE FORMULA (every number reproduced from the unmodified table: 95,704 / 703,884 / 842,876 / 106,216; files 1, 2, 3: 672, 44,660, 42,356, 320)
------------------------------------------------------------------------------------------------------------------------------------------
A save file is: a 0x20 header, then a pair area, then a heap.
  pair area  = 33 type sentinels (hash 0, value = type number) + ONE pair (u32 hash, u32 value or heap offset) for every row of the file
               (SaveFileIndex = the file's number) of every type except Bool64bitKey, BoolExp and Struct, + ONE pair for the Bool64bitKey list
               (hash 0xa3db7114, value = the heap offset of the list: its entries are the SET placement flags, 8 bytes each, no count word)
  SaveDataOffsetPos[f] = 0x20 + 8 * (33 + 1 + rows of file f)            (the heap starts here)
  SaveDataSize[f]      = SaveDataOffsetPos[f] + heap(f) + (8 * every Bool64bitKey row, file 0 only)        (the worst case: the real file is shorter)
  heap(f) = the sum over the file's heap rows of:
      Binary              4 + DefaultValue                  (DefaultValue = the byte size)
      BinaryArray         8 + ArraySize * (4 + DefaultValue)
      BoolArray           4 + roundup4(ceil(TotalSize / 8))      (bit-packed)
      Enum/Float/Int/UInt/Bool/Array of u32 or f32 types: IntArray, UIntArray, FloatArray, EnumArray   4 + 4 * TotalSize
      Int64Array, UInt64Array  4 + 8 * TotalSize;   String64Array 4 + 64 * TotalSize;   WString16Array 4 + 32 * TotalSize
      Int64, UInt64 8;  Vector3 12;  String32 32;  String64 64;  String16 16;  WString16 32 (only matter for rows of file f)
    (Bool, Int, UInt, Float, Enum take no heap: their value is in the pair.)
  AllDataSaveOffset = 0x20 + 8 * (33 + 1 + rows of ALL files incl. SaveFileIndex -1)
  AllDataSaveSize   = AllDataSaveOffset + heap of ALL rows (every SaveFileIndex incl. -1) + 8 * Bool64bitKey rows
So adding K Bool rows (file 0) changes SaveDataOffsetPos[0], SaveDataSize[0], AllDataSaveOffset and AllDataSaveSize by +8K each; adding K
Bool64bitKey rows changes SaveDataSize[0] and AllDataSaveSize by +8K and nothing else.

Run `python -X utf8 -I experiments\\gamedata_meta.py` (the Hookshot Builder python 3.14) for the self-check, the size-table headroom, and the
named flags per reset value.
"""
import os, struct, sys

from . import byml

GAMEDATA = "GameData/GameDataList.Product.110.byml.zs"
NO_PAIR = ("Bool64bitKey", "BoolExp", "Struct")
SENTINELS = 33
HEADER = 0x20
KEYS_PAIR = 1


def murmur3_32(name, seed=0):
    data = name.encode("utf-8") if isinstance(name, str) else bytes(name)
    c1, c2, M = 0xcc9e2d51, 0x1b873593, 0xffffffff
    h = seed & M
    n = len(data) // 4
    for i in range(n):
        k = struct.unpack_from("<I", data, i * 4)[0]
        k = (k * c1) & M; k = ((k << 15) | (k >> 17)) & M; k = (k * c2) & M
        h ^= k; h = ((h << 13) | (h >> 19)) & M; h = (h * 5 + 0xe6546b64) & M
    tail = data[n * 4:]
    k = 0
    for i in range(len(tail) - 1, -1, -1): k = (k << 8) | tail[i]
    if tail:
        k = (k * c1) & M; k = ((k << 15) | (k >> 17)) & M; k = (k * c2) & M; h ^= k
    h ^= len(data)
    h ^= h >> 16; h = (h * 0x85ebca6b) & M; h ^= h >> 13; h = (h * 0xc2b2ae35) & M; h ^= h >> 16
    return h


def load(game):
    return byml.read(game.read(GAMEDATA)[0])[1]


def heap_bytes(t, r):
    T = int(r["TotalSize"]) if "TotalSize" in r else 1
    if t == "Binary": return 4 + int(r["DefaultValue"])
    if t == "BinaryArray": return 8 + int(r["ArraySize"]) * (4 + int(r["DefaultValue"]))
    if t == "BoolArray": return 4 + (((T + 7) // 8 + 3) // 4) * 4
    el = {"EnumArray": 4, "FloatArray": 4, "IntArray": 4, "UIntArray": 4, "Int64Array": 8, "UInt64Array": 8, "String64Array": 64, "WString16Array": 32}
    if t in el: return 4 + el[t] * T
    return {"Int64": 8, "UInt64": 8, "Vector3": 12, "String32": 32, "String64": 64, "String16": 16, "WString16": 32}.get(t, 0)


def compute(root):
    data = root["Data"]
    rows, heap = {}, {}
    n_all, heap_all = 0, 0
    for t, lst in data.items():
        if t in NO_PAIR: continue
        for r in lst:
            f = int(r.get("SaveFileIndex", -1))
            h = heap_bytes(t, r)
            n_all += 1; heap_all += h
            if f >= 0:
                rows[f] = rows.get(f, 0) + 1; heap[f] = heap.get(f, 0) + h
    n_keys = len(data.get("Bool64bitKey", []))
    off = [HEADER + 8 * (SENTINELS + KEYS_PAIR + rows.get(f, 0)) for f in range(4)]
    size = [off[f] + heap.get(f, 0) + (8 * n_keys if f == 0 else 0) for f in range(4)]
    all_off = HEADER + 8 * (SENTINELS + KEYS_PAIR + n_all)
    return {"SaveDataOffsetPos": off, "SaveDataSize": size, "AllDataSaveOffset": all_off, "AllDataSaveSize": all_off + heap_all + 8 * n_keys}


def check(root):
    got, md = compute(root), root["MetaData"]
    return (got["SaveDataOffsetPos"] == [int(v) for v in md["SaveDataOffsetPos"]] and got["SaveDataSize"] == [int(v) for v in md["SaveDataSize"]]
            and got["AllDataSaveOffset"] == int(md["AllDataSaveOffset"]) and got["AllDataSaveSize"] == int(md["AllDataSaveSize"]))


def recompute(root):
    got, md = compute(root), root["MetaData"]
    for k in ("SaveDataOffsetPos", "SaveDataSize"):
        old = md[k]
        for i, v in enumerate(got[k]): old[i] = type(old[i])(v) if not isinstance(old[i], int) or type(old[i]) is not int else v
    for k in ("AllDataSaveOffset", "AllDataSaveSize"):
        md[k] = type(md[k])(got[k]) if type(md[k]) is not int else got[k]
    return got


def add_bool(root, name, default=False, reset=8, save_file=0):
    h = murmur3_32(name)
    lst = root["Data"]["Bool"]
    if any(int(r["Hash"]) == h for r in lst): raise ValueError("flag %s (0x%x) is already in the table" % (name, h))
    proto = lst[0]
    row = type(proto)() if hasattr(proto, "keys") else {}
    for k in proto.keys(): row[k] = proto[k]
    row["DefaultValue"] = bool(default); row["Hash"] = type(proto["Hash"])(h) if not isinstance(proto["Hash"], int) or type(proto["Hash"]) is not int else h
    row["ResetTypeValue"] = type(proto["ResetTypeValue"])(reset) if type(proto["ResetTypeValue"]) is not int else reset
    row["SaveFileIndex"] = type(proto["SaveFileIndex"])(save_file) if type(proto["SaveFileIndex"]) is not int else save_file
    lst.append(row)
    return h


def add_bool64(root, hash64, reset=24, save_file=0):
    lst = root["Data"]["Bool64bitKey"]
    hv = int(hash64)
    keys = [int(r["Hash"]) for r in lst]
    if hv in keys: raise ValueError("0x%x is already in Bool64bitKey" % hv)
    proto = lst[0]
    row = type(proto)() if hasattr(proto, "keys") else {}
    for k in proto.keys():
        if k != "ExtraByte": row[k] = proto[k]
    row["Hash"] = type(proto["Hash"])(hv) if type(proto["Hash"]) is not int else hv
    row["ResetTypeValue"] = type(proto["ResetTypeValue"])(reset) if type(proto["ResetTypeValue"]) is not int else reset
    row["SaveFileIndex"] = type(proto["SaveFileIndex"])(save_file) if type(proto["SaveFileIndex"]) is not int else save_file
    import bisect
    i = bisect.bisect_left(keys, hv)
    lst.insert(i, row)
    return i


def write(root, game, out_path):
    """byml-encode `root` and zstd it with the game's dictionary (the original's); returns the number of bytes written"""
    orig = game.read(GAMEDATA)[0]
    raw = byml.write(root, version=int.from_bytes(orig[2:4], "big" if orig[:2] == b"BY" else "little"), big_endian=orig[:2] == b"BY")   # (this file is big-endian)
    blob = game.compress(raw, game.read(GAMEDATA)[1])
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    open(out_path, "wb").write(blob)
    return len(blob)


def size_entry(game):
    """{"vanilla_table": the game's own size table value for the file, "now_table": the value in mods\\zz_SizeTable's table (all enabled mods),
    "plain": the unmodified file's decompressed size, "headroom": vanilla_table - plain}"""
    mods = os.path.join(os.path.dirname(game.romfs), "mods")
    sys.path.insert(0, os.path.join(mods, "zz_SizeTable"))
    import size_table as st
    rel = "System/Resource/ResourceSizeTable.Product.111.Nin_Ounce_NVN2.rsizetable.zs"
    van = st.Table(game.decompress(open(game.path(rel), "rb").read()))
    nowp = os.path.join(mods, "zz_SizeTable", "romfs", rel.replace("/", os.sep))
    now = st.Table(game.decompress(open(nowp, "rb").read())) if os.path.exists(nowp) else None
    name = GAMEDATA[:-3]                       # (the table lists the file without .zs)
    plain = len(game.read(GAMEDATA)[0])
    v = van.get(name)
    return {"name": name, "vanilla_table": v, "now_table": now.get(name) if now else None, "plain": plain, "headroom": (v - plain) if v is not None else None}


def flag_names(game, wanted):
    """{hash: name} for the Bool hashes that some logic module spells (identifier strings of the .ainb files, hashed)"""
    import re
    out = {}
    folder = os.path.join(game.romfs, "Logic")
    for fn in os.listdir(folder):
        if not fn.endswith(".ainb"): continue
        raw = open(os.path.join(folder, fn), "rb").read()
        for m in re.finditer(rb"[A-Za-z][A-Za-z0-9_.\-]{5,100}", raw):
            t = m.group(0).decode("ascii")
            h = murmur3_32(t)
            if h in wanted: out[h] = t
    return out


def main():
    import collections
    from oot.files import Game
    game = Game()
    root = load(game)
    got = compute(root)
    md = root["MetaData"]
    want = {"SaveDataOffsetPos": [int(v) for v in md["SaveDataOffsetPos"]], "SaveDataSize": [int(v) for v in md["SaveDataSize"]],
            "AllDataSaveOffset": int(md["AllDataSaveOffset"]), "AllDataSaveSize": int(md["AllDataSaveSize"])}
    print("computed:", got)
    print("table:   ", want)
    print("MATCH" if got == want else "MISMATCH")
    print("size table:", size_entry(game))
    from oot import evfl
    assert murmur3_32("Sequence_IsChildhood") == evfl.murmur3("Sequence_IsChildhood")
    print("\nnamed Bool flags by ResetTypeValue (names = identifier strings of the logic modules whose murmur3 is a Bool of the table):")
    names = flag_names(game, {int(r["Hash"]) for r in root["Data"]["Bool"]})
    by = collections.defaultdict(list)
    for r in root["Data"]["Bool"]:
        by[int(r["ResetTypeValue"])].append(int(r["Hash"]))
    for rv in sorted(by):
        named = sorted(names[h] for h in by[rv] if h in names)
        print("  reset %-4d %5d flags, %4d named: %s" % (rv, len(by[rv]), len(named), named[:8]))


if __name__ == "__main__":
    main()

r"""The game's resource size table, for every enabled mod at once.

The game gives each file the size its table (romfs\System\Resource\ResourceSizeTable.*.rsizetable.zs) lists, and
crashes on a bigger one. A mod that makes a file bigger needs the table raised, but only one copy of the table can win,
so mods must not ship their own. This writes the one copy, into this folder (zz_ sorts last: it wins), from:

  - the game's own table, untouched in romfs, and
  - every enabled mod's files (mods\<name>\romfs\...; folders starting with "-" or "_" are off): each entry raised by
    as much as the mod's file is bigger than the game's (decompressed), a new file given its size plus a margin.
    A NEW file the table does not list is left to the game, except a model (Model/...) and a file a mod names in its
    romfs\ZeldaMaker\size_hints.json ({new file: the game file it is a copy of}): each gets a row of its own (an unlisted
    model over about 1 MB does not load). The map editor's oot/sizerows.py did this after the run; now this does it too,
    so a mod shared with someone keeps its rows when they run this without the editor.
  - romfs\ZeldaMaker\size_extra.json ({file: bytes}): memory a file needs beyond its bytes, added to its entry on top of what
    it grew. A settings file's entry holds its bytes AND the objects the game makes from them: Game/BakeSceneLayerConfig
    entries are the file's size + 80 per Grid row + about 5,150 (all 80 game files, within 17 bytes), so a file given more
    rows needs more than its growth (the map editor's placed rooms, oot/roomlight.py: without it the game ran out on the
    first new row and crashed, 2026-11-24).
  - romfs\ZeldaMaker\size_inside.json ({file inside a pack: [the game file of its kind, bytes it is bigger]}): a NEW file inside a
    pack. Every file in the game's packs has a row of its own (all 274 in Pack/EnvPalette.pack), which no loose file gives, so
    each gets the row of the game file it is like plus what it is bigger (the map editor's Light Zones, oot/lightzone.py).

Run it after any mod changes (the volume mixer and the map editor run it themselves):
    python -I size_table.py
"""
import json
import os
import struct
import sys
import zlib
from compression import zstd

HERE = os.path.dirname(os.path.abspath(__file__))
MODS = os.path.dirname(HERE)
GAME = os.path.dirname(MODS)
ROMFS = os.environ.get("ZELDAMAKER_GAME_ROMFS") or os.path.join(GAME, "romfs")      # (a mods folder that is not in the game's folder, a test's own (game_run.py PRIVATE), names the game's romfs)
SELF = os.path.basename(HERE)
TABLE_DIR = os.path.join("System", "Resource")
HINTS = "ZeldaMaker/size_hints.json"
EXTRA = "ZeldaMaker/size_extra.json"
INSIDE = "ZeldaMaker/size_inside.json"
SIZE_TABLE_VERSION = 3      # (the map editor puts its own copy in a game's mods folder when this one is older: oot/runner.py ready_mods)
NEW_ROWS = ("Model/",)


def sarc(b):
    data_off = struct.unpack_from("<I", b, 0x0C)[0]
    n = struct.unpack_from("<H", b, 0x1A)[0]
    names_at = 0x20 + n * 16 + 8
    out = {}
    for i in range(n):
        _, attr, s, e = struct.unpack_from("<IIII", b, 0x20 + i * 16)
        no = (attr & 0xFFFF) * 4
        out[b[names_at + no: b.index(b"\0", names_at + no)].decode()] = b[data_off + s: data_off + e]
    return out


DICTS = None


def unpacked_size(path):
    """a file's size as the game holds it: decompressed when it is zstd"""
    global DICTS
    raw = open(path, "rb").read()
    if raw[:4] != b"\x28\xb5\x2f\xfd": return len(raw)
    fhd = raw[4]
    if fhd & 0x20 and fhd >> 6:   # (the frame's content size, when it says so)
        size = (1, 2, 4, 8)[fhd >> 6]
        pos = 5 + (0, 1, 2, 4)[fhd & 3]
        v = int.from_bytes(raw[pos: pos + size], "little")
        return v + 256 if size == 2 else v
    if DICTS is None:
        DICTS = {struct.unpack_from("<I", d, 4)[0]: zstd.ZstdDict(d) for d in
                 sarc(zstd.decompress(open(os.path.join(ROMFS, "Pack", "ZsDic.pack.zs"), "rb").read())).values()}
    size = (0, 1, 2, 4)[fhd & 3]
    pos = 5 + (0 if fhd & 0x20 else 1)
    did = int.from_bytes(raw[pos: pos + size], "little") if size else 0
    return len(zstd.decompress(raw, zstd_dict=DICTS[did]) if did else zstd.decompress(raw))


class Table:
    def __init__(self, b):
        if b[:6] != b"RESTBL": raise ValueError("not a resource size table")
        self.version, self.slen, ncrc, nname = struct.unpack_from("<IIII", b, 6)
        self.crc = {}
        for i in range(ncrc):
            c, v = struct.unpack_from("<II", b, 0x16 + i * 8)
            self.crc[c] = v
        at = 0x16 + ncrc * 8
        self.names = {}
        for i in range(nname):
            p = at + i * (self.slen + 4)
            self.names[b[p: p + self.slen].split(b"\0")[0].decode()] = struct.unpack_from("<I", b, p + self.slen)[0]

    def get(self, name):
        if name in self.names: return self.names[name]
        return self.crc.get(zlib.crc32(name.encode()))

    def set(self, name, value):
        if name in self.names: self.names[name] = value
        else: self.crc[zlib.crc32(name.encode())] = value

    def bytes(self):
        out = bytearray(b"RESTBL" + struct.pack("<IIII", self.version, self.slen, len(self.crc), len(self.names)))
        for c in sorted(self.crc): out += struct.pack("<II", c, self.crc[c])
        for n in sorted(self.names):
            out += n.encode().ljust(self.slen, b"\0") + struct.pack("<I", self.names[n])
        return bytes(out)


def round32(n):
    return (n + 31) & ~31


def main():
    srcs = [f for f in os.listdir(os.path.join(ROMFS, TABLE_DIR)) if f.endswith(".rsizetable.zs")]
    if len(srcs) != 1: sys.exit(f"expected one size table in romfs\\{TABLE_DIR}, found {srcs}")
    table_rel = os.path.join(TABLE_DIR, srcs[0])
    raw = open(os.path.join(ROMFS, table_rel), "rb").read()
    table = Table(zstd.decompress(raw))

    changed, seen = 0, {}
    for mod in sorted(os.listdir(MODS), key=str.lower):
        root = os.path.join(MODS, mod, "romfs")
        if mod == SELF or mod[:1] in "-_" or not os.path.isdir(root): continue
        for dirpath, _, files in os.walk(root):
            for f in files:
                rel = os.path.relpath(os.path.join(dirpath, f), root)
                if os.path.dirname(rel) == TABLE_DIR and f.endswith(".rsizetable.zs"):
                    print(f"note: {mod} has its own size table, which this one replaces")
                    continue
                seen[rel.lower()] = (mod, rel)   # (two mods with one file: the later one, as the game picks)
    hints, extra, inside = {}, {}, {}
    for mod in sorted({m for m, _ in seen.values()}):
        for name, into in ((HINTS, hints), (EXTRA, extra), (INSIDE, inside)):
            try:
                with open(os.path.join(MODS, mod, "romfs", *name.split("/")), encoding="utf-8") as f: h = json.load(f)
                if isinstance(h, dict): into[mod] = h
            except (OSError, ValueError):
                pass
    added = 0
    for mod, rel in seen.values():
        key = rel.replace(os.sep, "/")
        if key.endswith(".zs"): key = key[:-3]
        old = table.get(key)
        size = unpacked_size(os.path.join(MODS, mod, "romfs", rel))
        more = extra.get(mod, {}).get(key)
        more = int(more) if isinstance(more, (int, float)) and more > 0 else 0
        base = os.path.join(ROMFS, rel)
        if old is None:
            like = hints.get(mod, {}).get(key)
            if not key.startswith(NEW_ROWS) and not isinstance(like, str): continue   # (a file the table does not list: the game sizes it itself)
            row = round32(size) + 0x400
            if isinstance(like, str) and table.get(like) is not None:   # (a copy of a game file: that file's entry, plus what it grew)
                src = next((q for q in (os.path.join(ROMFS, *like.split("/")) + ".zs", os.path.join(ROMFS, *like.split("/"))) if os.path.isfile(q)), None)
                if src: row = table.get(like) + max(0, round32(size) - round32(unpacked_size(src)))
            row += round32(more)
            table.set(key, row)
            added += 1
            print(f"{key}: new row {row}  ({mod})")
            continue
        if os.path.exists(base):
            want = old + max(0, round32(size) - round32(unpacked_size(base))) + round32(more)
        else:
            want = round32(size) + 0x400 + round32(more)
        if want > old:
            table.set(key, want)
            changed += 1
            print(f"{key}: {old} -> {want}  ({mod})")
    for mod, rows in sorted(inside.items()):      # (new files inside a pack: the row of the game file they are like, plus what they are bigger)
        for key, v in sorted(rows.items()):
            if not (isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int)): continue
            base = table.get(v[0])
            if base is None: continue
            row = base + round32(max(0, v[1]))
            if (table.get(key) or 0) < row:
                table.set(key, row)
                added += 1
                print(f"{key}: row {row} inside a pack, like {v[0]}  ({mod})")
    out = os.path.join(HERE, "romfs", table_rel)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "wb").write(zstd.compress(table.bytes(), level=3))
    print(f"size table written: {changed} entries raised, {added} new rows, from {len(seen)} mod files")


if __name__ == "__main__":
    main()

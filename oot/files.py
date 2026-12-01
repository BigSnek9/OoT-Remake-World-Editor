"""The game's files: its folder, zstd with the game's dictionaries, SARC archives."""
import os
import struct
from compression import zstd


def game_folder():
    """the game's folder: the one the editor is pointed at (oot/runner.py; with none set, the editor's own parent folder, as before)"""
    from . import runner
    return runner.current()["folder"]


def sarc_read(b):
    if b[:4] != b"SARC": raise ValueError("not a SARC")
    data_off = struct.unpack_from("<I", b, 0x0C)[0]
    n = struct.unpack_from("<H", b, 0x1A)[0]
    names_at = 0x20 + n * 16 + 8
    out = {}
    for i in range(n):
        _, attr, s, e = struct.unpack_from("<IIII", b, 0x20 + i * 16)
        no = (attr & 0xFFFF) * 4
        out[b[names_at + no: b.index(b"\0", names_at + no)].decode()] = b[data_off + s: data_off + e]
    return out


def sarc_hash(name, key=0x65):
    h = 0
    for c in name.encode():
        h = (h * key + (c - 256 if c >= 128 else c)) & 0xFFFFFFFF   # (signed chars, as Nintendo's tools hash)
    return h


def sarc_write(files, align=8):
    """A SARC as the game's packs are laid out: nodes sorted by name hash, names 4-aligned, data in node order with
    each file `align`-aligned. `files` maps name -> bytes."""
    names = sorted(files, key=sarc_hash)
    sfnt, offs = bytearray(), []      # (bytearrays: `bytes +=` copied the whole archive so far for every file, slow for the message packs' thousands)
    for n in names:
        offs.append(len(sfnt))
        sfnt += n.encode() + b"\0"
        sfnt += b"\0" * (-len(sfnt) % 4)
    head = 0x14 + 0x0C + 16 * len(names) + 8 + len(sfnt)
    data_off = head + (-head % align)
    data, nodes = bytearray(), bytearray()
    for n, o in zip(names, offs):
        data += b"\0" * (-len(data) % align)
        nodes += struct.pack("<IIII", sarc_hash(n), 0x01000000 | (o // 4), len(data), len(data) + len(files[n]))
        data += files[n]
    total = data_off + len(data)
    out = struct.pack("<4sHHIIHH", b"SARC", 0x14, 0xFEFF, total, data_off, 0x100, 0)
    out += struct.pack("<4sHHI", b"SFAT", 0x0C, len(names), 0x65) + nodes
    out += struct.pack("<4sHH", b"SFNT", 8, 0) + bytes(sfnt)
    return bytes(out + b"\0" * (data_off - len(out)) + data)


def frame_dict_id(raw):
    """the dictionary ID a zstd frame names (0: none)"""
    if raw[:4] != b"\x28\xb5\x2f\xfd": raise ValueError("not a zstd frame")
    fhd = raw[4]
    size = (0, 1, 2, 4)[fhd & 3]
    pos = 5 + (0 if fhd & 0x20 else 1)
    return int.from_bytes(raw[pos: pos + size], "little") if size else 0


class Game:
    def __init__(self, folder=None):
        self.folder = folder or game_folder()
        self.romfs = os.path.join(self.folder, "romfs")
        self._dicts = None

    def path(self, rel):
        return os.path.join(self.romfs, rel.replace("/", os.sep))

    @property
    def dicts(self):
        if self._dicts is None:
            raw = open(self.path("Pack/ZsDic.pack.zs"), "rb").read()
            self._dicts = {struct.unpack_from("<I", d, 4)[0]: zstd.ZstdDict(d)
                           for d in sarc_read(zstd.decompress(raw)).values()}
        return self._dicts

    def decompress(self, raw):
        did = frame_dict_id(raw)
        return zstd.decompress(raw, zstd_dict=self.dicts[did]) if did else zstd.decompress(raw)

    def compress(self, data, dict_id, level=9):
        # (level 9, not 16: the game reads any level; 16 took ~25 s of each Play for files ~2% smaller. Timed on the actor database: 0.017 s at 9, 0.215 s at 16)
        return zstd.compress(data, level=level, zstd_dict=self.dicts[dict_id]) if dict_id else zstd.compress(data, level=level)

    def read(self, rel):
        """a RomFS file's contents, decompressed when it ends in .zs; (data, dictionary ID)"""
        raw = open(self.path(rel), "rb").read()
        if rel.endswith(".zs"): return self.decompress(raw), frame_dict_id(raw)
        return raw, 0

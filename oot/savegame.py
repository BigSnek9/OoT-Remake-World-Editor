r"""The save editor: read a save slot of the game, show it in plain words, and change it when the user presses Save.

The file (`user/save/<id>/slot_NN/progress.sav`, tasks/FLAGS_AND_SAVES.md 1): a 0x20 header (mark 0x01020304, the flag table's revision, the
end of the pair area), then (name hash, value) pairs for EVERY flag of save file 0, grouped by kind with (0, kind number) separators, then a
data area. A pair's value is the value itself for yes/no, whole numbers and Enums (the hash of the member's name), the float's bits for
Float, and an offset into the data area for Vector3 (3 floats), strings (a fixed size, zero padded) and arrays (a count, then the items).
`caption.sav` beside it is the same format for the file-select summary (CaptionData.*).

Changes are written IN PLACE: the same values in the same places, never a pair added or removed, so the file keeps its size and layout.
Before any write both files are copied to backups\saves\<id>\<slot>\<time>\ in the editor's folder; "Restore" puts a backup back. Nothing is
written while the game runs, and nothing at all unless the user presses Save (POST /api/save). Reading always works on a copy.

    GET  /api/saves                      -> {folder, slots: [{key, id, slot, savedAt, area, hearts, rupees, child, caption}], gameRunning}
    GET  /api/save/picture?key=<id>/slot_NN -> the save's picture as the game's file screen shows it (JPEG, from caption.sav)
    GET  /api/save?key=<id>/slot_NN      -> the slot in plain words: link, inventory, dungeons, story groups (see model())
    POST /api/save {key, changes: [{name | hash, value}]} -> writes (backup first); {backup, written, model}
    GET  /api/save/backups?key=          -> [{stamp, savedAt}]
    POST /api/save/restore {key, stamp}  -> the backup put back (the slot's current files backed up first)
    POST /api/saves/open                 -> {folder}: the game's save folder opened in Explorer, to be copied somewhere safe (the editor's
                                            Back Up Saves notice, web/js/savesnotice.js); 404 no-saves when the game has never saved"""
import csv
import glob
import math
import os
import re
import shutil
import struct
import tempfile
import threading
import time

from . import byml

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKUPS = os.path.join(HERE, "backups", "saves")
GAMEDATA = "GameData/GameDataList.Product.110.byml.zs"
POUCH = "UI/Pouch/PouchTable/PouchTable.game__ui__PouchTable.bgyml"
MAGIC = 0x01020304
KIND = {0: "Bool", 1: "BoolArray", 2: "Int", 3: "IntArray", 4: "Float", 5: "FloatArray", 6: "Enum", 7: "EnumArray", 10: "Vector3",
        14: "String32", 16: "String64", 17: "String64Array", 18: "Binary", 19: "BinaryArray", 20: "UInt", 21: "UIntArray", 22: "Int64",
        24: "UInt64", 25: "UInt64Array", 27: "WString16Array", 32: "Keys"}
STR_SIZE = {"String16": 16, "String32": 32, "String64": 64}


class SaveError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def murmur3_32(name, seed=0):
    data = name.encode("utf-8")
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


# ------------------------------------------------------------------------------------------------- the game's table and names
_lock = threading.Lock()
_table = {}


def table(game):
    """{hash: {type, default, reset, file, values?}} from the game's flag table (cached per game folder)"""
    with _lock:
        t = _table.get(game.folder)
        if t is None:
            root = byml.read(game.read(GAMEDATA)[0])[1]
            t = {}
            for typ, rows in root["Data"].items():
                for r in rows:
                    if "Hash" not in r: continue
                    e = {"type": typ, "reset": int(r.get("ResetTypeValue", 0)), "file": int(r.get("SaveFileIndex", -1))}
                    if "RawValues" in r: e["values"] = [str(v) for v in r["RawValues"]]
                    if "ArraySize" in r: e["size"] = int(r["ArraySize"])
                    t[int(r["Hash"])] = e
            _table[game.folder] = t
        return t


_names = None


def names():
    """{hash: name} recovered (kit/flag_names.csv), less the coincidences that end in file names"""
    global _names
    if _names is None:
        out = {}
        try:
            with open(os.path.join(HERE, "kit", "flag_names.csv"), encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    n = r["name"]
                    if not n or re.search(r"\.(bntx|bars|bwav|zs|phive|bcul|ainb|byml|bfres|json)\b", n) or "/" in n: continue
                    out[int(r["hash"], 16)] = n
        except (OSError, ValueError, KeyError):
            pass
        _names = out
    return _names


def h_of(name):
    return murmur3_32(name)


# ------------------------------------------------------------------------------------------------- one save file
class SaveFile:
    """a progress.sav or caption.sav: {hash: (pair offset, kind name, raw value)}; get/set by hash"""

    def __init__(self, data):
        b = bytes(data)
        if len(b) < 0x28 or struct.unpack_from("<I", b, 0)[0] != MAGIC: raise SaveError(400, "not-a-save", "this is not a save of this game")
        end = struct.unpack_from("<I", b, 8)[0]
        if not 0x20 <= end <= len(b) or (end - 0x20) % 8: raise SaveError(400, "not-a-save", "this save's pair area does not add up")
        self.b, self.end, self.revision = bytearray(b), end, struct.unpack_from("<I", b, 4)[0]
        self.at, kind = {}, None
        for o in range(0x20, end, 8):
            h, v = struct.unpack_from("<II", b, o)
            if h == 0:
                kind = KIND.get(v, "Kind%d" % v)
                continue
            self.at[h] = (o, kind)

    def raw(self, h):
        o, _ = self.at[h]
        return struct.unpack_from("<I", self.b, o + 4)[0]

    def kind(self, h):
        return self.at[h][1]

    def _heap(self, h, size):
        off = self.raw(h)
        if not self.end <= off <= len(self.b) - size: raise SaveError(500, "bad-save", "a value points outside the save")
        return off

    def get(self, h, tab=None):
        """the value in Python terms: bool, int, float, Enum member name (or its hash), [x, y, z], str, list"""
        if h not in self.at: return None
        k, v = self.kind(h), self.raw(h)
        if k == "Bool": return bool(v)
        if k == "Int": return struct.unpack("<i", struct.pack("<I", v))[0]
        if k == "UInt": return v
        if k == "Float": return struct.unpack("<f", struct.pack("<I", v))[0]
        if k == "Enum":
            vals = (tab or {}).get("values") or []
            return next((m for m in vals if murmur3_32(m) == v), v)
        if k == "Vector3": return list(struct.unpack_from("<3f", self.b, self._heap(h, 12)))
        if k in ("String32", "String64"):
            n = STR_SIZE[k]
            return bytes(self.b[self._heap(h, n): self._heap(h, n) + n]).split(b"\0")[0].decode("utf-8", "replace")
        if k in ("IntArray", "UIntArray", "EnumArray", "FloatArray"):
            off = self._heap(h, 4)
            n = struct.unpack_from("<I", self.b, off)[0]
            if n > 4096 or off + 4 + 4 * n > len(self.b): return None
            fmt = {"IntArray": "i", "UIntArray": "I", "EnumArray": "I", "FloatArray": "f"}[k]
            items = list(struct.unpack_from("<%d%s" % (n, fmt), self.b, off + 4))
            if k == "EnumArray":
                vals = (tab or {}).get("values") or []
                hv = {murmur3_32(m): m for m in vals}
                items = [hv.get(x, x) for x in items]
            return items
        return v

    def set(self, h, value, tab=None):
        """write one value in place (same kind, same size); raises SaveError on a value that does not fit"""
        if h not in self.at: raise SaveError(400, "no-flag", "this save has no flag %08x" % h)
        o, k = self.at[h]
        def pair(v): struct.pack_into("<I", self.b, o + 4, v & 0xFFFFFFFF)
        try:
            if k == "Bool": pair(1 if value else 0)
            elif k == "Int":
                v = int(value)
                if not -2 ** 31 <= v < 2 ** 31: raise ValueError
                pair(v)
            elif k == "UInt":
                v = int(value)
                if not 0 <= v < 2 ** 32: raise ValueError
                pair(v)
            elif k == "Float": pair(struct.unpack("<I", struct.pack("<f", float(value)))[0])
            elif k == "Enum":
                vals = (tab or {}).get("values") or []
                if value not in vals: raise SaveError(400, "bad-value", "%r is not one of %s" % (value, ", ".join(vals[:12])))
                pair(murmur3_32(value))
            elif k == "Vector3":
                x, y, z = (float(c) for c in value)
                struct.pack_into("<3f", self.b, self._heap(h, 12), x, y, z)
            elif k in ("String32", "String64"):
                n = STR_SIZE[k]
                e = str(value).encode("utf-8")
                if len(e) >= n: raise SaveError(400, "bad-value", "%r is longer than %d letters" % (value, n - 1))
                off = self._heap(h, n)
                self.b[off: off + n] = e + bytes(n - len(e))
            else:
                raise SaveError(400, "not-editable", "a %s cannot be changed here" % k)
        except (TypeError, ValueError, struct.error):
            raise SaveError(400, "bad-value", "%r does not fit a %s" % (value, k))


def read_copy(path):
    """the bytes of a save file, read from a scratch copy (the game may be writing it)"""
    with tempfile.TemporaryDirectory() as td:
        tmp = os.path.join(td, "x.sav")
        shutil.copyfile(path, tmp)
        with open(tmp, "rb") as f: return f.read()


# ------------------------------------------------------------------------------------------------- the slots
def save_root(game_folder):
    return os.path.join(game_folder, "user", "save")


def _show(folder):      # (Explorer at the folder; a test puts its own in)
    os.startfile(folder)


def open_saves(game_folder, show=None):
    """the game's save folder opened in Explorer, so it can be copied somewhere safe; its path. A game that has never saved has no such
    folder yet: said so (404 no-saves), and none is made here (the game makes it with its first save)"""
    root = save_root(game_folder)
    if not os.path.isdir(root): raise SaveError(404, "no-saves", "This game has no saves yet, so there is nothing to back up.")
    (show or _show)(root)
    return root


def slot_keys(game_folder):
    """[(key "<id>/slot_NN", progress path)] of every slot with a progress.sav"""
    out = []
    for p in glob.glob(os.path.join(save_root(game_folder), "*", "slot_*", "progress.sav")):
        slot = os.path.basename(os.path.dirname(p))
        out.append(("%s/%s" % (os.path.basename(os.path.dirname(os.path.dirname(p))), slot), p))
    return out


def slot_path(game_folder, key):
    """the slot folder of a key, checked: only <id>/slot_NN inside user\\save"""
    m = re.fullmatch(r"([0-9A-Za-z_-]{1,64})/(slot_\d{2})", str(key or ""))
    if not m: raise SaveError(400, "bad-slot", "the slot must be <account>/slot_NN")
    p = os.path.join(save_root(game_folder), m.group(1), m.group(2))
    if not os.path.isfile(os.path.join(p, "progress.sav")): raise SaveError(404, "no-slot", "there is no save in %s" % key)
    return p


def area_words(name):
    if not name: return ""
    m = re.fullmatch(r"(.+?)_(Adult|Child)(?:_(.*))?", name)
    base = m.group(1) if m else name
    w = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", base).replace("_", " ").strip()
    return w + (" (%s)" % m.group(2).lower() if m else "")


# THE FILE SCREEN (a design decision, 2026-11-18): caption.sav is what the
# game's file select reads: its picture (a JPEG, about 37 KB, in a Binary value), where and when it was saved, hearts, magic, rupees, Gold Skulltulas, the
# stones, medallions and songs, and whether the game was beaten. Some of its names are not in the flag list; known by their hashes, checked against slots.
CAP_PICTURE, CAP_YEAR, CAP_SET = 0x63696a32, 0x9811a3f7, 0x0cccc6cd
_caps = {}      # (path, mtime) -> (caption dict, picture byte range): a slot unchanged is not read again


def _caption(path, tab):
    try: st = os.stat(path)
    except OSError: return None, None
    k = (path, st.st_mtime_ns, st.st_ctime_ns, st.st_size)
    if k in _caps: return _caps[k]
    try: c = SaveFile(read_copy(path))
    except (OSError, SaveError, struct.error): return None, None
    g = lambda n: c.get(h_of(n), tab.get(h_of(n))) if h_of(n) in c.at else None
    pic = None
    if CAP_PICTURE in c.at:
        try:
            off = c.raw(CAP_PICTURE)
            n = struct.unpack_from("<I", c.b, off)[0]
            if 0 < n <= len(c.b) - off - 4 and bytes(c.b[off + 4: off + 6]) == b"\xff\xd8": pic = (off + 4, off + 4 + n)
        except struct.error: pic = None
    year = c.get(CAP_YEAR) if CAP_YEAR in c.at else None
    date = [year, g("CaptionData.Date.Month"), g("CaptionData.Date.Day"), g("CaptionData.Date.Hour"), g("CaptionData.Date.Minute")]
    nm = names()
    items = sorted(nm[h][len("CaptionData.Item."):] for h in c.at if nm.get(h, "").startswith("CaptionData.Item.") and c.get(h))
    out = {"location": g("CaptionData.LocationName") or "", "set": (c.get(CAP_SET) if CAP_SET in c.at else "") or "",
           "date": date if all(isinstance(x, int) for x in date) else None, "life": g("CaptionData.Life"), "maxLife": g("CaptionData.MaxLife"),
           "magic": g("CaptionData.MP"), "maxMagic": g("CaptionData.MPMax"), "rupees": g("CaptionData.CurrentRupee"), "tokens": g("CaptionData.GoldToken"),
           "cleared": bool(g("CaptionData.IsClear")), "autosave": bool(g("CaptionData.IsAutoSave")), "items": items, "picture": pic is not None}
    if len(_caps) > 64: _caps.clear()
    _caps[k] = (out, (bytes(c.b[pic[0]: pic[1]]) if pic else None))
    return _caps[k]


def picture(game_folder, game, key):
    """the JPEG the game's file screen shows for a slot, or None"""
    return _caption(os.path.join(slot_path(game_folder, key), "caption.sav"), table(game))[1]


def slots(game_folder, game):
    tab = table(game)
    out = []
    for key, p in slot_keys(game_folder):
        try:
            s = SaveFile(read_copy(p))
        except (OSError, SaveError, struct.error):
            continue
        g = lambda n: s.get(h_of(n), tab.get(h_of(n)))
        banc = g("Sequence_CurrentBanc") or ""
        capt = os.path.join(os.path.dirname(p), "caption.sav")
        cap = _caption(capt, tab)[0]
        out.append({"key": key, "id": key.split("/")[0], "slot": key.split("/")[1], "savedAt": os.path.getmtime(p), "area": banc,
                    "areaWords": area_words(banc), "hearts": (g("PlayerStatus.Life") or 0) / 4, "maxHearts": (g("PlayerStatus.MaxLife") or 0) / 4,
                    "rupees": g("PlayerStatus.CurrentRupee"), "child": bool(g("Sequence_IsChildhood")), "caption": cap,
                    "pictureAt": os.path.getmtime(capt) if cap and cap["picture"] else None})
    out.sort(key=lambda x: -x["savedAt"])
    if out: out[0]["newest"] = True
    return out


# ------------------------------------------------------------------------------------------------- the inventory, from the game's pouch table
COUNTS = {"Item_DekuStick": [10, 20, 30], "Item_DekuNut": [20, 30, 40], "Item_Bomb": [20, 30, 40], "Item_Bombchu": [50], "Item_Arrow_Normal": [30, 40, 50],
          "Item_DekuSeed": [30, 40, 50], "Item_MagicBean": [10], "Item_ScrubBusinessSeed": [99], "Item_Token_Gold": [100]}
BAG_OF = {"Item_DekuStick": "Item_StickBag", "Item_DekuNut": "Item_NutBag", "Item_Bomb": "Item_BombBag", "Item_Arrow_Normal": "Item_Quiver", "Item_DekuSeed": "Item_BulletBag"}
WORDS = {
    "Item_DekuStick": "Deku Stick", "Item_DekuNut": "Deku Nut", "Item_Bomb": "Bombs", "Item_Bombchu": "Bombchu", "Item_Hammer": "Megaton Hammer",
    "Item_Hookshot": "Hookshot", "Item_Longshot": "Longshot", "Weapon_Range_Bow": "Fairy Bow", "Item_Arrow_Normal": "Arrows", "Item_Arrow_Fire": "Fire Arrow",
    "Item_Arrow_Ice": "Ice Arrow", "Item_Arrow_Light": "Light Arrow", "Item_MagicBean": "Magic Beans", "Item_DinFire": "Din's Fire",
    "Item_FaroreWind": "Farore's Wind", "Item_NayruLove": "Nayru's Love", "Weapon_Range_SlingShot": "Fairy Slingshot", "Item_DekuSeed": "Deku Seeds",
    "Item_Boomerang": "Boomerang", "Item_ScrubBusinessSeed": "Scrub's seeds", "Pouch_Amiibo": "amiibo", "Item_Ocarina_Fairy": "Fairy Ocarina",
    "Item_Ocarina_Time": "Ocarina of Time", "Armor_GlassTruth": "Lens of Truth", "Item_AgonyStone": "Stone of Agony",
    "Weapon_Sword_Kokiri": "Kokiri Sword", "Weapon_Sword_Master": "Master Sword", "Weapon_Sword_Biggoron": "Biggoron's Sword",
    "Weapon_Sword_Giant": "Giant's Knife", "Weapon_Sword_BrokenGiant": "Broken Giant's Knife", "Weapon_Shield_Deku": "Deku Shield",
    "Weapon_Shield_Hylian": "Hylian Shield", "Weapon_Shield_Mirror": "Mirror Shield", "Obj_Armor_Child_Normal": "Kokiri Tunic (child)",
    "Armor_Adult_Normal": "Kokiri Tunic", "Armor_Adult_Goron": "Goron Tunic", "Armor_Adult_Zora": "Zora Tunic", "Armor_Adult_HoverBoot": "Hover Boots",
    "Armor_Adult_HeavyBoot": "Iron Boots", "Item_Token_Gold": "Gold Skulltula Tokens", "Item_Token_Gerudo": "Gerudo's Card",
    "Item_FairyBless_MP": "Magic", "Item_FairyBless_MPDouble": "Double Magic", "Item_FairyBless_DefenseDouble": "Double Defense",
    "Armor_Adult_Gauntlet_Silver": "Silver Gauntlets", "Armor_Adult_Gauntlet_Gold": "Golden Gauntlets", "Armor_Child_Gauntlet_Goron": "Goron's Bracelet",
    "Item_Scale_Silver": "Silver Scale", "Item_Scale_Gold": "Golden Scale", "Item_Wallet_Small": "Child's Wallet", "Item_Wallet_Medium": "Adult's Wallet",
    "Item_Wallet_Large": "Giant's Wallet", "Item_Medal_Light": "Light Medallion", "Item_Medal_Forest": "Forest Medallion", "Item_Medal_Fire": "Fire Medallion",
    "Item_Medal_Water": "Water Medallion", "Item_Medal_Shadow": "Shadow Medallion", "Item_Medal_Spirit": "Spirit Medallion",
    "Item_Stone_Forest": "Kokiri Emerald", "Item_Stone_Fire": "Goron Ruby", "Item_Stone_Water": "Zora Sapphire",
    "Item_Melody_ZeldaLullaby": "Zelda's Lullaby", "Item_Melody_EponaSong": "Epona's Song", "Item_Melody_SariaSong": "Saria's Song",
    "Item_Melody_SunSong": "Sun's Song", "Item_Melody_TimeSong": "Song of Time", "Item_Melody_StormSong": "Song of Storms",
    "Item_Melody_ForestMinuet": "Minuet of Forest", "Item_Melody_FireBolero": "Bolero of Fire", "Item_Melody_WaterSerenade": "Serenade of Water",
    "Item_Melody_SpiritRequiem": "Requiem of Spirit", "Item_Melody_ShadowNocturne": "Nocturne of Shadow", "Item_Melody_LightPrelude": "Prelude of Light",
    "Item_Melody_ScarecrowSong": "Scarecrow's Song", "Obj_Heart_Piece": "Pieces of Heart", "Item_NormalBoot": "Kokiri Boots",
    "Armor_Child_Mask_Keaton": "Keaton Mask", "Armor_Child_Mask_Skull": "Skull Mask", "Armor_Child_Mask_Spooky": "Spooky Mask",
    "Armor_Child_Mask_Bunny": "Bunny Hood", "Armor_Child_Mask_Goron": "Goron Mask", "Armor_Child_Mask_Zora": "Zora Mask",
    "Armor_Child_Mask_Gerudo": "Gerudo Mask", "Armor_Child_Mask_Truth": "Mask of Truth", "Armor_Child_Mask_Amiibo0": "amiibo mask",
    "Armor_Child_Mask_Amiibo1": "amiibo mask 2", "Item_ZeldaLetter": "Zelda's Letter", "Item_WeirdEgg": "Weird Egg", "Item_AlarmCucco": "Chicken",
    "Item_PocketEgg": "Pocket Egg", "Item_PocketCucco": "Pocket Cucco", "Item_CojiroCucco": "Cojiro", "Item_OddMushroom": "Odd Mushroom",
    "Item_OddPowder": "Odd Potion", "Item_PoacherSaw": "Poacher's Saw", "Item_BrokenSword": "Broken Goron's Sword", "Item_Prescription": "Prescription",
    "Item_EyeballFrog": "Eyeball Frog", "Item_EyeDrop": "World's Finest Eye Drops", "Item_ClaimCheck": "Claim Check",
    "Item_StickBag_Small": "Stick capacity 10", "Item_StickBag_Medium": "Stick capacity 20", "Item_StickBag_Large": "Stick capacity 30",
    "Item_NutBag_Small": "Nut capacity 20", "Item_NutBag_Medium": "Nut capacity 30", "Item_NutBag_Large": "Nut capacity 40",
    "Item_BulletBag_Small": "Bullet Bag (30)", "Item_BulletBag_Medium": "Bullet Bag (40)", "Item_BulletBag_Large": "Bullet Bag (50)",
    "Item_BombBag_Small": "Bomb Bag (20)", "Item_BombBag_Medium": "Big Bomb Bag (30)", "Item_BombBag_Large": "Biggest Bomb Bag (40)",
    "Item_Quiver_Small": "Quiver (30)", "Item_Quiver_Medium": "Big Quiver (40)", "Item_Quiver_Large": "Biggest Quiver (50)",
}
SONGS = ["Item_Melody_ForestMinuet", "Item_Melody_FireBolero", "Item_Melody_WaterSerenade", "Item_Melody_SpiritRequiem", "Item_Melody_ShadowNocturne",
         "Item_Melody_LightPrelude", "Item_Melody_ZeldaLullaby", "Item_Melody_EponaSong", "Item_Melody_SariaSong", "Item_Melody_SunSong",
         "Item_Melody_TimeSong", "Item_Melody_StormSong", "Item_Melody_ScarecrowSong"]
# (slots of one kind: own one; "levels": owning a better one means the lesser ones too, as the game's saves keep them; "one": only the current)
CUMULATIVE = {"Pa_ItemIcon_07", "Pa_Gauntlet_01", "Pa_Scales_00", "Pa_Bag_00", "Pa_Bag_01", "Pa_Bag_02", "Pa_Bag_03", "Pa_Bag_04", "Pa_Bag_05", "Pa_Ocarina"}
SPECIAL = {"Pa_ItemIcon_08": ("Weapon_Range_Bow", "Item_Arrow_Normal"), "Pa_ItemIcon_01": ("Weapon_Range_SlingShot", "Item_DekuSeed")}


def words(n):
    if n in WORDS: return WORDS[n]
    n = re.sub(r"^(Item|Weapon|Armor|Obj|Pouch)_", "", n)
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", n).replace("_", " ")


_pouch = {}


def pouch(game):
    """the game's pouch pages: {page: [{slot, actors: [best first], usable: {actor: "A"|"C"|"AC"}}]} (UI/Pouch/PouchTable)"""
    with _lock:
        if game.folder in _pouch: return _pouch[game.folder]
        root = byml.read(game.read(POUCH)[0])[1]
        out = {}
        for page, key in (("items", "ItemArray"), ("equipment", "EquipmentArray"), ("collect", "CollectArray"), ("medals", "MedalArray"),
                          ("stones", "StoneArray"), ("ocarina", "OcarinaArray")):
            out[page] = [{"slot": str(e.get("BtnName") or "%s_%d" % (key, i)), "actors": [str(a["ActorShort"]) for a in e.get("Actor", [])],
                          "usable": {str(a["ActorShort"]): ("A" if a.get("IsUsableAdult") else "") + ("C" if a.get("IsUsableChild") else "") for a in e.get("Actor", [])}}
                         for i, e in enumerate(root.get(key, []))]
        _pouch[game.folder] = out
        return out


def stock(s, tab, actor):
    h = h_of("PouchData.%s.StockNum" % actor)
    return s.get(h, tab.get(h)) if h in s.at else None


def has(s, tab, actor):
    st = stock(s, tab, actor)
    if st is not None: return st > 0
    h = h_of("IsGet." + actor)
    return bool(s.get(h)) if h in s.at else False


def slot_model(s, tab, e, page):
    """one pouch slot: what is there now and how it can change"""
    acts = e["actors"]
    slot = e["slot"]
    m = {"slot": slot, "page": page, "choices": [{"actor": a, "words": words(a), "icon": a, "usable": e["usable"].get(a, ""),
                                                   "has": has(s, tab, a)} for a in acts]}
    if slot in SPECIAL:
        own, ammo = SPECIAL[slot]
        m.update(kind="ammo", actor=own if has(s, tab, own) else None, count=stock(s, tab, ammo) or 0, ammo=ammo, max=cap(s, tab, ammo),
                 choices=[c for c in m["choices"] if c["actor"] == own] or [{"actor": own, "words": words(own), "icon": own, "has": has(s, tab, own)}])
        return m
    if len(acts) == 1 and acts[0] in COUNTS:
        a = acts[0]
        m.update(kind="ammo", actor=a if has(s, tab, a) else None, count=stock(s, tab, a) or 0, ammo=a, max=cap(s, tab, a))
        return m
    if all(a.startswith("Item_Bottle") for a in acts):
        m.update(kind="bottle")
        return m
    owned = [a for a in acts if has(s, tab, a)]
    m.update(kind="levels" if slot in CUMULATIVE else ("one" if len(acts) > 1 else "single"), actor=owned[0] if owned else None)
    return m


def cap(s, tab, ammo):
    caps = COUNTS.get(ammo, [99])
    bag = BAG_OF.get(ammo)
    if not bag: return caps[-1]
    for i, size in reversed(list(enumerate(("Small", "Medium", "Large")))):
        if has(s, tab, "%s_%s" % (bag, size)): return caps[min(i, len(caps) - 1)]
    return caps[0]


BOTTLE_WORDS = {"Empty": "Empty bottle", "RedPotion": "Red Potion", "GreenPotion": "Green Potion", "BluePotion": "Blue Potion", "BlueFire": "Blue Fire",
                "Fish": "Fish", "Letter": "Ruto's Letter", "BigPoe": "Big Poe", "Poe": "Poe", "Bug": "Bug", "Fairy": "Fairy", "MaxMilk": "Lon Lon Milk",
                "HalfMilk": "Half Milk"}
BOTTLE_ICON = {"Empty": "Item_Bottle", "MaxMilk": "Item_Bottle_Milk"}


def bottles(s, tab):
    """the bottle contents: the save keeps them as Enums whose names are not recovered, so they are listed in the table's order"""
    out = []
    for h, t in tab.items():
        if t["type"] == "Enum" and t["file"] == 0 and "RedPotion" in (t.get("values") or []) and h in s.at:
            v = s.get(h, t)
            out.append({"hash": "%08x" % h, "value": v, "words": BOTTLE_WORDS.get(v, str(v)), "icon": BOTTLE_ICON.get(v, "Item_Bottle_%s" % v),
                        "options": [{"value": o, "words": BOTTLE_WORDS.get(o, o), "icon": BOTTLE_ICON.get(o, "Item_Bottle_%s" % o)} for o in t["values"]]})
    out.sort(key=lambda b: b["hash"])
    return out


# ------------------------------------------------------------------------------------------------- the story and the rest, grouped
HIDE = re.compile(r"^(Sequence_(?!IsChildhood$)|UI_|System_|DebugParam|CaptionData|OptionData|AutogenGameDataLogicNode|PlayerStatus\.|IsGet\.|PouchData\.|"
                  r"DungeonInfo\.|WarpPoint_|Player_Pos|Amiibo|Fishing_|Horse_)")
GROUPS = [
    ("story", r"^Step_(?!Mini[Gg]ame)", "Story steps", "Where each quest is up to. Pick a step to move that quest there: the game checks these to decide what people say, who is where and what is open."),
    ("events", r"^HavePlayedEvent\.", "Scenes seen", "Cutscenes and events Link has watched. Turn one off and it plays again the next time Link is there."),
    ("gotscenes", r"^HavePlayedGetEvent\.", "First-time \"You got\" scenes", "Whether the item's first \"You got it!\" scene has played. Off: it plays again next time."),
    ("talked", r"^HaveTalked(_Special)?\.", "Talked to", "People Link has spoken to. Some people say something new after the first time."),
    ("visited", r"^IsVisitLocation\.", "Places visited", "Places Link has been to: the place's name banner shows on the first visit."),
    ("kills", r"^DefeatedEnemyNum\.", "Enemies beaten", "How many of each enemy Link has beaten (used by a few rewards)."),
    ("minigames", r"^(Mini[Gg]ame_|Step_Mini[Gg]ame)", "Minigames", "Where each minigame is up to, scores, best times and prizes."),
    ("navi", r"^(NaviHint_|HavePlayedNaviBalloonMessage|NaviChat|NaviHelp)", "Navi's hints", "Hints Navi has already given; off, she gives them again."),
    ("gossip", r"^(Gossip|BlewOcarinaByGossipStone)", "Gossip Stones", "Gossip Stones that were played to or have gone."),
    ("people", r"^(Npc_|NPC_)", "People's own state", "What individual people remember (a heart piece given, waiting somewhere...)."),
    ("shops", r"^Shop_", "Shops", "What shops have sold (most come back the next day)."),
    ("chests", r"^(IsTreasureBoxOpen|IsChainLockDoorOpen|IsGetSkulltula|IsOpen|IsBreak)", "Chests and locks", "Chests opened and locks undone, one per placed object."),
]
KNOWN = {"Sequence_IsChildhood": "On: Link is a child. Off: Link is an adult."}
TYPES_SHOWN = {"Bool", "Int", "Enum", "UInt", "Float"}
# (the main quests in story order, in plain words; the rest of the Step_ lists follow by name)
QUESTS = [("Step_Meet_DekuTree", "Meet the Deku Tree"), ("Step_Get_StoneOfForest", "The Kokiri Emerald"), ("Step_Goto_HyruleCastle", "Go to Hyrule Castle"),
          ("Step_Get_StoneOfFire", "The Goron Ruby"), ("Step_Get_StoneOfWater", "The Zora Sapphire"), ("Step_DoorOfTime", "The Door of Time"),
          ("Step_SageOfForest", "Forest Temple (Saria)"), ("Step_SageOfFire", "Fire Temple (Darunia)"), ("Step_SageOfWater", "Water Temple (Ruto)"),
          ("Step_SageOfShadow", "Shadow Temple (Impa)"), ("Step_SageOfSpirit", "Spirit Temple (Nabooru)"), ("Step_AllSage", "All the Sages"),
          ("Step_EscapeFromCrumblingGanonCastle", "Escape from Ganon's Castle"), ("Step_Defeat_Ganon", "Defeat Ganon"), ("Step_Get_Epona", "Epona"),
          ("Step_Meet_GreatFairy", "The Great Fairies"), ("Step_GatheringTokenGold", "Gold Skulltula rewards")]
QUEST_AT = {n: i for i, (n, _) in enumerate(QUESTS)}
QUEST_WORDS = dict(QUESTS)
# (prefixes of room and puzzle flags, as the game spells them, to the area they belong to)
PLACE_ALIAS = {"hrlfield": "HyruleField", "lostwood": "LostWood", "zorariver": "ZoraRiver", "insidejabujabu": "InsideJabuJabuBelly", "insidejaubjabubelly": "InsideJabuJabuBelly",
               "graveyard": "Graveyard", "hrlcity": "Market", "hountedwasteland": "HountedWasteland", "deathmountaintrail": "DeathMountainTrail", "mountaintrail": "DeathMountainTrail",
               "underthegrave": "Graveyard", "royalfamilytomb": "Graveyard", "escapefromcrumblingganoncastle": "GanonCastle", "insideganoncastle": "GanonCastle"}


def step_words(v):
    v = re.sub(r"^Step0*(\d+)", r"Step \1", str(v))
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", v).replace("_", " ").strip()


def place_key(prefix, areas):
    k = re.sub(r"[^a-z]", "", prefix.lower())
    if k in PLACE_ALIAS: return PLACE_ALIAS[k]
    return areas.get(k)


def flag_words(n):
    tail = n.split(".", 1)[1] if "." in n else n
    tail = re.sub(r"^(Npc|Enemy|Item|Obj|Dm|Demo)_", "", tail)
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", tail).replace("_", " ").replace(".", " · ").strip()


def groups(s, tab, game=None):
    nm = names()
    out = {g[0]: {"id": g[0], "title": g[2], "explain": g[3], "flags": []} for g in GROUPS}
    rx = [(g[0], re.compile(g[1])) for g in GROUPS]
    areas = {}
    for a in [x["name"] for x in (known_areas(game) if game is not None else [])] + DUNGEONS:
        base = re.sub(r"_(Adult|Child)(_.*)?$", "", a)
        areas[re.sub(r"[^a-z]", "", base.lower())] = base
    places, other = {}, []
    hidden = 0
    for h, (o, k) in s.at.items():
        t = tab.get(h)
        n = nm.get(h)
        if not t or t["file"] != 0 or t["type"] not in TYPES_SHOWN: continue
        if not n:
            hidden += 1
            continue
        if HIDE.match(n): continue
        f = {"name": n, "words": flag_words(n), "type": t["type"], "value": s.get(h, t)}
        if t["type"] == "Enum":
            f["options"] = t.get("values") or []
            if not f["options"]: continue
            f["optionWords"] = [step_words(v) for v in f["options"]]
        if n in KNOWN: f["explain"] = KNOWN[n]
        if n in QUEST_WORDS: f["words"] = QUEST_WORDS[n]
        elif n.startswith("Step_"): f["words"] = step_words(re.sub(r"^Step_(SubEvent_|Mini[Gg]ame_)?", "", n))
        if t["reset"] & 1: f["lasts"] = "until Link leaves the place"
        elif t["reset"] & 256: f["lasts"] = "comes back when Link leaves"
        elif t["reset"] & 2: f["lasts"] = "until the next day"
        gid = next((g for g, r in rx if r.match(n)), None)
        if gid:
            out[gid]["flags"].append(f)
            continue
        m = re.match(r"([A-Za-z]+?)(?:_|\.)", n)
        p = place_key(m.group(1), areas) if m else None
        if p: places.setdefault(p, []).append(f)
        else: other.append(f)
    for g in out.values():
        if g["id"] == "story": g["flags"].sort(key=lambda f: (QUEST_AT.get(f["name"], 99), f["name"].lower()))
        else: g["flags"].sort(key=lambda f: f["name"].lower())
    res = [g for g in out.values() if g["flags"]]
    for p in sorted(places, key=lambda x: area_words(x).lower()):
        res.append({"id": "place:" + p, "title": area_words(p), "place": True, "explain": "Rooms, puzzles and doors of %s, as the game names them." % area_words(p),
                    "flags": sorted(places[p], key=lambda f: f["name"].lower())})
    if other: res.append({"id": "other", "title": "Other", "explain": "Named flags that fit no group above.", "flags": sorted(other, key=lambda f: f["name"].lower())})
    return res, hidden


DUNGEONS = ["InsideTheDekuTree", "DodongoCavern", "InsideJabuJabuBelly", "ForestTemple", "FireTemple", "WaterTemple", "ShadowTemple", "SpiritTemple",
            "BottomOfTheWell", "IceCavern", "GerudoTrainingGround", "GanonCastle", "InsideGanonCastle", "GerudoFortress"]
# what a place has none of in the game (a design decision, 2026-11-17): the save
# keeps the flags for every place anyway. No map or compass: the Training Ground, Ganon's Castle and the Fortress; no boss key: the first three
# dungeons, the Well, the Ice Cavern, the Training Ground and the Fortress (Ganon's Castle's two parts left as they are: which one keeps its boss key
# is the game's)
HAS_NONE = {"InsideTheDekuTree": ("IsGetBossKey",), "DodongoCavern": ("IsGetBossKey",), "InsideJabuJabuBelly": ("IsGetBossKey",),
            "BottomOfTheWell": ("IsGetBossKey",), "IceCavern": ("IsGetBossKey",),
            "GerudoTrainingGround": ("IsGetMap", "IsGetCompass", "IsGetBossKey"), "GanonCastle": ("IsGetMap", "IsGetCompass"),
            "InsideGanonCastle": ("IsGetMap", "IsGetCompass"), "GerudoFortress": ("IsGetMap", "IsGetCompass", "IsGetBossKey")}


def dungeons(s, tab):
    out = []
    for d in DUNGEONS:
        def g(f, dflt=None):
            h = h_of("DungeonInfo.%s.%s" % (d, f))
            return s.get(h, tab.get(h)) if h in s.at else dflt
        if g("SmallKeyNum") is None and g("IsGetMap") is None: continue
        out.append({"id": d, "words": area_words(d), "map": g("IsGetMap"), "compass": g("IsGetCompass"), "bossKey": g("IsGetBossKey"), "keys": g("SmallKeyNum"),
                    "none": list(HAS_NONE.get(d, ()))})
    return out


LINK = [("life", "PlayerStatus.Life"), ("maxLife", "PlayerStatus.MaxLife"), ("magic", "PlayerStatus.MP"), ("maxMagic", "PlayerStatus.MPMax"),
        ("rupees", "PlayerStatus.CurrentRupee"), ("child", "Sequence_IsChildhood"), ("area", "Sequence_CurrentBanc"), ("pos", "PlayerStatus.SavePos"),
        ("facing", "PlayerStatus.SavePosRadY"), ("sword", "PlayerStatus.EquipWeapon"), ("shield", "PlayerStatus.EquipShield"),
        ("otherSword", "PlayerStatus.AnotherEraEquipWeapon"), ("otherShield", "PlayerStatus.AnotherEraEquipShield"),
        ("heartPieces", "PouchData.Obj_Heart_Piece.StockNum"), ("tokens", "PouchData.Item_Token_Gold.StockNum"), ("diveDepth", "PlayerStatus.DiveDepth")]


def model(game_folder, game, key):
    p = slot_path(game_folder, key)
    tab = table(game)
    s = SaveFile(read_copy(os.path.join(p, "progress.sav")))
    link = {}
    for k, n in LINK:
        h = h_of(n)
        link[k] = {"name": n, "value": s.get(h, tab.get(h)) if h in s.at else None}
    pg = pouch(game)
    inv = {page: [slot_model(s, tab, e, page) for e in pg[page]] for page in ("items", "equipment", "collect", "medals", "stones")}
    oc = pg["ocarina"]
    inv["items"].append(slot_model(s, tab, {"slot": "Pa_Ocarina", "actors": [a for e in reversed(oc) for a in e["actors"]],
                                            "usable": {a: u for e in oc for a, u in e["usable"].items()}}, "items"))
    inv["songs"] = [slot_model(s, tab, {"slot": a, "actors": [a], "usable": {a: "AC"}}, "songs") for a in SONGS]
    grp, hidden = groups(s, tab, game)
    nm = names()
    values = {}
    for h in s.at:
        n = nm.get(h)
        if n and (n.startswith("IsGet.") or (n.startswith("PouchData.") and n.endswith(".StockNum")) or n.startswith("DungeonInfo.")):
            t = tab.get(h)
            if t and t["file"] == 0: values[n] = s.get(h, t)
    for k, n in LINK: values[n] = link[k]["value"]
    return {"key": key, "values": values, "revision": s.revision, "savedAt": os.path.getmtime(os.path.join(p, "progress.sav")), "link": link, "inventory": inv,
            "bottles": bottles(s, tab), "dungeons": dungeons(s, tab), "groups": grp, "unnamed": hidden, "areas": known_areas(game)}


def facing_of(p):
    """an arrival point's turn about Y (radians), from its Rot; None without one"""
    try: x, y, z = (float(v) for v in p.get("Rot"))
    except (TypeError, ValueError): return None
    if abs(x) > 1.5 and abs(z) > 1.5: y = math.pi - y      # (turned over twice, [pi, y, pi]: the same as facing pi - y)
    return math.atan2(math.sin(y), math.cos(y))


_areas = {}      # game folder -> the arrival points table, read once (the table is the game's; a build that moves one restarts nothing here)


def known_areas(game):
    """the map names Link can be put in (the arrival points table's areas), each arrival point with its place and facing (radians about Y)"""
    k = getattr(game, "folder", None) or id(game)
    if k in _areas: return _areas[k]
    try:
        root = byml.read(game.read("Banc/BancBasedResource/StartPos.byml.zs")[0])[1]
        out = [{"name": a, "words": area_words(a), "points": [{"name": n, "pos": [float(c) for c in p["Trans"]], "facing": facing_of(p)}
                                                             for n, p in root[a].items() if "Trans" in p]}
               for a in sorted(root, key=str.lower)]
    except Exception:
        return []
    _areas[k] = out
    return out


# ------------------------------------------------------------------------------------------------- writing
CAPTION = {"PlayerStatus.CurrentRupee": "CaptionData.CurrentRupee", "PlayerStatus.Life": "CaptionData.Life", "PlayerStatus.MaxLife": "CaptionData.MaxLife",
           "PlayerStatus.MP": "CaptionData.MP", "PlayerStatus.MPMax": "CaptionData.MPMax", "PouchData.Item_Token_Gold.StockNum": "CaptionData.GoldToken"}


def _resolve(c, tab, nm_rev):
    if "hash" in c:
        try: return int(str(c["hash"]), 16)
        except ValueError: raise SaveError(400, "bad-change", "hash must be hex")
    n = c.get("name")
    if not isinstance(n, str) or not n: raise SaveError(400, "bad-change", "each change needs a name or a hash")
    return h_of(n)


def apply(s, tab, changes, cap_file=None, area_of=None):
    """the changes into a SaveFile (and the caption's matching numbers and items; where Link starts too, when `area_of(set)` names the set's area);
    [(name or hash, old, new)]"""
    nm = names()
    done = []
    mirrors = []
    for c in changes:
        if not isinstance(c, dict): raise SaveError(400, "bad-change", "each change is {name | hash, value}")
        h = _resolve(c, tab, None)
        t = tab.get(h)
        if t is None or t["file"] != 0 or h not in s.at: raise SaveError(400, "no-flag", "%s is not a saved flag of this game" % (c.get("name") or c.get("hash")))
        old = s.get(h, t)
        s.set(h, c.get("value"), t)
        new = s.get(h, t)
        if old != new:
            done.append((c.get("name") or nm.get(h) or "%08x" % h, old, new))
            if t["type"] in ("String32", "String64", "Vector3"): mirrors.append((h, t["type"], old, new))
        n = c.get("name") or nm.get(h)
        if cap_file is not None and n:
            cn = CAPTION.get(n) or ("CaptionData.Item." + n[6:] if n.startswith("IsGet.") else None)
            ch = h_of(cn) if cn else None
            if ch in cap_file.at:
                try: cap_file.set(ch, c.get("value"), tab.get(ch))
                except SaveError: pass
    # (where Link starts, changed: the file screen says the new place; a design decision, 2026-11-18)
    if cap_file is not None:
        hb, hp = h_of("Sequence_CurrentBanc"), h_of("PlayerStatus.SavePos")
        for h, typ, old, new in mirrors:
            try:
                if h == hb and area_of:
                    area = area_of(new)
                    if area:
                        for ch, v in ((h_of("CaptionData.LocationName"), area), (CAP_SET, "%s/%s" % (area, new))):
                            if ch in cap_file.at: cap_file.set(ch, v, tab.get(ch))
                elif h == hp and h_of("CaptionData.Pos") in cap_file.at:
                    cap_file.set(h_of("CaptionData.Pos"), new, tab.get(h_of("CaptionData.Pos")))
            except SaveError:
                pass
    # (the area and the position are kept twice in the save (unnamed copies): a copy holding the old value gets the new one too)
    for h, typ, old, new in mirrors:
        for h2, (o, k) in s.at.items():
            if h2 == h or k != typ or h2 in nm: continue
            t2 = tab.get(h2)
            if not t2 or t2["file"] != 0: continue
            v = s.get(h2, t2)
            if v == old or (typ == "Vector3" and isinstance(v, list) and all(abs(a - b) < 1e-4 for a, b in zip(v, old))):
                s.set(h2, new, t2)
        if typ == "String64":      # (its 32-letter copy; not 0x4a6bdb7d: it holds "DreamWorld" or nothing, not the map, tasks/LOAD_ZONES.md)
            for h2, (o, k) in s.at.items():
                if k == "String32" and h2 not in nm and h2 != 0x4a6bdb7d and s.get(h2) == old and len(new.encode()) < 32: s.set(h2, new, tab.get(h2))
    # (the start spot moved: the pause screen's map marker goes with it, and Link starts on foot, tasks/LOAD_ZONES.md Part 1)
    hp = h_of("PlayerStatus.SavePos")
    for h, typ, old, new in mirrors:
        if h != hp: continue
        for n2, v2 in (("Player_Pos_For_Map", new), ("Horse_IsRide", False)):
            h2 = h_of(n2)
            if h2 in s.at and tab.get(h2) and tab[h2]["file"] == 0:
                was = s.get(h2, tab[h2])
                s.set(h2, v2, tab[h2])
                if was != s.get(h2, tab[h2]): done.append((n2, was, s.get(h2, tab[h2])))
    return done


def backup(slot_dir, key):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = os.path.join(BACKUPS, *key.split("/"), stamp)
    n = 0
    while os.path.exists(dst):
        n += 1
        dst = os.path.join(BACKUPS, *key.split("/"), "%s-%d" % (stamp, n))
    os.makedirs(dst)
    for f in ("progress.sav", "caption.sav"):
        src = os.path.join(slot_dir, f)
        if os.path.isfile(src): shutil.copy2(src, os.path.join(dst, f))
    return os.path.basename(dst)


def _write(path, data, keep_time):
    tmp = path + ".zmtmp"
    with open(tmp, "wb") as f: f.write(data)
    os.replace(tmp, path)
    if keep_time is not None: os.utime(path, (keep_time, keep_time))
    for k in [k for k in _caps if k[0] == path]: del _caps[k]      # (its time is kept as it was: the file screen's copy is read again)


def _area_of(game, set_name):
    """the area folder (Banc/<area>) that holds a layout set, or None"""
    from .level import areas
    for a in areas(game):
        if any(r["name"] == set_name for r in a["sets"]): return a["name"]
    return None


def save(game_folder, game, key, changes, running=False):
    """the changes written into the slot, a backup of it first. With the game open too (a design decision, 2026-11-19): the file is written all the same, and the answer says so ("gameRunning"): the open game keeps its own copy, so it sees the changes once
    the save is loaded again from its title screen, and a save the game makes first writes over them"""
    if not isinstance(changes, list) or not changes: raise SaveError(400, "bad-body", "nothing to change")
    p = slot_path(game_folder, key)
    tab = table(game)
    prog = os.path.join(p, "progress.sav")
    capt = os.path.join(p, "caption.sav")
    s = SaveFile(read_copy(prog))
    c = SaveFile(read_copy(capt)) if os.path.isfile(capt) else None
    before = bytes(s.b)
    done = apply(s, tab, changes, c, lambda st: _area_of(game, st))
    if not done: return {"written": [], "backup": None, "model": model(game_folder, game, key)}
    if len(s.b) != len(before) or SaveFile(s.b).at.keys() != SaveFile(before).at.keys(): raise SaveError(500, "bad-write", "the save would change shape: nothing written")
    stamp = backup(p, key)
    t0 = os.path.getmtime(prog)
    _write(prog, bytes(s.b), t0)
    if c is not None: _write(capt, bytes(c.b), os.path.getmtime(capt))
    return {"written": [{"name": n, "old": o, "new": v} for n, o, v in done], "backup": stamp, "model": model(game_folder, game, key), "gameRunning": bool(running)}


def backups(key):
    d = os.path.join(BACKUPS, *key.split("/"))
    if not os.path.isdir(d): return []
    out = [{"stamp": f, "savedAt": os.path.getmtime(os.path.join(d, f, "progress.sav"))} for f in os.listdir(d) if os.path.isfile(os.path.join(d, f, "progress.sav"))]
    return sorted(out, key=lambda b: b["stamp"], reverse=True)


def restore(game_folder, key, stamp, running=False):
    """a backup put back in the slot (with the game open too, as save)"""
    p = slot_path(game_folder, key)
    if not re.fullmatch(r"\d{8}-\d{6}(-\d+)?", str(stamp or "")): raise SaveError(400, "bad-stamp", "no such backup")
    src = os.path.join(BACKUPS, *key.split("/"), stamp)
    if not os.path.isfile(os.path.join(src, "progress.sav")): raise SaveError(404, "no-backup", "no such backup")
    SaveFile(open(os.path.join(src, "progress.sav"), "rb").read())      # (a readable save, or nothing is put back)
    now = backup(p, key)
    for f in ("progress.sav", "caption.sav"):
        if os.path.isfile(os.path.join(src, f)): shutil.copy2(os.path.join(src, f), os.path.join(p, f))
    return {"restored": stamp, "backup": now, "gameRunning": bool(running)}


# ------------------------------------------------------------------------------------------------- routes
def routes(ApiError, game_running):
    from .files import Game

    def folder():
        from . import runner
        return runner.current()["folder"]

    def wrap(fn):
        def run(q, body):
            try:
                return fn(q, body)
            except SaveError as e:
                raise ApiError(e.status, e.code, e.message)
        return run

    def game():
        return Game(folder())

    def list_(q, body): return 200, {"folder": save_root(folder()), "slots": slots(folder(), game()), "gameRunning": bool(game_running())}

    def get(q, body):
        m = model(folder(), game(), q.get("key"))
        m["gameRunning"] = bool(game_running())
        m["backups"] = backups(q.get("key"))
        return 200, m

    def post(q, body):
        if not isinstance(body, dict): raise SaveError(400, "bad-body", "the body must be a JSON object")
        r = save(folder(), game(), body.get("key"), body.get("changes"), bool(game_running()))
        r["model"]["backups"] = backups(body.get("key"))
        r["model"]["gameRunning"] = bool(game_running())
        return 200, r

    def get_picture(q, body):
        jpg = picture(folder(), game(), q.get("key"))
        if not jpg: raise SaveError(404, "no-picture", "this save has no picture")
        out = _Jpeg(jpg)
        out.headers = [("Cache-Control", "private, max-age=31536000, immutable")]      # (the page asks with the file's time in the address: a new save, a new address)
        return 200, out

    def list_backups(q, body):
        slot_path(folder(), q.get("key"))
        return 200, {"backups": backups(q.get("key"))}

    def post_restore(q, body):
        if not isinstance(body, dict): raise SaveError(400, "bad-body", "the body must be a JSON object")
        r = restore(folder(), body.get("key"), body.get("stamp"), bool(game_running()))
        return 200, r

    def post_open(q, body): return 200, {"folder": open_saves(folder())}

    return {k: wrap(v) for k, v in {("GET", "/api/saves"): list_, ("GET", "/api/save"): get, ("POST", "/api/save"): post, ("POST", "/api/saves/open"): post_open,
                                     ("GET", "/api/save/backups"): list_backups, ("POST", "/api/save/restore"): post_restore,
                                     ("GET", "/api/save/picture"): get_picture}.items()}


class _Jpeg(bytes):
    ctype = "image/jpeg"

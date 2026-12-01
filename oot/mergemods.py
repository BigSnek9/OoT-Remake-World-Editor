r"""Several mods at once: the merged copy of the files they share (tasks/MODS_THAT_STACK.md).

The game never merges: when two enabled mods ship the same file, the mod whose folder sorts last wins the WHOLE file, and the
other mod's changes to it are lost (a person from mod A, a flag from mod B: one of them is gone). So, the way
mods\zz_SizeTable\ already writes the one size table, this writes ONE merged copy of every shared file into mods\zz_Merged\
(it sorts after every mod and before zz_SizeTable, so its copy is used and the size table sizes it):

    the actor tables (RSDB/*.rstbl)     rows by __RowId: a row one mod adds or changes is kept; rows sorted as the game's
    the thing tags (RSDB/Tag)           a row per thing name (the tag list must be the game's)
    the flag table (GameDataList)       rows by name hash per kind; the save-size numbers worked out again
    the text archives (Mals/*.sarc)     per message file, then per message label
    a map (Banc/**/*.bcett)             pieces by Hash (a piece one mod deletes is deleted); other parts whole
    the arrival points (StartPos)       per area and point name
    anything else                       whole file: the mod that comes last wins (a "clash", said in plain words)

Each mod's version is compared with the GAME's own file, so only what a mod really changed counts: two mods that each add a
row both keep it; two that change the same row differently clash, and the later one wins that row. Mods are in the game's order
(folder names, ignoring case) unless the user set another on the My mods page (zeldamaker-order.json in zz_Merged), and Play's
slot (EditorPlaytest) always comes last: what is being play-tested wins.

Off mods ("_" or "-" in front of the folder name, as the game skips them), hidden folders, zz_Merged and zz_SizeTable are not
read. Nothing in any mod's own folder is ever written; the game's romfs is only read. zz_Merged is rebuilt whole each time
(beside it, then swapped in), and removed when nothing is shared and no order is set.

`rebuild(game_mods, game)` -> {"merged": [...], "clashes": [...], "problems": [...], "order": [...]}"""
import bisect
import hashlib
import json
import os
import re
import shutil
import time
import uuid

from . import byml
from .files import frame_dict_id, sarc_read, sarc_write

MERGED = "zz_Merged"
SIZE_TABLE = "zz_SizeTable"
PLAYTEST = "EditorPlaytest"
MARKER = ".map-editor-merged.json"
ORDER = "zeldamaker-order.json"
MANIFEST = "zeldamaker.json"
MADE_BY = "oot-map-editor"
SIZE_FILE = re.compile(r"system/resource/[^/]+\.rsizetable\.zs", re.I)


class MergeError(Exception):
    pass


# --------------------------------------------------------------------------------------------- the mods and their order
def plain_name(folder):
    """a folder's mod name: without the "_" that switches it off"""
    return folder[1:] if folder[:1] == "_" else folder


def is_mod_folder(name):
    return not (name[:1] in ".-" or name.lower() in (MERGED.lower(), SIZE_TABLE.lower()) or name == "__pycache__")


def folders(game_mods):
    """[{folder, name, on, play, path}] every mod folder in mods\\ (on and off; not the editor's own merged and size folders)"""
    out = []
    if not os.path.isdir(game_mods): return out
    for f in os.listdir(game_mods):
        p = os.path.join(game_mods, f)
        if not os.path.isdir(p) or not is_mod_folder(f): continue
        name = plain_name(f)
        out.append({"folder": f, "name": name, "on": f[:1] != "_", "play": name.lower() == PLAYTEST.lower(), "path": p})
    return out


def saved_order(game_mods):
    """the order the user set (mod names, first loses to later), or []"""
    try:
        with open(os.path.join(game_mods, MERGED, ORDER), encoding="utf-8") as f: o = json.load(f)
        return [str(n) for n in o.get("order", [])] if isinstance(o, dict) else []
    except (OSError, ValueError):
        return []


def ordered(mods, order):
    """mods in loading order: the saved order first (in it), then the rest by name as the game sorts; Play's slot always last"""
    at = {n.lower(): i for i, n in enumerate(order)}
    return sorted(mods, key=lambda m: (m["play"], at.get(m["name"].lower(), len(at)), m["name"].lower()))


def romfs_files(path):
    """{rel lower: rel} of a mod's romfs files ("/" separated, under romfs/)"""
    root = os.path.join(path, "romfs")
    out = {}
    for dp, _, fs in os.walk(root):
        for f in fs:
            rel = os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/")
            out[rel.lower()] = rel
    return out


def sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------------------------------------- plain words
def words(s):
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return s.replace("_", " ").strip()


def area_words(name):
    m = re.fullmatch(r"(.+?)_(Adult|Child)(?:_(.*))?", name)
    if not m: return words(name)
    return "%s (%s%s)" % (words(m.group(1)), m.group(2).lower(), ", " + words(m.group(3)).lower() if m.group(3) else "")


LANG = {"USen": "English (US)", "EUen": "English (UK)", "USfr": "French (Canada)", "EUfr": "French", "EUde": "German", "EUes": "Spanish",
        "USes": "Spanish (Latin America)", "EUit": "Italian", "EUnl": "Dutch", "EUpl": "Polish", "EUru": "Russian", "JPja": "Japanese",
        "KRko": "Korean", "CNzh": "Chinese (simplified)", "TWzh": "Chinese (traditional)", "USpt": "Portuguese"}
TABLES = {"ActorInfo": "the list of game things", "GameActorInfo": "the game things' settings", "Tag": "the things' tags",
          "PouchActorInfo": "the items list", "Location": "the place names", "UIScreen": "the menu screens"}


def file_words(rel):
    """a romfs file in plain words: "the Kokiri Forest (child) map", "the game's text (English (US))" ..."""
    p = rel.split("/")
    if p[0] == "RSDB": return TABLES.get(p[-1].split(".")[0], "the %s table" % words(p[-1].split(".")[0]))
    if p[0] == "GameData": return "the saved flags table"
    if p[0] == "Mals": return "the game's text (%s)" % LANG.get(p[-1].split(".")[0], p[-1].split(".")[0])
    if rel == "Banc/BancBasedResource/StartPos.byml.zs": return "the arrival points"
    if p[0] == "Banc" and rel.endswith(".bcett.byml.zs"):
        stem = p[-1].split(".")[0]
        area = re.sub(r"_(Static|Dynamic)$", "", stem)
        return "the %s map" % area_words(area)
    if p[0] == "Foliage": return "the grass and plants of %s" % area_words(p[-2]) if len(p) > 2 else "the grass and plants"
    if p[0] == "Phive" and "/StaticCompoundBody/" in "/" + rel: return "the ground collision of %s" % words(p[-1].split(".")[0])
    if p[0] == "Pack" and p[1:2] == ["Actor"]: return "the thing %s" % p[-1].split(".")[0]
    if p[0] == "Model": return "the model %s" % p[-1].split(".")[0]
    if p[0] == "Logic": return "the behaviour %s" % p[-1].split(".")[0]
    return "the file " + rel


def describe(path, game=None):
    """what a mod's files add or change, in short plain lines (for its card): ["Changes the Kokiri Forest (child) map", "Adds 3 new things", ...]"""
    files = sorted(romfs_files(path).values())
    areas, new_things, models, logic, text, other = set(), 0, 0, 0, False, 0
    flags = tables = False
    for rel in files:
        p = rel.split("/")
        if p[0] == "Banc" and rel.endswith(".bcett.byml.zs"): areas.add(area_words(re.sub(r"_(Static|Dynamic)$", "", p[-1].split(".")[0])))
        elif p[0] == "Pack" and p[1:2] == ["Actor"]:
            if game is None or not os.path.isfile(game.path(rel)): new_things += 1
        elif p[0] == "Model": models += 1
        elif p[0] == "Logic": logic += 1
        elif p[0] == "Mals": text = True
        elif p[0] == "GameData": flags = True
        elif p[0] == "RSDB": tables = True
        elif p[0] in ("Foliage", "Phive", "System"): pass
        else: other += 1
    out = []
    if areas: out.append("Changes the %s map%s" % (", ".join(sorted(areas)[:3]) + (" and %d more" % (len(areas) - 3) if len(areas) > 3 else ""), "s" if len(areas) > 1 else ""))
    if new_things: out.append("Adds %d new thing%s" % (new_things, "s" if new_things > 1 else ""))
    if models: out.append("%d model%s" % (models, "s" if models > 1 else ""))
    if logic: out.append("%d behaviour%s" % (logic, "s" if logic > 1 else ""))
    if text: out.append("Changes text")
    if flags: out.append("Adds saved flags")
    if tables and not new_things: out.append("Changes things' settings")
    if other: out.append("%d other file%s" % (other, "s" if other > 1 else ""))
    return out


# ------------------------------------------------------------------------------------------------- merging
class Merge:
    """one shared file: the game's version and each mod's (in order); merges into one, noting clashes"""

    def __init__(self, rel, game, versions):
        self.rel, self.game, self.versions = rel, game, versions      # versions: [(mod name, raw bytes)]
        self.clashes = []

    def clash(self, what, a, b, winner=None):
        self.clashes.append({"file": self.rel, "what": what, "mods": [a, b], "winner": winner or b})

    def base(self):
        """(decompressed game data or None, dict id)"""
        p = self.game.path(self.rel)
        if not os.path.isfile(p): return None, None
        return self.game.read(self.rel)

    def unpack(self, raw):
        return self.game.decompress(raw) if self.rel.endswith(".zs") else raw

    def pack(self, data, did):
        if not self.rel.endswith(".zs"): return data
        if did is None: did = frame_dict_id(self.versions[-1][1])
        return self.game.compress(data, did)

    # (the generic three-way merge of keyed items against the game's)
    def keyed(self, base_items, mod_items, label, removals=True, eq=None):
        """base_items: [(key, value)] the game's; mod_items: [(mod, [(key, value)])]. -> [(key, value)] merged, game's order then new ones"""
        eq = eq or (lambda a, b: byml.same(a, b) is None)
        base = dict(base_items)
        out = dict(base_items)
        owner = {}
        for mod, items in mod_items:
            seen = set()
            for k, v in items:
                seen.add(k)
                if k in base and eq(v, base[k]): continue
                if k in owner and (k not in out or not eq(out[k], v)): self.clash(label(k), owner[k], mod)
                out[k] = v
                owner[k] = mod
            if removals:
                for k in base:
                    if k in seen or k not in out: continue
                    if k in owner: self.clash(label(k), owner[k], mod)
                    del out[k]
                    owner[k] = mod
        return list(out.items())

    def whole(self):
        """last wins; a clash with each earlier mod whose content differs"""
        last_mod, last = self.versions[-1]
        data = self.unpack(last)
        for mod, raw in self.versions[:-1]:
            if self.unpack(raw) != data: self.clash("the whole file", mod, last_mod)
        return last

    def run(self):
        k = kind(self.rel)
        try:
            return getattr(self, "m_" + k)() if k != "whole" else self.whole(), k
        except Exception as e:      # (a file we cannot read as its kind: as the game would, the last one wins)
            self.clashes = []
            out = self.whole()
            return out, "whole (%s: %s)" % (k, e)

    def m_rsdb(self):
        b, did = self.base()
        if b is None: return self.whole()
        v, base_rows, be = byml.read(b)
        mods = [(m, [(bytes(str(r["__RowId"]), "utf-8"), r) for r in byml.read(self.unpack(raw))[1]]) for m, raw in self.versions]
        rows = self.keyed([(str(r["__RowId"]).encode(), r) for r in base_rows], mods, lambda k: "the row %s" % k.decode())
        rows.sort(key=lambda kv: kv[0])
        return self.pack(byml.write([r for _, r in rows], v, be), did)

    def m_tag(self):
        from .tags import PREFIX, SUFFIX, TagTable
        b, did = self.base()
        if b is None: return self.whole()
        t = TagTable(b)
        base_rows = {n: t.rows[i] for n, i in t.index.items()}
        owner = {}
        for mod, raw in self.versions:
            m = TagTable(self.unpack(raw))
            if m.tags != t.tags: raise MergeError("its tag list is not the game's")
            for n, i in m.index.items():
                row = m.rows[i]
                if base_rows.get(n) == row: continue
                if n in owner and t.rows[t.index[n]] != row: self.clash("the tags of %s" % n, owner[n], mod)
                if n in t.index: t.rows[t.index[n]] = row
                else:
                    pos = bisect.bisect_left(t.names, n, 0, t.sorted_len)
                    t.names.insert(pos, n); t.fix.insert(pos, (PREFIX, SUFFIX)); t.rows.insert(pos, row)
                    t.sorted_len += 1
                    t.index = {nm: j for j, nm in enumerate(t.names) if t.fix[j] == (PREFIX, SUFFIX)}
                owner[n] = mod
        return self.pack(t.encode(), did)

    def m_gamedata(self):
        b, did = self.base()
        if b is None: return self.whole()
        v, root, be = byml.read(b)
        names = flag_names()
        mods = [(m, byml.read(self.unpack(raw))[1]) for m, raw in self.versions]
        for typ, rows in root["Data"].items():
            key = lambda r: int(r["Hash"]) if "Hash" in r else None
            if any(key(r) is None for r in rows): continue
            got = self.keyed([(key(r), r) for r in rows], [(m, [(key(r), r) for r in mr["Data"].get(typ, [])]) for m, mr in mods],
                             lambda h: "the flag %s" % names.get(h, "%08x" % h), removals=False)
            rows[:] = [r for _, r in got]
        from .savedflags import _meta
        _meta().recompute(root)
        return self.pack(byml.write(root, v, be), did)

    def m_mals(self):
        from . import msbt
        b, did = self.base()
        base = sarc_read(b) if b is not None else {}
        out = dict(base)
        per = {}      # (message file -> [(mod, bytes)] of the mods that changed it)
        for mod, raw in self.versions:
            for name, data in sarc_read(self.unpack(raw)).items():
                if base.get(name) == data: continue
                per.setdefault(name, []).append((mod, data))
        for name, vs in per.items():
            if len({d for _, d in vs}) == 1: out[name] = vs[-1][1]; continue
            bm = msbt.read(base[name]) if name in base else msbt.Msbt({})
            items = self.keyed(list(bm.messages.items()), [(m, list(msbt.read(d).messages.items())) for m, d in vs],
                               lambda lab: "the text %s (%s)" % (lab, name.split(".")[0]), removals=False, eq=lambda a, b: a == b)
            out[name] = msbt.write(msbt.Msbt(dict(items), bm.buckets))
        return self.pack(sarc_write(out), did)

    def m_banc(self):
        b, did = self.base()
        if b is None: return self.whole()
        v, root, be = byml.read(b)
        mods = [(m, byml.read(self.unpack(raw))[1]) for m, raw in self.versions]
        name = lambda a: "the %s object %s" % (words(str(a.get("Gyaml", "?"))), "%016x" % int(a["Hash"]))
        hashes = {int(a["Hash"]): a for a in root.get("Actors", [])}
        actors = self.keyed([(int(a["Hash"]), a) for a in root.get("Actors", [])],
                            [(m, [(int(a["Hash"]), a) for a in mr.get("Actors", [])]) for m, mr in mods],
                            lambda h: name(hashes.get(h) or next((a for _, mr in mods for a in mr.get("Actors", []) if int(a["Hash"]) == h), {"Hash": h})))
        others = self.keyed([(k, val) for k, val in root.items() if k != "Actors"],
                            [(m, [(k, val) for k, val in mr.items() if k != "Actors"]) for m, mr in mods], lambda k: "the map's %s" % k)
        new = byml.Node() if isinstance(root, byml.Node) else {}
        for k, val in others: new[k] = val
        if "Actors" in root or any("Actors" in mr for _, mr in mods): new["Actors"] = [a for _, a in actors]
        order = [k for k in root.keys() if k in new] + [k for k in new if k not in root]      # (the game's key order)
        out = byml.Node() if isinstance(root, byml.Node) else {}
        for k in order: out[k] = new[k]
        keep_order(out, root)
        return self.pack(byml.write(out, v, be), did)

    def m_startpos(self):
        b, did = self.base()
        if b is None: return self.whole()
        v, root, be = byml.read(b)
        flat = lambda r: [((a, n), p) for a, pts in r.items() for n, p in pts.items()]
        got = self.keyed(flat(root), [(m, flat(byml.read(self.unpack(raw))[1])) for m, raw in self.versions],
                         lambda k: "the arrival point %s in %s" % (k[1], area_words(k[0])), removals=False)
        out = byml.Node() if isinstance(root, byml.Node) else {}
        for (a, n), p in got:
            if a not in out: out[a] = byml.Node() if isinstance(root, byml.Node) else {}
            out[a][n] = p
        keep_order(out, root)
        for a in out:
            if a in root: keep_order(out[a], root[a])
        return self.pack(byml.write(out, v, be), did)


def keep_order(new, base):
    """a new Node keeps the game's file order of its children (byml.Node.order), new keys after"""
    if not isinstance(new, byml.Node): return
    known = [k for k in (getattr(base, "order", None) or []) if k in new]
    new.order = known + [k for k in new if k not in set(known)] if known else None


def kind(rel):
    if re.fullmatch(r"RSDB/Tag\.Product\.\d+\.rstbl\.byml\.zs", rel): return "tag"
    if re.fullmatch(r"RSDB/[^/]+\.rstbl\.byml\.zs", rel): return "rsdb"
    if re.fullmatch(r"GameData/GameDataList\.[^/]+\.byml\.zs", rel): return "gamedata"
    if re.fullmatch(r"Mals/[^/]+\.sarc\.zs", rel): return "mals"
    if rel == "Banc/BancBasedResource/StartPos.byml.zs": return "startpos"
    if re.fullmatch(r"Banc/.+\.bcett\.byml\.zs", rel): return "banc"
    return "whole"


_names = None


def flag_names():
    """{hash: name} of the recovered flag names (kit/flag_names.csv), for clash sentences"""
    global _names
    if _names is None:
        _names = {}
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit", "flag_names.csv")
        try:
            import csv
            with open(p, encoding="utf-8") as f:
                for r in csv.DictReader(f): _names[int(r["hash"], 0) if r["hash"].startswith("0x") else int(r["hash"])] = r["name"]
        except (OSError, ValueError, KeyError):
            pass
    return _names


def sentence(c):
    """a clash in plain words"""
    a, b = c["mods"]
    loser = a if c["winner"] == b else b
    if c["what"] == "the whole file":
        return "%s and %s both change %s, which cannot be mixed: %s's copy is used, so %s's changes to it are lost." % (a, b, file_words(c["file"]), c["winner"], loser)
    return "%s and %s both change %s in %s: %s's is used." % (a, b, c["what"], file_words(c["file"]), c["winner"])


# ------------------------------------------------------------------------------------------------- the plan, the folder
def plan(game_mods):
    """(enabled mods in order, {rel lower: [(mod, rel, path)]} of the files two or more of them ship with different contents)"""
    mods = ordered([m for m in folders(game_mods) if m["on"]], saved_order(game_mods))
    by = {}
    for m in mods:
        for low, rel in romfs_files(m["path"]).items():
            if SIZE_FILE.fullmatch(low): continue     # (the size table: zz_SizeTable writes the one copy)
            by.setdefault(low, []).append((m["name"], rel, os.path.join(m["path"], "romfs", *rel.split("/"))))
    shared = {}
    for low, vs in by.items():
        if len(vs) < 2: continue
        if len({sha1(p) for _, _, p in vs}) > 1: shared[low] = vs
    return mods, shared


def fingerprint(game_mods):
    """what a merge is made from: the enabled mods, their order and their files (name, size, time). My mods compares it with the
    merged folder's to say "mods changed since they were mixed" when they differ"""
    h = hashlib.sha1()
    for m in ordered([m for m in folders(game_mods) if m["on"]], saved_order(game_mods)):
        h.update(m["name"].lower().encode() + b"\0")
        root = os.path.join(m["path"], "romfs")
        for dp, _, fs in sorted(os.walk(root)):
            for f in sorted(fs):
                st = os.stat(os.path.join(dp, f))
                h.update(("%s|%d|%d\0" % (os.path.relpath(os.path.join(dp, f), root).lower(), st.st_size, int(st.st_mtime))).encode())
    return h.hexdigest()


def _ours(path):
    try:
        with open(os.path.join(path, MARKER), encoding="utf-8") as f: return json.load(f).get("madeBy") == MADE_BY
    except (OSError, ValueError, AttributeError):
        return False


def rebuild(game_mods, game):
    r"""write mods\zz_Merged\ for the enabled mods now in mods\ (see the top); {merged, clashes, problems, order}"""
    final = os.path.join(game_mods, MERGED)
    if os.path.isdir(final) and not _ours(final) and os.listdir(final):
        return {"merged": [], "clashes": [], "order": [], "problems": [{"level": "blocks", "code": "merged-not-ours",
                "message": "mods\\%s exists but was not made by the editor: shared files were not merged. Move or rename that folder." % MERGED}]}
    order = saved_order(game_mods)
    mods, shared = plan(game_mods)
    merged, clashes, problems = [], [], []
    if not shared and not order:
        if os.path.isdir(final): _remove(final, game_mods)
        return {"merged": [], "clashes": [], "problems": [], "order": [m["name"] for m in mods]}
    tmp = os.path.join(game_mods, "-%s.building-%s" % (MERGED, uuid.uuid4().hex[:8]))     # ("-": the game and the size table skip it)
    try:
        os.makedirs(tmp)
        for low, vs in sorted(shared.items()):
            rel = vs[-1][1]
            versions = []
            for mod, _, p in vs:
                with open(p, "rb") as f: versions.append((mod, f.read()))
            m = Merge(rel, game, versions)
            try:
                data, how = m.run()
            except Exception as e:     # (even the whole file failed: leave this file to the game's own rule)
                problems.append({"level": "likely", "code": "merge-failed", "file": rel, "message": "%s could not be merged (%s): the last mod's copy is used" % (file_words(rel), e)})
                continue
            out = os.path.join(tmp, "romfs", *rel.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f: f.write(data)
            for c in m.clashes: c["message"] = sentence(c)
            clashes += m.clashes
            merged.append({"file": rel, "words": file_words(rel), "kind": how, "mods": [mod for mod, _, _ in vs], "clashes": len(m.clashes)})
        if order:
            with open(os.path.join(tmp, ORDER), "w", encoding="utf-8") as f: json.dump({"order": order}, f, indent=1)
        with open(os.path.join(tmp, MARKER), "w", encoding="utf-8") as f:
            json.dump({"madeBy": MADE_BY, "builtAt": time.strftime("%Y-%m-%dT%H:%M:%S"), "fingerprint": fingerprint(game_mods), "order": [m["name"] for m in mods],
                       "merged": merged, "clashes": clashes}, f, indent=1)
        _swap(tmp, final, game_mods)
    finally:
        if os.path.isdir(tmp): shutil.rmtree(tmp, ignore_errors=True)
    return {"merged": merged, "clashes": clashes, "problems": problems, "order": [m["name"] for m in mods]}


def last_report(game_mods):
    """what the last rebuild wrote (its marker), or None"""
    try:
        with open(os.path.join(game_mods, MERGED, MARKER), encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError):
        return None


def _remove(path, game_mods):
    aside = os.path.join(game_mods, "-%s.old-%s" % (MERGED, uuid.uuid4().hex[:8]))
    os.replace(path, aside)
    shutil.rmtree(aside, ignore_errors=True)


def _swap(tmp, final, game_mods):
    old = None
    if os.path.isdir(final):
        old = os.path.join(game_mods, "-%s.old-%s" % (MERGED, uuid.uuid4().hex[:8]))
        for i in range(20):
            try:
                os.replace(final, old); break
            except PermissionError:
                if i == 19: raise
                time.sleep(0.05 * (i + 1))
    try:
        os.replace(tmp, final)
    except OSError:
        if old: os.replace(old, final)
        raise
    if old: shutil.rmtree(old, ignore_errors=True)


def set_order(game_mods, names):
    """save the user's order (mod names, earliest first; later ones win); the caller rebuilds"""
    names = [str(n) for n in names if isinstance(n, str) and n.strip()]
    final = os.path.join(game_mods, MERGED)
    if os.path.isdir(final) and not _ours(final) and os.listdir(final): raise MergeError("mods\\%s was not made by the editor" % MERGED)
    os.makedirs(final, exist_ok=True)
    if not os.path.isfile(os.path.join(final, MARKER)):
        with open(os.path.join(final, MARKER), "w", encoding="utf-8") as f: json.dump({"madeBy": MADE_BY}, f)
    with open(os.path.join(final, ORDER), "w", encoding="utf-8") as f: json.dump({"order": names}, f, indent=1)


def write_manifest(path, name, build_no=None, game=None, editor=MADE_BY):
    """zeldamaker.json beside a mod's romfs: who made it, what it adds, and each file (own: only this mod has it in the game; shared:
    the game has it too, so other mods may change it as well)"""
    files = {}
    for rel in sorted(romfs_files(path).values()):
        p = os.path.join(path, "romfs", *rel.split("/"))
        files["romfs/" + rel] = {"kind": "shared" if game is not None and os.path.isfile(game.path(rel)) else "own", "sha1": sha1(p)}
    doc = {"format": "zeldamaker-mod", "version": 1, "id": name, "name": name, "modVersion": build_no, "editor": editor,
           "game": "HeyListen", "adds": describe(path, game), "files": files, "needs": [], "order": {"after": []}}
    with open(os.path.join(path, MANIFEST), "w", encoding="utf-8") as f: json.dump(doc, f, indent=1)
    return doc


def manifest(path):
    try:
        with open(os.path.join(path, MANIFEST), encoding="utf-8") as f: m = json.load(f)
        return m if isinstance(m, dict) and m.get("format") == "zeldamaker-mod" else None
    except (OSError, ValueError):
        return None

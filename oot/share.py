"""Share a level / open a shared level (MAKER 30 A4). UNTESTED in the game (files only).

`Share…` writes `<name>.zmaker`: a zip holding the level's change list, triggers, settings, text and pictures. It holds NO game files: the player who opens it builds it from their own game.

    manifest.json   {format "zmaker", version, name, modId, sharedAt, editor, counts{...}, note}
    level.json      the level document (changes incl. triggers/text/tunes, characters, any settings) without base / rev / savedAt
    pictures/<n>    optional: png / jpg / webp the level carries (projects/<name>/pictures/), at most 20 files of 2 MB

`Open a shared level…` imports one as a NEW project (never over an existing one): a free name, a fresh random modId (so the names we give its generated files, new hashes and
characters never clash with another level's), `base` cleared (it is the other player's game's fingerprint, not ours), and optionally builds it at once from the player's own files.
"""
import base64
import binascii
import datetime
import io
import json
import os
import re
import secrets
import shutil
import zipfile

from . import build
from .project import NAME_RE, PLAYTEST, RESERVED, StoreError, write_atomic

FORMAT = "zmaker"
VERSION = 1
NOTE = "Contains no game files: it is built from the player's own game when opened."
MAX_ZIP = 16 << 20       # (the same as a request body)
MAX_UNPACKED = 32 << 20
MAX_JSON = 8 << 20
MAX_PICTURES, MAX_PICTURE = 20, 2 << 20
PICTURE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}\.(png|jpg|jpeg|webp)", re.I)
MOD_ID_RE = re.compile(r"[0-9a-f]{6}")
EDITOR = "OoT Remake World Editor"      # (the name a user reads; the names inside the file formats stay: the ZeldaMaker folder of a mod's romfs, the .zmaker file)


class Download(bytes):
    """bytes a route sends as a file: `ctype` and `headers` are read by server.Handler.call"""
    ctype = "application/zip"
    headers = ()


def new_mod_id():
    return secrets.token_hex(3)


def file_name(name):
    """the download's file name: the level's name, safe to save as"""
    return re.sub(r"[^A-Za-z0-9 _-]", "_", str(name)).strip() or "level"


def pictures_of(folder):
    d = os.path.join(folder, "pictures")
    if not os.path.isdir(d): return []
    out = []
    for f in sorted(os.listdir(d), key=str.lower):
        p = os.path.join(d, f)
        if PICTURE_RE.fullmatch(f) and os.path.isfile(p) and os.path.getsize(p) <= MAX_PICTURE: out.append((f, p))
    return out[:MAX_PICTURES]


def counts(doc):
    ch = doc.get("changes", [])
    ops = {}
    for c in ch: ops[c.get("op")] = ops.get(c.get("op"), 0) + 1
    return {"changes": len(ch), "characters": len(doc.get("characters", [])), "added": ops.get("add", 0), "triggers": ops.get("trigger", 0), "text": ops.get("text", 0),
            "sets": sorted({c.get("set") for c in ch if isinstance(c.get("set"), str)})}


def export(store, name):
    """the `.zmaker` bytes of project `name` (a Download), with its Content-Disposition"""
    r = store.load(name, check_base=False)
    real, folder = store.folder(name)
    doc = {k: v for k, v in r["doc"].items() if k not in ("base", "rev", "savedAt")}
    doc.setdefault("modId", new_mod_id())    # (an old project with none: the copy carries one, the project is left as it is)
    pics = pictures_of(folder)
    manifest = {"format": FORMAT, "version": VERSION, "name": real, "modId": doc["modId"], "sharedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                "editor": EDITOR, "counts": counts(doc), "pictures": [f for f, _ in pics], "note": NOTE}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False))
        z.writestr("level.json", json.dumps(doc, indent=1, ensure_ascii=False))
        for f, p in pics:
            with open(p, "rb") as fh: z.writestr("pictures/" + f, fh.read())
    out = Download(buf.getvalue())
    out.headers = (("Content-Disposition", f'attachment; filename="{file_name(real)}.zmaker"'),)
    return out


# ----------------------------------------------------------------------------- Export: a mod folder to unzip into any game's mods
# (a design decision, 2026-11-17: anything exported can be shared and works in anyone's mod folder.) The `.zip` holds
#   <Mod>/romfs/...                   the built files (the game reads only this; tasks/MOD_FORMAT.md 3), and the mod's OWN size table
#                                     (System/Resource/...rsizetable.zs: the game's plus this mod): the GameBanana way, so the folder
#                                     works alone on an emulator and new Hookshot (2.2) merges it with other mods' (tasks/MOD_COMPAT.md 4)
#   <Mod>/zeldamaker.json             what the mod is and adds (My mods reads it)
#   <Mod>/<Mod>.zmaker                the level itself: Import opens the zip (or this) in the editor; the game ignores it
#   <Mod>/How to install.txt
#   zz_SizeTable/romfs/...            the one size table, worked out for the game plus this mod (MOD_FORMAT 4): HeyListen and Hookshot
#                                     before 2.2 use only the last mod's table; zz_ sorts last and size_table.py skips mods' own
#   zz_SizeTable/size_table.py        works it out again for every mod in that mods folder ...
#   zz_SizeTable/Update size table.bat  ... with a double-click, on the Python of the player's Hookshot or HeyListen builder
# No marker (.map-editor-mod.json): on someone else's PC the editor's Install must not take the folder for its own. No build.json
# (it holds this PC's paths). Built from the saved level (the last build when it is of that save), so the zip is what is saved now.
MOD_NAME_MAX = 32       # (short: every path stays well under Windows' 260 with room for the player's own game folder)
MOD_PATH_MAX = 180
SIZE_TABLE_DIR, MERGED_DIR = "zz_SizeTable", "zz_Merged"
SIZE_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "install", SIZE_TABLE_DIR, "size_table.py")
UPDATE_BAT = "Update size table.bat"
STORED = (".zs", ".zmaker", ".bfres", ".bntx", ".pack", ".sarc", ".png", ".jpg", ".jpeg", ".webp")

BAT = r"""@echo off
rem Works out the game's size table again for every mod in this mods folder (zz_SizeTable sorts last, so its table is the one
rem the game uses). Run it after adding or removing a mod. Uses the Python that comes with HeyListen's or Hookshot's builder.
setlocal
set PY=
for %%B in (HeyListenBuilder HookshotBuilder) do for /d %%V in ("%LOCALAPPDATA%\%%B\versions\*") do if not defined PY if exist "%%V\HookshotBuilder\tools\python\python.exe" ("%%V\HookshotBuilder\tools\python\python.exe" -c "import compression.zstd" >nul 2>&1 && set "PY=%%V\HookshotBuilder\tools\python\python.exe")
if defined PY (
  "%PY%" -X utf8 -I "%~dp0size_table.py"
) else (
  py -3.14 -X utf8 -I "%~dp0size_table.py"
)
if errorlevel 1 (
  echo.
  echo The size table was NOT updated. It needs Python 3.14: the one in HeyListen's or Hookshot's builder, or python.org's.
) else (
  echo.
  echo Done: the size table now covers every mod in this folder.
)
pause
"""

HOW_TO = """{name}
{line}
A mod made with the OoT Remake World Editor{built} for The Legend of Zelda: Ocarina of Time (Switch 2), game version 1.1.1 (update v131072).

Install on HeyListen, Hookshot or Longshot (PC)
  1. Close the game.
  2. Unzip everything into the game's mods folder (the "mods" folder next to HeyListen.exe, hookshot.exe or longshot.exe), so you get
       mods\\{folder}\\romfs\\...
       mods\\zz_SizeTable\\...
     If Windows asks to replace files in zz_SizeTable, say yes.
  3. If you have other mods too, double-click mods\\zz_SizeTable\\{bat} (it works out the size table for all of them).
     With no other mods you can skip this.
  4. Start the game.

Install on an emulator (Eden, Fritchii, Lichii and other yuzu-style ones)
  1. Copy only the {folder} folder into the game's mod folder (right-click the game, "Open Mod Data Location"), so you get
       ...\\load\\0400486024DEC000\\{folder}\\romfs\\...
     Leave zz_SizeTable out: the mod carries its own size table.
  2. Switch the mod on under Add-ons in the game's properties, and start the game.

Turn it off: rename the folder to _{folder} (a name starting with _ is skipped). Remove it: delete the folder, then run step 3.

Two mods that change the same game file: the game uses the copy of the one whose folder name sorts last.{shared}
The editor's My Mods window combines such files for you.

To open this mod in the editor: Options, Import, then pick the zip (or {folder}.zmaker in this folder).
"""


def mod_folder(real):
    """the mod's folder name in mods\\: the level's name, plain ASCII, not starting with - _ or . (the game would skip it), short"""
    n = re.sub(r"[^A-Za-z0-9 _-]", "", str(real))
    n = re.sub(r" +", " ", n).strip().lstrip("-_. ")[:MOD_NAME_MAX].rstrip(" .")
    if not n or n.upper() in RESERVED or n.lower() in (SIZE_TABLE_DIR.lower(), MERGED_DIR.lower(), PLAYTEST.lower()): n = "WorldEditorMod"
    return n


def _size_table(mods, romfs):
    """work out zz_SizeTable for the game plus the mods in `mods` (a temporary folder): its printed lines"""
    import contextlib
    import importlib.util
    here = os.path.join(mods, SIZE_TABLE_DIR)
    os.makedirs(here, exist_ok=True)
    shutil.copyfile(SIZE_SRC, os.path.join(here, "size_table.py"))
    spec = importlib.util.spec_from_file_location("zm_export_size_table", os.path.join(here, "size_table.py"))
    st = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(st)
    st.HERE, st.MODS, st.ROMFS = here, mods, romfs
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out): st.main()
    except SystemExit as e:
        raise StoreError(500, "size-table", f"the game's list of file sizes could not be worked out: {e}")
    return out.getvalue().splitlines()


def build_options(body):
    """Play's two experimental options as a request says them, for Export: {"ground_light", "walk_map"}, each True only when the request switches
    it on ({"groundLight": true}, {"walkMap": true}). EXPORT BUILDS THE MOD AS PLAY WOULD RIGHT NOW (a design decision, 2026-12-01): what was
    tested is what is shared. Until then Export always baked the ground's light, whatever Play did. A request that says nothing of them, as an
    older page's, bakes no light and remakes no walk map: both are off unless switched on"""
    b = body if isinstance(body, dict) else {}
    return {"ground_light": b.get("groundLight") is True, "walk_map": b.get("walkMap") is True}


def made_as(info):
    """(ground light baked, walk map remade) of a build report. One from before 2026-12-01 says neither: it was made with its light baked and
    no walk map remade, as every build to keep was"""
    return bool(info.get("groundLight", True)), bool(info.get("walkMap", False))


def _built(store, real, ground_light=False, walk_map=False):
    """(the build report of project `real` as saved now, whether it was the last build reused): the last build when it is of that save AND was
    made the way asked for (build_options), as Install takes it; else built again (a level that can't build says "Can't export yet: ...")"""
    rev = store.load(real, check_base=False)["rev"]
    try:
        with open(os.path.join(store.out, real, "build.json"), encoding="utf-8") as f: info = json.load(f)
        if (isinstance(info, dict) and int(info.get("rev") or 0) == rev and made_as(info) == (bool(ground_light), bool(walk_map))
                and os.path.isdir(os.path.join(store.out, real, "romfs"))): return info, True
    except (OSError, ValueError, TypeError):
        pass
    try:
        return store.build(real, ground_light=bool(ground_light), walk_map=bool(walk_map)), False
    except StoreError as e:
        if e.code == "blocked": e.message = re.sub(r"^Can't play yet", "Can't export yet", e.message)
        raise


# what the Export window shows (a design decision, 2026-11-18: how many changes, which maps, how many of what type, the file size, the size
# table, tidily, with a foot note that it is untested)
OPS = (("add", "Objects added"), ("move", "Moved"), ("delete", "Removed"), ("set", "Settings changed"), ("tune", "Tuned"), ("trigger", "Triggers"),
       ("text", "Text"), ("rail", "Paths"), ("orbit", "Circling spikes"))
KINDS = (("Banc", "Map layouts"), ("RSDB", "Actor tables"), ("GameData", "Saved flags"), ("Mals", "Text"), ("Pack", "Actor packs"), ("Model", "Models"),
         ("Logic", "Logic"), ("Event", "Cutscenes"), ("TerrainArc", "Ground shape"), ("Foliage", "Grass and plants"), ("Bake", "Baked light"), ("Phive", "Collision"),
         ("System", "Size table"))
GAME_VERSION = "1.1.1 (update v131072)"


def _file_words(rel):
    """a romfs file in plain words (My mods' words; baked light by its area)"""
    from . import mergemods
    p = rel.split("/")
    if p[0] == "Bake":
        m = re.match(r"(.+?_(?:Adult|Child))(?:_|\.|$)", p[-1])
        return "the baked light of %s" % (mergemods.area_words(m.group(1)) if m else mergemods.words(p[-1].split(".")[0]))
    if p[0] == "TerrainArc":       # (the ground tool: a terrain's tile list and its height tiles, one name for them all)
        return "the ground shape of %s" % mergemods.words((p[1] if len(p) > 2 else p[-1]).split(".")[0]).replace(" 0", " ")
    return mergemods.file_words(rel)


def mod_info(store, name, ground_light=False, walk_map=False):
    """what Export will save, in plain words: {name, folder, file, game, build{no, at, reused}, changes{total, ops[{label, count}], characters},
    areas[{name, changes}], pieces[{name, count}], people[{name, area}], ground[terrain names], files{count, bytes, zipBytes, kinds[{label, count, bytes}], own, shared, sharedNames[]},
    sizeTable{raised, newRows, gameSized, rows[{file, from, to}]}}. Builds the level when its last build is not of the save."""
    from . import mergemods
    from .project import piece_name
    real, _ = store.folder(name)
    info, reused = _built(store, real, ground_light, walk_map)
    doc = store.load(real, check_base=False)["doc"]
    ch = doc.get("changes", [])
    ops = {}
    for c in ch: ops[c.get("op")] = ops.get(c.get("op"), 0) + 1
    known = dict(OPS)
    op_rows = [{"label": l, "count": ops[o]} for o, l in OPS if ops.get(o)] + \
              ([{"label": "Other", "count": sum(n for o, n in ops.items() if o not in known)}] if any(o not in known for o in ops) else [])
    # (not only the change list: people, the game's text, its people's talk steps and shaped ground are built too; a reported bug, 2026-11-18: export
    # was refused for a mod that had only people placed)
    people = [p for p in doc.get("characters") or [] if isinstance(p, dict)]
    lists = lambda k: [x for x in (doc.get(k) or []) if x] if isinstance(doc.get(k), list) else []
    words, talk = lists("words"), lists("talkSteps")
    ground = doc.get("ground") if isinstance(doc.get("ground"), dict) else {}
    shaped = sorted(t for t, v in ground.items() if v)
    extra = [("People", len(people)), ("Text lines", len(words)), ("Talk steps", len(talk)), ("Ground shaped", len(shaped))]
    op_rows += [{"label": l, "count": n} for l, n in extra if n]
    areas = {}
    for c in ch + people:
        s = c.get("set")
        if isinstance(s, str) and s: areas[s] = areas.get(s, 0) + 1
    # (each row says where it is, for the Export window's Go To: a map's `set`, a piece's maps and hashes, a person's map and id; a design decision, 2026-11-18:
    # hovering a person or an added piece shows its card with a Go To button)
    area_rows = sorted(({"name": mergemods.area_words(s.split("/")[-1]), "changes": n, "set": s} for s, n in areas.items()), key=lambda a: (-a["changes"], a["name"]))
    kinds, at = {}, {}
    for c in ch:
        if c.get("op") == "add" and isinstance(c.get("type"), str):
            kinds[c["type"]] = kinds.get(c["type"], 0) + 1
            if isinstance(c.get("set"), str):      # (a piece placed in the editor keeps its hash; without one, Go To opens its map only)
                at.setdefault(c["type"], []).append({"set": c["set"], "hash": c["hash"] if isinstance(c.get("hash"), str) else "", "id": str(c.get("id") or ""),
                                                     "where": mergemods.area_words(c["set"].split("/")[-1])})
    pieces, types = {}, {}
    for t, n in kinds.items():
        nm = piece_name(t)
        pieces[nm] = pieces.get(nm, 0) + n
        types.setdefault(nm, []).append(t)
    piece_rows = sorted(({"name": k, "count": v, "type": types[k][0], "at": [x for t in types[k] for x in at.get(t, [])][:200]} for k, v in pieces.items()),
                        key=lambda p: (-p["count"], p["name"]))
    root = os.path.join(store.out, real, "romfs")
    by, total, count, own, shared = {}, 0, 0, 0, []
    for dp, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            size = os.path.getsize(p)
            total += size
            count += 1
            top = rel.split("/")[0]
            k = by.setdefault(top, [0, 0])
            k[0] += 1
            k[1] += size
            if os.path.isfile(store.game.path(rel)): shared.append(rel)
            else: own += 1
    labels = dict(KINDS)
    kind_rows = [{"label": l, "count": by[t][0], "bytes": by[t][1]} for t, l in KINDS if t in by] + \
                [{"label": "Other", "count": sum(v[0] for t, v in by.items() if t not in labels), "bytes": sum(v[1] for t, v in by.items() if t not in labels)}
                 for _ in [0] if any(t not in labels for t in by)]
    try:
        with open(os.path.join(root, "ZeldaMaker", "size_hints.json"), encoding="utf-8") as f: hints = json.load(f)
        if not isinstance(hints, dict): hints = {}
    except (OSError, ValueError):
        hints = {}
    raised, new_rows, game_sized, rows = 0, 0, 0, []
    for e in info.get("sizeTable") or []:
        if e.get("listed"):
            if e.get("raised_to"):
                raised += 1
                rel = e["key"] + ".zs" if os.path.isfile(os.path.join(root, *(e["key"] + ".zs").split("/"))) else e["key"]
                rows.append({"file": _file_words(rel), "from": e["entry"], "to": e["raised_to"]})
        elif e["key"].startswith("Model/") or e["key"] in hints: new_rows += 1
        else: game_sized += 1
    table = 0
    try:
        t = [f for f in os.listdir(store.game.path("System/Resource")) if f.endswith(".rsizetable.zs")]
        if t: table = os.path.getsize(os.path.join(store.game.path("System/Resource"), t[0]))
    except OSError:
        pass
    folder = mod_folder(real)
    return {"name": real, "folder": folder, "file": folder + ".zip", "game": GAME_VERSION,
            "build": {"no": info.get("buildNo"), "at": info.get("builtAt"), "reused": reused, "groundLight": made_as(info)[0], "walkMap": made_as(info)[1]},
            "changes": {"total": len(ch) + sum(n for _, n in extra), "ops": op_rows, "characters": len(people)},
            "areas": area_rows, "pieces": piece_rows,
            "people": [{"name": str(p.get("name") or "A person"), "area": mergemods.area_words(str(p.get("set") or "").split("/")[-1]) if p.get("set") else "",
                        "set": str(p.get("set") or ""), "id": str(p.get("id") or ""), "type": str(p.get("base") or "")} for p in people][:500],
            "ground": [mergemods.words(t).replace(" 0", " ") for t in shaped],
            "files": {"count": count, "bytes": total, "zipBytes": total + 2 * table + 64 * 1024, "kinds": kind_rows, "own": own, "shared": len(shared),
                      "sharedNames": sorted({_file_words(r) for r in shared})[:40]},
            "sizeTable": {"raised": raised, "newRows": new_rows, "gameSized": game_sized, "rows": rows[:40]}}


def export_mod(store, name, ground_light=False, walk_map=False):
    """the mod-folder `.zip` of project `name` (a Download): built from the saved level now, ready to unzip into a game's mods folder.
    ground_light, walk_map: Play's two experimental options as they stand (build_options): the mod is built as Play would build it"""
    from . import mergemods
    import tempfile
    real, folder = store.folder(name)
    info, _ = _built(store, real, ground_light, walk_map)
    src = os.path.join(store.out, real, "romfs")
    mod = mod_folder(real)
    tmp = tempfile.mkdtemp(prefix="zm_export_")
    try:
        mods = os.path.join(tmp, "mods")
        dst = os.path.join(mods, mod)
        shutil.copytree(src, os.path.join(dst, "romfs"))
        man = mergemods.write_manifest(dst, mod, info.get("buildNo"), store.game)
        lines = _size_table(mods, store.game.romfs)
        tables = os.path.join(mods, SIZE_TABLE_DIR, "romfs", "System", "Resource")
        for f in os.listdir(tables):      # (the mod's own copy: the game's table plus this mod, at the game's path)
            if f.endswith(".rsizetable.zs"):
                os.makedirs(os.path.join(dst, "romfs", "System", "Resource"), exist_ok=True)
                shutil.copyfile(os.path.join(tables, f), os.path.join(dst, "romfs", "System", "Resource", f))
        level = export(store, real)
        with open(os.path.join(dst, mod + ".zmaker"), "wb") as f: f.write(level)
        with open(os.path.join(mods, SIZE_TABLE_DIR, UPDATE_BAT), "w", encoding="ascii", newline="\r\n") as f: f.write(BAT)
        shared = sorted(k[len("romfs/"):] for k, v in man.get("files", {}).items() if v.get("kind") == "shared")
        said = ("\nThis mod changes these game files, which other mods may change too:\n" + "".join(f"  {s}\n" for s in shared[:12]) +
                (f"  and {len(shared) - 12} more\n" if len(shared) > 12 else "")) if shared else ""
        text = HOW_TO.format(name=real, line="=" * len(real), folder=mod, bat=UPDATE_BAT, shared=said.rstrip("\n"),
                             built=f" (build {info.get('buildNo')}, {info.get('builtAt', '')[:10]})" if info.get("buildNo") else "")
        with open(os.path.join(dst, "How to install.txt"), "w", encoding="utf-8", newline="\r\n") as f: f.write(text)
        entries = []
        for top in (mod, SIZE_TABLE_DIR):
            for dp, dirs, fs in os.walk(os.path.join(mods, top)):
                dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                for f in sorted(fs):
                    p = os.path.join(dp, f)
                    entries.append((os.path.relpath(p, mods).replace(os.sep, "/"), p))
        long = [n for n, _ in entries if len("mods/" + n) > MOD_PATH_MAX]
        if long: raise StoreError(409, "path-too-long", f"a file's path is too long for Windows once unzipped ({long[0][:80]}...): give the mod a shorter name")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n, p in entries:
                z.write(p, n, compress_type=zipfile.ZIP_STORED if n.lower().endswith(STORED) else zipfile.ZIP_DEFLATED)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = Download(buf.getvalue())
    out.headers = (("Content-Disposition", f'attachment; filename="{mod}.zip"'),)
    out.lines = lines      # (what the size table raised: the tests read it)
    return out


def inner_zmaker(data):
    """the `.zmaker` inside an exported mod zip (`<Mod>/<x>.zmaker`, one level down, or at the top), or None"""
    try:
        z = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except zipfile.BadZipFile:
        return None
    names = [i for i in z.infolist() if not i.is_dir() and re.fullmatch(r"(?:[^/]+/)?[^/]+\.zmaker", i.filename, re.I) and i.file_size <= MAX_ZIP]
    if len(names) != 1: return None
    try:
        return z.read(names[0])
    except (zipfile.BadZipFile, RuntimeError, OSError, NotImplementedError):
        return None


def _bad(msg):
    raise StoreError(400, "bad-share", msg)


def read_zip(data):
    """(manifest, doc, {picture name: bytes}) of a `.zmaker`; a plain 400 `bad-share` for anything else, and nothing is trusted: only the listed names, sizes capped"""
    if not isinstance(data, (bytes, bytearray)) or not data: _bad("that is not a shared level (empty)")
    if len(data) > MAX_ZIP: _bad("that file is too big to be a shared level")
    try:
        z = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except zipfile.BadZipFile:
        _bad("that is not a shared level (not a .zmaker file)")
    infos = z.infolist()
    if "manifest.json" not in {i.filename for i in infos}:     # (an exported mod zip: the level inside it)
        inner = inner_zmaker(data)
        if inner is not None: return read_zip(inner)
        _bad("that zip was not exported from this editor: unzip it into the game's mods folder to play it")
    if len(infos) > 2 + MAX_PICTURES: _bad("that shared level holds too many files")
    names = [i.filename for i in infos]
    if len(set(names)) != len(names): _bad("that shared level lists a file twice")
    if sum(i.file_size for i in infos) > MAX_UNPACKED: _bad("that shared level unpacks too big")
    pics = {}
    raw = {}
    for i in infos:
        n = i.filename
        if i.is_dir(): continue
        if n in ("manifest.json", "level.json"):
            if i.file_size > MAX_JSON: _bad(f"{n} is too big")
        elif n.startswith("pictures/") and PICTURE_RE.fullmatch(n[9:]):
            if i.file_size > MAX_PICTURE: _bad(f"{n} is too big")
        else:
            _bad(f"that shared level holds a file it shouldn't ({n[:40]}): a shared level has no game files")
        try:
            body = z.read(i)
        except (zipfile.BadZipFile, RuntimeError, OSError, NotImplementedError):
            _bad(f"{n[:40]} can't be read")
        if len(body) != i.file_size: _bad(f"{n[:40]} is not the size it says")
        if n.startswith("pictures/"): pics[n[9:]] = body
        else: raw[n] = body
    try:
        manifest = json.loads(raw["manifest.json"].decode("utf-8"))
        doc = json.loads(raw["level.json"].decode("utf-8"))
    except KeyError:
        _bad("that is not a shared level (manifest.json or level.json is missing)")
    except (ValueError, UnicodeDecodeError):
        _bad("that shared level's files can't be read")
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT: _bad("that is not a shared level (wrong format)")
    if not isinstance(manifest.get("version"), int) or manifest["version"] > VERSION:
        _bad("that shared level was made by a newer editor: update the editor to open it")
    return manifest, doc, pics


def free_name(store, want):
    """a project name from `want` that is valid and not taken (Windows ignores case): `Name`, then `Name shared`, `Name shared 2`..."""
    base = re.sub(r"[^A-Za-z0-9 _-]", " ", str(want or "")).strip(" ")
    base = re.sub(r" +", " ", base).lstrip(" _-")[:36].rstrip(" ")
    if not base or base.upper() in RESERVED or base.lower() == PLAYTEST.lower(): base = "Shared level"
    tries = [base, f"{base} shared"] + [f"{base} shared {i}" for i in range(2, 100)]    # (the name rule has no brackets)
    for t in tries:
        if NAME_RE.fullmatch(t) and not t.endswith(" ") and t.upper() not in RESERVED and t.lower() != PLAYTEST.lower() and store.resolve(t) is None: return t
    raise StoreError(409, "exists", "there are too many levels with that name already")


def import_(store, data, name=None, build_it=False):
    """open a `.zmaker` as a NEW project: {name, rev, modId, counts, pictures, problems[, built]}"""
    manifest, doc, pics = read_zip(data)
    doc = store.check_doc(doc)
    for k in ("rev", "savedAt"): doc.pop(k, None)
    want = name if name else (doc.get("name") or manifest.get("name"))
    if name is not None:    # (a name the player typed is theirs to be told about when it is not allowed)
        if not isinstance(name, str) or not NAME_RE.fullmatch(name) or name.endswith(" "): raise StoreError(400, "bad-name", "a level name is 1 to 48 letters, digits, spaces, - or _")
        if store.resolve(name) is not None: raise StoreError(409, "exists", f"a level called {store.resolve(name)} already exists: choose another name")
        use = name
    else:
        use = free_name(store, want)
    store.create(use)
    mod_id = new_mod_id()
    doc["name"], doc["modId"], doc["base"] = use, mod_id, {}
    try:
        out = store.save(use, 1, doc, rebase=True)
    except Exception:
        shutil.rmtree(store.folder(use)[1], ignore_errors=True)    # (a level that could not be saved leaves nothing behind)
        raise
    _, folder = store.folder(use)
    if pics:
        d = os.path.join(folder, "pictures")
        os.makedirs(d, exist_ok=True)
        for f, body in pics.items(): write_atomic(os.path.join(d, f), body)
    res = {"name": use, "rev": out["rev"], "modId": mod_id, "counts": counts(doc), "pictures": sorted(pics), "problems": out["problems"],
           "from": {"name": manifest.get("name"), "modId": manifest.get("modId"), "sharedAt": manifest.get("sharedAt")}}
    if build_it:
        try:
            res["built"] = store.build(use)
        except StoreError as e:
            res["built"] = {"error": e.code, "message": e.message}
    return res


def decode(b):
    """the zip bytes of a request body {data: base64}"""
    d = b.get("data") if isinstance(b, dict) else None
    if not isinstance(d, str) or not d: raise StoreError(400, "bad-body", "the body needs data: the .zmaker file as base64")
    try:
        return base64.b64decode(d.split(",", 1)[-1], validate=False)
    except (binascii.Error, ValueError):
        raise StoreError(400, "bad-body", "data is not base64")

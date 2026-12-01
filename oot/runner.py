r"""WHICH GAME THE EDITOR WORKS WITH (a design decision, 2026-11-16: the editor is a standalone tool that saves mods into
the mods folder of whichever recomp it is pointed at, and Play starts that one).

A GAME FOLDER is a recompiled game's own folder: `romfs\` (the game's files), `bin\<runner>.exe` (the game), `mods\` (where it reads mods: made when
missing) and `<runner>_version.txt`. Three runners are known, told apart by the file in `bin` (tasks/MOD_FORMAT.md section 2):
  Hookshot   bin\hookshot.exe     (v2.0.14: the folder this editor first lived in)
  HeyListen  bin\HeyListen.exe    (v0.4.0: a fork of Hookshot; the same mod rules, the same switches Play uses)
  Longshot   bin\longshot.exe     (v3.0.0, Team MagicBean's continuation of Hookshot; Play launches it too since 2026-11-21).
             Its Longshot Launcher keeps each build in <launcher data>\builds\<channel>\<version>\ and starts it with --user <launcher data>\user (the
             settings longshot_options.ini, the Mods tab's mods.json and the shared saves; the build's own user\save is a link to that save). The
             launcher's folder (the one with LongshotLauncher-data, or that folder itself) can be chosen: it stands for its default build, so an
             update of the game is followed. Its program cache is cache\longshot_programs.bin/.idx (the same format as Hookshot's).
             Docs: https://longshot.magicbean.dev/mods/ and /settings/advanced/ (bin\longshot.exe --user <folder>; HOS_MODS=<mods folder>)
THE CHOICE is kept in runner.json beside this editor (not shared: each PC has its own folders): {"current": folder, "known": [folders]}. With none,
the editor's own parent folder when it is a game folder (as before), else the first known one. A detect()ed folder's `source` is the folder as
chosen (a Longshot launcher folder), its `folder` the game folder itself (the build).

WHO READS IT: the game's files (oot/files.py game_folder, at the editor's start), Play's start (oot/play.py launch), Install's and Play's mods folder
and its size table (oot/project.py Store), "is the game running" (server.py), the quiet runner (game_run.py). The shared size table script comes with
the editor (install/zz_SizeTable/size_table.py) and is put into a game's mods folder that has none."""
import json
import os
import shutil

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # (the editor's folder)
SETTINGS = os.path.join(HERE, "runner.json")
SIZE_TABLE_SRC = os.path.join(HERE, "install", "zz_SizeTable", "size_table.py")
KINDS = (("Longshot", "longshot.exe"), ("HeyListen", "HeyListen.exe"), ("Hookshot", "hookshot.exe"))      # (forks first: a fork's folder may also keep a hookshot.exe)
LAUNCHER_DATA = "LongshotLauncher-data"      # (the portable Longshot Launcher's data folder, beside its setup)


def _launcher_data(folder):
    """the Longshot Launcher data folder (the one with builds.json) a folder is, holds, or is inside (a build of it), or None"""
    if os.path.isfile(os.path.join(folder, LAUNCHER_DATA, "builds.json")): return os.path.join(folder, LAUNCHER_DATA)
    f = folder
    for _ in range(4):      # (<data>\builds\<channel>\<version>: three up from a build)
        if os.path.isfile(os.path.join(f, "builds.json")): return f
        up = os.path.dirname(f)
        if up == f: break
        f = up
    return None


def _default_build(data):
    """the launcher's default build folder (else its newest listed one that is still there), or None"""
    try:
        with open(os.path.join(data, "builds.json"), encoding="utf-8") as f: builds = json.load(f).get("builds") or []
    except (OSError, ValueError, AttributeError):
        return None
    builds = [b for b in builds if isinstance(b, dict) and isinstance(b.get("folder"), str) and os.path.isdir(b["folder"])]
    builds.sort(key=lambda b: (bool(b.get("default")), str(b.get("updated") or "")), reverse=True)
    return os.path.normpath(builds[0]["folder"]) if builds else None


def _family_stem(folder):
    """a Hookshot-family recomp's own name in a game folder ("longshot", "heylisten" …): bin\\<name>.exe with <name>_version.txt beside it; or None"""
    try:
        exes = {os.path.splitext(f)[0].lower() for f in os.listdir(os.path.join(folder, "bin")) if f.lower().endswith(".exe")}
        for f in os.listdir(folder):
            if f.lower().endswith("_version.txt") and f[:-12].lower() in exes: return f[:-12].lower()
    except OSError:
        pass
    return None


def programs_of(folder, stem=""):
    """the recomp's program cache in a game folder, [bin, idx]: <name>_programs.bin and .idx beside the game or in its cache\\ folder (Hookshot and
    HeyListen keep hookshot_programs.* beside it, Longshot cache\\longshot_programs.*). Its own name first, then any other with both files; of
    several, the newest (the one the recomp writes to now). None when there is none."""
    found = []
    for d in (folder, os.path.join(folder, "cache")):
        try: names = os.listdir(d)
        except OSError: continue
        for f in names:
            if not f.lower().endswith("_programs.bin"): continue
            b, i = os.path.join(d, f), os.path.join(d, f[:-4] + ".idx")
            try: t = os.path.getmtime(i)
            except OSError: continue
            found.append((bool(stem) and f.lower() == stem + "_programs.bin", t, b, i))
    if not found: return None
    found.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [found[0][2], found[0][3]]


def detect(folder):
    """{source, folder, kind, name, version, exe, process, args, romfs, mods, sizeTable, programs, ok, problem} for a game folder (ok False and
    why when it is not one). A Longshot launcher folder stands for its default build: `source` is the folder given, `folder` the build."""
    source = os.path.normpath(os.path.abspath(os.path.expanduser(str(folder or "").strip().strip('"'))))
    folder = source
    data = _launcher_data(source) if os.path.isdir(source) and not os.path.isdir(os.path.join(source, "bin")) else None
    if data:
        folder = _default_build(data) or folder
    out = {"source": source, "folder": folder, "kind": None, "name": os.path.basename(folder), "version": None, "exe": None, "process": None,
           "args": [], "romfs": os.path.join(folder, "romfs"), "mods": os.path.join(folder, "mods"),
           "sizeTable": os.path.join(folder, "mods", "zz_SizeTable", "size_table.py"),
           "programs": [os.path.join(folder, "hookshot_programs.bin"), os.path.join(folder, "hookshot_programs.idx")],
           "options": os.path.join(folder, "hookshot_options.ini"), "log": os.path.join(folder, "hookshot_log.txt"), "ok": False, "problem": None}
    if not os.path.isdir(source): out["problem"] = "That folder does not exist."; return out
    if data and folder == source: out["problem"] = "The Longshot Launcher has no build of the game yet: build it in the launcher first."; return out
    for kind, exe in KINDS:
        if os.path.isfile(os.path.join(folder, "bin", exe)):
            out.update(kind=kind, exe=os.path.join(folder, "bin", exe), process=exe)
            break
    stem = os.path.splitext(out["process"] or "")[0].lower()
    if not out["kind"]:      # (any other Hookshot-family recomp: bin\<name>.exe with its <name>_version.txt; a design decision, 2026-11-23: any
        stem = _family_stem(folder) or ""      # recomp works and finds its shaders; most are based on Hookshot)
        if stem:
            exe = next(f for f in os.listdir(os.path.join(folder, "bin")) if f.lower() == stem + ".exe")
            out.update(kind=stem[:1].upper() + stem[1:], exe=os.path.join(folder, "bin", exe), process=exe)
    if not out["kind"]:
        out["problem"] = ("No game in it: a game folder has bin\\<recomp>.exe and <recomp>_version.txt (Longshot, HeyListen, Hookshot …), "
                          "or pick the Longshot Launcher's folder.")
        return out
    if not os.path.isfile(os.path.join(out["romfs"], "Pack", "ZsDic.pack.zs")): out["problem"] = "Its romfs folder has no game files."; return out
    # (none yet: where it will be once the game has drawn, so the editor's note names the right file: a recomp with a cache folder (Longshot) keeps
    # it there under its own name; Hookshot and HeyListen keep hookshot_programs.* beside the game)
    out["programs"] = programs_of(folder, stem) or ([os.path.join(folder, "cache", stem + "_programs." + x) for x in ("bin", "idx")]
                                                     if os.path.isdir(os.path.join(folder, "cache")) or stem == "longshot" else out["programs"])
    version_file = stem + "_version.txt" if os.path.isfile(os.path.join(folder, stem + "_version.txt")) else "hookshot_version.txt"
    for f in (os.path.join(folder, "logs", stem + "_log.txt"), os.path.join(folder, stem + "_log.txt")):
        if os.path.isfile(f): out["log"] = f; break
    if os.path.isfile(os.path.join(folder, stem + "_options.ini")): out["options"] = os.path.join(folder, stem + "_options.ini")
    if out["kind"] == "Longshot":
        out["log"] = os.path.join(folder, "logs", "longshot_log.txt")
        data = data or _launcher_data(folder)
        user = os.path.join(data, "user") if data else None
        if user and os.path.isdir(user):
            out["args"] = ["--user", user]      # (as the launcher starts it: its settings, Mods tab and saves)
            out["options"] = os.path.join(user, "longshot_options.ini")
    try:
        for line in open(os.path.join(folder, version_file), encoding="utf-8", errors="replace"):
            if line.startswith("version="): out["version"] = line.split("=", 1)[1].strip()
    except OSError:
        pass
    out["name"] = out["kind"] + (" " + out["version"] if out["version"] else "")
    out["ok"] = True
    return out


def _load():
    try:
        with open(SETTINGS, encoding="utf-8") as f: s = json.load(f)
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(s):
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f: json.dump(s, f, indent=1)
    os.replace(tmp, SETTINGS)


def _same(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def known():
    """every game folder the editor knows, each detect()ed: the editor's parent first when it is one, then those added"""
    s, out = _load(), []
    for f in [os.path.dirname(HERE)] + [k for k in s.get("known", []) if isinstance(k, str)] + ([s["current"]] if isinstance(s.get("current"), str) else []):
        if any(_same(f, o["source"]) or _same(f, o["folder"]) for o in out): continue
        d = detect(f)
        if any(_same(d["folder"], o["folder"]) for o in out): continue      # (a launcher folder and its build: listed once)
        d["home"] = _same(f, os.path.dirname(HERE))      # (the editor's own parent: always listed, never forgotten)
        if d["ok"] or not d["home"]: out.append(d)
    return out


def current():
    """the game folder the editor works with now (detect()ed), or the editor's parent folder when nothing is set (as before)"""
    s = _load()
    if isinstance(s.get("current"), str):
        d = detect(s["current"])
        if d["ok"]: return d
    parent = detect(os.path.dirname(HERE))
    if parent["ok"]: return parent
    for d in known():
        if d["ok"]: return d
    return parent


def choose(folder):
    """make `folder` the game the editor works with (it must be a game folder, or a Longshot launcher folder: kept as given, so its next
    default build is followed): its detect(); else ValueError(why)"""
    d = detect(folder)
    if not d["ok"]: raise ValueError(d["problem"])
    s = _load()
    ks = [k for k in s.get("known", []) if isinstance(k, str) and not _same(k, d["source"]) and not _same(k, d["folder"])]
    s["known"] = ks + [d["source"]]
    s["current"] = d["source"]
    _save(s)
    return d


def forget(folder):
    """take a folder off the list (never the editor's parent); the current one goes back to the default"""
    s = _load()
    s["known"] = [k for k in s.get("known", []) if isinstance(k, str) and not _same(k, folder)]
    if isinstance(s.get("current"), str) and _same(s["current"], folder): s.pop("current")
    _save(s)


def ready_mods(d=None):
    """the game's mods folder made when missing, with the shared size table script in it (copied from the editor's own when it has none). → the
    size table script's path"""
    d = d or current()
    os.makedirs(d["mods"], exist_ok=True)
    if os.path.isfile(SIZE_TABLE_SRC) and (not os.path.isfile(d["sizeTable"]) or _table_version(d["sizeTable"]) < _table_version(SIZE_TABLE_SRC)):
        os.makedirs(os.path.dirname(d["sizeTable"]), exist_ok=True)      # (none, or an older copy of the editor's own: the editor's)
        shutil.copyfile(SIZE_TABLE_SRC, d["sizeTable"])
    return d["sizeTable"]


def _table_version(path):
    """the SIZE_TABLE_VERSION a size table script says (0 for one from before it had one)"""
    import re
    try:
        with open(path, encoding="utf-8") as f: m = re.search(r"^SIZE_TABLE_VERSION = (\d+)", f.read(), re.M)
    except OSError:
        return 0
    return int(m.group(1)) if m else 0


def routes(ApiError, game_running):
    """GET /api/runner → {current, known}; POST /api/runner {"folder"} chooses a game folder (added to the list), {"forget": folder} takes
    one off. Not while the game runs (its mods folder may be open). The game's files already read stay the ones read at the editor's start
    (the same game in both runners); the mods folder, Install and Play switch at once."""
    def get(q, body):
        return 200, {"current": current(), "known": known()}

    def post(q, body):
        if not isinstance(body, dict): raise ApiError(400, "bad-body", 'send {"folder": ...} or {"forget": ...}')
        if game_running(): raise ApiError(409, "game-running", "the game is running: close it first, then switch")
        if isinstance(body.get("forget"), str):
            forget(body["forget"])
        elif isinstance(body.get("folder"), str) and body["folder"].strip():
            try:
                choose(body["folder"])
            except ValueError as e:
                raise ApiError(400, "not-a-game", str(e))
        else:
            raise ApiError(400, "missing", 'send {"folder": ...} or {"forget": ...}')
        return 200, {"current": current(), "known": known()}
    return {("GET", "/api/runner"): get, ("POST", "/api/runner"): post}

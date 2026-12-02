r"""Mods as the editor keeps them: map_editor\projects\<name>\mod.json, saved safely; validating and building them.

mod.json is the mod document (tasks/README.md 2.1: the change list of oot/build.py, version 2, with `base` and
`characters`) plus two bookkeeping fields, `rev` (bumped by every save) and `savedAt`. build.py reads it as it is.

Saving: the client sends the `rev` it loaded; a different rev on disk means another tab or window saved first (409
conflict, nothing written). The new file is written beside the old one, flushed, then swapped in (os.replace), so a
crash never leaves half a file; a copy goes to history\<rev>_<time>.json (the last 30 kept, plus the newest of every
older day). A mod.json that can't be read opens from the newest readable history copy, and the response says so.

`base`: for every set the mod touches, the SHA-1 of its two original layout files (Static then Dynamic, as stored in
romfs) when the change was first saved. If the game's files change (an update), opening, validating and building
report "base-changed" at the level "blocks" until the user re-records them (save with "rebase": true).

Names: ^[A-Za-z0-9][A-Za-z0-9 _-]{0,47}$, no trailing space, not a Windows device name (CON, NUL, COM1...), unique
ignoring case (Windows folders are). A leading - or _ is refused because size_table.py skips such mods.

Builds go to map_editor\out\mods\<name>\ (built in a temporary folder, then swapped in). Install copies the last build
into the game's mods\<name>\ (the one exception to "never write into mods\"): only a folder that is absent or carries the
editor's marker (.map-editor-mod.json), never while the game runs, never a build older than the last save; then
mods\zz_SizeTable\size_table.py runs. projects\settings.json {"installAllowed": false} switches it off.
"""
import datetime
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid

from . import build, friendly, level, trigger
from .files import Game

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.join(HERE, "projects")
OUT_MODS = os.path.join(HERE, "out", "mods")
GAME_MODS = os.path.join(os.path.dirname(HERE), "mods")      # (the editor's parent folder's, as before oot/runner.py; a Store given
SIZE_TABLE = os.path.join(GAME_MODS, "zz_SizeTable", "size_table.py")      # none uses the chosen game's: runner.current())
MARKER = ".map-editor-mod.json"   # (in an installed mod's folder: the editor made it, so it may replace it)
MADE_BY = "oot-map-editor"
PLAYTEST = "EditorPlaytest"   # (Play's one slot in the game's mods folder: replaced on every Play)
PLAYTEST_OUT = "_playtest"    # (its build in out\mods\: "_" names are never a saved mod's)
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,47}")
RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}
KEEP = 30
DOC_VERSION = 2

# Validation levels for the UI (tasks/README.md 2.2): blocks = certain to break, likely, untested.
BLOCKS = {"duplicate-hash", "missing-link", "unknown-type", "bad-change", "base-changed", "bad-doc",
          "ai-reference", "needs-logic", "trigger-kind",
          "unit-alone", "unit-count"}   # (ai-reference: deleting what a logic module names leaves the area black, D1 test 1. unit-alone: a Hand no Dead Hand takes never rises; it stops Play with its Remove fix, but a build or Play anyway still goes: oot/units.py)
LIKELY = {"no-collision", "far", "phive-id", "link-src", "start-pos-new", "start-pos-deleted", "start-pos-other",
          "start-pos-name-taken", "enemy-not-native"}
UNTESTED = {"appear-flag", "trigger-untested", "lock-key", "moving-group", "no-template", "untested-in-game", "start-pos-table", "start-pos-table-new"}

# What the game has loaded and played as intended. The only list of it: a change that matches no row is reported
# "untested-in-game". Evidence: tasks/STATUS_D.md "D1 in-game results" (D1) and FINDINGS.md "test 1" (F1).
#   op       which changes                                     types (prefixes; None = any)          evidence
PROVEN = [
    {"op": "move", "fields": {"translate", "rotate"}, "types": ("Obj_TBox_", "Obj_Pot_"),
     "evidence": "D1 test 1: a chest moved 3.2 m and turned (solid, opens); a pot moved. D1 test 2: a chest moved. F1: pots"},
    {"op": "set", "keys": {("Dynamic", "Drop__DropActor")}, "types": ("Obj_TBox_",),
     "evidence": "D1 tests 1 and 2: a chest's item changed (red to gold rupee; silver gauntlets to Deku nuts)"},
    {"op": "add", "types": ("Obj_Pot_", "Enemy_Tektite_"),
     "evidence": "D1 test 1: a Red Tektite copied from Death Mountain Trail into Goron City (no preloading needed). F1: pots"},
    {"op": "add", "solid": True, "fields": {"translate", "rotate"}, "types": None,
     "evidence": "Maker M1 (game test): scenery placed as solid clones in Desert Colossus: solid from the side, 0.46 m steps "
                 "climbed, stood and walked on, a floating floor slab, 30 pieces at 60 fps"},
    {"op": "delete", "types": None,
     "evidence": "D1 test 1: a pot no logic module names (one a logic module names blocks: ai-reference)"},
    {"op": "condition", "target": "chest", "switch": "Obj_SwitchHit_A_05",
     "evidence": "game test run 11 (runs\\maker\\21_appear_run4): a chest with a hit switch is hidden at load; the switch shot with the "
                 "slingshot plays the game's appear cutscene and the chest rises. Not shown: opening it, its item, a sword hit, the saved flag"},
    {"op": "condition", "target": "chest", "style": "materialize", "switch": "Obj_StepSwitch_A_01",
     "evidence": "game test run 13 (runs\\maker\\23_magic_run1): the chest is hidden at load and materializes with the sparkle when the floor "
                 "switch is stepped on, then stands solid. Not shown: opening it, its item, stepping on the switch again (the modules only "
                 "ever set their flag true, but it was not tried in game)"},
    {"op": "condition", "target": "platform", "switch": "Obj_InsideJabu_Jabu_SwitchHit_A_01", "types": ("Obj_InsideJabu_Jabu_MoveFloor_A_01",),
     "evidence": "game test (runs\\maker\\30_jabu2): the Jabu hit switch seeded in Desert Colossus turns green, the game's scene plays and the "
                 "lift disc drops out of sight, with the game's module copied so that the lift reads the flag alone. Not shown: riding it down, "
                 "the lift coming back, the saved flag"},
    {"op": "add", "fields": {"translate", "rotate", "scale"}, "types": ("Obj_WaterPlane_A_01",),
     "evidence": "game test (runs\\maker\\34): a stretched water plane (5 x 15 m, turned, 1.3 m above a gully floor) added in Hyrule Field draws and Link wades in it. "
                 "Not tried: swimming, joined rectangles"},
    {"op": "rail", "types": ("Obj_FireTemple_MoveFloor_A_01", "Obj_ShadowTemple_MoveFloor_A_03"),
     "evidence": "game test runs 14 and 16 (runs\\maker\\24, 26_batch2): the Fire Temple slab and the Shadow Temple lift placed on a drawn rail "
                 "in Desert Colossus move along it (the slab pushed Link around with no input). Not shown: Link being carried, the exact path and pause"},
    {"op": "condition", "target": "gate", "switch": "Obj_StepSwitch_A_01", "types": ("Obj_ForestTemple_SwitchShutter_A_02",),
     "evidence": "game test run 12 (runs\\maker\\22_gate_run3): the gate is shut and solid at load; Link on the floor switch opens it and he "
                 "walks through; it stays open. Not shown: the camera cutscene, the saved flag, closing again"},
    {"op": "add", "fields": {"translate", "rotate"}, "types": ("Obj_MoveSpike_A_01", "Obj_MoveSpike_A_02", "Obj_MoveSpike_A_03"), "exact": True,
     "evidence": "game lab 2026-11-28 (runs/logic/spike_*, circle_*; tasks/atlas/movespike.md): the three Spike Discs placed in Desert Colossus "
                 "draw, move and hurt Link"},
    {"op": "rail", "types": ("Obj_MoveSpike_A_01", "Obj_MoveSpike_A_03"), "exact": True,
     "evidence": "game lab 2026-11-28 (spike_toward, spike_away, spike_wall, spike_nowall, spike_water): a 2-point path drawn by the editor: the disc "
                 "slides toward its far end (turned round, the other way), a gate across it turns it back, the water disc too. A path not of the "
                 "game's shape (3 points, a loop, a pause) is not proven: oot/rail.py says so (spike-path)"},
    {"op": "orbit", "types": ("Obj_MoveSpike_A_02",), "exact": True,
     "evidence": "game lab 2026-11-28 (circle_hit, circle_outside, circle_way): it circles its own centre, hits Link on its circle and not 5 m out; "
                 "anticlockwise filmed. Not run: two spikes round one centre (oot/movespike.py still says so, spike-orbit)"},
    {"op": "add", "fields": {"translate", "rotate"}, "exact": True,
     "types": ("Enemy_DungeonBoss_Barinade", "Enemy_DungeonBoss_Volvagia", "Enemy_DungeonBoss_Ganondorf", "Enemy_DungeonBoss_Ganon",
               "Enemy_MiddleBoss_BigOcto", "Enemy_MiddleBoss_IronKnuckle_Nabooru", "Enemy_MiddleBoss_GerudoThief", "Enemy_Wolfos_White",
               "Enemy_Dinolfos", "Enemy_Lizalfos", "Enemy_Stalfos_Weak"),
     "evidence": "game lab 2026-11-28 (tasks/atlas/bosses.md 'Seen in the game (lab)'): placed alone (Dinolfos and Lizalfos as a pair) on the Colossus "
                 "sand as Play builds them, each appeared and hurt Link. Not proven: the ones that never reached Link, or whose scene set more than the "
                 "editor writes (Flare Dancer, the Lizalfos chiefs, Meg)"},
]


def proven(change, typ, switch=None):
    """the PROVEN row a change matches, or None. `switch`: the type of the switch a condition change waits for"""
    op = change.get("op")
    for row in PROVEN:
        if row["op"] != op: continue
        if op == "condition":   # (a chest or a gate, with this kind of switch; only one switch is ever built)
            if row["target"] != ("gate" if "gate" in change else "platform" if "platform" in change else "chest") or row["switch"] != switch: continue
            if row.get("style", "drop") != ("materialize" if change.get("style") == "materialize" or change.get("how") == "magic" else "drop"): continue
        if "solid" in row:
            from . import solid
            if solid.wanted(change, typ) is not row["solid"]: continue
        if row.get("types") is not None and not (isinstance(typ, str) and typ.startswith(row["types"])): continue
        if row.get("exact") and typ not in row["types"]: continue   # (whole type names, not prefixes: a game run proves that type only)
        if "fields" in row and not {k for k in ("translate", "rotate", "scale") if k in change} <= row["fields"]: continue
        if "keys" in row and (change.get("in", "Dynamic"), change.get("key")) not in row["keys"]: continue
        return row
    return KIT_ROW if op == "add" and kit_placed(change, typ) else None


# A piece the kit itself marks proven in the game (`proven: "game"`) and added as the kit places it is proven too: the user is never told "not tried in
# the game yet" about a piece shown as working. As strict as the rows above: no scale (a stretched piece is not the one seen), not a solid clone
# (that is the `solid` row's), no copy of a game placement (`from`), links or special box, and Dynamic only the piece's own values plus a room number.
# A type is proven only if EVERY kit piece placing it is "game" (an add does not say which piece it came from, so a variant never rides on another).
KIT_ROW = {"op": "add", "evidence": "the kit piece of this type is proven in the game (kit/kit.json `proven: \"game\"`), placed as the kit places it"}
KIT_ADD_KEYS = {"id", "set", "op", "type", "translate", "rotate", "dynamic", "replace_dynamic", "file", "name", "hash", "ages", "roomNo"}
KIT_ROOM_KEYS = ("DefaultDungeonRoomIndex", "IsDungeonRoomCheckDisable")
_kit_game = None      # type -> the piece's Dynamic, for types whose every kit piece is "game" (read once: kit_game())


def kit_game():
    global _kit_game
    if _kit_game is None:
        from . import kit
        by = {}
        for p in kit.load().get("pieces", []):
            t = p.get("type")
            if not isinstance(t, str): continue
            by[t] = None if (t in by and by[t] is None) or p.get("proven") != "game" else dict(p.get("dynamic") or {})
        _kit_game = {t: d for t, d in by.items() if d is not None}
    return _kit_game


def kit_placed(change, typ):
    """an `add` of a type whose kit piece is proven in the game, placed as the kit places it"""
    if not isinstance(typ, str) or typ not in kit_game(): return False
    if set(change) - KIT_ADD_KEYS: return False
    from . import solid
    if solid.wanted(change, typ): return False
    own = kit_game()[typ]
    dyn = change.get("dynamic") or {}
    if not isinstance(dyn, dict): return False
    return all(k in KIT_ROOM_KEYS or (k in own and own[k] == v) for k, v in dyn.items())


class StoreError(Exception):
    def __init__(self, status, code, message, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def check_name(name):
    if not isinstance(name, str) or not NAME_RE.fullmatch(name) or name.endswith(" "):
        raise StoreError(400, "bad-name", "a mod name is 1 to 48 letters, digits, spaces, - or _, and starts with a letter "
                         "or digit (the game skips mods that start with - or _)")
    if name.upper() in RESERVED:
        raise StoreError(400, "bad-name", f"{name} can't be used as a name on Windows: choose another")
    return name


# YOUR ROOMS (tasks/ROOMS_PLAN.md Step C0, web/js/edit/changes.js): a room is a number on each object you add and a name; no number is Outside (the game's
# outdoor objects carry none [files: Death Mountain Crater]). The game's room numbers are under 64 [program]; 0 is the outdoors' "Field", so a room is 1-63.
ROOM_MAX = 63
ROOM_NAME_MAX = 80


def room_problems(rooms, changes=(), characters=()):
    """what is wrong with a document's `rooms` ({map key: [{n, name}]}) and the `roomNo` of its adds and characters: [message], empty when fine"""
    out = []
    if not isinstance(rooms, dict):
        return ["rooms must be an object of {map: [{n, name}]}"]
    for key, lst in rooms.items():
        if not isinstance(key, str) or "/" not in key: out.append(f"rooms: {key!r} is not a map (Area/Set)")
        if not isinstance(lst, list) or not all(isinstance(r, dict) for r in lst):
            out.append(f"rooms of {key}: a list of {{n, name}}"); continue
        nums = [r.get("n") for r in lst]
        if any(not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= ROOM_MAX for n in nums): out.append(f"rooms of {key}: each n is 1 to {ROOM_MAX}")
        if len(set(map(str, nums))) != len(nums): out.append(f"rooms of {key}: a number used twice")
        if any(not isinstance(r.get("name"), str) or not r["name"].strip() or len(r["name"]) > ROOM_NAME_MAX for r in lst):
            out.append(f"rooms of {key}: each name is 1 to {ROOM_NAME_MAX} letters")
    for c in list(changes or []) + list(characters or []):
        if not isinstance(c, dict) or "roomNo" not in c: continue
        n = c["roomNo"]
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= ROOM_MAX: out.append(f"{c.get('id', '?')}: roomNo is 1 to {ROOM_MAX}")
    return out


def write_atomic(path, data, tries=20):
    """write beside, flush to disk, swap in; retried while another program has the file open (Windows)"""
    tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    for i in range(tries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == tries - 1:
                try: os.remove(tmp)
                except OSError: pass
                raise StoreError(503, "file-busy", f"{os.path.basename(path)} is in use by another program; nothing was "
                                 "saved, your changes are still in the editor: try again")
            time.sleep(0.05 * (i + 1))


class Store:
    """The projects folder. Thread-safe: one lock per mod (by lower-case name), one for builds."""

    def __init__(self, root=None, out=None, game=None, game_mods=None, size_table=None, romfs=None):
        self.root, self.out = root or PROJECTS, out or OUT_MODS
        self._game_mods, self._size_table = game_mods, size_table      # (None: the chosen game's, asked each time: oot/runner.py)
        self._romfs = romfs      # (the game's romfs, for a mods folder that is not in the game's folder: a test's own, game_run.py private_store; None: beside it)
        self.game = game or Game()
        self._locks, self._guard = {}, threading.Lock()
        self.build_lock = threading.Lock()
        self._sha = {}
        self._areas = None

    @property
    def game_mods(self):
        """the mods folder of the game the editor works with (oot/runner.py), or the one given"""
        if self._game_mods: return self._game_mods
        from . import runner
        return runner.current()["mods"]

    @property
    def size_table(self):
        """the shared size table script in that mods folder (put there when it has none: runner.ready_mods), or the one given"""
        if self._size_table: return self._size_table
        from . import runner
        return runner.ready_mods()

    # --------------------------------------------------------------------------------------------- names, locks
    def lock(self, name):
        with self._guard:
            return self._locks.setdefault(name.lower(), threading.RLock())

    def resolve(self, name):
        """the existing folder for `name`, matched ignoring case; None when there is none"""
        check_name(name)
        if not os.path.isdir(self.root): return None
        for f in os.listdir(self.root):
            if f.lower() == name.lower() and os.path.isdir(os.path.join(self.root, f)): return f
        return None

    def folder(self, name):
        real = self.resolve(name)
        if real is None: raise StoreError(404, "no-mod", f"there is no mod called {name}")
        return real, os.path.join(self.root, real)

    def settings(self):
        try:
            with open(os.path.join(self.root, "settings.json"), encoding="utf-8") as f: s = json.load(f)
            return s if isinstance(s, dict) else {}
        except (OSError, ValueError):
            return {}

    # ------------------------------------------------------------------------------------------------- storage
    def list(self):
        out = []
        if not os.path.isdir(self.root): return out
        for f in sorted(os.listdir(self.root), key=str.lower):
            if not os.path.isdir(os.path.join(self.root, f)) or not NAME_RE.fullmatch(f): continue
            try:
                r = self.load(f, check_base=False)
            except StoreError as e:
                out.append({"name": f, "error": e.code, "message": e.message})
                continue
            d = r["doc"]
            out.append({"name": f, "rev": r["rev"], "savedAt": r.get("savedAt"), "changes": len(d.get("changes", [])),
                        "characters": len(d.get("characters", [])), "sets": sorted({c.get("set") for c in d.get("changes", [])
                                                                                     if isinstance(c.get("set"), str)}),
                        **({"recovered": r["recovered"]} if "recovered" in r else {})})
        return out

    def create(self, name):
        if isinstance(name, str) and name.strip().lower() == PLAYTEST.lower():
            raise StoreError(400, "bad-name", f"{PLAYTEST} is the name kept for test play: choose another")
        check_name(name)
        with self._guard:   # (two creates of one name: one wins)
            if self.resolve(name) is not None:
                raise StoreError(409, "exists", f"a mod called {self.resolve(name)} already exists (names ignore case)")
            folder = os.path.join(self.root, name)
            os.makedirs(os.path.join(folder, "history"))
        doc = {"format": build.FORMAT, "version": DOC_VERSION, "name": name, "modId": secrets.token_hex(3), "base": {}, "changes": [], "characters": []}
        with self.lock(name):
            self._write(folder, doc, 1)
        return {"name": name, "rev": 1, "doc": doc}

    def _write(self, folder, doc, rev):
        rec = dict(doc)
        rec["rev"], rec["savedAt"] = rev, now()
        data = json.dumps(rec, indent=1, ensure_ascii=False).encode("utf-8")
        write_atomic(os.path.join(folder, "mod.json"), data)
        hist = os.path.join(folder, "history")
        os.makedirs(hist, exist_ok=True)
        try:
            write_atomic(os.path.join(hist, f"{rev:06d}_{datetime.datetime.now():%Y%m%d-%H%M%S}.json"), data)
            self._prune(hist)
        except (OSError, StoreError) as e:   # (the save itself is done; a history copy that failed is only logged)
            sys.stderr.write(f"history copy for {folder}: {e}\n")
        return rec["savedAt"]

    def _prune(self, hist):
        files = sorted((f for f in os.listdir(hist) if re.fullmatch(r"\d{6}_\d{8}-\d{6}\.json", f)), reverse=True)
        days = set()
        for i, f in enumerate(files):   # (newest first: the newest 30, then the newest of each older day)
            day = f[7:15]
            if i < KEEP or day not in days:
                days.add(day)
                continue
            try: os.remove(os.path.join(hist, f))
            except OSError: pass

    @staticmethod
    def _parse(data):
        rec = json.loads(data.decode("utf-8"))
        if not isinstance(rec, dict) or not isinstance(rec.get("rev"), int) or not isinstance(rec.get("changes"), list):
            raise ValueError("not a mod document")
        return rec

    def load(self, name, check_base=True):
        """{doc, rev, savedAt, problems[, recovered][, upgraded]}"""
        real, folder = self.folder(name)
        with self.lock(real):
            path = os.path.join(folder, "mod.json")
            out = {}
            try:
                with open(path, "rb") as f: rec = self._parse(f.read())
            except (OSError, ValueError) as e:
                rec, why = None, f"{type(e).__name__}: {e}"
                hist = os.path.join(folder, "history")
                for f in sorted(os.listdir(hist), reverse=True) if os.path.isdir(hist) else []:
                    try:
                        with open(os.path.join(hist, f), "rb") as fh: rec = self._parse(fh.read())
                        out["recovered"] = (f"mod.json could not be read ({why}); opened the save of {f[7:15]} "
                                            f"{f[16:22]} (rev {rec['rev']}) from the history instead")
                        if os.path.exists(path):   # (the bad file kept for a look, not overwritten by the next save)
                            shutil.copyfile(path, f"{path}.unreadable-{datetime.datetime.now():%Y%m%d-%H%M%S}")
                        break
                    except (OSError, ValueError):
                        continue
                if rec is None: raise StoreError(500, "unreadable", f"mod.json of {real} can't be read ({why}) and no "
                                                 "history copy can either")
            rev, saved = rec.pop("rev"), rec.pop("savedAt", None)
            if int(rec.get("version", 1)) < DOC_VERSION:
                rec["version"] = DOC_VERSION
                out["upgraded"] = True
            rec.setdefault("base", {})
            rec.setdefault("characters", [])
            rec["name"] = real
            out.update({"doc": rec, "rev": rev, "savedAt": saved})
            if check_base: out["problems"] = self.base_problems(rec)
            return out

    def save(self, name, rev, doc, rebase=False):
        """save if `rev` is the one on disk: {rev, savedAt, base, problems}; 409 conflict otherwise"""
        real, folder = self.folder(name)
        doc = self.check_doc(doc)
        with self.lock(real):
            try:
                with open(os.path.join(folder, "mod.json"), "rb") as f: cur = self._parse(f.read())["rev"]
            except (OSError, ValueError):
                cur = self.load(real, check_base=False)["rev"]   # (recovered from history, or raises)
            if rev != cur:
                raise StoreError(409, "conflict", f"this mod was saved elsewhere (another tab or window) since you opened "
                                 f"it: it is at rev {cur}, yours is from rev {rev}. Nothing was saved.", rev=cur)
            doc["name"] = real
            doc["version"] = DOC_VERSION
            doc["base"] = self.record_base(doc, rebase)
            saved = self._write(folder, doc, cur + 1)
            return {"rev": cur + 1, "savedAt": saved, "base": doc["base"], "problems": self.base_problems(doc)}

    @staticmethod
    def check_doc(doc):
        """the document's shape (not its meaning: that is validate's): a copy with the defaults filled in"""
        def bad(msg): raise StoreError(400, "bad-doc", msg)
        if not isinstance(doc, dict): bad("the mod document is a JSON object")
        if doc.get("format", build.FORMAT) != build.FORMAT: bad(f"format must be {build.FORMAT!r}")
        v = doc.get("version", DOC_VERSION)
        if not isinstance(v, int) or not 1 <= v <= DOC_VERSION: bad(f"version {v!r} is not 1 or 2")
        ch = doc.get("changes", [])
        if not isinstance(ch, list) or not all(isinstance(c, dict) for c in ch): bad("changes must be a list of objects")
        ids = [str(c.get("id")) for c in ch]
        if any(c.get("id") is None for c in ch): bad("every change needs an id")
        if len(set(ids)) != len(ids): bad("change ids must be unique")
        chars = doc.get("characters", [])
        if not isinstance(chars, list) or not all(isinstance(c, dict) for c in chars): bad("characters must be a list of objects")
        if not isinstance(doc.get("base", {}), dict): bad("base must be an object")
        wd = doc.get("words", [])      # (changed lines of the game's own text: oot/words.py)
        if not isinstance(wd, list) or not all(isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ("file", "label", "text")) for e in wd):
            bad("words must be a list of {file, label, text}")
        ts = doc.get("talkSteps", [])      # (steps of the level's own in game people's talk: oot/gametalk.py)
        if not isinstance(ts, list) or not all(isinstance(e, dict) and isinstance(e.get("flow"), str) and isinstance(e.get("at"), dict) and isinstance(e.get("steps"), list) for e in ts):
            bad("talkSteps must be a list of {flow, at, steps}")
        gd = doc.get("ground", {})      # (the level's raised and lowered ground: oot/ground.py)
        if gd:
            from . import ground
            pr = ground.problems(gd)
            if pr: bad(pr[0]["message"])
        rm = doc.get("rooms", {})      # (your rooms, the editor's active room: {map key: [{n, name}]}, tasks/ROOMS_PLAN.md Step C0; a door's two sides, Step C: oot/roomdoors.py)
        pr = room_problems(rm, ch, chars)
        if pr: bad(pr[0])
        from . import roomdoors
        pr = roomdoors.problems(ch)
        if pr: bad(pr[0])
        cb = doc.get("cubes", {})      # (cubes painted by hand in the Ground panel's Cubes brush: oot/voxels.py _paint)
        if cb:
            from . import voxels
            pr = voxels.paint_problems(cb)
            if pr: bad(pr[0])
        out = {k: v for k, v in doc.items() if k not in ("rev", "savedAt")}
        out.setdefault("base", {})
        out.setdefault("characters", [])
        out.setdefault("changes", [])
        out["format"] = build.FORMAT
        return out

    # ------------------------------------------------------------------------------------- base fingerprints
    def set_ids(self, doc):
        """{canonical "Area/Set" for each set the document names (unknown ones left out)}"""
        if self._areas is None: self._areas = level.areas(self.game)
        names = {c.get("set") for c in doc.get("changes", []) + doc.get("characters", []) if isinstance(c.get("set"), str)}
        from . import ages      # (a Both ages piece is built into the other age's map too: oot/ages.py)
        sib = ages.sibling_of(self._areas)
        adds = {str(c.get("id")): c for c in doc.get("changes", []) if isinstance(c, dict) and c.get("op") == "add"}; names |= {sib(c.get("set")) for c in adds.values() if ages.is_both_add(c, sib, adds)}
        out = set()
        for s in names:
            area, _, n = s.rpartition("/")
            hits = [f"{a['name']}/{x['name']}" for a in self._areas for x in a["sets"] if x["name"] == n and (not area or a["name"] == area)]
            if len(hits) == 1: out.add(hits[0])
        return out

    def fingerprint(self, sid):
        """SHA-1 of the set's original Static then Dynamic file (None: the set is not in the game)"""
        area, name = sid.split("/", 1)
        h, any_file = hashlib.sha1(), False
        for w in build.WHICH:
            p = self.game.path(f"Banc/{area}/{name}_{w}{level.SUFFIX}")
            try: st = os.stat(p)
            except OSError: continue
            key = (p, st.st_size, st.st_mtime_ns)
            with self._guard: d = self._sha.get(key)
            if d is None:
                with open(p, "rb") as f: d = hashlib.sha1(f.read()).digest()
                with self._guard: self._sha[key] = d
            h.update(d)
            any_file = True
        return h.hexdigest() if any_file else None

    def record_base(self, doc, rebase=False):
        base = {} if rebase else dict(doc.get("base") or {})
        for sid in self.set_ids(doc):
            if sid not in base:
                fp = self.fingerprint(sid)
                if fp: base[sid] = fp
        return base

    def base_problems(self, doc):
        out = []
        for sid, fp in sorted((doc.get("base") or {}).items()):
            now_fp = self.fingerprint(sid) if isinstance(sid, str) and "/" in sid else None
            if now_fp != fp:
                out.append(friendly.apply({"level": "blocks", "code": "base-changed", "set": sid,
                            "message": (f"{sid} is no longer in the game" if now_fp is None else
                                        f"the game's {sid} files changed since this mod's changes were made (a game "
                                        "update?): check the changes there, then save with \"rebase\" to accept")}))
        return out

    # ------------------------------------------------------------------------------------- validate and build
    def problems(self, doc, mod_name=None, load=None, cuts=None, reach=None):
        """every problem with the document, in the UI's three levels. `load`: a dict that gets {set id: {near, total, logic}} of every map the
        document changes, as built (the editor's Load meter, oot/actorcount.py)"""
        try:
            doc = self.check_doc(doc)
        except StoreError as e:
            return [friendly.explain(x) for x in [{"level": "blocks", "code": "bad-doc", "message": e.message}]]
        b = build.Builder(self.game)
        b.mod_name = mod_name or str(doc.get("name", ""))
        b.mod_id = str(doc.get("modId") or "")
        layouts = {}
        try:
            from . import actorcount      # (the build of this very document, shared with the Load meter's POST /api/load: once, not twice, when a level opens)
            b, layouts, _, warn, made = actorcount.applied(self.game, doc, b.mod_name, b.mod_id)
            warn = list(warn)      # (the shared list stays as built: this one gets the document's own problems)
            if load is not None:
                for sid, lay in layouts.items():
                    n, _at, total = actorcount.peak(self.game, [(a.get("Gyaml"), a.get("Translate")) for _w, a in lay.actors()])
                    load[sid] = {"near": n, "total": total, "logic": actorcount.ai_groups(lay.root)}
        except build.ChangeError as e:
            warn, made = [build.W("error", "bad-change", str(e))], {}
        out = [to_level(w) for w in warn] + self.base_problems(doc)

        ids = {k: int(v, 16) for k, v in made.items()}   # (the hashes the document's adds got, for "@id")
        if cuts is not None and getattr(b, "cuts", None):      # (the pieces a cut reaches and their cut copies: the editor draws the hole, oot/cut.py view_names)
            from . import cut as _cutv
            cuts.update(_cutv.view_names(b, made))
        if reach is not None and getattr(b, "cut_boxes", None):      # (each Cut Box's Cutting list: what it reaches, oot/cut.py reach)
            from . import cut as _cutr
            reach.update(_cutr.reach(b))

        def type_of(c):
            if c.get("op") == "add": return c.get("type")
            try:
                lay = layouts.get("/".join(b.set_id(c.get("set"))))
                return lay.find(build.parse_hash(c.get("hash", c.get("chest", c.get("gate", c.get("platform")))), ids))[1]["Gyaml"] if lay else None
            except (build.ChangeError, TypeError, KeyError):
                return None
        def switch_of(c):   # (the type of the one switch a condition waits for, if it is there)
            on = c.get("on")
            if c.get("op") != "condition" or not isinstance(on, list) or len(on) != 1: return None
            try:
                lay = layouts.get("/".join(b.set_id(c.get("set"))))
                g = lay.find(build.parse_hash(on[0], ids))[1]["Gyaml"] if lay else None
                from . import cut as cut_, solid as solid_
                return (solid_.base_of(g) or cut_.base_of(g) or g) if g else None      # (a piece placed as its solid clone, the Torch: known by what it is)
            except (build.ChangeError, TypeError, KeyError):
                return None
        for c in doc.get("changes", []):   # (see PROVEN)
            if c.get("op") == "trigger":   # (a trigger a preset builds is proven as the condition it maps onto)
                if isinstance(c.get("when"), dict) and not c["when"].get("on"): continue
                c = trigger.as_condition(c) or c
            t = type_of(c)
            if c.get("op") == "add" and (c.get("cutBox") is True or c.get("oob") == "safe" or c.get("walkBox") is True): continue   # (a Cut Box, a Safe Box, a Walk Map Box: never placed in the game; the build says what it did)
            if c.get("op") == "condition" and not c.get("on"): continue   # (nothing is written: an ordinary chest or gate)
            if proven(c, t, switch_of(c)) is None:
                what = {"move": "moving" + (" (with scale)" if "scale" in c else ""), "set": f"setting {c.get('key')} on",
                        "add": "adding", "delete": "deleting", "link": "linking", "unlink": "unlinking",
                        "text": "giving its own text to", "rail": "putting on a rail", "orbit": "setting circling", "lock": "locking", "trigger": "setting up a trigger for", "condition": ("starting" if "platform" in c else "opening" if "gate" in c else "making materialize" if c.get("style") == "materialize" or c.get("how") == "magic" else "making appear") + (f" (with {switch_of(c)})" if switch_of(c) else "")}.get(c.get("op"), c.get("op"))
                out.append({"level": "untested", "code": "untested-in-game", "change": str(c.get("id")), "set": c.get("set"),
                            "message": f"{what} {t or 'this object'}: no change like this has been loaded by the game yet"})
        for modname, fn in (("npc", "validate"), ("refs", "problems"), ("teleportcheck", "problems"), ("tpdoor", "problems")):      # (teleportcheck: a Teleport Link spot that would send Link straight back, oot/teleportcheck.py; tpdoor: the TP doors' channels, oot/tpdoor.py)
            f = optional(modname, fn)
            if f is None: continue
            try:
                extra = f(doc) or []
                out.extend(p if p.get("level") in ("blocks", "likely", "untested") else to_level(p) for p in extra)
            except Exception as e:
                out.append({"level": "untested", "code": f"{modname}-failed", "message": f"oot.{modname}.{fn} failed: {e}"})
        chars = {c.get("id"): c for c in doc.get("characters") or [] if isinstance(c, dict)}
        for x in out:      # (a person's problem: in that person's map)
            c = chars.get(x.get("character")) if x.get("character") else None
            if c and not x.get("set") and isinstance(c.get("set"), str): x["set"] = c["set"]
        return [friendly.explain(x, self._piece_of(x, doc, layouts, ids, b, chars)) for x in out]

    def _piece_of(self, p, doc, layouts, ids, b, chars=None):
        """{"name", "type", "hash", "change"} of the piece a problem is about (the editor's "Show me" and "Undo" use it), or None.
        A person's problem: {"name", "type": their look, "hash": None, "change": None, "character": their id}"""
        c = (chars or {}).get(p.get("character")) if p.get("character") else None
        if c is not None:
            return {"name": c.get("name") if isinstance(c.get("name"), str) and c.get("name") else piece_name(c["base"]) if isinstance(c.get("base"), str) else "A person",
                    "type": c.get("base"), "hash": None, "change": None, "character": str(p["character"])}
        try:
            chg = next((c for c in doc.get("changes", []) if str(c.get("id")) == str(p.get("change"))), None)
            raw = p.get("hash")
            if raw is None and chg:
                for k in ("hash", "chest", "gate", "platform"):
                    if k in chg: raw = chg[k]; break
                else:
                    raw = (chg.get("then") or {}).get("target") if isinstance(chg.get("then"), dict) else None
            typ, h = None, None
            if raw is not None:
                h = build.parse_hash(raw, ids)
                lay = layouts.get("/".join(b.set_id(p.get("set") or (chg or {}).get("set"))))
                a = lay.find(h)[1] if lay else None
                typ = a["Gyaml"] if a else None
            if typ is None and chg and chg.get("op") == "add": typ = chg.get("type")
            if h is None and chg and chg.get("op") == "add" and str(chg.get("id")) in ids: h = ids[str(chg["id"])]
            if typ is None and h is None and not chg: return None
            if chg and chg.get("op") == "add" and chg.get("cutBox") is True and typ == chg.get("type"):      # (a Cut Box: not "Trigger Box", the Area it is made as)
                return {"name": "Cut Box", "type": typ, "hash": build.hexh(h) if h is not None else None,
                        "change": str(chg.get("id"))}
            return {"name": piece_name(typ) if typ else friendly.OP_WORDS.get((chg or {}).get("op")), "type": typ, "hash": build.hexh(h) if h is not None else None,
                    "change": str(p["change"]) if p.get("change") not in (None, "") else None}
        except (build.ChangeError, TypeError, KeyError, ValueError, AttributeError):
            return None

    def build(self, name, ground_light=True, walk_map=False):
        """build the saved mod into out\\mods\\<name>\\ (one build at a time; a failed build leaves the last good one).
        ground_light, walk_map: Play's two experimental options, as Export passes them (oot/share.py: Export builds what Play would)"""
        real, folder = self.folder(name)
        r = self.load(real)
        # (a snapshot: a save arriving during the build goes into the next one)
        return self._build(r["doc"], real, r["rev"], os.path.join(self.out, real), os.path.join(folder, "builds.json"), ground_light=ground_light, walk_map=walk_map)

    def build_doc(self, doc, anyway=False, ground_light=True, walk_map=False):
        """build an unsaved document (the browser's current one) into the play-test slot out\\mods\\_playtest\\.
        Nothing is written under projects\\. anyway: Play anyway, built past the problems that would stop it (the build itself may still fail)"""
        # (ground_light False: Play's option "Bake ground light" off, the ground keeps the game's baked light: a quick test, oot/groundlight.py)
        # (walk_map True: Play's option "Remake enemy walk map" on, every changed area's walk map made again whole: oot/navbake.py files_generated)
        doc = self.check_doc(doc)
        if not isinstance(doc.get("name"), str) or not doc["name"]: doc["name"] = PLAYTEST
        r = self._build(doc, PLAYTEST, None, os.path.join(self.out, PLAYTEST_OUT),
                        os.path.join(self.out, PLAYTEST_OUT + ".builds.json"), anyway=anyway, ground_light=ground_light, walk_map=walk_map)
        r["slot"] = PLAYTEST
        return r

    def _build(self, doc, real, rev, final, counter, anyway=False, ground_light=True, walk_map=False):
        from .progress import say      # (Play's card: oot/progress.py; nothing when no page is listening)
        say("check", "start", f"{len(doc.get('changes') or [])} changes")
        probs = self.problems(doc, real)
        blocks = [p for p in probs if p["level"] == "blocks"]
        say("check", "fail" if blocks and not anyway else "done", (f"{len(blocks)} left as they are" if anyway else f"{len(blocks)} to fix") if blocks else "All clear")
        if blocks and not anyway:
            first = blocks[0]
            raise StoreError(409, "blocked", "Can't play yet: " + first["message"] + (f" ({len(blocks) - 1} more to fix)" if len(blocks) > 1 else ""),
                             problems=probs, count=len(blocks))
        if doc.get("characters") and optional("npc", "build") is None:
            raise StoreError(409, "blocked", "the mod has characters, but this copy of the editor can't build characters",
                             problems=probs)
        say("build", "start", "Waiting for the last build" if self.build_lock.locked() else "")
        if not self.build_lock.acquire(timeout=300):
            raise StoreError(503, "busy", "another build is still running")
        try:
            os.makedirs(self.out, exist_ok=True)
            tmp = os.path.join(self.out, f".{real}.building-{uuid.uuid4().hex[:8]}")
            try:
                b = build.Builder(self.game)
                b.ground_light = ground_light      # (Play's option Bake ground light; Export follows it since 2026-12-01: what was tested is what is shared)
                b.walk_map = walk_map      # (Play's option Remake enemy walk map, and Export's with it: the remake takes minutes in a big area)
                rep = b.build(doc, tmp, clean=False)
                if not rep["ok"]:
                    say("build", "fail", "Found errors")
                    raise StoreError(409, "blocked", "the build found errors", problems=[to_level(w) for w in rep["warnings"]])
                say("build", "done", f"{len(rep['files'])} files")
                npc_rep, merged = None, []
                if doc.get("characters"):
                    say("characters", "start", f"{len(doc['characters'])} people")
                    tables = self._own_tables(tmp)      # (the build's own tables, merged back after the characters' writer: _keep_build_rows)
                    npc_rep = optional("npc", "build")(doc, tmp, built={f["path"] for f in rep["files"]},
                                                        baked=[(p["set"], p["hash"]) for p in (rep.get("bakeentry") or {}).get("pieces", []) if p.get("bakeable")])
                    merged = self._keep_build_rows(tmp, tables)
                    if getattr(b, "sign_messages", None):   # (the characters' writer rebuilt the message archives
                        build.write_messages(self.game, b.sign_messages, os.path.join(tmp, "romfs"))   # from the game's)
                    say("characters", "done", f"{len(doc['characters'])} people")
                try:   # (under build_lock: one build at a time)
                    with open(counter, encoding="utf-8") as f: n = int(json.load(f).get("last", 0)) + 1
                except (OSError, ValueError, AttributeError):
                    n = 1
                write_atomic(counter, json.dumps({"last": n}).encode())
                result = {"name": real, "level": str(doc.get("name", "")), "buildNo": n, "rev": rev, "builtAt": now(), "folder": final,      # (level: the document's own name, what its saved flags are named by)
                          "files": rep["files"], "sizeTable": rep["size_table"], "log": rep["log"] + merged,
                          "newHashes": rep["new_hashes"], "problems": probs,
                          "groundLight": bool(ground_light), "walkMap": bool(walk_map)}      # (how it was made: Export reuses a build only when it was made the way it is asked for now, oot/share.py _built)
                if npc_rep is not None: result["characters"] = npc_rep
                os.makedirs(os.path.join(tmp, "romfs"), exist_ok=True)   # (a document with no changes: an empty mod)
                with open(os.path.join(tmp, "build.json"), "w", encoding="utf-8") as f: json.dump(result, f, indent=1)
                from . import flaglist
                flaglist.write(b, tmp)      # (flags.json next to build.json: every saved flag of the signal layer, its role, whether it resets, the value it should have: the save readout of the game tests)
                self._swap(tmp, final)
                return result
            finally:
                if os.path.isdir(tmp): shutil.rmtree(tmp, ignore_errors=True)
        finally:
            self.build_lock.release()

    @staticmethod
    def _own_tables(tmp):
        """{romfs path: bytes} of the RSDB tables the build wrote into `tmp`: what the character builder is about to write again"""
        root, out = os.path.join(tmp, "romfs", "RSDB"), {}
        for f in sorted(os.listdir(root)) if os.path.isdir(root) else ():
            with open(os.path.join(root, f), "rb") as fh: out["RSDB/" + f] = fh.read()
        return out

    def _keep_build_rows(self, tmp, before):
        """the character builder writes the RSDB tables again from the game's (the game's rows plus the characters'). Each table the build had
        written (`before`) is merged with that one row by row against the game's own, as two mods are merged (oot/mergemods.py): every row the build
        made stays exactly as it made it, the characters' rows join it. (Until 2026-11-26 the clones' rows were made again from their bases instead,
        so a clone whose row is its own lost it: the young Dark Link kept the adult's model and animations in the table and his young weapons had
        no rows (seen in testing: he did not appear); a recoloured enemy lost its own model the same way.) -> log lines (rows both wrote differently)"""
        from . import mergemods
        lines = []
        for rel, raw in sorted(before.items()):
            path = os.path.join(tmp, "romfs", *rel.split("/"))
            now_ = open(path, "rb").read() if os.path.isfile(path) else None
            if now_ == raw: continue
            if now_ is None: data, how = raw, mergemods.kind(rel)
            else:
                m = mergemods.Merge(rel, self.game, [("the build", raw), ("the characters", now_)])
                data, how = m.run()
                lines += ["%s: %s was written differently by the build and the characters; the characters' is kept" % (rel, c["what"]) for c in m.clashes]
            if how != mergemods.kind(rel):      # (a table the merge could not read as a table: one side would lose its rows)
                raise StoreError(500, "tables", f"{rel}: the build's and the characters' rows could not be merged ({how})")
            with open(path, "wb") as f: f.write(data)
        return lines

    @staticmethod
    def _swap(new, final, aside="."):
        """the new folder in place of the old one: the old renamed aside first (its name starting with `aside`),
        put back if the swap fails, then removed"""
        old = None
        if os.path.exists(final):
            old = os.path.join(os.path.dirname(final), f"{aside}{os.path.basename(final)}.old-{uuid.uuid4().hex[:8]}")
            for i in range(20):
                try:
                    os.replace(final, old)
                    break
                except PermissionError:
                    if i == 19: raise StoreError(503, "file-busy", f"{final} is in use (is the game or an explorer window "
                                                 "holding it?); nothing was changed")
                    time.sleep(0.05 * (i + 1))
        try:
            os.replace(new, final)
        except OSError:
            if old: os.replace(old, final)
            raise
        if old: shutil.rmtree(old, ignore_errors=True)

    # ------------------------------------------------------------------------- install into the game's mods\
    def _installed(self, name):
        r"""(the folder in mods\ for this name, matched ignoring case, or None; its marker or None)"""
        check_name(name)
        if not os.path.isdir(self.game_mods): return None, None
        for f in os.listdir(self.game_mods):
            if f.lower() in (name.lower(), "_" + name.lower()) and os.path.isdir(os.path.join(self.game_mods, f)):   # ("_": switched off on My mods)
                path = os.path.join(self.game_mods, f)
                try:
                    with open(os.path.join(path, MARKER), encoding="utf-8") as fh: m = json.load(fh)
                    if not (isinstance(m, dict) and m.get("madeBy") == MADE_BY): m = None
                except (OSError, ValueError):
                    m = None
                return path, m
        return None, None

    def _leftovers(self, real):
        """temporary folders of an earlier install or uninstall of this mod that was cut short ("-" names: the size
        table never reads them)"""
        rx = re.compile(r"-" + re.escape(real) + r"\.(installing|old|removing)-[0-9a-f]{8}", re.I)
        for f in os.listdir(self.game_mods) if os.path.isdir(self.game_mods) else []:
            if rx.fullmatch(f): shutil.rmtree(os.path.join(self.game_mods, f), ignore_errors=True)

    def merge(self):
        r"""mods\zz_Merged\: one merged copy of each file two enabled mods both ship (oot/mergemods.py); its report, kept as last_merge"""
        from . import mergemods
        try:
            self.last_merge = mergemods.rebuild(self.game_mods, self.game)
        except Exception as e:
            self.last_merge = {"merged": [], "clashes": [], "order": [], "problems": [{"level": "likely", "code": "merge-failed",
                               "message": "the mods' shared files could not be merged (%s: %s): each shared file is the last mod's, as the game picks" % (type(e).__name__, e)}]}
        return self.last_merge

    def run_size_table(self):
        r"""merge the mods' shared files (mods\zz_Merged), then run mods\zz_SizeTable\size_table.py (the one shared table for every
        enabled mod, the merged copies included): {ok, output, problems, merge}"""
        from .progress import say
        say("merge", "start", "Mods that share files")
        merge = self.merge()
        n = len(merge.get("merged") or [])
        say("merge", "done", f"{n} file{'' if n == 1 else 's'} merged" if n else "Nothing shared")
        say("sizetable", "start", "Sizing every mod's files")
        try:
            r = subprocess.run([sys.executable, "-X", "utf8", "-I", self.size_table], capture_output=True, text=True,
                               timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                               env=dict(os.environ, ZELDAMAKER_GAME_ROMFS=self._romfs) if self._romfs else None)
            ok, out = r.returncode == 0, (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip().splitlines()
            if ok and os.path.isfile(self.size_table) and os.path.basename(os.path.dirname(self.size_table)) == "zz_SizeTable":
                try:      # (a NEW model file (a recoloured enemy's copy) gets a row of its own: oot/sizerows.py; the table lists none for it and the copies over 1 MB did not load)
                    from . import sizerows
                    out += [f"{k}: new row {row} (file {size})" for k, size, row in sizerows.add_unlisted(self.game_mods, romfs=self._romfs)]
                except Exception as e:
                    out.append(f"sizerows: {type(e).__name__}: {e}")
        except (OSError, subprocess.SubprocessError) as e:
            ok, out = False, [f"{type(e).__name__}: {e}"]
        say("sizetable", "done" if ok else "fail", "Done" if ok else "Failed")
        probs = [] if ok else friendly.apply_all([{"level": "blocks", "code": "size-table-failed", "output": out[-60:],
                                "message": "mods\\zz_SizeTable\\size_table.py failed: the game may crash loading the "
                                           "mods; do not play until it runs cleanly (its output is attached)"}])
        return {"ok": ok, "output": out[-200:], "problems": friendly.apply_all(merge.get("problems", [])) + probs, "merge": merge}

    def conflicts(self, real, files):
        r"""other enabled mods in mods\ that ship a file this mod writes and that could not be mixed ({mod, file, winner} each): a
        file merged cleanly into zz_Merged (oot/mergemods.py), the same bytes, an off mod ("_"), the size table and the editor's own
        folders are not conflicts. In a file that cannot be mixed the later mod wins (My mods' order; Play's slot last). Read only."""
        from . import mergemods
        out = []
        if not os.path.isdir(self.game_mods): return out
        rep = getattr(self, "last_merge", None) or {}
        clean = {m["file"].lower() for m in rep.get("merged", []) if not m.get("clashes")}
        clashes = {}
        for c in rep.get("clashes", []): clashes.setdefault(c["file"].lower(), []).append(c)
        mods = [m for m in mergemods.folders(self.game_mods) if m["on"]]
        at = {m["name"].lower(): i for i, m in enumerate(mergemods.ordered(mods, mergemods.saved_order(self.game_mods)))}
        me = mergemods.plain_name(real)
        for other in mods:
            if other["name"].lower() == me.lower(): continue
            for rel in files:
                if not rel.startswith("romfs/"): continue
                r = rel[len("romfs/"):]
                theirs = os.path.join(other["path"], *rel.split("/"))
                if not os.path.isfile(theirs) or mergemods.SIZE_FILE.fullmatch(r.lower()) or r.lower() in clean: continue
                mine = os.path.join(self.game_mods, real, *rel.split("/"))
                if os.path.isfile(mine) and mergemods.sha1(mine) == mergemods.sha1(theirs): continue
                said = [c for c in clashes.get(r.lower(), []) if {n.lower() for n in c["mods"]} == {me.lower(), other["name"].lower()}]
                if r.lower() in clashes and not said: continue      # (merged; its clashes are between other mods)
                winner = me if at.get(me.lower(), -1) > at.get(other["name"].lower(), -1) else other["name"]
                c = {"mod": other["folder"], "file": r, "winner": winner}
                if said: c["what"] = [x["message"] for x in said][:5]
                out.append(c)
        return out

    @staticmethod
    def conflict_message(conflicts):
        by = {}
        for c in conflicts: by.setdefault(c["mod"], []).append(c)
        parts = []
        for m, cs in by.items():
            fs = [c["file"] for c in cs]
            win = {c.get("winner") for c in cs} - {None}
            parts.append("mods\\%s also ships %s%s%s" % (m, ", ".join(fs[:3]), " and %d more" % (len(fs) - 3) if len(fs) > 3 else "",
                                                          " (%s's copy is used)" % win.pop() if len(win) == 1 else ""))
        return ("; ".join(parts) + ". Only one copy of a file that cannot be mixed is used in game, so the other mod's changes to it "
                "are lost. Change the order or turn one off on the My mods page; both mods were left untouched.")

    def _allowed(self, game_running):
        if not install_allowed(self.root):
            raise StoreError(403, "install-not-allowed", "installing into the game's mods folder is switched off "
                             "(projects\\settings.json \"installAllowed\": false)")
        if game_running: raise StoreError(409, "game-running", "close the game first: it holds the mods' files open")

    def install(self, name, game_running=False):
        r"""the last build into mods\<name>\ (only a folder that is absent or carries the editor's marker), then the
        shared size table. Files the previous install wrote that this build lacks are removed; files someone else put
        in the folder are kept; nothing else in mods\ is touched."""
        self._allowed(game_running)
        real, _ = self.folder(name)
        rev = self.load(real, check_base=False)["rev"]
        src = os.path.join(self.out, real)
        try:
            with open(os.path.join(src, "build.json"), encoding="utf-8") as f: info = json.load(f)
        except (OSError, ValueError):
            info = None
        if info is None or not os.path.isdir(os.path.join(src, "romfs")):
            raise StoreError(409, "not-built", f"{real} has not been built yet: build it first")
        if int(info.get("rev", 0)) < rev:
            raise StoreError(409, "stale-build", f"{real} was saved (rev {rev}) after its last build (rev {info.get('rev')}): "
                             "build again before installing", rev=rev, buildRev=info.get("rev"))
        return self._install_from(real, src, info)

    def install_playtest(self, game_running=False):
        r"""the play-test build (out\mods\_playtest) into mods\EditorPlaytest\, replacing what Play put there before"""
        self._allowed(game_running)
        src = os.path.join(self.out, PLAYTEST_OUT)
        try:
            with open(os.path.join(src, "build.json"), encoding="utf-8") as f: info = json.load(f)
        except (OSError, ValueError):
            info = None
        if info is None or not os.path.isdir(os.path.join(src, "romfs")):
            raise StoreError(409, "not-built", "nothing has been built for a play test yet")
        r = self._install_from(PLAYTEST, src, info)
        r["slot"] = PLAYTEST
        return r

    def playtest_state(self):
        """{name, installed, buildNo} of the play-test slot in mods\\"""
        dst, marker = self._installed(PLAYTEST)
        return {"name": PLAYTEST, "installed": dst is not None and marker is not None,
                "buildNo": (marker or {}).get("buildNo"), "installedAt": (marker or {}).get("installedAt")}

    def _install_from(self, real, src, info):
        from . import mergemods
        from .progress import say
        say("install", "start", f"Copying into mods\\{real}")
        with self.build_lock:
            dst, marker = self._installed(real)
            if dst is not None and marker is None:
                raise StoreError(409, "not-ours", f"mods\\{os.path.basename(dst)} exists but was not made by the editor "
                                 f"(no {MARKER}): it is left alone. Rename the mod or move that folder.")
            if dst is None: dst = os.path.join(self.game_mods, real)
            elif real == PLAYTEST and os.path.basename(dst)[:1] == "_":      # (Play's slot switched off on My mods: Play turns it on)
                on = os.path.join(self.game_mods, PLAYTEST)
                os.replace(dst, on)
                dst = on
            os.makedirs(self.game_mods, exist_ok=True)
            self._leftovers(real)
            tmp = os.path.join(self.game_mods, f"-{real}.installing-{uuid.uuid4().hex[:8]}")   # ("-": size_table skips it)
            try:
                shutil.copytree(os.path.join(src, "romfs"), os.path.join(tmp, "romfs"))
                files = sorted(os.path.relpath(os.path.join(dp, f), tmp).replace(os.sep, "/")
                               for dp, _, fs in os.walk(tmp) for f in fs)
                ours = set(marker.get("files", [])) if marker else set()
                kept, removed = [], sorted(ours - set(files))
                if marker:   # (files the editor did not write: carried over untouched in a mod of your own. Play's slot is the editor's
                             # alone and holds this build and nothing else: a file an earlier build left there unlisted (2026-11-26: a
                             # Graveyard build's Gimmick0 light rigs, carried into every play test after it without the memory its
                             # extra entry needs, crashed each one at start: oot/lightrig.py MEMORY) goes with the rest)
                    for dp, _, fs in os.walk(dst):
                        for f in fs:
                            rel = os.path.relpath(os.path.join(dp, f), dst).replace(os.sep, "/")
                            if rel in (MARKER, mergemods.MANIFEST) or rel in ours or rel in files: continue
                            if real == PLAYTEST:
                                removed.append(rel)
                                continue
                            os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
                            shutil.copy2(os.path.join(dp, f), os.path.join(tmp, rel))
                            kept.append(rel)
                    removed.sort()
                try:      # (zeldamaker.json: what the mod is and adds, for My mods and other tools)
                    mergemods.write_manifest(tmp, real, info.get("buildNo"), self.game)
                except Exception:
                    pass
                with open(os.path.join(tmp, MARKER), "w", encoding="utf-8") as f:
                    json.dump({"madeBy": MADE_BY, "name": real, "buildNo": info.get("buildNo"), "rev": info.get("rev"),
                               "installedAt": now(), "files": files}, f, indent=1)
                self._swap(tmp, dst, aside="-")
            finally:
                if os.path.isdir(tmp): shutil.rmtree(tmp, ignore_errors=True)
            say("install", "done", f"{len(files)} files")
            table = self.run_size_table()
            clash = self.conflicts(os.path.basename(dst), files)
        msg = (f"{real} (build {info.get('buildNo')}) is in place in mods\\{os.path.basename(dst)}. Start the game "
               "yourself to play it." if table["ok"] else
               f"{real} was copied into mods\\{os.path.basename(dst)}, but the size table failed: do not play yet.")
        if clash: msg = "Another mod ships the same files: " + self.conflict_message(clash) + " " + msg
        probs = friendly.apply_all(table["problems"] + ([{"level": "likely", "code": "mod-conflict", "conflicts": clash,
                                       "message": self.conflict_message(clash)}] if clash else []))
        return {"name": real, "folder": dst, "buildNo": info.get("buildNo"), "rev": info.get("rev"), "installed": True,
                "files": len(files), "removed": removed, "kept": kept, "sizeTableOk": table["ok"],
                "sizeTable": table["output"], "conflicts": clash, "problems": probs, "message": msg}

    def uninstall(self, name, game_running=False):
        r"""remove mods\<name>\ if the editor made it (marker), then re-run the shared size table"""
        self._allowed(game_running)
        check_name(name)
        with self.build_lock:
            dst, marker = self._installed(name)
            if dst is None: raise StoreError(404, "not-installed", f"there is no mods\\{name} folder")
            if marker is None:
                raise StoreError(409, "not-ours", f"mods\\{os.path.basename(dst)} was not made by the editor (no {MARKER}): "
                                 "left alone")
            real = os.path.basename(dst)
            self._leftovers(real)
            aside = os.path.join(self.game_mods, f"-{real}.removing-{uuid.uuid4().hex[:8]}")
            for i in range(20):
                try:
                    os.replace(dst, aside)
                    break
                except PermissionError:
                    if i == 19: raise StoreError(503, "file-busy", f"mods\\{real} is in use; nothing was removed")
                    time.sleep(0.05 * (i + 1))
            shutil.rmtree(aside, ignore_errors=True)
            table = self.run_size_table()
        return {"name": real, "removed": True, "sizeTableOk": table["ok"], "sizeTable": table["output"],
                "problems": table["problems"],
                "message": f"mods\\{real} removed." + ("" if table["ok"] else " The size table failed: do not play yet.")}


_names = {}


def piece_name(typ):
    """the player's name for a placed piece: the kit piece of that type (the first, as the editor's labels do), else the type's words"""
    if not _names:
        try:
            from . import kit
            for p in kit.load()["pieces"]: _names.setdefault(p["type"], p["name"])
        except (OSError, ValueError, KeyError):
            pass
    if typ in _names: return _names[typ]
    t = re.sub(r"^(Obj|Npc|Enemy|Item|FldObj|Land)_", "", str(typ))
    t = re.sub(r"_[A-Z]_\d+$|_\d+$", "", t)
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", t).replace("_", " ").strip() or "This object"


def to_level(w):
    """a build.py warning ({level: error|warning|info, code, ...}) in the UI's levels"""
    p = {k: v for k, v in w.items() if k != "level"}
    code = w.get("code", "")
    if code in BLOCKS or w.get("level") == "error": lvl = "blocks"
    elif code in UNTESTED or w.get("level") == "info": lvl = "untested"
    else: lvl = "likely"
    p["level"] = lvl
    return friendly.apply(p)   # (a gentle line; the technical text goes to `detail`)


def optional(module, fn):
    """oot.<module>.<fn> when that module exists and has it (other parts of the editor); None otherwise"""
    import importlib
    try:
        m = importlib.import_module(f"oot.{module}")
    except ImportError:
        return None
    except Exception as e:
        sys.stderr.write(f"oot.{module} failed to import: {e}\n")
        return None
    f = getattr(m, fn, None)
    return f if callable(f) else None


def install_allowed(root=None):
    """projects\\settings.json "installAllowed": on unless set to false (a design decision, 2026-11-11)"""
    try:
        with open(os.path.join(root or PROJECTS, "settings.json"), encoding="utf-8") as f: st = json.load(f)
        return not (isinstance(st, dict) and st.get("installAllowed") is False)
    except (OSError, ValueError):
        return True


def routes(ApiError, game_running, store=None):
    """the storage, validate, build and install routes for server.py: {(method, path): fn(query, body)}"""
    store = store or Store()

    def wrap(fn):
        def run(q, body):
            try:
                return fn(q, body)
            except StoreError as e:
                err = ApiError(e.status, e.code, e.message)
                err.extra = e.extra
                raise err
        return run

    def need(q, key):
        if not q.get(key): raise StoreError(400, "missing", f"the query needs {key}=")
        return q[key]

    def body_obj(body):
        if not isinstance(body, dict): raise StoreError(400, "bad-body", "the body must be a JSON object")
        return body

    def mods_get(q, body): return 200, {"mods": store.list()}

    def mods_post(q, body): return 201, store.create(body_obj(body).get("name"))

    def mod_get(q, body): return 200, store.load(need(q, "name"))

    def mod_post(q, body):
        b = body_obj(body)
        if not isinstance(b.get("rev"), int): raise StoreError(400, "bad-body", "the body needs the rev you loaded")
        return 200, store.save(need(q, "name"), b["rev"], b.get("doc"), rebase=b.get("rebase") is True)

    def validate(q, body):
        b = body_obj(body)
        name = b.get("name") or q.get("name")
        load, cuts, reach = {}, {}, {}      # (each changed map's full objects and logic groups as built: the editor's Load meter, oot/actorcount.py; the cut pieces, oot/cut.py view_names)
        return 200, {"problems": store.problems(b.get("doc"), name if isinstance(name, str) else None, load, cuts, reach), "load": load, "cuts": cuts, "cutReach": reach}

    def build_post(q, body):
        if isinstance(body, dict) and "doc" in body: return 200, store.build_doc(body["doc"])
        return 200, store.build(need(q, "name"))

    def feedback_post(q, body):   # ("Did it work?" answers: oot/feedback.py)
        from . import feedback
        b = body_obj(body)
        name = q.get("name") or b.get("name")
        if not name: raise StoreError(400, "missing", "the query needs name=")
        return 201, {"entry": feedback.add(store, name, b)}

    def feedback_get(q, body):
        from . import feedback
        return 200, feedback.read(store, need(q, "name"))

    def share_get(q, body):   # (the .zmaker file: oot/share.py)
        from . import share
        return 200, share.export(store, need(q, "name"))

    def share_mod(q, body):   # (Export: the mod folder as a .zip, built again from the saved level: oot/share.py)
        from . import share
        b = body_obj(body)
        return 200, share.export_mod(store, need(b, "name"), **share.build_options(b))

    def share_info(q, body):   # (the Export window: what the zip will hold, in plain words)
        from . import share
        b = body_obj(body)
        return 200, share.mod_info(store, need(b, "name"), **share.build_options(b))

    def share_open(q, body):
        from . import share
        b = body_obj(body)
        return 201, share.import_(store, share.decode(b), b.get("name") or None, b.get("build") is True)

    def install(q, body): return 200, store.install(need(q, "name"), game_running())

    def uninstall(q, body): return 200, store.uninstall(need(q, "name"), game_running())

    return {k: wrap(v) for k, v in {
        ("GET", "/api/mods"): mods_get, ("POST", "/api/mods"): mods_post,
        ("GET", "/api/mod"): mod_get, ("POST", "/api/mod"): mod_post,
        ("GET", "/api/share"): share_get, ("POST", "/api/share/open"): share_open, ("POST", "/api/share/mod"): share_mod, ("POST", "/api/share/mod/info"): share_info,
        ("POST", "/api/feedback"): feedback_post, ("GET", "/api/feedback"): feedback_get,
        ("POST", "/api/validate"): validate, ("POST", "/api/build"): build_post, ("POST", "/api/install"): install, ("POST", "/api/uninstall"): uninstall,
    }.items()}

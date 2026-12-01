"""Maker's Play button: build, install, then start the chosen game (oot/runner.py: bin/longshot.exe, bin/HeyListen.exe or bin/hookshot.exe) the
way a player would (a normal window, normal saves: Longshot with --user <launcher data>\\user, as its launcher starts it), detached. Used for POST /api/play only; never while the game runs. Tests pass their own `launcher`.

Three of this recomp's own test switches are ON in a Play (a design decision, 2026-11-14), none of
game_run.py's quiet ones. Another recomp or emulator ignores them; the editor itself uses none of them (a design decision, 2026-11-18: the editor's own
features are only what the save file can really hold):
  HOS_OOT_PROTECT_HEARTS=1   Link cannot die (the game's Cheats page's Hearts row still overrides it)
  HOS_OOT_CHEATS=1           the recomp's debug tools are on (the switch above is only read with it)
  HOS_INPUT_LIVE=<file>      the recomp reads `!cheat n` lines appended to runs\\play_live.txt while it runs: only a separate
                             testing trainer writes them. Emptied at every Play, so nothing old is replayed.

Also the playground (GET /api/playground): an empty build zone in an existing area, with its own arrival point and an
entrance that leads to it, as changes the editor adds to a mod."""
import os
import re
import subprocess
import sys
import threading
import time

from . import flight, runner      # (runner: which game, its folder and the file to start)
from .progress import Stream, say      # (Play's card: each step as it happens, POST /api/play?stream=1)

TEST_VARS = ("HOS_", "RX_VK_")   # (a test run's switches must never reach the player's game)
_STARTED = time.time()      # (when this editor loaded its code: `stale`)


def stale(root=None, since=None):
    """the editor's own code files changed on disk since this editor started (newest first): a fix made while the editor is open is not in it until it
    is started again (seen in testing, 2026-11-16: a Play 12 minutes after a fix still ran the code from before it, and looked like the fix had failed)"""
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    since = _STARTED if since is None else since
    out = []
    for folder in (root, os.path.join(root, "oot")):
        try: names = os.listdir(folder)
        except OSError: continue
        for f in names:
            if not f.endswith(".py"): continue
            try: m = os.path.getmtime(os.path.join(folder, f))
            except OSError: continue
            if m > since + 1: out.append((m, os.path.relpath(os.path.join(folder, f), root).replace(os.sep, "/")))
    return [f for _m, f in sorted(out, reverse=True)]
LIVE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runs", "play_live.txt")
PLAY_VARS = {"HOS_OOT_CHEATS": "1", "HOS_OOT_PROTECT_HEARTS": "1"}      # (see the module's text)
# A FILE THAT TURNS ON THE GAME'S GPU PASS TIMING for the next Plays (hookshot_vk.dll RX_VK_PASS_TIMING=1: every 600 presents the game's log
# gets the milliseconds of GPU work a frame by pass and by shader program). It slows the game a little, so it is off unless this file is there.
# Made and removed by hand or by a session chasing a slowdown (tasks/GROUND.md section 7). Its other lines of the form RX_VK_NAME=value are set
# too (only RX_VK_ ones: the graphics layer's own switches), e.g. RX_VK_DRAW_STATS=1 and RX_VK_DUMP_DIR=<folder>: a file draw_stats.now made in that
# folder while the game runs has the next frame's triangles and pixels counted by program, written there as draw_stats_<frame>.
GPU_TIMING = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runs", "gpu_timing.on")
def launch():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(TEST_VARS)}
    env.update(PLAY_VARS)
    if os.path.exists(GPU_TIMING):      # (a design decision, 2026-11-17)
        env["RX_VK_PASS_TIMING"] = "1"
        try:
            for line in open(GPU_TIMING, encoding="utf-8", errors="replace").read().splitlines():
                m = re.match(r"\s*(RX_VK_[A-Z0-9_]+)=(\S.*?)\s*$", line)
                if m: env[m.group(1)] = m.group(2)
        except OSError:
            pass
    os.makedirs(os.path.dirname(LIVE), exist_ok=True)
    open(LIVE, "w").close()      # (the game reads the file from its start: nothing from an earlier Play may be in it)
    env["HOS_INPUT_LIVE"] = LIVE
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    os.makedirs(os.path.dirname(flight.GAME_LOG), exist_ok=True)
    g = runner.current()
    if not g["ok"]: raise OSError(g["problem"] or "no game folder chosen")
    if g["kind"] == "Longshot": env["HOS_MODS"] = g["mods"]      # (Longshot's own switch for the mods folder: the one Install wrote to, whatever else is set)
    with open(flight.GAME_LOG, "wb") as log:      # (the game's log: its fps, draws and uploads every 5 s; oot/flight.py copies its tail into the play's folder)
        p = subprocess.Popen([g["exe"]] + list(g.get("args") or []), cwd=g["folder"], env=env, creationflags=flags, close_fds=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log)
    return p.pid


# ---- the playground: a flat ground in Desert Colossus (child), straight ahead of where the game's own arrival
# from the Haunted Wasteland puts Link (STATUS_D "M1 results": terrain y 100.00 for 30 m ahead and 14 m across; Link
# stood at 100.13; the slab and step tests ran there). The zone keeps clear of every placed object (problems() checks).
PG_START = "EditorPlayground"
PG_ENTRANCE_TYPE = "FieldAndDungeonEntranceEventRequestActor"
PLAYGROUND = {
    "name": "Playground",
    "area": "DesertColossus", "set": "DesertColossus_Child", "setId": "DesertColossus/DesertColossus_Child",
    "zone": {"min": [-32.0, 100.0, -6.0], "max": [-6.0, 100.0, 6.0], "ground": 100.0,
             "note": "26 x 12 m of flat sand at y 100 (terrain within 0.1 m), Link arriving at its +x end facing -x"},
    "start": {"name": PG_START, "translate": [-5.0, 100.1, 0.0], "rotate": [0.0, -1.5097098350524902, 0.0],
              "note": "a new StartPos (written into the game's arrival table by the build), 2 m ahead of the game's "
                      "own arrival DesertColossus_FromHountedWasteland and facing the same way (-x)"},
    "entrance": {"set": "HyruleField/HyruleField_Child", "hash": "0x05b4a136af532a5d",
                 "name": "HyruleField_FrontOfGerudoValley", "type": PG_ENTRANCE_TYPE,
                 "was": {"NextBancParamNameChild": "GerudoValley_Child", "NextStartPosName": "GerudoValley_Entrance",
                         "NextEventName": "FromHyruleField_ArriveGerudoValley"},
                 "now": {"NextBancParamNameChild": "DesertColossus_Child", "NextStartPosName": PG_START,
                         "NextEventName": "Dm_SY_BancChangeArrive"},
                 "note": "the editor cannot make a new working exit (a game exit is an Area box and a logic module "
                         "driving this actor), so the playground re-points one: child Link's road from Hyrule Field "
                         "into Gerudo Valley leads to the playground instead, while the mod is installed. "
                         "Dm_SY_BancChangeArrive is the plain arrival most exits use"},
    "fallbackStart": "DesertColossus_FromHountedWasteland",
    "proven": "no",
    "notes": ["Not run in game yet: a game test is to prove the new arrival point (a moved arrival onto the statue's hand in "
              "this area stayed black, D1) and the re-pointed exit. If the new arrival fails, the entrance can name "
              "fallbackStart, the game's own arrival 2 m away, which the game tests used",
              "Child only: the zone is in DesertColossus_Child; Hyrule Field's adult exit is untouched",
              "Beyond about 14 m from the arrival the game's no-enemy box ends (ForbidAutoPlacementAreaBox): Leevers "
              "may come up in the far half of the zone"],
}


def playground_changes():
    """the changes a mod gets when the user picks the playground: the arrival point, then the re-pointed exit"""
    pg, e = PLAYGROUND, PLAYGROUND["entrance"]
    out = [{"id": "playground-start", "set": pg["setId"], "op": "add", "type": "StartPos", "name": PG_START,
            "translate": list(pg["start"]["translate"]), "rotate": list(pg["start"]["rotate"]), "file": "Dynamic"}]
    for i, (k, v) in enumerate(e["now"].items()):
        out.append({"id": f"playground-entrance-{i + 1}", "set": e["set"], "op": "set", "hash": e["hash"], "key": k, "value": v})
    return out


def playground_problems(game):
    """what in the game's files no longer matches the playground (an empty list: all as described)"""
    from . import build, byml
    out, pg = [], PLAYGROUND
    (lo, hi), e = (pg["zone"]["min"], pg["zone"]["max"]), pg["entrance"]
    table = byml.read(game.read(build.START_POS_TABLE)[0])[1]
    if PG_START in (table.get(pg["set"]) or {}): out.append(f"{pg['set']} already has an arrival named {PG_START}")
    lay = build.Layout(game, pg["area"], pg["set"])
    for _, a in lay.actors():
        p = a.get("Translate")
        if isinstance(p, list) and all(lo[i] <= p[i] <= hi[i] for i in (0, 2)) and abs(p[1] - pg["zone"]["ground"]) < 6:
            out.append(f"{a['Gyaml']} {a.get('Name', '')} stands in the zone at {[round(v, 1) for v in p]}")
    s = pg["start"]["translate"]
    if not (lo[0] - 2 <= s[0] <= hi[0] + 2 and lo[2] <= s[2] <= hi[2]): out.append("the arrival point is not at the zone")
    area, sname = e["set"].split("/")
    w, a = build.Layout(game, area, sname).find(int(e["hash"], 16))
    if a is None or a.get("Gyaml") != e["type"] or a.get("Name") != e["name"]:
        out.append(f"the entrance {e['hash']} ({e['name']}) is not in {e['set']}")
    else:
        for k, v in e["was"].items():
            if (a.get("Dynamic") or {}).get(k) != v: out.append(f"the entrance's {k} is {(a.get('Dynamic') or {}).get(k)!r}, not {v!r}")
    return out


# LAUNCH INTO MAP (Play's options, a design decision, 2026-11-18: boot into the selected stage at a chosen load zone, with a chosen age
# and save file): the game's warp is compiled into the runner (31 places, each its entrance), so a map of your own or a
# load zone of your choosing cannot be warped to. What the game does read is the save: before the game starts, the chosen slot is set to start in that
# map, at that arrival point (its place and facing from the arrival table, the play test's own copy first: the level may have moved one), as that age.
# Written by the save editor (oot/savegame.py: in place, a backup of the slot first). The player loads that slot from the game's file screen.
# NOT SEEN IN THE GAME: a save set this way has been read back, not loaded by the game.
def start_changes(game, start, mods=None):
    """[{name, value}] for the save: {map, arrival, child?} checked against the arrival table (the play test's copy when it has one)"""
    from . import byml, savegame
    from .build import START_POS_TABLE
    if not isinstance(start, dict) or not isinstance(start.get("map"), str) or not isinstance(start.get("arrival"), str):
        raise ValueError("start needs a map and an arrival point")
    table = None
    own = os.path.join(mods, "EditorPlaytest", "romfs", *START_POS_TABLE.split("/")) if mods else None
    if own and os.path.isfile(own):
        try:
            with open(own, "rb") as f: table = byml.read(game.decompress(f.read()))[1]
        except Exception as e:
            sys.stderr.write(f"play: the play test's arrival table could not be read ({type(e).__name__}: {e}); the game's is used\n")
    if table is None: table = {a["name"]: {p["name"]: p for p in a["points"]} for a in savegame.known_areas(game)}
    else: table = {k: {n: {"pos": [float(c) for c in p["Trans"]], "facing": savegame.facing_of(p)} for n, p in v.items() if isinstance(p, dict) and "Trans" in p}
                   for k, v in table.items() if isinstance(v, dict)}
    pts = table.get(start["map"])
    if pts is None: raise ValueError("the game has no arrival points in %s" % start["map"])
    pt = pts.get(start["arrival"])
    if pt is None: raise ValueError("%s has no arrival point %r" % (start["map"], start["arrival"]))
    out = [{"name": "Sequence_CurrentBanc", "value": start["map"]}, {"name": "PlayerStatus.SavePos", "value": pt["pos"]}]
    if pt.get("facing") is not None: out.append({"name": "PlayerStatus.SavePosRadY", "value": pt["facing"]})
    if isinstance(start.get("child"), bool): out.append({"name": "Sequence_IsChildhood", "value": start["child"]})
    return out


def put_away(store, how, game_running):
    """once the game Play started has closed, the play-test slot is switched off ("_EditorPlaytest", as My mods does it), so
    starting the game on its own runs without the play test. The next Play switches it back on."""
    if how != "closed" or not os.path.isdir(os.path.join(store.game_mods or "", "EditorPlaytest")): return None   # (already off, or gone)
    from . import mymods
    from .project import PLAYTEST
    try:
        return mymods.switch(store, PLAYTEST, False, game_running())
    except Exception as e:      # (the game started again, the folder is busy, ...: it stays on, as before)
        sys.stderr.write(f"play: could not switch {PLAYTEST} off: {type(e).__name__}: {e}\n")
        return None


def ground_light_asked(body):
    """Play's option Bake ground light, as a request says it: True only for {"groundLight": true}. Off unless switched on (a design decision,
    2026-12-01: light baking is experimental and may not look right); a request that says nothing of it, as an older page's, bakes none"""
    return isinstance(body, dict) and body.get("groundLight") is True


def routes(ApiError, game_running, store, launcher=None):
    def play(q, body):
        """{doc} (the browser's current document, unsaved) or ?name (a saved mod): either way it is built into the one
        play-test slot and installed as mods\\EditorPlaytest (never under the mod's own name). ?stream=1: the answer is the steps as they
        happen, then this answer (oot/progress.py; the page's Play card shows them)"""
        if q.get("stream") == "1": return 200, Stream(lambda: _play(q, body))
        return _play(q, body)

    def _play(q, body):
        if isinstance(body, dict) and "doc" in body: doc = body["doc"]
        else:
            name = q.get("name") or (body.get("name") if isinstance(body, dict) else None)
            if not isinstance(name, str) or not name: raise ApiError(400, "missing", 'send {"doc": ...} or ?name=')
            doc = store.load(name)["doc"]   # (a missing mod is said first)
        if game_running(): raise ApiError(409, "game-running", "the game is already running: close it, then press Play")
        anyway = isinstance(body, dict) and body.get("anyway") is True
        gl = ground_light_asked(body)      # (Play's options: Bake ground light, off unless switched on)
        wm = isinstance(body, dict) and body.get("walkMap") is True      # (Play's options: Remake enemy walk map, off unless switched on)
        kw = dict(([("anyway", True)] if anyway else []) + ([("ground_light", False)] if not gl else []) + ([("walk_map", True)] if wm else []))      # (the kwargs only when asked: a store without them still builds)
        b = store.build_doc(doc, **kw)
        skipped = None
        skip = body.get("titleSkip") if isinstance(body, dict) else None
        if skip:      # (Play's options, Skip the title screen: the game's own title module, changed to load this slot at once, in the play-test build, oot/titleskip.py)
            from . import savegame, titleskip
            from .project import PLAYTEST_OUT
            if not isinstance(skip, dict): raise ApiError(400, "bad-title-skip", "titleSkip is {slot}")
            try:
                savegame.slot_path(runner.current()["folder"], skip.get("slot"))
                say("titleskip", "start", "Changing the title screen")
                data = titleskip.build(store.game, titleskip.slot_number(skip.get("slot")))
            except savegame.SaveError as e: raise ApiError(e.status, e.code, "Skip the title screen: " + e.message)
            except titleskip.TitleSkipError as e: raise ApiError(409, "title-skip", "Skip the title screen: " + str(e))
            dst = os.path.join(store.out, PLAYTEST_OUT, "romfs", *titleskip.PATH.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f: f.write(data)
            skipped = {"slot": skip.get("slot")}
            say("titleskip", "done", "Loads the file by itself")
        i = store.install_playtest(game_running())
        if not i.get("sizeTableOk"):
            raise ApiError(409, "install-refused", "installed, but the game could not be set up for it, so the game was not started")
        started = None
        if isinstance(body, dict) and body.get("start"):      # (Play's options: Launch into map; the slot is written last, just before the game starts)
            from . import savegame
            st = body["start"]
            say("start", "start", "Writing the save file")
            try:
                ch = start_changes(store.game, st, store.game_mods)
                r = savegame.save(runner.current()["folder"], store.game, st.get("slot"), ch, bool(game_running()))
            except ValueError as e: raise ApiError(400, "bad-start", str(e))
            except savegame.SaveError as e: raise ApiError(e.status, e.code, e.message)
            started = {"slot": st.get("slot"), "map": st["map"], "arrival": st["arrival"], "child": st.get("child"), "backup": r.get("backup")}
            say("start", "done", "Saved")
        folder, short = None, None
        try:   # (the flight recorder, oot/flight.py: it must never keep the game from starting)
            who = q.get("name") or (body.get("name") if isinstance(body, dict) else None) or (doc.get("name") if isinstance(doc, dict) else None)
            folder, short = flight.record(store, doc, who if isinstance(who, str) else None, b, i, None)
        except Exception as e:
            sys.stderr.write(f"flight recorder: {type(e).__name__}: {e}\n")
        say("launch", "start", "Starting the game")
        pid = (launcher or launch)()
        say("launch", "done", "Started")
        try:   # (when the game closes: the play's notes, then the play-test slot switched off)
            if folder: flight.note_pid(folder, pid)
            flight.start_watch(folder, game_running, then=lambda how: put_away(store, how, game_running))
        except Exception as e:
            sys.stderr.write(f"flight recorder: {type(e).__name__}: {e}\n")
        clash = i.get("conflicts") or []
        return 200, {"buildNo": b["buildNo"], "installed": True, "launched": True, "pid": pid,
                     "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S"), "spot": None, "slot": i.get("slot"), "conflicts": clash,
                     "message": i.get("message", "") if clash else "", "record": short, "stale": stale(), "start": started, "titleSkip": skipped}
    checked = []
    lock = threading.Lock()

    def playground(q, body):
        """the playground: where it is, its arrival point and entrance, and the changes that make it"""
        with lock:
            if not checked: checked.append(playground_problems(store.game))
        return 200, dict(PLAYGROUND, changes=playground_changes(), problems=list(checked[0]))
    def plays(q, body):
        """the project's recorded Plays, newest first (oot/flight.py)"""
        if not q.get("name"): raise ApiError(400, "missing", "the query needs name=")
        return 200, {"plays": flight.listing(store, q["name"])}
    def vanilla(q, body):
        """Play's arrow, Play Vanilla (a design decision, 2026-11-18: the game started without
        the editor's mod loaded): mods\\EditorPlaytest switched off (as My mods does, "_EditorPlaytest"; the next Play turns it on), then the game
        started as Play starts it (same switches, so the counts compare). The user's other mods stay as My mods has them."""
        from . import mymods
        from .project import PLAYTEST
        if game_running(): raise ApiError(409, "game-running", "the game is already running: close it, then press Play")
        was_on = bool(store.game_mods) and os.path.isdir(os.path.join(store.game_mods, PLAYTEST))
        if was_on: mymods.switch(store, PLAYTEST, False, game_running())
        pid = (launcher or launch)()
        return 200, {"launched": True, "pid": pid, "switchedOff": was_on, "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S")}
    return {("POST", "/api/play"): play, ("POST", "/api/play/vanilla"): vanilla, ("GET", "/api/playground"): playground, ("GET", "/api/plays"): plays}

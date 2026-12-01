"""The flight recorder on Play (MAKER 31 A2). Every Play saves, in projects/<name>/plays/<time>/:

    mod.json          the document that was played (the project snapshot, unsaved changes included)
    changes.json      just its change list (and characters), so a play can be read without the rest
    server_log.txt    the tail of this server's own log (errors and tracebacks it printed) up to the moment of Play
    play.json         {at, name, buildNo, pid, slot, conflicts, warnings[], closedAt?, closedHow?}
    game_log.txt      added when the game closes: the tail of the game's own log (runs/play_game_log.txt: Play gives the game that file
                      as its error output, so it logs there, fps and draw counts every 5 s included)

An unsaved document with no project goes to out/mods/_plays/<time>/ (nothing is written under projects/ for it). The newest KEEP plays of a project are kept.
The recorder never starts or stops the game; it only reads the log the game writes.
"""
import io
import json
import os
import shutil
import sys
import threading
import time

from .project import write_atomic

KEEP = 20
LOG_LINES = 6000      # (the game logs about a dozen lines every 5 s: this keeps the last 30 minutes or so)
# (the game writes hookshot_log.txt itself only when its error output goes nowhere. Play gave it the null device until 2026-11-16, so no
# Play had a game log, and the path here was bin\, where the game never wrote. Now Play hands it this file: outside the game folder)
GAME_LOG = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "runs", "play_game_log.txt"))
WATCH = {"poll": 2.0, "appear": 60.0, "limit": 12 * 3600.0}      # (seconds: how often to look; how long to wait for the game to show up; when to give up)


class Tail(io.TextIOBase):
    """a stream that passes everything through and keeps the last lines (the server's stderr, tee'd)"""

    def __init__(self, inner, keep=1000):
        self.inner, self.keep, self.lines, self.part = inner, keep, [], ""
        self.lock = threading.Lock()

    def writable(self): return True

    def write(self, s):
        try:
            self.inner.write(s)
        except (OSError, ValueError):
            pass
        with self.lock:
            self.part += s
            *done, self.part = self.part.split("\n")
            self.lines.extend(done)
            if len(self.lines) > self.keep: del self.lines[:len(self.lines) - self.keep]
        return len(s)

    def flush(self):
        try: self.inner.flush()
        except (OSError, ValueError): pass

    def tail(self, n=LOG_LINES):
        with self.lock: return list(self.lines[-n:]) + ([self.part] if self.part else [])


def tee_stderr():
    """the server's stderr keeps its last lines (idempotent); returns the Tail"""
    if not isinstance(sys.stderr, Tail): sys.stderr = Tail(sys.stderr)
    return sys.stderr


def server_tail(n=LOG_LINES):
    return sys.stderr.tail(n) if isinstance(sys.stderr, Tail) else []


def stamp(t=None):
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(t))


def plays_folder(store, name):
    """projects/<name>/plays, or out/mods/_plays for a document that is not a saved project (Play of an unsaved document writes nothing under projects/)"""
    real = store.resolve(name) if isinstance(name, str) and name else None
    return os.path.join(store.root, real, "plays") if real else os.path.join(store.out, "_plays")


def record(store, doc, name, built, installed, pid, now=None):
    """write the play's folder before the game starts: -> (folder path, its short name)"""
    root = plays_folder(store, name)
    short = stamp(now)
    folder = os.path.join(root, short)
    n = 2
    while os.path.exists(folder):    # (two Plays in one second)
        folder, n = os.path.join(root, f"{short}-{n}"), n + 1
    os.makedirs(folder)
    text = json.dumps(doc, indent=1, ensure_ascii=False).encode("utf-8")
    write_atomic(os.path.join(folder, "mod.json"), text)
    write_atomic(os.path.join(folder, "changes.json"), json.dumps({"changes": doc.get("changes", []), "characters": doc.get("characters", [])}, indent=1, ensure_ascii=False).encode("utf-8"))
    write_atomic(os.path.join(folder, "server_log.txt"), ("\n".join(server_tail()) + "\n").encode("utf-8"))
    info = {"at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), "name": name or doc.get("name"), "buildNo": (built or {}).get("buildNo"), "pid": pid,
            "slot": (installed or {}).get("slot"), "conflicts": (installed or {}).get("conflicts") or [],
            "warnings": [w.get("code") for w in ((built or {}).get("warnings") or []) if isinstance(w, dict) and w.get("level") in ("error", "warning")][:50]}
    write_atomic(os.path.join(folder, "play.json"), json.dumps(info, indent=1).encode("utf-8"))
    prune(root)
    return folder, os.path.basename(folder)


def note_pid(folder, pid):
    p = os.path.join(folder, "play.json")
    with open(p, encoding="utf-8") as f: info = json.load(f)
    info["pid"] = pid
    write_atomic(p, json.dumps(info, indent=1).encode("utf-8"))


def prune(root, keep=KEEP):
    try:
        runs = sorted(f for f in os.listdir(root) if os.path.isdir(os.path.join(root, f)))
    except OSError:
        return
    for f in runs[:max(0, len(runs) - keep)]: shutil.rmtree(os.path.join(root, f), ignore_errors=True)


def read_tail(path, n=LOG_LINES):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - (4 << 20)))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    return "\n".join(data.splitlines()[-n:]) + "\n"


def finish(folder, how, log_path=None):
    """the game closed (or was never seen): add its log tail and the closing time to the play's folder"""
    tail = read_tail(log_path or GAME_LOG)
    if tail is not None: write_atomic(os.path.join(folder, "game_log.txt"), tail.encode("utf-8"))
    p = os.path.join(folder, "play.json")
    try:
        with open(p, encoding="utf-8") as f: info = json.load(f)
    except (OSError, ValueError):
        info = {}
    info.update({"closedAt": time.strftime("%Y-%m-%dT%H:%M:%S"), "closedHow": how, "gameLog": tail is not None})
    write_atomic(p, json.dumps(info, indent=1).encode("utf-8"))


def watch(folder, game_running, log_path=None, poll=None, appear=None, limit=None, sleep=time.sleep, then=None):
    """wait for the game to show up, then for it to close, then `finish` (when there is a play folder) and `then(how)`.
    (Blocking: play.routes runs it on a daemon thread.)"""
    poll = WATCH["poll"] if poll is None else poll
    appear = WATCH["appear"] if appear is None else appear
    limit = WATCH["limit"] if limit is None else limit
    waited, seen, how = 0.0, False, "still-running-after-limit"
    while waited < limit:
        running = bool(game_running())
        if running: seen = True
        elif seen:
            how = "closed"
            break
        elif waited >= appear:
            how = "never-seen-running"
            break
        sleep(poll)
        waited += poll
    if folder: finish(folder, how, log_path)
    if then: then(how)
    return how


def start_watch(folder, game_running, log_path=None, then=None):
    t = threading.Thread(target=lambda: watch(folder, game_running, log_path, then=then), name="flight-recorder", daemon=True)
    t.start()
    return t


def listing(store, name):
    """the project's plays, newest first: [{play, ...play.json}]"""
    root = plays_folder(store, name)
    out = []
    for f in sorted(os.listdir(root) if os.path.isdir(root) else [], reverse=True):
        try:
            with open(os.path.join(root, f, "play.json"), encoding="utf-8") as fh: info = json.load(fh)
        except (OSError, ValueError):
            info = {}
        out.append(dict(info, play=f, files=sorted(os.listdir(os.path.join(root, f)))))
    return out

"""THE LAST THINGS THAT WENT WRONG IN THE SERVER, kept for a bug report (GET /api/report, oot/routes_report.py; Options > Report a Bug in the editor).

server.py notes each request that ended in an error it did not expect (its 500 answers). A short list in memory, the newest last: nothing is written
to disk, and nothing leaves this PC unless the user copies the report or opens the bug form with it.

NO FOLDER OF THE USER'S IS KEPT. A frame names one of the editor's own files by its path inside the editor (oot/level.py), any other file by its
bare name; an error's own words (FileNotFoundError names its file) have the editor's folder, the game's folder and the user's home folder
written as <editor>, <game> and <home>, and any other C:\\Users\\<name> as <home> too.

    note(where, exc)   server.py, in its `except Exception` (where: "GET /api/kit", the path only, never its query)
    recent()           -> [{"when": "14:03:22", "where", "what": "KeyError: 'Area'", "trace": ["oot/level.py:412 catalog", ...]}], oldest first
"""
import collections
import os
import re
import threading
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP = 20      # errors kept
FRAMES = 6     # the innermost frames of each
WORDS = 300    # characters of an error's own words
_lock = threading.Lock()
_last = collections.deque(maxlen=KEEP)
_USERS = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s'\"]+", re.I)


def _file(path):
    """a frame's file: inside the editor, its path there; else its bare name"""
    p = os.path.abspath(str(path))
    try: rel = os.path.relpath(p, ROOT)
    except ValueError: rel = None      # (another drive)
    if rel and not rel.startswith(".."): return rel.replace(os.sep, "/")
    return os.path.basename(p)


def _swap(text, folder, word):
    """`text` with `folder` written as `word`, in either slash and with doubled backslashes (a repr), whatever the letters' case"""
    if not folder: return text
    f = os.path.normpath(str(folder))
    if len(f) < 4: return text      # (a bare drive: not a name worth hiding, and it would eat every path)
    for form in {f, f.replace("\\", "/"), f.replace("\\", "\\\\")}:
        text = re.sub(re.escape(form), lambda m: word, text, flags=re.I)
    return text


def clean(text, game=None):
    """`text` with no folder of the user's in it (see the module's text). game: the game's folder(s), when known"""
    text = str(text)
    text = _swap(text, ROOT, "<editor>")
    for g in ([game] if isinstance(game, str) else list(game or [])): text = _swap(text, g, "<game>")
    text = _swap(text, os.path.expanduser("~"), "<home>")
    return _USERS.sub("<home>", text.replace("\\\\", "\\"))


def _game():
    try:
        from . import runner
        d = runner.current()
        return [d.get("source"), d.get("folder")]
    except Exception: return []


def note(where, exc):
    """keep this error for a bug report. Never raises: a fault here must not hide the error being answered"""
    try:
        tb = traceback.extract_tb(exc.__traceback__)
        frames = [f"{_file(f.filename)}:{f.lineno} {f.name}" for f in tb[-FRAMES:]]
        what = clean(f"{type(exc).__name__}: {exc}", _game())
        if len(what) > WORDS: what = what[:WORDS - 1] + "…"
        row = {"when": time.strftime("%H:%M:%S"), "where": str(where).split("?", 1)[0][:120], "what": what, "trace": frames}
        with _lock: _last.append(row)
    except Exception: pass


def recent():
    with _lock: return [dict(r) for r in _last]


def clear():
    with _lock: _last.clear()

"""Answers worked out from the game's files, kept on disk between runs of the editor: cache/<name>/<stamp>/<key>.bin.

Working a character's clip out takes about half a second in Python and an area asks for dozens; the game's files never change, so the answer is
kept. The STAMP names everything an answer depends on besides the files it was read from: the code that makes it and the game folder. A changed
stamp is a new folder, and the old ones are taken away (they would never be read again). The KEY names the files it was read from, with their
size and time, so a changed file is read again.

    folder(name, *parts)      the folder for this stamp (made; older stamps' folders removed); parts: text, bytes, or a module (its source file)
    key(game, *parts)         a file name from text parts and RomFS paths ("romfs:<rel>": the file's size and time go in)
    get(folder, key)          the kept bytes, or None (none kept, or the file cannot be read: it is worked out again)
    put(folder, key, data)    keeps them, zstd-packed (a failure is not an error: the answer is worked out again next time)
"""
import hashlib
import os
import shutil
import sys
import threading
from compression import zstd

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache")
_folders = {}
_lock = threading.Lock()


def folder(name, *parts):
    h = hashlib.sha1()
    for p in parts:
        if isinstance(p, bytes): h.update(p)
        elif isinstance(p, str): h.update(p.encode())
        else:
            with open(p.__file__, "rb") as f: h.update(f.read())
        h.update(b"\0")
    stamp = h.hexdigest()[:16]
    with _lock:
        if (name, stamp) not in _folders:
            base = os.path.join(ROOT, name)
            d = os.path.join(base, stamp)
            try:
                for other in os.listdir(base):
                    if other != stamp: shutil.rmtree(os.path.join(base, other), ignore_errors=True)
            except OSError:
                pass
            os.makedirs(d, exist_ok=True)
            _folders[(name, stamp)] = d
        return _folders[(name, stamp)]


def key(game, *parts):
    h = hashlib.sha1()
    for p in parts:
        p = str(p)
        if p.startswith("romfs:"):
            st = os.stat(game.path(p[6:]))
            p = f"{p}|{st.st_size}|{st.st_mtime_ns}"
        h.update(p.encode() + b"\0")
    return h.hexdigest() + ".bin"


def get(folder_, key_):
    try:
        with open(os.path.join(folder_, key_), "rb") as f: return zstd.decompress(f.read())
    except (OSError, zstd.ZstdError):
        return None


def put(folder_, key_, data):
    path = os.path.join(folder_, key_)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
    try:
        with open(tmp, "wb") as f: f.write(zstd.compress(data, level=3))
        os.replace(tmp, path)
    except OSError as e:
        sys.stderr.write(f"not kept ({key_}): {e}\n")

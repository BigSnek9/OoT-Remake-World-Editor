"""The "Did it work?" answers (MAKER 30 A6): after the game closes, the editor's toast asks "Did the Wallmaster work? Yes / No" for each experimental piece or option the level used.

`POST /api/feedback?name=<project>` with `{piece, option?, worked: "yes" | "no", note?}` stores one answer in `projects/<name>/feedback.json`
(`{"version": 1, "entries": [{id, at, piece, option, worked, note}]}`, newest last, at most 500 kept); `GET /api/feedback?name=<project>` returns the entries and
`counts` {piece: {yes, no}} (an option counts under "<piece> / <option>"). They show what to prove next. Nothing leaves the machine.
"""
import json
import os

from .project import StoreError, now, write_atomic

FILE = "feedback.json"
MAX_ENTRIES, MAX_NOTE, MAX_NAME = 500, 500, 120


def _text(v, what, limit, required=False):
    if v is None or v == "":
        if required: raise StoreError(400, "bad-body", f"feedback needs a {what}")
        return None
    if not isinstance(v, str) or len(v) > limit: raise StoreError(400, "bad-body", f"{what} must be text of at most {limit} characters")
    return v.strip()


def _read(path):
    try:
        with open(path, encoding="utf-8") as f: d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("entries"), list): return d
    except (OSError, ValueError):
        pass
    return {"version": 1, "entries": []}


def counts(entries):
    out = {}
    for e in entries:
        key = e["piece"] + (" / " + e["option"] if e.get("option") else "")
        c = out.setdefault(key, {"yes": 0, "no": 0})
        c[e["worked"]] += 1
    return out


def add(store, name, body):
    """store one answer -> the entry"""
    if not isinstance(body, dict): raise StoreError(400, "bad-body", "the body must be a JSON object")
    piece = _text(body.get("piece"), "piece", MAX_NAME, True)
    option = _text(body.get("option"), "option", MAX_NAME)
    note = _text(body.get("note"), "note", MAX_NOTE)
    worked = body.get("worked")
    if worked not in ("yes", "no"): raise StoreError(400, "bad-body", "worked is 'yes' or 'no'")
    _, folder = store.folder(name)
    with store.lock(name):
        path = os.path.join(folder, FILE)
        d = _read(path)
        n = max([e.get("id", 0) for e in d["entries"]] or [0]) + 1
        entry = {"id": n, "at": now(), "piece": piece, "option": option, "worked": worked, "note": note}
        d["entries"] = (d["entries"] + [entry])[-MAX_ENTRIES:]
        write_atomic(path, json.dumps(d, indent=1, ensure_ascii=False).encode("utf-8"))
    return entry


def read(store, name):
    _, folder = store.folder(name)
    d = _read(os.path.join(folder, FILE))
    return {"name": name, "entries": d["entries"], "counts": counts(d["entries"])}

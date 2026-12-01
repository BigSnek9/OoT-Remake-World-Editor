r"""The My mods page (tasks/MODS_THAT_STACK.md 5): every mod in the game's mods folder as a card, on or off, in the order they load,
with what each adds and plain sentences for what two mods both change.

    GET  /api/mymods                     -> {mods: [card...], clashes, merged, upToDate, gameRunning, installAllowed, folder}
    POST /api/mymods/switch {folder, on} -> the listing after turning one mod on or off (its folder renamed with or without "_", the
                                            game's own rule for an off mod), then the shared files merged again and the size table run
    POST /api/mymods/order {order: [names]} -> the listing after saving the order (first loads first; a later one wins a clash)
    POST /api/mymods/merge               -> the listing after merging again (after mods were added or removed by hand)
    POST /api/mymods/open                -> {folder}: the chosen game's mods folder opened in Explorer (the top bar's Mods Folder button,
                                            2026-11-17: the selected recomp's Mods folder in one click). It
                                            opens only that folder, never a path sent by the page; made first when the game has none yet

Writes happen only on these POSTs (the user's own clicks), never while the game runs, and only when installing is allowed
(projects\settings.json). A mod's own files are never changed: on/off renames its folder; the order lives in zz_Merged."""
import json
import os
import time

from . import mergemods
from .project import MARKER, MADE_BY, PLAYTEST, StoreError, install_allowed


def _marker(path):
    try:
        with open(os.path.join(path, MARKER), encoding="utf-8") as f: m = json.load(f)
        return m if isinstance(m, dict) and m.get("madeBy") == MADE_BY else None
    except (OSError, ValueError):
        return None


def _show(folder):   # (Explorer at the folder; a test puts its own in)
    os.startfile(folder)


def open_folder(store, show=None):
    """open the chosen game's mods folder in Explorer; its path. Made first when the game has none yet (a fresh game folder)."""
    try:
        gm = store.game_mods
    except Exception:
        gm = None
    if not gm: raise StoreError(409, "no-game", "Pick the game first (the Game menu): its mods folder is opened.")
    gm = os.path.abspath(gm)
    try:
        os.makedirs(gm, exist_ok=True)
    except OSError as e:
        raise StoreError(500, "no-folder", f"Couldn't make the mods folder {gm}: {e}")
    try:
        (show or _show)(gm)
    except OSError as e:
        raise StoreError(500, "not-opened", f"Couldn't open {gm}: {e}")
    return gm


def listing(store, game_running=False):
    gm = store.game_mods
    every = mergemods.folders(gm)
    order = mergemods.saved_order(gm)
    on = mergemods.ordered([m for m in every if m["on"]], order)
    off = sorted([m for m in every if not m["on"]], key=lambda m: m["name"].lower())
    rep = mergemods.last_report(gm) or {}
    clashes = rep.get("clashes", [])
    fp = mergemods.fingerprint(gm)
    shared_by = {}
    for m in rep.get("merged", []):
        for n in m["mods"]: shared_by[n.lower()] = shared_by.get(n.lower(), 0) + 1
    cards = []
    for i, m in enumerate(on + off):
        mk, man = _marker(m["path"]), mergemods.manifest(m["path"])
        files = mergemods.romfs_files(m["path"])
        cards.append({
            "folder": m["folder"], "name": (man or {}).get("name") or m["name"], "id": m["name"], "on": m["on"], "play": m["play"],
            "place": i + 1 if m["on"] else None, "madeHere": mk is not None, "buildNo": (mk or {}).get("buildNo"),
            "installedAt": (mk or {}).get("installedAt"), "author": (man or {}).get("author"), "description": (man or {}).get("description"),
            "adds": (man or {}).get("adds") if man and man.get("adds") else mergemods.describe(m["path"], store.game),
            "files": len(files), "shared": shared_by.get(m["name"].lower(), 0) if m["on"] else 0,
            "needs": [n for n in (man or {}).get("needs", []) if isinstance(n, str)],
            "clashes": [c["message"] for c in clashes if m["on"] and m["name"].lower() in {n.lower() for n in c["mods"]}][:20],
        })
    names = {m["name"].lower() for m in on}
    for c in cards:      # (a mod that needs another that is missing or off: said on its card)
        c["missing"] = [n for n in c["needs"] if n.lower() not in names]
    return {"mods": cards, "clashes": [c["message"] for c in clashes], "merged": [{"words": m["words"], "file": m["file"], "mods": m["mods"],
            "clashes": m["clashes"]} for m in rep.get("merged", [])],
            "upToDate": (rep.get("fingerprint") == fp) if rep else not mergemods.plan(gm)[1],
            "builtAt": rep.get("builtAt"), "gameRunning": bool(game_running), "installAllowed": install_allowed(store.root), "folder": gm,
            "playSlot": PLAYTEST}


def _remerge(store):
    """merge and size again, as an install does"""
    with store.build_lock:
        return store.run_size_table()


def switch(store, folder, on, game_running=False):
    store._allowed(game_running)
    gm = store.game_mods
    m = next((x for x in mergemods.folders(gm) if x["folder"] == folder), None)
    if m is None: raise StoreError(404, "no-mod", "there is no mods\\%s folder" % folder)
    if m["on"] == bool(on): return None
    new = m["name"] if on else "_" + m["name"]
    dst = os.path.join(gm, new)
    if os.path.exists(dst): raise StoreError(409, "name-taken", "mods\\%s already exists, so %s cannot be turned %s: move one of them" % (new, m["name"], "on" if on else "off"))
    for i in range(20):
        try:
            os.replace(m["path"], dst)
            break
        except PermissionError:
            if i == 19: raise StoreError(503, "file-busy", "mods\\%s is in use (is the game or a folder window holding it?); nothing changed" % folder)
            time.sleep(0.05 * (i + 1))
    return _remerge(store)


def set_order(store, names, game_running=False):
    store._allowed(game_running)
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names): raise StoreError(400, "bad-body", "order must be a list of mod names")
    try:
        mergemods.set_order(store.game_mods, [n for n in names if n.lower() != PLAYTEST.lower()])
    except mergemods.MergeError as e:
        raise StoreError(409, "merged-not-ours", str(e))
    return _remerge(store)


def routes(ApiError, game_running, store):
    def wrap(fn):
        def run(q, body):
            try:
                return fn(q, body)
            except StoreError as e:
                err = ApiError(e.status, e.code, e.message)
                err.extra = e.extra
                raise err
        return run

    def body_obj(body):
        if not isinstance(body, dict): raise StoreError(400, "bad-body", "the body must be a JSON object")
        return body

    def answer(table):
        out = listing(store, game_running())
        if table is not None:
            out.update({"sizeTableOk": table["ok"], "problems": table["problems"]})
        return 200, out

    def get(q, body): return 200, listing(store, game_running())

    def post_switch(q, body):
        b = body_obj(body)
        if not isinstance(b.get("folder"), str): raise StoreError(400, "bad-body", "the body needs the mod's folder")
        return answer(switch(store, b["folder"], b.get("on") is True, game_running()))

    def post_order(q, body): return answer(set_order(store, body_obj(body).get("order"), game_running()))

    def post_merge(q, body):
        store._allowed(game_running())
        return answer(_remerge(store))

    def post_open(q, body): return 200, {"folder": open_folder(store)}

    return {k: wrap(v) for k, v in {("GET", "/api/mymods"): get, ("POST", "/api/mymods/switch"): post_switch,
                                     ("POST", "/api/mymods/order"): post_order, ("POST", "/api/mymods/merge"): post_merge,
                                     ("POST", "/api/mymods/open"): post_open}.items()}

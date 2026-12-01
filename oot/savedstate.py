"""What a player's saves remember of a level (2026-11-15: how these are tracked per save, and whether enemies and traps
made not to come back stay so after a save is loaded again).

How it is kept (tasks/specs/saving.md, and read again from real saves on 2026-11-15):
  - Every outcome of a level that "stays done" (a wire with the pin, an enemy that stays gone, a fire wall that stays off...) is one saved flag: a named
    Bool the build adds to the game's flag table (oot/savedflags.py). The game writes each of them into the save as a pair (the name's hash, 0 or 1).
  - It is PER SAVE: the pairs are in `user/save/<id>/slot_NN/progress.sav`, so each save carries its own, and a new game starts with none set.
    The game keeps six slots and writes the newest state into them in turn; the newest file is where the game is.
  - A flag's name is made from the level's name, the area, the piece and what happens to it, so it is the same every build: what a save remembers of
    the level survives a rebuild, and comes back wrong only if the piece itself is deleted and made again.
  - The game writes only the names its table has NOW. Play another level (or the game with no level) and save, and this level's pairs are gone from that
    save: the level starts again there. Two levels installed at once cannot both be remembered: only one flag table wins.
  - "Start fresh" (oot/savedflags.start_fresh) renames every flag of the level, so every outcome starts again in every save. No save file is written by
    the editor, ever: this module only reads, and reads a copy.

`report(game_folder, flags)` is what GET /api/saved answers: the save slots (newest first) and, for each saved outcome of the last Play build, whether
each slot has it set."""
import glob
import json
import os
import re
import shutil
import struct
import tempfile
import time


# a flag the build did not put into words (the signal layer's): what its kind of flag means
ROLE_WORDS = {"cleared": "what it waits for has happened", "stay": "it has happened, and stays so", "held": "a switch is held down", "chest_now": "its chest was opened",
              "chest_opened": "the chest was opened", "chest_finished": "the chest's opening has played", "camera_done": "the camera look has played",
              "bridge": "what it waits for has happened", "gone": "beaten, and stays gone"}
DID = {"enemy_appear": "appeared", "enemy_disappear": "went away", "firewall_on": "turned on", "firewall_off": "turned off", "gate_open": "opened", "gate_close": "closed",
       "door_unlock": "unlocked", "door_lock": "locked", "seal_on": "appeared", "seal_off": "went away", "chest_appear": "appeared", "platform_start": "started", "box_on": "appeared", "rupeegate_on": "appeared",
       "ladder_fall": "fell", "ladder_up": "went back up", "log_fall": "fell", "torch_light": "lit", "torch_out": "went out", "box_off": "went away", "rupeegate_off": "went away", "platform_stop": "stopped", "chest_disappear": "disappeared"}
PIECE = re.compile(r"0x[0-9a-f]{16}")


def read_pairs(path):
    """{name hash: value} of one progress.sav, read from a scratch copy (a running game does not matter, nothing is written)"""
    with tempfile.TemporaryDirectory() as td:
        tmp = os.path.join(td, "progress.sav")
        shutil.copyfile(path, tmp)
        with open(tmp, "rb") as f: b = f.read()
    if len(b) < 0x28 or struct.unpack_from("<I", b, 0)[0] != 0x01020304: raise ValueError("not a save of this game")
    end = struct.unpack_from("<I", b, 8)[0]
    if not 0x20 <= end <= len(b): raise ValueError("not a save of this game")
    return dict(struct.unpack_from("<II", b, o) for o in range(0x20, end - 7, 8))


def slots(game_folder):
    """[{slot, path, savedAt (seconds), pairs}] the save slots of the game folder, newest first; a file that cannot be read is left out"""
    out = []
    for p in glob.glob(os.path.join(game_folder, "user", "save", "*", "slot_*", "progress.sav")):
        try:
            out.append({"slot": os.path.basename(os.path.dirname(p)), "path": p, "savedAt": os.path.getmtime(p), "pairs": read_pairs(p)})
        except (OSError, ValueError, struct.error):
            continue
    return sorted(out, key=lambda s: -s["savedAt"])


def flags_of(build_folder):
    """the saved outcomes of a built level (its flags.json, oot/flaglist.py): [{name, hash (int), label, set, piece, resets}], [] when it has none"""
    try:
        with open(os.path.join(build_folder, "flags.json"), encoding="utf-8") as f: d = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for r in (d.get("flags") or []) + (d.get("info") or []):
        try: h = int(str(r["hash"]), 16)
        except (KeyError, ValueError): continue
        m = PIECE.search(str(r.get("key") or ""))
        words = ROLE_WORDS.get(str(r.get("role")), "a saved outcome")
        if r.get("did"): words = "%s, and stays so" % DID.get(str(r["did"]), "it has happened")
        out.append({"name": r.get("name"), "hash": h, "label": r.get("plain") or None, "words": words, "role": r.get("role"), "set": r.get("set"),
                    "piece": r.get("piece") or (m.group(0) if m else None), "resets": bool(r.get("resets"))})
    return out


def report(game_folder, flags, name=None):
    """{level, slots: [{slot, savedAt, when, has}], rows: [{label, set, piece, resets, values: [1 | 0 | None per slot], now}], kept, done}
    `has`: the slot carries this level's flags at all (it was saved while this level was installed); a row's `now` is its value in the newest slot
    that has them (None when no slot has)."""
    ss = slots(game_folder)
    rows = []
    for f in flags:
        vals = [s["pairs"].get(f["hash"]) for s in ss]
        vals = [None if v is None else int(bool(v)) for v in vals]
        rows.append({"label": f["label"] or f["words"][:1].upper() + f["words"][1:], "words": f["words"], "named": bool(f["label"]), "set": f["set"], "piece": f["piece"], "resets": f["resets"], "values": vals,
                     "now": next((v for v in vals if v is not None), None)})
    kept = [r for r in rows if not r["resets"]]
    return {"level": name,
            "slots": [{"slot": s["slot"], "savedAt": s["savedAt"], "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(s["savedAt"])),
                       "has": any(f["hash"] in s["pairs"] for f in flags)} for s in ss],
            "rows": rows, "kept": len(kept), "done": sum(1 for r in kept if r["now"] == 1)}

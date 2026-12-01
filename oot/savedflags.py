"""Saved flags for "cleared stays cleared" (MAKER 36; files only, ON by default (ZMAKER_SAVED_FLAGS=0 turns it off)).

What game test 34 v2 showed (tasks/specs/saving.md): a NAMED Bool added to GameData/GameDataList.Product.110.byml.zs IS saved by the game (it writes the pair into the save, an old
save loads fine, removing the mod breaks nothing); a Bool64bitKey row for a NEW placement does nothing. So a wired group that should stay solved goes through a named Bool:
the module writes it (`TriggerGameDataSetBoolTrue`, driven by the group's latched result) and reads it back (`HoldGameDataGetBoolSimple`, ORed in), see oot/ainb_gen.py `flag_write` /
`flag_read`. This file collects the names a build used and ships the table with them appended (oot/gamedata_meta.py, the save layout calculator: the layout offsets of the save are
recomputed, the Revision is NOT changed).

The switch: ON by default since game test batch 45; the environment variable ZMAKER_SAVED_FLAGS=0 turns it off (a build then says the info `remember-not-built` as before). The trigger asks for it with `then.remember: "done"`
(the existing "when Link comes back" word for 'stays done'); the editor still offers none of this (REMEMBER values[1].available stays false)."""
import hashlib
import importlib.util
import os

from . import byml

GAMEDATA = "GameData/GameDataList.Product.110.byml.zs"
RESET = 8        # (ResetTypeValue of the game test's flag: 9,784 of the game's 11,292 Bools use it)


HEADROOM = 288          # (bytes: the game's size table lists GameDataList at 1,463,176, the file is 1,462,888)
PER_FLAG = 41           # (bytes one added Bool takes: 1 flag +44, 2 +84, 5 +208, 10 +412 measured)
FITS = (HEADROOM - 4) // PER_FLAG      # (6 flags fit in the headroom as it is; the size table size_table.py writes at Install is raised by as much as the file grew, so a document with more still loads)
CEILING = 1000                         # (flags one room may use: the Install step raises the table row by 41 bytes a flag (40 flags: 1,463,176 -> 1,464,808, tests/test_savedflags.py), and the save file has a reserve of
                                       # 580,000 bytes at 8 a flag; 1,000 is the number this was checked to, far more than a room has outcomes)
# What the flag covers: every When (switch, torch, enemies, chest, near) with a Then that TURNS ON or OPENS something in a generated module (seen in the game: the gate, batch 45), and since the full
# ambush the OFF Thens too (fire wall off, gate closes, door locks, enemy disappears: "Stays gone"; built, not seen): the Off slot's flag is written when it fires, read back at load, and VETOES every On of
# its group, so a cleared puzzle does not start again. NOT covered: chest appears and platform starts (other builds), and a plain enemy's "stays beaten" (a game placement's own kill flag)
PROVEN_THENS = ("enemy_appear", "firewall_on", "gate_open", "door_unlock")      # (seen in the game: test batch 45)
OFF_THENS = ("firewall_off", "gate_close", "door_lock", "enemy_disappear", "seal_on", "seal_off")      # (seal bars: both of their wires can stay done)
LATER_THENS = ("ladder_fall", "torch_light")      # (the Falling Ladder stays down, a torch stays lit: the wire's saved flag, as the game keeps its own ladder down. Built, not seen)
COVERS = PROVEN_THENS + OFF_THENS + LATER_THENS


def enabled(): return os.environ.get("ZMAKER_SAVED_FLAGS") != "0"      # (ON: a game test saw the gate stay open after leaving and after a reboot, batch 45; ZMAKER_SAVED_FLAGS=0 turns it off)


def status():
    """GET /api/triggers `saved`: what 'Stays done' covers and how many flags fit"""
    return {"available": enabled(), "proven": "game", "covers": list(COVERS), "provenThens": list(PROVEN_THENS), "offThens": list(OFF_THENS),
            "notCovered": {"chest_appear": "other build", "platform_start": "other build"},
            "chests": {"proven": "files", "how": "a chest that should stay open takes over the memory of one of the room's own chests that the document removes (POST /api/memory says how many are spare)",
                       "limit": "as many staying-open chests as the room had removable chests; the rest refill (info chest-refills)",
                       "startsOpenIfOpenedBefore": "The old chest's own saved state comes with its memory: a player who opened it in the real game finds the new chest open."},
            "gone": {"proven": "game", "seen": "a play test of 2026-11-13 (PlayNext_ForestTemple_B, the old wiring): a beaten enemy that stays gone was not there on return, the other one was", "how": "Stays gone is an Off outcome (fire wall off, gate closes, door locks, enemy disappears) that stays done: the flag is read back at load and vetoes the group's Ons",
                     "limit": "built from the game's own flag nodes; seen in the game for an enemy you add (it stays gone), not yet for the other Off outcomes (a gate that closes, a door that locks)"},
            "fits": FITS, "fitsWithoutInstall": FITS, "ceiling": CEILING, "installRaisesTable": True, "headroomBytes": HEADROOM, "bytesPerFlag": PER_FLAG,
            "limits": "Up to %d saved outcomes in one document. Installing the mod makes room for them in the game's size table (6 would fit without it). A chest's memory is separate: it needs a spare chest of the room (see `chests`)." % CEILING,
            "explain": "Once it has happened it stays that way when Link leaves and comes back, and after the game is restarted (the game keeps a saved flag for it)."}


FRESH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "projects", "progress.json")      # ({level name: its Start fresh count})


def fresh_count(name, path=None):
    """how many times "Start fresh" was pressed for the level `name` (0 when never)"""
    import json
    try:
        with open(path or FRESH, encoding="utf-8") as f: return int((json.load(f) or {}).get(str(name), 0))
    except (OSError, ValueError, TypeError):
        return 0


def start_fresh(name, path=None):
    """one more "Start fresh" for the level `name` -> its new count. Only this small file is written: never a save file."""
    import json
    p = path or FRESH
    try:
        with open(p, encoding="utf-8") as f: d = json.load(f) or {}
    except (OSError, ValueError):
        d = {}
    d[str(name)] = int(d.get(str(name), 0)) + 1
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline=chr(10)) as f: json.dump(d, f, indent=1)
    return d[str(name)]


def key(b):
    """what names a level's saved flags: the level's own key (build.mod_key: its name, and its mod ID when it has one) and its START FRESH count.
    A flag's name is the same every build of the same level, so what a save remembers of the level survives a rebuild; "Start fresh" raises the count,
    which renames every flag at once, so every saved outcome of the level starts again in every save with no save file written (the game drops the
    pairs of names its table no longer has at its next save: tasks/specs/saving.md, finding 3)."""
    from .build import mod_key
    n = getattr(b, "fresh", None)
    if n is None: n = fresh_count(getattr(b, "mod_name", ""))
    return mod_key(b) + (f"~{int(n)}" if n else "")


def note(b, name, role, what, label, lay=None, h=None):
    """what a saved flag stands for, in plain words, for the readout of a save (flags.json, GET /api/saved): `label` is said to the user"""
    b.__dict__.setdefault("flag_info", {}).setdefault(name, {"role": role, "key": what, "reset": False, "label": label,
                                                             "set": getattr(lay, "id", None), "hash": None if h is None else f"0x{int(h):016x}"})
    return name


def flag_name(mod_key, lay_id, group, n):
    """ZelMk_<6 hex of the mod and place>_<n>: the same every build of the same document; a name the game's table does not have"""
    h = hashlib.blake2b(f"{mod_key}/{lay_id}/{group}".encode(), digest_size=3).hexdigest()
    return f"ZelMk_{h}_{n}"


def talk_end_flag(mod_key, cid):
    """THE TALK ENDED (a Logic When "talk", `when.who` = a character id; added 2026-11-23): the saved Bool every end of
    that person's talk sets true (oot/npc.py writes the SetFlag step and its table row), and the Logic reads (oot/signals.py, HoldGameDataGetBoolSimple).
    `mod_key`: key(b), the same as npc.flag_key(doc). One function, so the two sides can never name it differently"""
    return flag_name(mod_key, "talk/" + str(cid), "ended", 0)


def _meta():
    from . import gamedata_meta      # (it was experiments/gamedata_meta.py until 2026-12-01: the build needs it, so it lives with the build)
    return gamedata_meta


RESET_SIGNAL = 9       # (the row of the game's own `ForestTemple_Room00_AppearWolfos`: ResetTypeValue 9, SaveFileIndex 0 (progress.sav); 91 of the flag names its modules use have it. What the extra 1 does is not documented)


def files(game, names, resets=None):
    """[{path, data, dict_id, original_size}] the GameDataList with each name in `names` added as a Bool (default false, reset 8 (a name in `resets` {name: value}: that value), progress.sav) and MetaData recomputed; [] for no names"""
    names = sorted(set(names))
    if not names: return []
    gm = _meta()
    root = gm.load(game)
    for n in names: gm.add_bool(root, n, default=False, reset=(resets or {}).get(n, RESET), save_file=0)
    gm.recompute(root)
    orig, did = game.read(GAMEDATA)
    data = byml.write(root, version=int.from_bytes(orig[2:4], "big" if orig[:2] == b"BY" else "little"), big_endian=orig[:2] == b"BY")
    return [{"path": GAMEDATA, "data": data, "dict_id": did, "original_size": len(orig)}]

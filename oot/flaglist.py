"""The FLAG LIST of a build (MAKER 41, for the game tests' save readout): every saved flag the signal layer made, with its role, whether it resets, and the value it should have after a scripted scene.

`export(builder)` -> the dict written as `flags.json` next to `build.json` in every built mod folder (oot/project.py) and by `experiments/flag_export.py`:

    {"format": "zelmk-flags", "version": 1, "test": bool, "autosaveFrames": int | None, "afterFrames": 300,
     "flags":  [{"name", "hash", "role", "resets", "expect", "label", "key"}],      # what the game tests JUDGE: the flags that never reset with a known `expect` (0 / 1), plus the resetting signals (resets true: info only)
     "info":   [{"name", "hash", "role", "resets", "expect", "label", "key"}],      # everything else (no known value, or a flag that needs an event): printed, never judged
     "onload": ["<set>/<hash>", ...]}                                              # the pieces that are ON AT LOAD in a test build

`name` is the `savedflags.flag_name` string (the GameDataList row; murmur3_32(name) = `hash` is the save's pair key); `resets` is true only for the level signals (ResetTypeValue 9); `expect` is 1 or 0, or null when no scenario is known
(a normal build has none: every `expect` is null and `flags` holds only the resetting signals). In a TEST build (`ZMAKER_TEST=1`) the pieces that say `"test_onload": true` are on at load and `expect` follows from the wires.
`role`: cleared (the wire's cleared flag, written ~300 frames after the cause: `afterFrames`) | chest_now (the chest's trigger, at once) | stay (a wire's memory) | held (a switch held down) | chest_opened | signal (a resetting level signal) |
chest_finished | camera_done | chest_game_flag (info only)."""
ROLE = {"def": "cleared", "now": "chest_now", "stay": "stay", "held": "held", "opened": "chest_opened", "sig": "signal", "chestdone": "chest_finished", "camdone": "camera_done", "chestown": "chest_game_flag"}
JUDGED = ("def", "now", "stay", "held", "opened")
AFTER_FRAMES = 300


def rows(b):
    """[{name, hash, role, resets, expect (True / False / None), judged, label, key, why}] for every flag of the build"""
    from . import savedflags
    from .build import hexh
    murmur = savedflags._meta().murmur3_32
    onload = getattr(b, "onload_pieces", set())
    wires = getattr(b, "signal_wires", [])
    info = getattr(b, "flag_info", {})
    expect = {}

    for w in wires:
        vals = [p in onload for p in w["ons"]]
        truth = all(vals) if w["combine"] == "and" else any(vals)
        for kind in ("now", "def", "stay"):
            name = w["flags"].get(kind)
            if not name: continue
            prev = expect.get(name)
            expect[name] = (bool(truth) or bool(prev and prev[0]), f"wire {w['cid']}: {'sources on at load' if truth else 'no source on'}" + (f", after the {AFTER_FRAMES}-frame delay" if kind == "def" else ""))
    for piece in onload:
        for name, i in info.items():
            if i["role"] == "sig" and i["key"] == "sig/" + hexh(piece[1]): expect.setdefault(name, (True, "on at load (resets: info)"))
    test_scenario = bool(onload)
    of_wire = {}      # (a wire's flags -> the wire: which piece it acts on and what happens there, for the readout of a save: oot/savedstate.py)
    for w in wires:
        for name in w["flags"].values():
            if name: of_wire.setdefault(name, w)
    out = []
    for name in sorted(getattr(b, "saved_flags", [])):
        i = info.get(name, {"role": "?", "key": "", "reset": False})
        role = i["role"]
        if name in expect and test_scenario: val, why = expect[name]
        elif role in ("held", "opened") and test_scenario: val, why = False, "a machine check presses no switch and opens no chest"
        else: val, why = None, ""
        judged = role in JUDGED and not i["reset"] and val is not None
        out.append({"name": name, "hash": murmur(name), "role": role, "resets": bool(i["reset"]), "reset": bool(i["reset"]), "expect": val, "expected": val, "judged": judged, "label": f"{ROLE.get(role, role)}: {i['key']}", "key": i["key"], "why": why,
                    "plain": i.get("label"), "set": i.get("set") or (of_wire[name]["target"][0] if name in of_wire else None),
                    "piece": i.get("hash") or (hexh(of_wire[name]["target"][1]) if name in of_wire else None),
                    "did": of_wire[name].get("kind") if name in of_wire and role == "stay" else None})      # (plain: what it stands for, said to the user: oot/savedflags.py `note`, oot/savedstate.py)
    return out


def export(b):
    rs = rows(b)

    def item(r):
        return {"name": r["name"], "hash": f"0x{r['hash']:08x}", "role": ROLE.get(r["role"], r["role"]), "resets": r["resets"], "expect": None if r["expect"] is None else int(r["expect"]),
                "label": r["label"] + (f" ({r['why']})" if r["why"] else ""), "key": r["key"], **{k: r[k] for k in ("plain", "set", "piece", "did") if r.get(k)}}
    flags = [item(r) for r in rs if r["judged"] or r["resets"]]
    rest = [item(r) for r in rs if not (r["judged"] or r["resets"])]
    return {"format": "zelmk-flags", "version": 1, "test": bool(getattr(b, "onload_pieces", None)) or bool(getattr(b, "autosave_added", False)), "autosaveFrames": getattr(b, "autosave_frames", None),
            "afterFrames": AFTER_FRAMES, "flags": flags, "info": rest, "onload": sorted(f"{s}/{h:#x}" for s, h in getattr(b, "onload_pieces", set()))}


def write(b, folder):
    """flags.json in `folder` (the built mod's root, next to build.json)"""
    import json
    import os
    with open(os.path.join(folder, "flags.json"), "w", encoding="utf-8", newline="\n") as f: json.dump(export(b), f, indent=1)

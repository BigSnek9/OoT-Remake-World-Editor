"""A DOOR OF THE LEVEL'S OWN AS A WHEN: the Door opened Trigger (oot/trigger.py DOOR) on a door the level's own logic runs (a design decision, 2026-11-24: the
level's own doors work too).

HOW THE GAME RUNS ITS DOORS [files] (every layout and module, 2026-11-24: 258 doors of the two kinds the Trigger knows, in 201 AI groups):
- A door is a reference of an AI group. Its `Path` says where its slot is: no prefix, the slot is in the group's own module (a door set used as the group's
  module: `DungeonSwitchShutterSet_3e0e`, `DungeonDoorSingleSetLarge_bda0` ...); `<prefix>/.../<Id>`, inside a module the group's module calls, as deep as the
  prefixes go (a boss room's door is inside the boss's module, inside the room's). Each prefix has a marker reference `<prefix>/AiGroup` carrying the call's
  `InstanceName` and its module's `Logic` path; the call is the element of the parent module whose `InstanceName` property is that name.
- A module's outputs are its elements of type 204, named by their `Name` property; their one input says what feeds them. The sliding lock sets
  (`DungeonSwitchShutterWithLockSet_3b94` and its kin) pass their door's `IsPlayingEvent` out, and the game's rooms read it off the call: Ice Cavern room 04's White
  Wolfos, Dodongo's Cavern's mini-boss Lizalfos, Jabu-Jabu room 09, Forest Temple room 08. The door's own slot (`ActorLogicSwitchShutter`,
  `ActorLogicDungeonDoor`) has the output itself. Where it is read: 202 doors in the group's own module (the call's output or the slot), 41 one module in (a set
  that does not pass it out: the chain-lock sets, `DungeonDoorSingleSet_3701`, the Treasure Chest game's door), 15 two in (boss and mini-boss rooms, Forest Temple's
  two odd doors).
- An element's header word 0x0c is murmur3_32 of its name (all 20,866 elements of the 1,822 modules); a module's caller table lists each module file it calls
  once, as "<element name>.ainb" with the module's own header word 0x60 and 1 (all 1,822 modules: the table is exactly the set of files called). So a call is
  pointed at another file by its name, that hash and that table, and the marker's `Logic`.

WHAT THE EDITOR DOES: the module nearest the group's own where this one door's `IsPlayingEvent` can be read (a call's output when what feeds it is this door's slot,
straight or through the calls below; else the slot itself) gets the game's `TriggerGameDataSetBoolTrue` from it, writing the wire's signal (oot/signals.py `sig/`),
as a door we placed writes it (oot/doorset.py). The modules from the group's down to that one are copied under names of ours (the group's `Logic`, each marker's
`Logic`; each call pointed at the next copy); nothing else in them changes, so the room runs as it did, its own flags and all. A module the build already made for
the group (Dodongo's pillar room, oot/dodongo.py) is added to as it is, never copied over (the rule: two parts of the editor writing one game file merge).
Files only: not seen in the game.
"""
import hashlib
import os
import struct

from . import ainb, ainb_edit as ed
from .evfl import murmur3

OUT = "IsPlayingEvent"
OUTPUT_TYPE = 204      # (an element that is one of its module's outputs: its `Name` property)
NESTED = 2             # (header byte 6: the element calls a module file)
NO_READ = ("The level's own logic runs this door in a way the editor can't read yet: nothing in its room's logic says when Link goes through it.")
_raw = {}              # (game Logic folder, file) -> bytes: the game's modules, read once per server


def _props(a, s):
    return {a.s(struct.unpack_from("<I", e, 0)[0]): a.s(struct.unpack_from("<I", e, 8)[0]) for e in s.props[3]}


def _outs(a, s):
    return [a.s(struct.unpack_from("<I", e, 0)[0] & 0x7fffffff) for e in s.outs[1]]


def file_of(logic):
    """a group's or marker's `Logic` ("Logic/Module/<dir>/<stem>.logic.module.ain") -> its file in romfs/Logic ("<stem>.logic.module.ainb")"""
    stem = str(logic).rsplit("/", 1)[-1]
    return stem[:-4] + ".ainb" if stem.endswith(".ain") else stem


def _is_root(logic):
    return str(logic).endswith(".logic.root.ain")


def group_of(lay, h):
    """(the AI group that names piece `h`, its reference), or (None, None)"""
    for gw in ("Static", "Dynamic"):
        for g in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            for r in g.get("References", []) or []:
                if "Reference" in r and r.get("Id") != "AiGroup" and int(r["Reference"]) == int(h): return g, r
    return None, None


def _markers(g):
    """{prefix: its marker reference} of a group's nested calls"""
    return {str(r.get("Path", ""))[:-len("/AiGroup")]: r for r in g.get("References", []) or [] if r.get("Id") == "AiGroup" and str(r.get("Path", "")).endswith("/AiGroup")}


def _load(b, logic):
    """(the module, its elements, True when it is one the build already made) of a `Logic` path"""
    rel = "Logic/" + file_of(logic)
    own = (getattr(b, "extra_files", None) or {}).get(rel)
    if own is not None: data = own[0]
    else:
        folder = os.path.join(b.game.folder, "romfs", "Logic")
        key = (folder, file_of(logic))
        if key not in _raw:
            with open(os.path.join(*key), "rb") as f: _raw[key] = f.read()
        data = _raw[key]
    a = ainb.parse(bytes(data))
    return a, ed.decompose(a), own is not None


def _fed(a, sp, name):
    """(element, output name) that feeds the module's output `name`, or None"""
    hits = [s for s in sp if struct.unpack_from("<H", s.head, 0)[0] == OUTPUT_TYPE and _props(a, s).get("Name") == name]
    if len(hits) != 1 or len(hits[0].ins[1]) != 1: return None
    e = hits[0].ins[1][0]
    src, pl = struct.unpack_from("<h", e, 4)[0], struct.unpack_from("<h", e, 6)[0]
    if src < 0 or src >= len(sp) or pl >= len(sp[src].outs[1]): return None
    return src, a.s(struct.unpack_from("<I", sp[src].outs[1][pl], 0)[0] & 0x7fffffff)


def _named(a, sp, inst):
    return [i for i, s in enumerate(sp) if _props(a, s).get("InstanceName") == inst]


def resolve(b, lay, h, load=None):
    """where the door `h`'s IsPlayingEvent is read: {"group", "parts": its Path's parts, "at": the level (0 = the group's module), "steps": [the call element of each
    level above it into the next], "read": the element read there, "mods": {level: (module, elements, ours)}}. ValueError with the reason in plain words.
    `load(level, logic)`: the (module, elements, ours) of a level (default: the build's own file of that `Logic`, else the game's)"""
    g, r = group_of(lay, h)
    if g is None: raise ValueError("This door is not run by the level's own logic.")
    load = load or (lambda i, logic: _load(b, logic))
    parts = str(r.get("Path") or r.get("Id")).split("/")
    marks = _markers(g)
    d = len(parts) - 1
    logics = [g.get("Logic")] + [None] * d
    for i in range(1, d + 1):
        mk = marks.get("/".join(parts[:i]))
        if mk is None or not mk.get("Logic") or not mk.get("InstanceName"): raise ValueError(NO_READ)
        logics[i] = mk["Logic"]
    mods, steps = {}, []
    try:
        for i in range(d + 1): mods[i] = load(i, logics[i])
    except (OSError, ainb.AinbError, ValueError):
        raise ValueError(NO_READ)
    for i in range(d):      # (the call of each level into the next: by the marker's InstanceName, and it must call that marker's file)
        a, sp, _ = mods[i]
        c = _named(a, sp, str(marks["/".join(parts[:i + 1])]["InstanceName"]))
        if len(c) != 1 or not sp[c[0]].head[6] & NESTED or ed.element_name(a, sp[c[0]]) + ".ainb" != file_of(logics[i + 1]): raise ValueError(NO_READ)
        steps.append(c[0])
    a, sp, _ = mods[d]
    slot = [i for i in _named(a, sp, parts[-1]) if OUT in _outs(a, sp[i])]
    if len(slot) != 1: raise ValueError(NO_READ)
    slot = slot[0]

    def passes(i):
        """does level i's module pass out THIS door's IsPlayingEvent (fed by its slot, or by the call below that does)"""
        a_, sp_, _ = mods[i]
        f = _fed(a_, sp_, OUT)
        if f is None or f[1] != OUT: return False
        return f[0] == slot if i == d else (f[0] == steps[i] and passes(i + 1))
    at = next((i for i in range(d) if OUT in _outs(mods[i][0], mods[i][1][steps[i]]) and passes(i + 1)), d)
    return {"group": g, "parts": parts, "at": at, "steps": steps[:at], "read": steps[at] if at < d else slot, "mods": mods, "logics": logics}


def why_not(b, lay, h):
    """None when the Door opened Trigger can read the level's own door `h`, else the reason in plain words"""
    try:
        resolve(b, lay, h)
        return None
    except ValueError as e:
        return str(e)


def want(b, lay, h, flag):
    """the wire's signal `flag` is written when Link goes through the level's own door `h` (built at `finish`)"""
    b.__dict__.setdefault("game_door_through", {})[(lay.id, int(h))] = flag


def _point_call(a, sp, i, name):
    """the call element `i` calls the module `name` ("<stem>.logic.module"): its name, its name hash and the caller table (the old file stays listed while another
    element still calls it)"""
    old = ed.element_name(a, sp[i])
    if old == name: return
    struct.pack_into("<I", sp[i].head, 8, a.add_string(name))
    struct.pack_into("<I", sp[i].head, 0x0c, murmur3(name))
    mc = a.raw.get("modcaller") or struct.pack("<I", 0)
    ent = [struct.unpack_from("<III", mc, 4 + 12 * k) for k in range(struct.unpack_from("<I", mc, 0)[0])]
    if not any(ed.element_name(a, s) == old for s in sp): ent = [e for e in ent if a.s(e[0]) != old + ".ainb"]
    if not any(a.s(e[0]) == name + ".ainb" for e in ent): ent.append((a.add_string(name + ".ainb"), a.words[23], 1))
    a.raw["modcaller"] = struct.pack("<I", len(ent)) + b"".join(struct.pack("<III", *e) for e in ent)


def finish(b, lay, warn):
    """every level's own door a Door opened wire waits for: its room's module (and the ones under it, down to where the door is read) copied with the flag write.
    After every other part of the build that writes a group's module. -> log lines"""
    from . import ainb_gen
    from .build import W, hexh, mod_key
    wanted = sorted((h, fl) for (sid, h), fl in (getattr(b, "game_door_through", None) or {}).items() if sid == lay.id)
    if not wanted: return []
    game_logic = os.path.join(b.game.folder, "romfs", "Logic")
    out, groups = [], {}
    for h, fl in wanted:
        g, _ = group_of(lay, h)
        if g is None:
            warn.append(W("error", "condition-source", "This door is no longer run by the level's own logic, so nothing writes Link going through it.", set=lay.id, hash=h))
            continue
        groups.setdefault(int(g["Hash"]), (g, []))[1].append((h, fl))
    for gh, (g, doors) in sorted(groups.items()):
        marks = _markers(g)
        mods = {}      # prefix -> {"a", "sp", "own", "holder"}: each module of the group loaded once, so two doors in one module are one copy

        def load_at(prefix):
            if prefix not in mods:
                holder = g if prefix == "" else marks[prefix]
                a, sp, own = _load(b, holder["Logic"])
                mods[prefix] = {"a": a, "sp": sp, "own": own, "holder": holder, "dirty": False}
            return mods[prefix]
        lines = []
        for h, fl in doors:
            r = group_of(lay, h)[1]
            parts = str(r.get("Path") or r.get("Id")).split("/")
            pre = lambda i, p=parts: "/".join(p[:i])
            try:      # (the walk of `resolve` on this group's modules as loaded here: a second door in one module is added to the same copy)
                rs = resolve(b, lay, h, load=lambda i, logic, p=pre: (lambda m: (m["a"], m["sp"], m["own"]))(load_at(p(i))))
            except (ValueError, KeyError, OSError, ainb.AinbError) as e:
                warn.append(W("error", "condition-source", str(e) if isinstance(e, ValueError) else NO_READ, set=lay.id, hash=h))
                continue
            at = rs["at"]
            for i in range(at + 1): mods[pre(i)]["dirty"] = True
            m = mods[pre(at)]
            ainb_gen.flag_write(game_logic, m["a"], m["sp"], (rs["read"], OUT), fl)
            lines.append(f"door {hexh(h)}" + (f" ({len(parts) - 1} module(s) in, read {at} in)" if len(parts) > 1 else "") + f": going through it sets {fl}")
            for i, call in enumerate(rs["steps"]): mods[pre(i)].setdefault("calls", {})[call] = pre(i + 1)
        # NAMES: a copy of ours for every module changed that is still the game's; then each call into a copy is pointed at it, deepest first
        name_of = {}
        for prefix, m in mods.items():
            if not m["dirty"]: continue
            if m["own"]: name_of[prefix] = m["a"].s(m["a"].words[1]).rsplit(".logic.", 1)[0]
            else: name_of[prefix] = "MkDoorSeen_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{gh}/{prefix}".encode(), digest_size=4).hexdigest()
        for prefix in sorted((p for p in mods if mods[p]["dirty"]), key=lambda p: -len(p)):
            m = mods[prefix]
            for call, below in sorted((m.get("calls") or {}).items()): _point_call(m["a"], m["sp"], call, name_of[below] + ".logic.module")
            root = _is_root(m["holder"]["Logic"]) and prefix == ""
            kind = "root" if root else "module"
            ed.compose(m["a"], m["sp"])
            m["a"].words[1] = m["a"].add_string("%s.logic.%s" % (name_of[prefix], kind))
            b.extra_files["Logic/%s.logic.%s.ainb" % (name_of[prefix], kind)] = (m["a"].build(), None, None)
            m["holder"]["Logic"] = "Logic/%s/%s/%s.logic.%s.ain" % ("Root" if root else "Module", name_of[prefix], name_of[prefix], kind)
        copied = sorted(name_of[p] for p in name_of if not mods[p]["own"])
        out.extend(f"{x}" + (f" (the level's own logic, copied as {', '.join(copied)})" if copied else " (the level's own logic, added to the build's copy)") for x in lines)
    return out

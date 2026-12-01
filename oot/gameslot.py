"""AN OBJECT THE LEVEL'S OWN LOGIC RUNS, AS A THEN OR A WHEN (a design decision, 2026-11-25: no arbitrary limits; any wire can open any
such object). The way oot/gamedoor.py reads the level's own doors, for every slot: the group's module chain is copied down to the module that holds the object's
slot, and there our wire is merged into the slot's own input (a Then) or a flag is written off the slot's own output (a When). The game's wiring stays as it is.

HOW THE GAME RUNS THEM [files]: see oot/gamedoor.py for the chain (a group's reference `Path`, the `<prefix>/AiGroup` markers, the call elements by `InstanceName`).
The slot is the element of the deepest module whose `InstanceName` is the last part of the reference's `Path`. Its inputs are a constant, or one source (an element of
the same module and one of its outputs: a module input element, a latch, a flag reader, another slot). experiments/gameslot_survey.py reads every one: of the 3,803
AI groups' objects a Then or a When can name, 5 have a slot it can't find (two Areas, the Kokiri Forest Deku Scrub elder twice, one eye switch); no slot input is fed
by more than one source.

A THEN (`plan`, built at `finish`): each kind of thing has its ways in (MERGE), an input of its slot or of the call into its prefab (the prefab's own way in: a chest's
`EventRequestTrigger`, a rupee gate's `ExternalTrigger`, the engine's `PrefabAllDelete`). An input that its module reads from one of the module's own inputs is
followed up to the call that feeds it, so everything the prefab builds from that input follows our wire as it follows the room's (a sliding lock set's bars follow
its `LockMinusZ`). At the group's own module, nobody calls it: every reader of that module input is fed the merge. Our side is the wires' flags joined as a slot
of ours joins them (ainb_gen.join_sources: each wire's Wait, ALL or ANY), "Stays done" kept in a saved flag, the Focus cutscene first (camera_first: its requester
a reference of the group), and with both sides the LATEST of on and off winning (ainb_gen.lock_state, as a door). It is built in the module of the highest way in;
a way in deeper reads it through a flag of its own (`gon/`, `goff/`). Files and program: not seen in the game until a scene of experiments/logic_ingame.py says so.

A WHEN (`want_when`): the slot's output, read where it can be read nearest the group's own module (chain `out`: a call's output fed by it), writes the wire's level
signal (TriggerGameDataSetBoolTrue, and False off its inverse: the game's own pair, Forest Temple room 00). An Area's `IsHit` is its observer's
(HoldActorObserverBySensorHitInfo watching 'Player'): the room's own when it has one, else one added beside the slot as add_source does.
"""
import hashlib
import os
import struct

from . import ainb, ainb_edit as ed
from .gamedoor import _load, _markers, _named, _outs, _props, _fed, _point_call, _is_root, file_of, group_of, NESTED

NO_READ = "The level's own logic runs this object in a way the editor can't read, so it can't be wired."
INPUT_TYPE = 104       # (an element that is one of its module's inputs: its `Name` property [files])
LATCH = "OperateORFixInputTrue"      # (the game's own latch: True stays on once any of its BoolMulti is; its own True is one of them [files])
OBSERVER = "HoldActorObserverBySensorHitInfo"

# THE WAYS IN, per kind of thing (oot/multi.py thing_kind) and slot class ("*": any). Each entry is the choices for one input, tried in order: (point, rule); a point
# "call:X" is the input X of the call into the slot's module, else the slot's own input X. With G what feeds the point now, O our "on" and F our "off":
#   create   O when G is a constant (the game makes it from the load: now it waits for the wire), else G OR O
#   trigger  G OR O (G a constant 1: on from the load, nothing to join)
#   delete   G OR F
#   open     (G AND NOT F) OR O         (the game's, unless our latest says off; or ours says on)
#   lock     (G AND NOT O) OR F
#   force    G OR O OR F                (a torch's ForceControl: its Burn decides while a wire holds it; the Deku Tree's room E drives both from one signal [files])
#   lift     (G AND NOT F) OR (Z AND O) (Z: Link in the zone this input reads; the game's lifts AND a flag with it, Forest Temple room 11, Jabu room 1 [files])
# A G that is the game's latch takes O (or F) as one more of its BoolMulti, so all that the latch drives follows (the rupee gate's TokenVisible, the Deku Tree
# ladder's stopper), as when the room's own trigger fires it.
MERGE = {
    "enemy": {"*": [[("Logic_Create", "create")], [("Logic_Delete", "delete")]]},
    "seal": {"*": [[("Logic_Create", "create")], [("Finish", "delete")]]},
    "box": {"*": [[("Logic_Create", "create")], [("Logic_Delete", "delete")]]},
    "shutter": {"*": [[("Open", "open")]]},
    "door": {"ActorLogicDungeonDoor": [[("DoSendAttention", "open")]],
             "ActorLogicSwitchShutter": [[("LockMinusZ", "lock")], [("LockPlusZ", "lock")]]},
    "rupeegate": {"*": [[("call:ExternalTrigger", "trigger"), ("Start", "trigger")], [("Vanish", "delete")]]},
    "torch": {"*": [[("Burn", "open")], [("ForceControl", "force")]]},
    "chest": {"*": [[("call:EventRequestTrigger", "trigger"), ("Logic_Create", "create")], [("call:PrefabAllDelete", "delete")]]},
    "platform": {"ActorLogicElevatorLift_A_00": [[("IsInPlayer", "lift")], [("IsTargetFloor", "lift")]]},
    "ladder": {"ActorLogicOnOffActor": [[("IsOn", "trigger")]]},
    "log": {"ActorLogicFallFloor": [[("StartFallImmediate", "trigger")]]},
    # a fire wall or pillar the game drives by its Burn (ForceControl a constant 1: the planes and pillars), else by making it: `_ways`
    "firewall": {"*": [[("Logic_Create", "create")], [("Logic_Delete", "delete")]]},
    "firewall@burn": {"*": [[("Burn", "open")]]},
}
USES = {"create": ("on",), "trigger": ("on",), "delete": ("off",), "open": ("on", "off"), "lock": ("on", "off"), "force": ("on", "off"), "lift": ("on", "off")}
ZONE_OF = {"IsInPlayer": "shaft", "IsTargetFloor": "call"}      # (oot/lift.py zones: the lift's own inputs and the zone each reads)
NO_WAY = {      # (why a way in is missing, in plain words)
    ("chest", "delete"): "The game can't take this chest away on its own: it only removes a chest together with the group it belongs to, "
                         "and none of the game's chests is ever taken away by itself.",
    "*": "The level's own logic runs this object in a way a wire can't join: it has no way in for this.",
}
NO_SIDE = {      # (a side the game's own slot has no way in for at all)
    ("ladder", "off"): "The Deku Tree's own ladder falls by its own animation when its room turns it on (IsOn, from a latch the room never lets go), and what it does "
                       "if IsOn goes off is not known, so it can't be sent back up. A ladder you place falls in a moving group and can go back up.",
}


def _ins(a, s, k=1):
    return [a.s(struct.unpack_from("<I", e, 0)[0]) for e in s.ins[k]]


def _type(s):
    return struct.unpack_from("<H", s.head, 0)[0]


def feed(a, sp, i, name, k=1):
    """what feeds input `name` of element `i`: ("const", value) | ("src", element, output name) | ("multi", [(element, output name)]) | None (no such input)"""
    s = sp[i]
    for e in s.ins[k]:
        if a.s(struct.unpack_from("<I", e, 0)[0]) != name: continue
        off, poff = ed._src_at(k)
        src, pl = struct.unpack_from("<h", e, off)[0], struct.unpack_from("<h", e, poff)[0]
        if src == -1: return ("const", struct.unpack_from("<i", e, 12)[0])
        if src <= -100:
            base, got = -100 - src, []
            for m in range(pl):
                el, p = struct.unpack_from("<HH", s.multi[base + m], 0)
                got.append((el, a.s(struct.unpack_from("<I", sp[el].outs[k][p], 0)[0] & 0x7fffffff)))
            return ("multi", got)
        return ("src", src, a.s(struct.unpack_from("<I", sp[src].outs[k][pl], 0)[0] & 0x7fffffff))
    return None


def chain(b, lay, h, load=None, out=None):
    """the walk from piece `h`'s group down to its slot (gamedoor.resolve, for any slot): {"group", "parts", "logics", "mods": {level: (module, elements, ours)},
    "steps": [the call element of each level into the next], "slot": the slot's element in the deepest module, "cls": its class, "depth"}. With `out` (an output of
    the slot): "at", the level nearest the group's own where that output can be read (a call's output fed by this slot, straight or through the calls below), and
    "read", the element read there. ValueError with the reason in plain words"""
    g, r = group_of(lay, h)
    if g is None: raise ValueError("This object is not run by the level's own logic.")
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
    for i in range(d):
        a, sp, _ = mods[i]
        c = _named(a, sp, str(marks["/".join(parts[:i + 1])]["InstanceName"]))
        if len(c) != 1 or not sp[c[0]].head[6] & NESTED or ed.element_name(a, sp[c[0]]) + ".ainb" != file_of(logics[i + 1]): raise ValueError(NO_READ)
        steps.append(c[0])
    a, sp, _ = mods[d]
    slot = [i for i in _named(a, sp, parts[-1]) if not sp[i].head[6] & NESTED]
    if len(slot) != 1: raise ValueError(NO_READ)
    slot = slot[0]
    res = {"group": g, "parts": parts, "logics": logics, "mods": mods, "steps": steps, "slot": slot, "cls": ed.element_name(a, sp[slot]), "depth": d}
    if out is not None:
        if out not in _outs(a, sp[slot]): raise ValueError(NO_READ)

        def passes(i):
            a_, sp_, _ = mods[i]
            f = _fed(a_, sp_, out)
            if f is None or f[1] != out: return False
            return f[0] == slot if i == d else (f[0] == steps[i] and passes(i + 1))
        at = next((i for i in range(d) if out in _outs(mods[i][0], mods[i][1][steps[i]]) and passes(i + 1)), d)
        res["at"], res["read"] = at, (steps[at] if at < d else slot)
    return res


# ---------------------------------------------------------------------------------------------------------------- a Then: the ways in
def _ways(kind, c):
    """the MERGE entries of a thing of `kind` whose slot `c` was found, or None"""
    if kind == "firewall":
        a, sp, _ = c["mods"][c["depth"]]
        if feed(a, sp, c["slot"], "ForceControl") == ("const", 1): kind = "firewall@burn"
    by = MERGE.get(kind) or {}
    return by.get(c["cls"]) or by.get("*")


def _settle(c, L, el, name):
    """(level, element, input, what feeds it) of a way in, walked up while its module reads it from one of its own inputs: to the call's input of that name, so
    everything the prefab builds from it follows. At a module nobody calls (the group's own), the feed is ("input", name): every reader of that module input"""
    while True:
        a, sp, _ = c["mods"][L]
        f = feed(a, sp, el, name)
        if f is None or f[0] != "src" or _type(sp[f[1]]) != INPUT_TYPE: return L, el, name, f
        nm = str(_props(a, sp[f[1]]).get("Name"))
        if L == 0: return L, el, name, ("input", nm)
        ca, csp, _ = c["mods"][L - 1]
        call = c["steps"][L - 1]
        if nm not in _ins(ca, csp[call]): return L, el, name, ("input", nm)
        L, el, name = L - 1, call, nm


def _prefab_alone(lay, c, h):
    """the chest's prefab holds nothing else a wire could name (PrefabAllDelete takes the whole prefab away): None, else the reason"""
    from . import logic_general as lg, multi
    if c["depth"] < 1: return NO_WAY[("chest", "delete")]
    pre = "/".join(c["parts"][:-1]) + "/"
    for r in c["group"].get("References", []) or []:
        p = str(r.get("Path", ""))
        if not p.startswith(pre) or "Reference" not in r: continue
        if r.get("Id") == "AiGroup":
            if p == pre + "AiGroup": continue      # (the prefab's own marker)
            return "This chest's prefab holds a prefab of its own too, and the game takes a chest away only with its whole prefab (PrefabAllDelete)."
        if int(r["Reference"]) == int(h): continue
        a = lay.find(int(r["Reference"]))[1]
        if a is not None and (multi.thing_kind(str(a["Gyaml"])) or lg.source_kind(str(a["Gyaml"]))):
            from .project import piece_name
            return f"This chest's prefab holds the {piece_name(str(a['Gyaml']))} too, and the game takes a chest away only with its whole prefab (PrefabAllDelete)."
    return None


def _points(b, lay, h, kind, sides, c):
    """[{"rule", "level", "el", "input", "feed", "zone"?}] of a Then on `h` with the sides `sides` ("on", "off"). ValueError with the reason"""
    ways = _ways(kind, c)
    if not ways: raise ValueError(NO_WAY["*"])
    pts = []
    for alts in ways:
        if not any(set(USES[rule]) & set(sides) for _p, rule in alts): continue
        got = None
        for point, rule in alts:
            if not set(USES[rule]) & set(sides): continue
            call = point.startswith("call:")
            name = point[5:] if call else point
            if call:
                if c["depth"] < 1: continue
                L, el = c["depth"] - 1, c["steps"][c["depth"] - 1]
            else: L, el = c["depth"], c["slot"]
            a, sp, _ = c["mods"][L]
            if name not in _ins(a, sp[el]): continue
            if call and name == "PrefabAllDelete":
                why = _prefab_alone(lay, c, h)
                if why: raise ValueError(why)
            L, el, name, f = _settle(c, L, el, name)
            if f is None or f[0] == "multi": raise ValueError(NO_WAY["*"])
            got = {"rule": rule, "level": L, "el": el, "input": name, "feed": f}
            ca, csp, _ = c["mods"][L]
            if kind == "chest" and name == "EventRequestTrigger" and csp[el].head[6] & NESTED and "Clear" in _ins(ca, csp[el]) and "EventFinish" in _outs(ca, csp[el]):
                got["clear"] = True      # (the prefab's own way back at a load: finish)
            break
        if got is None: raise ValueError(NO_WAY.get((kind, alts[0][1])) or NO_WAY["*"])
        if got["rule"] == "lift" and "on" in sides:
            got["zone"] = _zone(c, got)
            if got["zone"] is None: raise ValueError("The level's own logic runs this lift in a way a Start can't join.")
        pts.append(got)
    if not pts: raise ValueError(NO_SIDE.get((kind, sides[0])) if len(sides) == 1 and (kind, sides[0]) in NO_SIDE else NO_WAY["*"])
    return pts


def _zone(c, p):
    """the zone (Link is in it) a lift input reads: ("own", element, output) the game's observer, ("place", role) one to place for the wire (the input a constant),
    ("same",) the input is the zone alone (the lift runs from the load: Start joins nothing), or None"""
    a, sp, _ = c["mods"][p["level"]]
    f = p["feed"]
    if f[0] == "const": return ("place", ZONE_OF[p["input"]]) if p["input"] in ZONE_OF else None
    if f[0] != "src": return None
    def members(el):
        m = feed(a, sp, el, "BoolMulti")
        return m[1] if m and m[0] == "multi" else [(m[1], m[2])] if m and m[0] == "src" else []

    def zone(x):      # (Link in a zone: an observer, or the OR of observers, Forest Temple room 11's element 16: either of two areas)
        cls_ = ed.element_name(a, sp[x[0]])
        return cls_ == OBSERVER or (cls_ == "OperateOR" and x[1] == "True" and members(x[0]) and all(ed.element_name(a, sp[y[0]]) == OBSERVER for y in members(x[0])))
    if zone((f[1], f[2])): return ("same",)
    if ed.element_name(a, sp[f[1]]) == "OperateAND" and f[2] == "True":
        zs = [x for x in members(f[1]) if zone(x)]
        if len(zs) == 1: return ("own",) + tuple(zs[0])
    return None


def plan(b, lay, h, kind, sides):
    """how a Then of `kind` with the sides `sides` joins the level's own object `h`: {"points", "top" (the level our side is built in), "deep": {"on", "off"} the
    sides read through a flag by a way in below it, "zones": [roles to place]}. ValueError with the reason in plain words"""
    c = chain(b, lay, h)
    pts = _points(b, lay, h, kind, sides, c)
    top = min(p["level"] for p in pts)
    deep = {s for p in pts if p["level"] > top for s in USES[p["rule"]] if s in sides}
    zones = [p["zone"][1] for p in pts if (p.get("zone") or ("",))[0] == "place"]
    return {"points": pts, "top": top, "deep": deep, "zones": zones, "depth": c["depth"], "cls": c["cls"], "done": any(p.get("clear") for p in pts)}


def then_why_not(b, lay, h, kind, sides):
    try:
        plan(b, lay, h, kind, sides)
        return None
    except ValueError as e:
        return str(e)


def want_then(b, lay, h, job):
    """the wires of a Then into the level's own object `h`, joined into its slot at `finish`. `job`: {"kind", "on", "off" (each None or {"kinds": the source kinds
    the side reads, "flag_groups", "join", "stay", "camera": {"id", "hash", "hold", "lead"}}), "flags": {"on", "off"} the flags a deep way in reads, "zones":
    {role: Area hash}, "done": the flag a chest prefab's EventFinish writes (plan "done")}"""
    b.__dict__.setdefault("game_slot_then", {})[(lay.id, int(h))] = job


NO_OUT = "The level's own logic runs this object in a way a When can't read: it never tells when it was used."


def when_why_not(b, lay, h, out):
    """None when a When can read the level's own object `h`'s output `out` ("IsHit": an Area, through its observer), else the reason"""
    try: c = chain(b, lay, h)
    except ValueError as e: return str(e)
    a, sp, _ = c["mods"][c["depth"]]
    if out is None or (c["cls"] != "ActorLogicAreaActor" if out == "IsHit" else out not in _outs(a, sp[c["slot"]])): return NO_OUT
    return None


def want_when(b, lay, h, out, flag):
    """the slot's output `out` writes the level signal `flag` (built at `finish`)"""
    b.__dict__.setdefault("game_slot_when", {})[(lay.id, int(h), out)] = flag


# ---------------------------------------------------------------------------------------------------------------- building
def _val(gl, a, sp):
    """the little algebra of the merge rules over (element, output) and constants ("c", 0 / 1), with the game's own nodes (ainb_gen)"""
    from . import ainb_gen as g

    def AND(*xs):
        if any(x == ("c", 0) for x in xs): return ("c", 0)
        xs = [x for x in xs if x != ("c", 1)]
        return ("c", 1) if not xs else xs[0] if len(xs) == 1 else g.combiner(gl, a, sp, xs, "and")

    def OR(*xs):
        if any(x == ("c", 1) for x in xs): return ("c", 1)
        xs = [x for x in xs if x != ("c", 0)]
        return ("c", 0) if not xs else xs[0] if len(xs) == 1 else g.combiner(gl, a, sp, xs, "or")

    def NOT(x):
        return ("c", 1 - x[1]) if x[0] == "c" else g.invert(gl, a, sp, x)
    return AND, OR, NOT


def _join_latch(a, sp, el, x):
    """the game's latch `el` takes `x` as one more of its BoolMulti"""
    f = feed(a, sp, el, "BoolMulti")
    ms = f[1] if f[0] == "multi" else [(f[1], f[2])] if f[0] == "src" else []
    ed.set_multi(a, sp, el, "BoolMulti", list(ms) + [x])


def _merge(gl, a, sp, rule, G, O, F, Z=None):
    """the value the way in gets under `rule` (MERGE), or "latch" when the game's latch took the signal, or None when nothing changes"""
    AND, OR, NOT = _val(gl, a, sp)
    O, F = O or ("c", 0), F or ("c", 0)
    latch = G[0] != "c" and ed.element_name(a, sp[G[0]]) == LATCH and G[1] == "True"
    if rule in ("create", "trigger", "delete"):
        x = F if rule == "delete" else O
        if x == ("c", 0): return None
        if G[0] == "c": return x if rule == "create" or G == ("c", 0) else None
        if latch:
            _join_latch(a, sp, G[0], x)
            return "latch"
        return OR(G, x)
    if rule == "open": return OR(AND(G, NOT(F)), O)
    if rule == "lock": return OR(AND(G, NOT(O)), F)
    if rule == "force": return OR(G, O, F)
    if rule == "lift": return OR(AND(G, NOT(F)), AND(Z, O) if Z is not None else ("c", 0))
    raise ValueError(rule)


def _set(a, sp, el, name, v):
    """input `name` of element `el` <- `v` (element, output) or a constant"""
    if v[0] == "c":
        ed.set_const(a, sp[el], name, int(v[1]))
        ed.refresh_links(a, sp, el)
    else: ed.connect(a, sp, el, name, v[0], v[1])


def _redirect(a, sp, src, out, to, upto):
    """every element below `upto` that reads specs[src].<out> (an input of its own or one of a multi input) reads `to` (element, output) instead"""
    pl = ed.output_index(a, sp[src], out)
    npl = ed.output_index(a, sp[to[0]], to[1])
    off, poff = ed._src_at(1)
    for i in range(upto):
        s, hit = sp[i], False
        for ent in s.ins[1]:
            if struct.unpack_from("<h", ent, off)[0] == src and struct.unpack_from("<h", ent, poff)[0] == pl:
                struct.pack_into("<h", ent, off, to[0]); struct.pack_into("<h", ent, poff, npl)
                hit = True
        for j, m in enumerate(s.multi):
            el, p = struct.unpack_from("<HH", m, 0)
            if el == src and p == pl:
                s.multi[j] = struct.pack("<HH", to[0], npl) + bytes(m[4:])
                hit = True
        if hit: ed.refresh_links(a, sp, i)


def _apply(gl, a, sp, p, O, F, Z=None):
    """one way in `p` ({"rule", "el", "input", "feed"}) of module (a, sp) takes O / F under its rule (_merge) -> what was done, in words"""
    base = len(sp)
    f = p["feed"]
    if f[0] == "input":      # (the group's own module, nobody calls it: every reader of its input gets the merge)
        for e in [i for i in range(base) if _type(sp[i]) == INPUT_TYPE and str(_props(a, sp[i]).get("Name")) == f[1]]:
            G = (e, _outs(a, sp[e])[0])
            v = _merge(gl, a, sp, p["rule"], G, O, F, Z)
            if v not in (None, "latch") and v != G: _redirect(a, sp, e, G[1], v, base)
        return f"{p['input']} ({p['rule']}, every reader of the module's input {f[1]})"
    G = ("c", f[1]) if f[0] == "const" else (f[1], f[2])
    v = _merge(gl, a, sp, p["rule"], G, O, F, Z)
    if v is None or v == G: return f"{p['input']} (" + (f"already {G[1]} from the load" if G[0] == "c" else "the game's own already") + ": nothing to join)"
    if v == "latch": return f"{p['input']} (into the game's latch that drives it)"
    _set(a, sp, p["el"], p["input"], v)
    return f"{p['input']} ({p['rule']})"


def _observer(gl, a, sp, slot):
    """(element, "IsHit") on while Link is in the Area of slot `slot`: the room's own observer watching 'Player' when it has one, else one added (add_source)"""
    from . import ainb_gen as g
    off, poff = ed._src_at(5)
    for i, s in enumerate(sp):
        if ed.element_name(a, s) != OBSERVER: continue
        names = {a.s(struct.unpack_from("<I", e, 0)[0]): a.s(struct.unpack_from("<I", e, 12)[0]) for e in s.ins[3]}
        if names.get("ActorName") != "Player": continue
        if any(struct.unpack_from("<h", e, off)[0] == slot for e in s.ins[5]): return i, "IsHit"
    src = g._read(gl, g.AREA_FROM)
    obs = g.import_spec(a, src, ed.decompose(src)[2])
    obs.q, obs.multi = [], []
    obs.plugs[0] = []
    obs.qrank = obs.mrank = None
    sp.append(obs)
    ed.connect(a, sp, len(sp) - 1, "SensorHitInfoMulti", slot, "SensorHitInfo", 5, 5)
    return len(sp) - 1, "IsHit"


def _ours(gl, a, sp, job, refs):
    """our side of a Then, built in module (a, sp): (O, F), each (element, output) or None. `refs` gets the group references it needs (the camera's requester:
    (id, hash, None), at our side's level)"""
    from . import ainb_gen as g
    AND, OR, NOT = _val(gl, a, sp)

    def side(s):
        if not s: return None, []
        members = [g.add_source(gl, a, sp, k, f"GsIn_{i:02d}") for i, k in enumerate(s["kinds"])]
        parts = []
        sig = g.join_sources(gl, a, sp, members, "or", False, s["flag_groups"], s["join"], parts)
        if s.get("stay"):      # ("Stays done": the cause is written to a saved flag and read back, as a copied group of ours keeps it)
            g.flag_write(gl, a, sp, sig, s["stay"])
            sig = OR(sig, g.flag_read(gl, a, sp, s["stay"]))
        cam = s.get("camera")
        if cam:      # (the Focus cutscene first: the game's requester, a reference of the group where our side is built)
            sig = g.camera_first(gl, a, sp, cam["id"], sig, hold=[cam["hold"]], lead=cam.get("lead"))
            refs.append((cam["id"], cam["hash"], None))
        return sig, parts
    on, on_parts = side(job.get("on"))
    off, off_parts = side(job.get("off"))
    if on is not None and off is not None:      # (the latest of on and off wins: lock_state's "open", started off)
        O = g.lock_state(gl, a, sp, on, off, on_parts, off_parts, starts_locked=True, want="open")
        O = ("c", O) if isinstance(O, int) else O
        return O, AND(off, NOT(O))
    return on, off


def finish(b, lay, warn):
    """every Then and When on an object the level's own logic runs: its group's modules copied down to where it is joined, the joins made. After every other pass
    that writes a group's module (gamedoor.finish too: its copies are added to, never copied over). -> log lines"""
    from . import ainb_gen, byml
    from .build import W, hexh, mod_key
    thens = [(h, j) for (sid, h), j in sorted((getattr(b, "game_slot_then", None) or {}).items()) if sid == lay.id]
    whens = [(h, o, fl) for (sid, h, o), fl in sorted((getattr(b, "game_slot_when", None) or {}).items()) if sid == lay.id]
    if not thens and not whens: return []
    gl = os.path.join(b.game.folder, "romfs", "Logic")
    out, groups = [], {}
    for h, *rest in [(h, "then", j) for h, j in thens] + [(h, "when", o, fl) for h, o, fl in whens]:
        g, _ = group_of(lay, h)
        if g is None:
            warn.append(W("error", "condition-source", "This object is no longer run by the level's own logic, so its wire could not be joined to it.", set=lay.id, hash=h))
            continue
        groups.setdefault(int(g["Hash"]), (g, []))[1].append((h,) + tuple(rest))
    for gh, (g, jobs) in sorted(groups.items()):
        marks = _markers(g)
        mods = {}

        def load_at(prefix):
            if prefix not in mods:
                holder = g if prefix == "" else marks[prefix]
                a, sp, own = _load(b, holder["Logic"])
                mods[prefix] = {"a": a, "sp": sp, "own": own, "holder": holder, "dirty": False}
            return mods[prefix]
        lines = []
        for job in jobs:
            h = job[0]
            r = group_of(lay, h)[1]
            parts = str(r.get("Path") or r.get("Id")).split("/")
            pre = lambda i, p=parts: "/".join(p[:i])
            view = lambda i, logic, p=pre: (lambda m: (m["a"], m["sp"], m["own"]))(load_at(p(i)))

            def touch(L, c):
                for i in range(L + 1): mods[pre(i)]["dirty"] = True
                for i in range(L): mods[pre(i)].setdefault("calls", {})[c["steps"][i]] = pre(i + 1)
            try:
                if job[1] == "when":
                    _, _, o, fl = job
                    c = chain(b, lay, h, load=view, out=None if o == "IsHit" else o)
                    if o == "IsHit":
                        m = load_at(pre(c["depth"]))
                        at, sig = c["depth"], _observer(gl, m["a"], m["sp"], c["slot"])
                    else:
                        m = load_at(pre(c["at"]))
                        at, sig = c["at"], (c["read"], o)
                    ainb_gen.flag_write(gl, m["a"], m["sp"], sig, fl)
                    ainb_gen.flag_clear(gl, m["a"], m["sp"], ainb_gen.invert(gl, m["a"], m["sp"], sig), fl)
                    touch(at, c)
                    lines.append(f"{hexh(h)} ({c['cls']}, {c['depth']} module(s) in, read {at} in): its {o} sets {fl}")
                    continue
                j = job[2]
                c = chain(b, lay, h, load=view)
                sides = [s for s in ("on", "off") if j.get(s)]
                pts = _points(b, lay, h, j["kind"], sides, c)
            except (ValueError, KeyError, OSError, ainb.AinbError) as e:
                warn.append(W("error", "condition-source", str(e) if isinstance(e, ValueError) else NO_READ, set=lay.id, hash=h))
                continue
            top = min(p["level"] for p in pts)
            mt = load_at(pre(top))
            refs = []
            O, F = _ours(gl, mt["a"], mt["sp"], j, refs)
            fl = j.get("flags") or {}
            for side_, sig in (("on", O), ("off", F)):      # (a way in below the top reads our side through a flag of its own)
                if fl.get(side_) and sig is not None and sig[0] != "c":
                    ainb_gen.flag_write(gl, mt["a"], mt["sp"], sig, fl[side_])
                    ainb_gen.flag_clear(gl, mt["a"], mt["sp"], ainb_gen.invert(gl, mt["a"], mt["sp"], sig), fl[side_])
            said = []
            for p in pts:
                m = load_at(pre(p["level"]))
                a, sp = m["a"], m["sp"]
                if p["level"] == top: o_, f_ = O, F
                else:
                    o_ = ainb_gen.flag_read(gl, a, sp, fl["on"]) if O is not None and "on" in fl else None
                    f_ = ainb_gen.flag_read(gl, a, sp, fl["off"]) if F is not None and "off" in fl else None
                z = None
                zs = p.get("zone")
                if zs and zs[0] == "own": z = zs[1:]
                elif zs and zs[0] == "same": o_ = None      # (the input is Link in the zone alone: the lift runs from the load, a Start joins nothing)
                elif zs and zs[0] == "place":
                    zid = f"GsZone_{zs[1]}_{hexh(h)[-6:]}"
                    z = ainb_gen.add_source(gl, a, sp, "area", zid)
                    refs.append((zid, j["zones"][zs[1]], p["level"]))
                said.append(_apply(gl, a, sp, p, o_, f_, z))
                touch(p["level"], c)
                if p.get("clear") and j.get("done"):
                    # (THE CHEST'S OWN WAY BACK AT A LOAD: the room writes its flag on the prefab's EventFinish and reads it into `Clear`, which makes the chest at once and
                    # takes the requester away [files: the Colossus, Spirit Temple room 7, Ganon's Castle room 8]. Ours the same, beside the room's own: else a wire that
                    # stays done would play the appear event again at every load (in the child's Colossus the room's own `Clear` is ANDed with Adulthood))
                    ainb_gen.flag_write(gl, a, sp, (p["el"], "EventFinish"), j["done"])
                    L2, el2, nm2, f2 = _settle(c, p["level"], p["el"], "Clear")
                    m2 = load_at(pre(L2))
                    said.append(_apply(gl, m2["a"], m2["sp"], {"rule": "trigger", "el": el2, "input": nm2, "feed": f2}, ainb_gen.flag_read(gl, m2["a"], m2["sp"], j["done"]), None))
                    touch(L2, c)
            for rid, rh, lv in refs:      # (a requester or zone of ours: a reference of the group, in the module it is built in: our side's, or the lift's)
                g.setdefault("References", []).append({"Id": rid, "Path": "/".join(parts[:top if lv is None else lv] + [rid]), "Reference": byml.U64(int(rh))})
            lines.append(f"{hexh(h)} ({c['cls']}, {c['depth']} module(s) in): joined at " + ", ".join(said))
        # NAMES: a copy of ours for every module changed that is still the game's; then each call into a copy is pointed at it, deepest first (gamedoor.finish)
        name_of = {}
        for prefix, m in mods.items():
            if not m["dirty"]: continue
            if m["own"]: name_of[prefix] = m["a"].s(m["a"].words[1]).rsplit(".logic.", 1)[0]
            else: name_of[prefix] = "MkGameSlot_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{gh}/{prefix}".encode(), digest_size=4).hexdigest()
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

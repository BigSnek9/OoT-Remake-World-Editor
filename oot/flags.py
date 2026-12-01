"""The game's starting value of every flag a set's pieces use (the viewer's "state lens": what shows in a new game).

A piece can carry a `Presence` condition {FlagName, IsNegation}: it is there only while that game flag is true (or false). The flags are
defined in GameData/GameDataList (by murmur3 hash of the name): a plain `Bool` has a `DefaultValue`; a `BoolExp` is an expression over
other flags, stored as a list of `[opcode, operand hash]` steps.

`GET /api/flags?set=<Area>/<Set>` (or `set=<Set>` when the set name is unique) ->
  {"set", "age": "Child" | "Adult" | null, "alternative": {...} | null, "flags": {name: {"value": bool, "type", "via", "inferred": bool}},
   "assumed": {flag name: bool}, "notes": [plain words], "unknown": [flag names whose value could not be worked out (shown as false)]}

How a value is worked out (`via`):
  "age"         Sequence_IsChildhood: true for a Child set, false for an Adult set (what the set name says; the game picks the set by age)
  "assumed"     a flag the set needs true: an `_Alternative` set is the game's version of the area for when the alternative condition holds
                (Sequence_IsAlternative_<Area><Age>, e.g. ZoraDomain_Adult_Alternative = adult Link after the Water Temple); the fewest
                flags that make that expression true are assumed true, and every other flag is worked out with them
  "default"     a Bool's DefaultValue
  "expression"  a BoolExp evaluated from the flags it names

The BoolExp steps, read from named examples in the game's own data (the codes are NOT documented; each is checked against expressions whose
meaning is known, so "inferred": true marks them):
  0 push a Bool flag    10 push another BoolExp    3 AND    4 OR    5 NOT        (checked: Sequence_IsAlternative_ZoraDomainAdult =
  [0 Sequence_IsChildhood, 5, 10 SageOfWater_IsCompleted_Exp, 3] = adult AND water sage done; ZoraDomain_ExistWater = water sage done OR child)
  1 + 2   an Enum flag equals the member whose name hash follows ("== Complete": all 12 expressions named ..._IsCompleted_... use it; the
          member is always one of the enum's own, 367 of 367)
  12 + 2  an Enum flag is at or after that member in the enum's own order ("IsAfter Step08": all 25 expressions named ..._IsAfter_... use it)
  15, 18, 19 + 16   a number flag is above the number that follows (all 167 + 6 + 137 use a number flag whose start value is 0 and a literal
          that is nearly always 0 or 1; the named ones are "HaveDefeatedEnemy_...", "CompleteStatue": inferred; it only matters that the start
          value is false for them)
  11 + 2 (5 uses) and 8 (7 uses) are not decoded: such an expression is "unknown" and counts as false. Nothing else is guessed.
"""
import itertools
import threading

from . import byml, evfl

GAMEDATA = "GameData/GameDataList.Product.110.byml.zs"
PUSH_BOOL, PUSH_EXP, AND, OR, NOT = 0, 10, 3, 4, 5
ENUM_EQ, ENUM_GE, LIT_ENUM, LIT_INT = 1, 12, 2, 16
INT_GT = (15, 18, 19)
KNOWN = {PUSH_BOOL, PUSH_EXP, AND, OR, NOT, ENUM_EQ, ENUM_GE, LIT_ENUM, LIT_INT, *INT_GT}
MAX_LEAVES = 16     # (flags tried when an alternative set's condition is solved)
_cache = {}
_lock = threading.Lock()


class FlagError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def table(game):
    """{hash: (type, row)} of every flag in GameDataList (read once per game folder)"""
    with _lock:
        if game.romfs not in _cache:
            data = byml.read(game.read(GAMEDATA)[0])[1]["Data"]
            _cache[game.romfs] = {int(r["Hash"]): (typ, r) for typ, rows in data.items() for r in rows}
        return _cache[game.romfs]


class Eval:
    """works out flag values with some flags forced (`forced`: {hash: bool})"""
    def __init__(self, tbl, forced=None):
        self.tbl, self.forced, self.memo = tbl, dict(forced or {}), {}
        self.unknown = False

    def value(self, h, depth=0):
        """bool, or None when the flag is not known / uses a step that is not decoded"""
        if h in self.forced: return self.forced[h]
        if h in self.memo: return self.memo[h]
        ent = self.tbl.get(h)
        out = None
        if depth > 24 or ent is None: out = None
        elif ent[0] == "Bool": out = bool(ent[1].get("DefaultValue", False))
        elif ent[0] == "BoolExp": out = self.expression(ent[1].get("Values") or [], depth + 1)
        self.memo[h] = out
        return out

    def compare(self, op, flag, literal):
        """an enum or number test against its literal (see the module doc), or None"""
        ent = self.tbl.get(flag)
        if ent is None: return None
        if op in (ENUM_EQ, ENUM_GE) and ent[0] == "Enum":
            members = [evfl.murmur3(x) for x in ent[1].get("RawValues") or []]
            cur = int(ent[1].get("DefaultValue", 0))
            if literal not in members or cur not in members: return None
            return cur == literal if op == ENUM_EQ else members.index(cur) >= members.index(literal)
        if op in INT_GT and ent[0] == "Int": return int(ent[1].get("DefaultValue", 0)) > literal
        return None

    def expression(self, steps, depth):
        st = []
        skip = False
        for i, s in enumerate(steps):
            if skip:
                skip = False
                continue
            op = int(s[0])
            if op in (ENUM_EQ, ENUM_GE, *INT_GT):
                nxt = steps[i + 1] if i + 1 < len(steps) else None
                want = LIT_ENUM if op in (ENUM_EQ, ENUM_GE) else LIT_INT
                if nxt is None or int(nxt[0]) != want or len(nxt) < 2: return None
                v = self.compare(op, int(s[1]), int(nxt[1]))
                if v is None: return None
                st.append(v)
                skip = True
            elif op in (PUSH_BOOL, PUSH_EXP):
                v = self.value(int(s[1]), depth)
                if v is None: return None
                st.append(v)
            elif op == NOT:
                if not st: return None
                st.append(not st.pop())
            elif op in (AND, OR):
                if len(st) < 2: return None
                b, a = st.pop(), st.pop()
                st.append((a and b) if op == AND else (a or b))
            else:
                return None
        return st[-1] if len(st) == 1 else None

    def leaves(self, h, depth=2, seen=None):
        """the flags an expression names (Bool flags and other expressions, down `depth` levels): the ones to try turning on or off"""
        seen = set() if seen is None else seen
        ent = self.tbl.get(h)
        out = set()
        if ent is None or ent[0] != "BoolExp" or depth <= 0 or h in seen: return out
        seen.add(h)
        for s in ent[1].get("Values") or []:
            if int(s[0]) in (PUSH_BOOL, PUSH_EXP):
                o = int(s[1])
                out.add(o)
                out |= self.leaves(o, depth - 1, seen)
        return out


def uses_unknown_step(tbl, h, seen=None):
    seen = set() if seen is None else seen
    if h in seen: return False
    seen.add(h)
    ent = tbl.get(h)
    if ent is None or ent[0] != "BoolExp": return False
    for s in ent[1].get("Values") or []:
        if int(s[0]) not in KNOWN: return True
        if int(s[0]) == PUSH_EXP and uses_unknown_step(tbl, int(s[1]), seen): return True
    return False


def age_of(set_name):
    for a in ("Child", "Adult"):
        if f"_{a}" in set_name or set_name.endswith(a): return a
    return None


def _alternative_exp(tbl, area, set_name, age):
    """(name, hash) of the Sequence_IsAlternative_* expression that picks this `_Alternative` set, or None"""
    stems = [area, area.replace("Village", ""), area.replace("Castle", ""), set_name.split("_")[0]]
    for st in dict.fromkeys(stems):
        name = f"Sequence_IsAlternative_{st}{age or ''}"
        h = evfl.murmur3(name)
        if h in tbl: return name, h
    return None


def solve(tbl, goal, base_forced):
    """the fewest flags to flip (from their start value) so that expression `goal` holds: {hash: forced value} or None. The flags tried are
    the ones the expression names, two levels down (a Bool or another expression, whose own start value is turned over)."""
    ev = Eval(tbl, base_forced)
    leaves = sorted(ev.leaves(goal) - set(base_forced))
    if len(leaves) > MAX_LEAVES: return None
    start = {h: ev.value(h) for h in leaves}
    leaves = [h for h in leaves if start[h] is not None]
    for flips in range(len(leaves) + 1):
        for combo in itertools.combinations(leaves, flips):
            forced = dict(base_forced)
            forced.update({h: (not start[h]) for h in combo})
            if Eval(tbl, forced).value(goal) is True: return {h: forced[h] for h in combo}
    return None


def flag_names(game, area, set_name):
    """the flag names the set's pieces use (Presence.FlagName), sorted"""
    from . import build
    lay = build.Layout(game, area, set_name)
    return sorted({str(a["Presence"].get("FlagName")) for _, a in lay.actors() if isinstance(a.get("Presence"), dict) and a["Presence"].get("FlagName")})


def for_set(game, area, set_name):
    """the answer of GET /api/flags (see the module doc)"""
    from . import capture
    if set_name not in capture.sets_of(game, area): raise FlagError("no-set", f"{area} has no set {set_name}", 404)
    tbl = table(game)
    age = age_of(set_name)
    notes, assumed_names = [], {}
    forced = {}
    childhood = evfl.murmur3("Sequence_IsChildhood")
    if age: forced[childhood] = (age == "Child")
    alt = None
    if set_name.endswith("_Alternative"):
        found = _alternative_exp(tbl, area, set_name, age)
        if found is None:
            notes.append(f"{set_name} is an alternative version of the area, but the condition that picks it was not found: its flags are shown at their start values")
        else:
            name, h = found
            sol = solve(tbl, h, forced)
            alt = {"expression": name, "assumed": sol is not None}
            if sol is None: notes.append(f"{name} (what picks this set) could not be satisfied by switching on a few flags: start values shown")
            else:
                forced.update(sol)
                names = _names_of(game, area, set_name, sol)
                assumed_names = {names.get(k, f"0x{k:08x}"): v for k, v in sol.items()}
                notes.append(f"{set_name} is the game's version of the area when {name} holds; assumed true to show it: "
                             + ", ".join(sorted(assumed_names)) + " (inferred)")
    ev = Eval(tbl, forced)
    out, unknown = {}, []
    for name in flag_names(game, area, set_name):
        h = evfl.murmur3(name)
        ent = tbl.get(h)
        typ = ent[0] if ent else None
        v = ev.value(h)
        if h == childhood and age: via = "age"
        elif h in forced: via = "assumed"
        elif typ == "Bool": via = "default"
        elif typ == "BoolExp": via = "expression"
        else: via = "unknown"
        if v is None:
            unknown.append(name)
            v, via = False, "unknown"
        inferred = via == "assumed" or (typ == "BoolExp" and via != "unknown") or via == "age"
        out[name] = {"value": bool(v), "type": typ, "via": via, "inferred": inferred}
    if unknown: notes.append("these flags are not in the game's flag list or use a test that is not decoded, so they count as false: " + ", ".join(unknown))
    return {"set": f"{area}/{set_name}", "age": age, "alternative": alt, "flags": out, "assumed": assumed_names, "notes": notes, "unknown": unknown}


def _names_of(game, area, set_name, hashes):
    """names for flag hashes: the ones the set's own pieces use, Sequence_IsChildhood, and the ones the alternative condition names
    (found by trying the names that appear in the area's layouts and the game's event flows)"""
    names = {evfl.murmur3(n): n for n in flag_names(game, area, set_name)}
    names[evfl.murmur3("Sequence_IsChildhood")] = "Sequence_IsChildhood"
    missing = set(hashes) - set(names)
    if missing:
        import glob
        import os
        import re
        for f in glob.glob(game.path("Event/EventFlow/*.zs")) + glob.glob(game.path("Banc/%s/*.zs" % area)):
            try: blob = game.decompress(open(f, "rb").read())
            except Exception: continue
            for m in re.finditer(rb"[A-Za-z][A-Za-z0-9_.]{5,90}", blob):
                s = m.group().decode()
                if evfl.murmur3(s) in missing:
                    names[evfl.murmur3(s)] = s
                    missing.discard(evfl.murmur3(s))
            if not missing: break
    return names


def routes(ApiError, game):
    def flags(q, body):
        s = q.get("set", "")
        if not s: raise ApiError(400, "bad-set", "set= is required: <Area>/<Set> or a set name")
        try:
            if "/" not in s:
                from . import level
                hits = [(a["name"], st["name"]) for a in level.areas(game) for st in a["sets"] if st["name"] == s]
                if len(hits) != 1: raise FlagError("bad-set", f"{s} is not one set name: write <Area>/<Set>", 400)
                area, name = hits[0]
            else:
                area, name = s.split("/", 1)
            return 200, for_set(game, area, name)
        except FlagError as e:
            raise ApiError(e.status, e.code, str(e))
        except (OSError, KeyError) as e:
            raise ApiError(404, "no-set", f"{s}: {e}")
    return {("GET", "/api/flags"): flags}

"""THE GAME'S WORDS IN ONE PLACE (a design decision, 2026-11-15: all characters' text seen and changed in one
tidy place, for example a shop's lines about an item taken out of the shop; every edit kept for an easy undo; the multiple choice questions, the dialogue
trees and the flags they set shown). Files only: a changed line has not been seen in the game.

WHERE THE WORDS ARE. Every language is one archive, `Mals/<Lang>.Product.110.sarc.zs`, of 540 message files (oot/msbt.py): 21,138 messages in English. The files
are named after what speaks: `EventFlowMsg/Npc_Kokiri_010_Child.msbt` is that character's lines, `EventFlowMsg/NaviHint_Enemy.msbt` Navi's enemy hints,
`ActorMsg/PouchContent.msbt` the items' descriptions. A character's lines are spoken by its scene file of the same name (`Event/EventFlow/<name>.bfevfl`), whose
steps say which line comes when: a question with its answers, a check of a saved flag, a flag being set (oot/npc.py reads it: `_conversation`).

`index(game)`        every English line: [{"file", "label", "text" (markup, oot/msbt.py), "low" (plain, lower case, for the search)}], read once.
`search(game, q)`    the lines that hold every word of `q`, grouped by who speaks, most lines first.
`speaker(game, f)`   one file: its lines in order, and its conversation as a tree when it has a scene file: per entry point the steps
                     (say / choice / setFlag / if / call / do / together / goto / return, as oot/npc.py gives them), each say with its "file:label".
`who(game, f)`       a plain name for a file.

AN EDIT is {"file", "label", "text"} in the level's own `words` list (beside `changes` and `characters`): the editor's undo covers it, and the Words panel lists
every one with what the game had. THE BUILD (`messages`) writes the changed files into the English archives (USen and EUen: the same new words in both); every
other language keeps its own file as it is. A file the signs also write (SignboardWood) takes both."""
import re

from . import msbt

ENGLISH = ("EUen", "USen")      # (what is shown and searched is the first the game has: en-GB before en-US)
LIMIT = 400                     # lines a search gives back at most
MAX_STEPS = 400                 # steps of one entry point's tree
_cache = {}


def flag_set(query, value):
    """what a case of the game's flag check means: True (the flag is set), False (it is not) or None. The game's GameDataActor
    EventQueryIsGameDataBool answers 0 when the flag is set and 1 when it is not (read off its flows: a case-1 branch then sets the same flag
    on 916 times, a case-0 branch 4 times; tasks/DIALOGUE.md)"""
    if "IsGameDataBool" in str(query or ""):
        return {0: True, 1: False}.get(value if not isinstance(value, bool) else int(not value))
    return None      # (another check that names a flag: a number, a text, a compare. Not "set" or "not set": its answer is shown as it is)

def _archive(game, lang):
    from .files import sarc_read
    key = ("arc", game.romfs, lang)
    if key not in _cache: _cache[key] = sarc_read(game.read(msbt.mals_path(lang))[0])
    return _cache[key]


def shown_language(game):
    import os
    return next((l for l in ENGLISH if os.path.exists(game.path(msbt.mals_path(l)))), ENGLISH[-1])


def index(game):
    key = ("index", game.romfs)
    if key in _cache: return _cache[key]
    out = []
    for name, data in sorted(_archive(game, shown_language(game)).items()):
        if not name.endswith(".msbt"): continue
        try: m = msbt.read(data)
        except Exception: continue      # (a file of another form: not offered)
        for label, parts in m.messages.items():
            plain = " ".join("".join(p for p in parts if isinstance(p, str)).split())
            if not plain: continue
            out.append({"file": name, "label": label, "text": msbt.to_markup(parts), "low": plain.lower()})
    _cache[key] = out
    return out


def line(game, file, label):
    """the game's own text of one line (markup), or None"""
    key = ("lines", game.romfs)
    if key not in _cache: _cache[key] = {(r["file"], r["label"]): r["text"] for r in index(game)}
    return _cache[key].get((file, label))


KINDS = (("EventFlowMsg/Npc_", "People"), ("EventFlowMsg/Navi", "Navi"), ("EventFlowMsg/", "Scenes and signs"), ("ActorMsg/", "Items and names"),
         ("LayoutMsg/", "Menus and screens"), ("", "Other"))


def kind(file):
    return next(k for p, k in KINDS if file.startswith(p))


def who(game, file):
    """a plain name for a message file: the game's own name of the character it is named after, else the file's name tidied"""
    from . import level
    stem = file.rsplit("/", 1)[-1][:-len(".msbt")] if file.endswith(".msbt") else file.rsplit("/", 1)[-1]
    name, src = level.friendly(stem, level.text_names(game))
    age = " (adult)" if stem.endswith("_Adult") else " (child)" if stem.endswith("_Child") else ""
    if src == "game" and age and age.strip(" ()") not in name.lower(): name += age
    return name


PEOPLE_LIMIT = 24               # speakers a search by name gives back at most


def speakers(game):
    """every speaker of the game's talk (a file of EventFlowMsg): [{"file", "who", "kind", "lines": how many, "low": the name to search}], read once"""
    key = ("speakers", game.romfs)
    if key not in _cache:
        n = {}
        for r in index(game):
            if r["file"].startswith("EventFlowMsg/"): n[r["file"]] = n.get(r["file"], 0) + 1
        out = []
        for f, c in n.items():
            name = who(game, f)
            stem = f.rsplit("/", 1)[-1][:-len(".msbt")]
            out.append({"file": f, "who": name, "kind": kind(f), "lines": c, "low": ("%s %s" % (name, stem.replace("_", " "))).lower()})
        _cache[key] = out
    return _cache[key]


def everyone(game):
    """every speaker of the game's talk, A to Z by name: [{"file", "who", "kind", "lines": how many, "name", "stem", "age", "group", "region", "area"}]
    (a design decision, 2026-11-16: the default view lists every character with its icon in alphabetical order; 2026-11-18: sorted
    into lists by whether the lines are from adult or child Link's adventure). `sorting` says what the new keys are."""
    key = ("everyone", game.romfs)
    if key not in _cache:
        out = []
        for x in speakers(game):
            stem = x["file"].rsplit("/", 1)[-1][:-len(".msbt")]
            out.append(dict({"file": x["file"], "who": x["who"], "kind": x["kind"], "lines": x["lines"]}, **sorting(game, stem, x["who"])))
            if x["file"] == TIPS:      # (Navi's tips: a part per enemy, listed under her row)
                out[-1]["name"] = "Enemy Tips"
                out[-1]["subs"] = [{"key": t["key"], "name": t["name"], "kind": t["kind"], "lines": len(t["labels"])}
                                   for t in enemy_tips([{"label": r["label"], "text": r["text"]} for r in index(game) if r["file"] == TIPS])]
        out.sort(key=lambda x: (natural(x["name"]), x["file"]))
        _cache[key] = out
    return _cache[key]


# ---------------------------------------------------------------------------------------------------------------- sorting the speakers
# WHO SPEAKS IN WHICH HALF OF THE GAME (2026-11-18). Read, in this order, from: the file's own name (Npc_Goron_001_Adult_FireTemple), then the maps
# the game places that character in (a layout set named *_Child or *_Adult: `placed`). A speaker found in neither (most cutscenes, signs, Navi) has no age:
# "" (the editor says "Any age"). The region is the province of the area it is placed in most (oot/where.py AREAS), else of an area its file names.
GROUPS = ("People", "Scenes", "Minigames", "Signs", "Navi", "Shared")
REGIONS = ("Kokiri", "Hyrule Field", "Castle Town", "Kakariko", "Death Mountain", "Zora's", "Lake Hylia", "Gerudo", "Ganon's Castle", "Boss stages", "Sages")
_ALIAS = (("Hrl", "Hyrule"), ("Mt", "Mountain"))     # (the game's short forms in file names: Dm_HrlCastle_0010, Dm_DeathMtTrail_0020)
_SMALL = {"of", "the", "in", "to", "by", "for", "a", "an", "and", "on", "at"}
_WORD = {"Hylia": "Hylian", "Msg": "Messages"}      # (a people's or a thing's name as a player says it)


def natural(text):
    """a sort key that puts Goron 2 before Goron 10"""
    return re.sub(r"\d+", lambda m: m.group().zfill(6), str(text or "").lower())


def _words_of(token):
    return re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", token)


def _area_in(stem):
    """(area folder or None, its region, the tokens it took) of an area the file's name holds: Dm_HrlCastle_0010 -> HyruleCastle. A cutscene's first word may
    be the start of one (Dm_Kokiri_0000 -> KokiriForest, the only area that starts so; Dm_Gerudo_0010 -> no one area, but all that start so are in Gerudo);
    anywhere else only a whole area name counts (Npc_Goron_010_Child is a Goron, not Goron City). (None, "", ()) for none"""
    from . import where
    toks = stem.split("_")
    for i in range(len(toks)):
        for j in range(min(len(toks), i + 3), i, -1):      # (an area spelt over two tokens: Dm_InsideJabu_Jabu_0010)
            name = "".join(toks[i:j])
            for a, b in _ALIAS: name = re.sub(a + r"(?=[A-Z]|$)", b, name)
            if not re.match(r"[A-Z][a-z]", name) or len(name) < 4: continue
            if name in where.AREAS: return name, where.info(name)[2] or "", tuple(range(i, j))
            some = [k for k in where.AREAS if k.startswith(name)]
            if len(some) == 1 and i == 1 and toks[0] == "Dm": return some[0], where.info(some[0])[2] or "", tuple(range(i, j))
            if not (i == 1 and toks[0] == "Dm"): continue
            if some and len({where.info(k)[2] for k in some}) == 1: return None, where.info(some[0])[2] or "", ()
    return None, "", ()


# A SCENE'S AGE FROM ITS CAST: the characters its own scene file (Event/EventFlow/<name>) brings in, each one's age read as a speaker's is (Dm_Awake_Forest has
# Npc_Kokiri_Saria_Child: child). Only characters count (Npc_, Dm_Npc_, Animal_): a world piece the game happens to place in one age's map says nothing.
CAST = ("Npc_", "Dm_Npc_", "Animal_")


def _age_of_type(game, t):
    toks = set(t.split("_"))
    if "Adult" in toks: return {"adult"}
    if "Child" in toks: return {"child"}
    ages = set()
    for _area, s in placed(game).get(t, []):
        if s.endswith(("_Adult", "_Adult_Alternative")): ages.add("adult")
        elif s.endswith("_Child"): ages.add("child")
    return ages


def _cast_ages(game, stem):
    from . import evfl
    try:
        f = evfl.read(game.read("Event/EventFlow/%s.bfevfl.zs" % stem)[0])
    except Exception:      # (no scene file of that name, or one this reader can't read: no age)
        return set()
    ages = set()
    for fc in list(f.flowcharts or []) + list(f.timelines or []):
        d = fc if isinstance(fc, dict) else fc.__dict__
        for a in d.get("actors", []):
            n = str((a if isinstance(a, dict) else a.__dict__).get("name") or "")
            if n.startswith(CAST) and n != stem:
                one = _age_of_type(game, n[3:] if n.startswith("Dm_Npc_") else n)
                if len(one) == 1: ages |= one
    return ages


def group_of(stem, kind_):
    if kind_ == "Navi" or stem.startswith("Navi"): return "Navi"
    if stem.startswith(("Npc_Common", "Npc_Dream")) or stem.endswith("_Event"): return "Shared"
    if stem.startswith(("Npc_", "Animal_")): return "People"
    if stem.lower().startswith("minigame_"): return "Minigames"
    if stem.startswith(("Dm_", "Get_", "SubEvent_", "SageOf", "AllSage", "DoorOfTime", "WarpEvent", "LinkSleepInBed")): return "Scenes"
    return "Signs"


def nice(stem):
    """a file's name as words, for a speaker the game has no name for: Npc_Goron_001_Adult_FireTemple -> "Goron 1, Fire Temple", Dm_HrlCastle_0010 ->
    "Hyrule Castle 10", SageOfFire -> "Sage of Fire". Its age is left out (the list shows it beside the name)"""
    from . import where
    area, _region, took = _area_in(stem)
    toks = stem.split("_")
    if toks and toks[0] in ("Npc", "Dm", "Animal", "Enemy", "Obj", "SubEvent", "Get", "MiniGame", "Minigame") and len(toks) > 1:
        head = toks[0]
        toks = toks[1:]
        took = tuple(i - 1 for i in took)
    else:
        head = ""
    words, at = [], []
    for i, t in enumerate(toks):
        if i in took:
            if i == took[0]: at.append(where.info(area)[0])
            continue
        if t in ("Adult", "Child"): continue
        for w in _words_of(t):
            words.append(str(int(w)) if w.isdigit() else _WORD.get(w, w))
    if head == "Get": words.insert(0, "Get")
    if head == "Dm" and at and not words: words = ["Scene"]
    text = " ".join(w if i == 0 or w.lower() not in _SMALL else w.lower() for i, w in enumerate(words))
    if at: text = (at[0] + " " + text).strip() if head == "Dm" or not text else text + ", " + at[0]
    return text or stem.replace("_", " ")


def sorting(game, stem, who_=None):
    """{"name", "stem", "age": "child" | "adult" | "both" | "", "group", "region", "area"} of a speaker (a message file's name without .msbt)"""
    from . import level, where
    name, src = level.friendly(stem, level.text_names(game))
    ages = _age_of_type(game, stem)
    if not ages: ages = _cast_ages(game, stem)
    count = {}
    for a, _s in placed(game).get(stem, []): count[a] = count.get(a, 0) + 1
    if count:
        area = max(sorted(count), key=lambda a: count[a])
        region = where.info(area)[2] or ""
    else:
        area, region, _took = _area_in(stem)
    if src == "game": name = re.sub(r" \((?:adult|child)\)$", "", (who_ or name)) if ages else (who_ or name)
    else: name = nice(stem)
    return {"name": name, "stem": stem, "age": "both" if len(ages) > 1 else (ages.pop() if ages else ""),
            "group": group_of(stem, kind("EventFlowMsg/" + stem)), "region": region, "area": where.info(area)[0] if area else ""}


def speech_of(game, actor_type):
    """{"type", "file", "who", "lines"}: the speech a placed piece of this type has (the file of its own name); lines 0 when it has none"""
    f = "EventFlowMsg/%s.msbt" % actor_type
    row = next((s for s in speakers(game) if s["file"] == f), None)
    return {"type": actor_type, "file": f if row else None, "who": row["who"] if row else None, "lines": row["lines"] if row else 0}


def search(game, q, limit=LIMIT):
    """{"q", "total", "shown", "groups": [{"file", "who", "kind", "lines": [{"label", "text"}]}], "people": [{"file", "who", "kind", "lines": how many}]}:
    the lines holding every word of `q` (any case), and the speakers whose NAME holds every word (a design decision, 2026-11-15)"""
    terms = [t for t in re.split(r"\s+", str(q or "").strip().lower()) if t]
    if not terms: return {"q": "", "total": 0, "shown": 0, "groups": [], "people": []}
    named = [s for s in speakers(game) if all(t in s["low"] for t in terms)]
    named.sort(key=lambda s: (s["kind"] != "People", s["who"].lower(), s["file"]))
    people = [{"file": s["file"], "who": s["who"], "kind": s["kind"], "lines": s["lines"]} for s in named[:PEOPLE_LIMIT]]
    hits = [r for r in index(game) if all(t in r["low"] for t in terms)]
    groups = {}
    for r in hits[:limit]:
        groups.setdefault(r["file"], []).append({"label": r["label"], "text": r["text"]})
    out = [{"file": f, "who": who(game, f), "kind": kind(f), "lines": ls} for f, ls in groups.items()]
    out.sort(key=lambda g: (-len(g["lines"]), g["who"]))
    return {"q": " ".join(terms), "total": len(hits), "shown": min(len(hits), limit), "groups": out, "people": people}


def _retext(game, steps):
    """the tree's say lines as the shown language has them, each with its file and label (oot/npc.py reads USen)"""
    for st in steps:
        if "say" in st and isinstance(st.get("label"), str) and ":" in st["label"]:
            arc, _, lab = st["label"].partition(":")
            st["file"], st["at"] = arc + ".msbt", lab
            t = line(game, st["file"], lab)
            if t is not None: st["say"] = t
        for o in st.get("choice") or []:      # (an answer is a message of the question's file: its own label, so it can be changed too)
            if st.get("file") and isinstance(o.get("at"), str):
                o["file"] = st["file"]
                t = line(game, st["file"], o["at"])
                if t is not None: o["label"] = t
                else: o.pop("at", None)
        for k in ("choice", "cases"):
            for o in st.get(k) or []: _retext(game, o.get("then") or [])
        for t in st.get("together") or []: _retext(game, t)
    return steps


# NAVI'S TIPS, ONE PART PER ENEMY (a design decision, 2026-11-18). Her tips file names each
# line Enemy_<enemy>[_<more>]_<nn>, in the game's order (dungeon by dungeon); a boss's lines Enemy_DungeonBoss_<boss>_..., a mini-boss's Enemy_MiddleBoss_...
TIPS = "EventFlowMsg/NaviHint_Enemy.msbt"
_COLOURED = re.compile(r"\{0\.3:0000\}(.+?)\{0\.3:ffff\}")      # (a word Navi's box shows in her highlight colour)


def enemy_tips(lines):
    """[{"key", "name", "kind": "boss" | "mini" | "", "labels"}]: Navi's tips (NaviHint_Enemy's lines) as one part per enemy, in the game's order. A part's name
    is the one her own words colour first, most often (Armos, King Dodongo, Fire Keese, Sharp the Elder; the file's labels say Amos, Dodongo). A boss's tips
    colour its weak spot first (Ganon's "arms"), so a boss takes the coloured name only when it matches its labels, else its labels' words. Two parts named
    alike get the rest of their labels: Deku Baba (Withered), Stalchild (Big). A boss's tip that names another enemy first goes to that enemy: King Dodongo's
    Enemy_DungeonBoss_Dodongo_SpawnBabyDodongo lines are the Baby Dodongo's (a design decision, 2026-11-18).
    From the files: 318 lines, 89 enemies."""
    import collections
    parts = {}
    for l in lines:
        m = re.match(r"Enemy_(.+?)(?:_\d+)*$", l["label"])
        if not m: continue
        toks = m.group(1).split("_")
        boss = toks[0] in ("DungeonBoss", "MiddleBoss") and len(toks) > 1
        key = "_".join(toks[:2] if boss else toks)
        p = parts.get(key)
        if p is None:
            p = parts[key] = {"key": key, "kind": ("boss" if toks[0] == "DungeonBoss" else "mini") if boss else "", "labels": [],
                              "own": toks[1:2] if boss else toks, "said": collections.Counter(), "boss": set(), "first": {}}
        p["labels"].append(l["label"])
        if boss: p["boss"].update(t.lower() for t in toks[1:3] if not t.isdigit())
        said = [re.sub(r"\{[^}]*\}", "", x).strip(" !?.,'\"") for x in _COLOURED.findall(l["text"])]
        if said and said[0]: p["said"][said[0]] += 1
        p["first"][l["label"]] = said[0] if said else ""
    flat = lambda t: re.sub(r"[^a-z]", "", t.lower())
    for p in parts.values():
        said = p["said"]
        for a in sorted(said, key=len):      # (Deku Scrubs is Deku Scrub, Gohma Larvae Gohma Larva)
            for b in list(said):
                if b != a and b.startswith(a) and len(b) - len(a) <= 1: said[a] += said.pop(b)
        fits = lambda c: any(t in flat(c) or any(len(w) >= 3 and w.rstrip("s") in t for w in re.findall(r"[a-z]+", c.lower())) for t in p["boss"])
        names = [c for c, _n in said.most_common() if not p["kind"] or fits(c)]
        name = names[0] if names else " ".join(w for t in p["own"] for w in _words_of(t))
        p["name"] = name[:1].upper() + name[1:]
    named = {}
    for p in parts.values(): named.setdefault(flat(p["name"]).rstrip("s"), p)
    for p in parts.values():
        if not p["kind"]: continue
        for label, said in p["first"].items():
            q = named.get(flat(said).rstrip("s")) if said else None
            if q is not None and q is not p and flat(said).rstrip("s") != flat(p["name"]).rstrip("s"):
                p["labels"].remove(label)
                q["labels"].append(label)
    alike = collections.Counter(flat(p["name"]).rstrip("s") for p in parts.values())
    for p in parts.values():
        if alike[flat(p["name"]).rstrip("s")] < 2: continue
        if p["name"].endswith("s") and any(q["name"] == p["name"][:-1] for q in parts.values()): p["name"] = p["name"][:-1]      # (Leevers (Big): Leever (Big))
        left, more = flat(p["name"]), []
        for t in p["own"]:
            if flat(t) and flat(t) in left: left = left.replace(flat(t), "", 1)
            else: more.append(" ".join(_words_of(t)))
        if more: p["name"] += " (%s)" % ", ".join(more)
    return [{"key": p["key"], "name": p["name"], "kind": p["kind"], "labels": p["labels"]} for p in parts.values()]


def speaker(game, file):
    """{"file", "who", "kind", "lines": [{"label", "text"}], "talks": [{"entry", "when", "steps", "truncated"}]}: one file's lines, and its conversation tree
    when a scene file of the same name speaks them (None: no such file)"""
    lines = [{"label": r["label"], "text": r["text"]} for r in index(game) if r["file"] == file]
    if not lines: return None
    out = {"file": file, "who": who(game, file), "kind": kind(file), "lines": lines, "talks": []}
    if file == TIPS: out["parts"] = enemy_tips(lines)
    stem = file.rsplit("/", 1)[-1][:-len(".msbt")]
    try:
        from . import npc
        fc = npc._flows(game).get(stem)
        if fc is None: return out
        when = {}
        try:
            first = npc._conversation(stem, None, game, 1)      # (which entry the character's schedule starts, and under which flag)
            for t in (first or {}).get("talks", []):
                if t.get("flow") == stem and t.get("entry"): when.setdefault(t["entry"], t.get("when"))
        except Exception: when = {}
        order = sorted(fc.entry_points, key=lambda e: (e not in when, e))      # (what the player's talk starts first, then the sub parts)
        for entry in order:
            c = npc._conversation(stem, "%s:%s" % (stem, entry), game, MAX_STEPS)
            if c is None: continue
            out["talks"].append({"entry": entry, "starts": entry in when, "when": when.get(entry), "steps": _retext(game, c["steps"]), "truncated": bool(c.get("truncated"))})
    except Exception as e:      # (a scene file of a form the reader does not know: the lines are still listed)
        out["talkError"] = "%s: %s" % (type(e).__name__, e)
    return out


# ---------------------------------------------------------------------------------------------------------------- an edit, checked and built
def problems(game, edits):
    """[{"level", "code", "message", "file", "label"}] for the level's `words` list: an entry that is not {file, label, text}, a line the game does not have,
    words the message format cannot take"""
    out = []
    seen = set()
    if not isinstance(edits, list): return [{"level": "error", "code": "words-form", "message": "words must be a list"}]
    for e in edits:
        if not (isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ("file", "label", "text"))):
            out.append({"level": "error", "code": "words-form", "message": "A changed line is {file, label, text}."}); continue
        f, lab = e["file"], e["label"]
        if (f, lab) in seen: out.append({"level": "error", "code": "words-twice", "message": "This line is changed twice.", "file": f, "label": lab})
        seen.add((f, lab))
        if line(game, f, lab) is None:
            out.append({"level": "error", "code": "words-none", "message": "The game has no such line.", "file": f, "label": lab}); continue
        try: msbt.from_markup(e["text"])
        except Exception as x:
            out.append({"level": "error", "code": "words-markup", "message": "These words can't be written: %s" % x, "file": f, "label": lab}); continue
        # (a colour this kind of text never shows: it shows as plain words, npc.kind_colours)
        from . import npc
        stray = npc.stray_colours(e["text"], npc.kind_colours(game).get(f.split("/")[0], {"ffff"}))
        if stray:
            out.append({"level": "warning", "code": "words-colour", "file": f, "label": lab,
                        "message": "A colour the game never uses in this kind of text ({0.3:%s}): those words show plain in the game. Pick another colour." % "}, {0.3:".join(stray)})
    return out


def messages(game, edits, have=None):
    """the message files the level's word edits change, as build.write_messages takes them: {file: {lang: bytes}}. The English archives get the new words; every
    other language keeps its own file. `have`: files another writer already made ({file: bytes or {lang: bytes}}: the signs'), which the edits go on top of."""
    by = {}
    for e in edits or []: by.setdefault(e["file"], {})[e["label"]] = e["text"]
    out = {}
    for f, labs in by.items():
        per = {}
        for lang in msbt.LANGUAGES:
            raw = None
            h = (have or {}).get(f)
            if isinstance(h, dict): raw = h.get(lang) or h.get("USen")
            elif h is not None: raw = h
            if raw is None: raw = _archive(game, lang).get(f)
            if raw is None: continue
            if lang in ENGLISH:
                m = msbt.read(raw)
                for lab, text in labs.items():
                    if lab in m.messages: m.messages[lab] = msbt.from_markup(text)
                raw = msbt.write(m)
            per[lang] = raw
        if per: out[f] = per
    return out


# ---------------------------------------------------------------------------------------------------------------- who, where and when
# A design decision, 2026-11-15: each line shows who says it, where and when. WHO is the file's name (`who`). WHERE: the areas the game places
# that character in (every layout read once: `placed`). WHEN: the way through its conversation that leads to the line: which part, which flags must be set or
# not, which answer was picked (`context`, from the tree `speaker` reads).
def placed(game):
    """{actor type: [(area, set)]} for every type the game places, read from all the layouts once (kept in cache/placed.json: the game's files do not change)"""
    import json
    import os
    key = ("placed", game.romfs)
    if key in _cache: return _cache[key]
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "placed.json")
    try:
        with open(path, encoding="utf-8") as f: _cache[key] = json.load(f)
        return _cache[key]
    except (OSError, ValueError):
        pass
    from . import byml, level
    out = {}
    for a in level.areas(game):
        for s in a["sets"]:
            seen = set()
            for rel in s["files"]:
                for x in byml.read(game.read(rel)[0])[1].get("Actors", []): seen.add(str(x["Gyaml"]))
            for t in seen: out.setdefault(t, []).append([a["name"], s["name"]])
    _cache[key] = out
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f: json.dump(out, f)
    except OSError:
        pass
    return out


def where(game, file):
    """the places a file's speaker stands in, as plain words: ["Kokiri Forest (child)", ...]; [] for a file that is not a placed character's"""
    from . import level
    stem = file.rsplit("/", 1)[-1][:-len(".msbt")] if file.endswith(".msbt") else file
    names = level.text_names(game)
    out = []
    for area, s in placed(game).get(stem, []):
        age = " (adult)" if "_Adult" in s else " (child)" if "_Child" in s else ""
        later = ", later" if s.endswith("_Alternative") else ""
        n = re.sub(r"([a-z])([A-Z])", lambda m: m.group(1) + " " + m.group(2), level.friendly(area, names)[0]) + (age[:-1] + later + ")" if age else (" (later)" if later else ""))
        if n not in out: out.append(n)
    return out


def _flag_words(n):
    return str(n or "").replace("_", " ")


def context(game, file):
    """{"file", "who", "where": [...], "when": {label: [crumb, ...]}}: for each line of the file's conversation, the way that leads to it"""
    key = ("context", game.romfs, file)
    if key in _cache: return _cache[key]
    sp = speaker(game, file)
    out = {"file": file, "who": who(game, file), "where": where(game, file), "when": {}}
    if sp is None: return out

    def walk(steps, trail):
        for st in steps or []:
            if "say" in st and st.get("at") and st.get("file") == file: out["when"].setdefault(st["at"], list(trail))
            for o in st.get("choice") or []:
                if o.get("at"): out["when"].setdefault(o["at"], list(trail) + ["an answer to the question"])
                ans = " ".join(re.sub(r"\{[^}]*\}", "", str(o.get("label") or "")).split())
                walk(o.get("then"), trail + ['after answering "%s"' % ans[:40]] if ans else trail)
            if "if" in st:
                flag = (st.get("params") or {}).get("GameDataName")
                for c in st.get("cases") or []:
                    v = c.get("value")
                    if flag: crumb = "%s %s" % (_flag_words(flag), {True: "is set", False: "is not set"}.get(flag_set(st.get("if"), v), "= %s" % v))
                    else: crumb = None      # (a check that is not a saved flag: a random pick, a distance: not a "when" the user can read)
                    walk(c.get("then"), trail + [crumb] if crumb else trail)
            elif st.get("cases"):
                for c in st["cases"]: walk(c.get("then"), trail)
            for t in st.get("together") or []: walk(t, trail)

    for t in sp["talks"]:
        if t.get("starts"): first = "When Link talks to them" + (", once %s is set" % _flag_words(t["when"]) if t.get("when") else "")
        else: first = "In the part \"%s\"" % t["entry"].replace("_", " ")
        walk(t["steps"], [first])
    _cache[key] = out
    return out

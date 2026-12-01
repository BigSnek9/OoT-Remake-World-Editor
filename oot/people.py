"""People: the Toolbox's tiles for characters who stand and talk (a design decision, 2026-11-14: characters
without their own scripts, standing alone, e.g. Sheik; they stand, and when Link talks to them they say what the user
wrote).

The character builder was already there and seen working in the game with a Kokiri (oot/npc.py, tasks/STATUS_D.md D4):
a character is a COPY of a game character under its own type name, with its own schedule (stand at its spot, play one
idle animation) and its own talk (the lines the mod gives it). None of the base's scripts come along: its quest
schedule, its level logic and its talk events stay with the game's own character. What was missing after the v1.0
screen was a way to place one: this module gives the kit one tile per character the builder can copy.

`decorate(kit, game, cat)` (GET /api/kit, last in the chain) adds:
  kit.tabs      the "people" tab, after the others
  kit.pieces    one piece per `npc.cast()` type that has a model:
      id         "npc_<type without Npc_, lower case>"
      type       the game character it copies (the look, the animations, the voice)
      name       the game's own name for it where it has one ("Sheik"), else its people and number ("Hylian 31");
                 "(child)" / "(adult)" when the game has both
      character  {} : the mark the editor places it by. Placing one adds an entry to doc.characters (not a layout
                 change): {id, name, base: type, set, translate, rotate, talk: [{say}]}
      size, bounds  the model's own box (RSDB ActorInfo), as every piece
      proven     "game" for a child Kokiri (the only look the game has been seen to load), else "files"
The editor does not look these up by type: one of the game's own characters standing in an area is not a kit piece.
"""
import re

TAB = {"id": "people", "label": "People", "hint": "Characters who stand in place and say written lines."}
HINT = "A character who stands in place and says written lines."
SECTION = "Puzzles & journey"   # (one of the kit's own sections, oot/sections.py; the Toolbox shows them by `tab`)
PEOPLES = {"Hylia": "Hylian"}
SEEN_LOOK = re.compile(r"^Npc_Kokiri_.*_Child$")   # (STATUS_D D4: a Kokiri child was loaded, stood and talked)
AGES = ("child", "adult")


def _words(s):
    return re.sub(r"([A-Z]+)([A-Z][a-z])", r"\g<1> \g<2>", re.sub(r"([a-z])([A-Z])", r"\g<1> \g<2>", s))


def split(t):
    """(the type's name parts without its age, its age or None): Npc_Zora_KingZora_adult -> (("Zora", "KingZora"), "adult");
    the age is a part of its own anywhere in the name, in either case (Npc_Zora_Ruto_Child_002)"""
    parts = t[len("Npc_"):].split("_")
    age = next((p.lower() for p in parts if p.lower() in AGES), None)
    return tuple(p for p in parts if p.lower() not in AGES), age


def plain_name(t, name, ages):
    """the tile's name: the game's own, else the people and number in the type's name; the age when the game has this
    character at more than one (`ages`: the ages of every type with the same name parts)"""
    key, age = split(t)
    if not name:
        name = " ".join(str(int(p)) if p.isdigit() else PEOPLES.get(p, _words(p)) for p in key)
    return f"{name} ({age})" if age and len(ages) > 1 else name


def pieces(game, cat):
    """the People pieces: named ones first by name, then the rest in the game's own order"""
    from . import build, npc, where
    cast = npc.cast(game)
    idx = build.Builder(game).index   # (where the game places each character: the same where-from fields as every piece)
    ages = {}
    for c in cast:
        key, age = split(c["type"])
        ages.setdefault(key, set()).add(age)
    out, used = [], {}
    for c in cast:
        t = c["type"]
        if t not in cat.model or t not in cat.bounds: continue   # (nothing to show, nothing to size)
        lo, hi = cat.bounds[t]
        size = [round(hi[i] - lo[i], 3) for i in range(3)]
        if min(size) <= 0: continue
        name = plain_name(t, c.get("name"), ages[split(t)[0]])
        used[name] = used.get(name, 0) + 1
        if used[name] > 1: name = f"{name} {used[name]}"   # (the game names two looks alike: Dampé, Dampé 2)
        out.append({"id": "npc_" + t[len("Npc_"):].lower(), "type": t, "name": name, "hint": HINT, "internalName": t,
                    "category": "People", "section": SECTION, "tab": TAB["id"], "tags": ["person", "npc", "talk"],
                    "dynamic": {}, "size": size, "bounds": [[round(v, 3) for v in lo], [round(v, 3) for v in hi]],
                    "pivot": "bottom", "grid": 0.25, "turn": 45, "solid": "yes",
                    "proven": "game" if SEEN_LOOK.match(t) else "files", "tier": "core", "tierWhy": "a character who stands and talks", "kept": False,
                    "character": {}, "named": bool(c.get("name")), **where.where(idx, t)})
    out.sort(key=lambda p: (not p["named"], p["name"].lower() if p["named"] else p["type"]))
    return out


def decorate(kit, game, cat):
    """the kit with the People tab and its pieces (a copy); the kit as it is when the character builder is not there"""
    try:
        extra = pieces(game, cat)
    except Exception:   # (no oot.npc, or a game file it reads is missing: the rest of the Toolbox still loads)
        return kit
    if not extra: return kit
    have = {p.get("id") for p in kit.get("pieces", [])}
    return dict(kit, pieces=list(kit.get("pieces", [])) + [p for p in extra if p["id"] not in have],
                tabs=list(kit.get("tabs", [])) + [dict(TAB)])

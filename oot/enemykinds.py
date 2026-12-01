r"""Every creature kind in the game, and how the Toolbox offers it (a design decision, 2026-11-16). Files only.
Run once from map_editor with -X utf8 -I:   python oot\enemykinds.py      (writes kit/enemy_kinds.json, adds the missing pieces to kit/kit.json)

WHY SOME WERE MISSING: the kit's enemies came from hand-made lists (oot/enemykit.py PIECES, MAKER 23 and 35). A kind nobody wrote down never got a tile: the
Shadow Temple and Ice Cavern Flying Pots, the Spirit Temple Trap Door, the blue and red tentacles, two of the four Poe sisters, the Stage Scrub elder, and every
creature the game makes at run time instead of placing (Stalchild, Leever, Gohma Larva ...).

THE RULE (`scan`), for every `Enemy_*` actor in the actor database (RSDB ActorInfo) that has a model:
  It is a CREATURE when the game places it in an area (not the monster museum, DreamWorld, whose `_Dictionary` statues are display models), or when it has an
  entry in the monster book (a `<kind>_Dictionary` actor: the game lists it as a monster you meet).
  A creature is OFFERED by one of:
    piece      a kit piece of that type
    option     an answer of a kit piece's option (oot/options.py: the Lens one, the stick-dropping Deku Baba ...)
    comes back the game's `_AlwaysRespawn` copy: the "When Link comes back" setting of every enemy (options.RESPAWN_ACTORS)
    twin       the same name entry (ActorInfo `ActorName`) and the same look (model and colour frame, oot/variant.py) as an offered kind: only its numbers differ
               (the four Gerudo Fortress thieves, the Ganon's Castle finale ReDeads)
    book entry never placed, and placed offered kinds share its name entry and its model (only their colours differ): the monster book's entry for them
               (`Enemy_FlyingPot`: the game places only its temple pots)
  or is LEFT OUT, with the reason:
    leaf       `<scrub>_Leaf`: the leaf a scrub hides in, part of the scrub (the build adds it to Business and Mad Scrubs, oot/scrubs.py)
    boss part  its type starts with a boss's type (`<boss>_LeftHand`), its name entry is a boss, or its monster-book statue stands on a boss pedestal
               (`Land_Dream_BossPedestal*`): made by the boss in its fight
    dummy      `*_Haribote`: the game's own word for a dummy figure (the castle's fall), no name entry of its own
    performer  `Enemy_GhostPicturePerformer_*`: the Forest Temple paintings' actors
  Everything else is MISSING, and `make` gives it a piece the way oot/enemykit.py does (kitgen.piece: size and box measured from the game's model).
  A creature the game never places gets a note that says so: the game makes it at run time, so placed alone it is not proven.

THE PIECE of a missing kind: its FAMILY is the kit piece with the same name entry, else the one whose type shares the longest start with it (at least
`Enemy_<Name>`, e.g. Enemy_FlyingPot_SpiritTemple for Enemy_FlyingPot_ShadowTemple). Its name is the game's own (the text files) when no kit piece has that
name and it has no family of the same model, else the family's name and the type's ending in plain words ("Flying Pot (Shadow Temple)", "Big Leever");
its hint, section and needs (wall, water, sand) are the family's. The Toolbox's enemy group follows the family too (oot/toolbox.py group_of).
"""
import json
import math
import os
import re
import sys

if __name__ == "__main__" and __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "oot"
from . import byml, level

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE = os.path.join(HERE, "kit", "enemy_kinds.json")
MUSEUM = "DreamWorld"
BOOK = "_Dictionary"
BOSS_PEDESTAL = "Land_Dream_BossPedestal"
DUMMY, PERFORMER, LEAF = "_Haribote", "Enemy_GhostPicturePerformer_", "_Leaf"
SIZE_WORDS = {"Big": "Big", "Little": "Little"}      # (an ending that is a size goes before the name: "Big Leever", not "Leever (Big)")
# Plain hints for the kinds the rule found missing on 2026-11-16 (a kind the rule finds later without one takes its family's hint)
HINTS = {
    "Enemy_FlyingPot_ShadowTemple": "A Shadow Temple pot that flies at Link when he comes near.",
    "Enemy_FlyingPot_IceCavern": "An Ice Cavern pot that flies at Link when he comes near.",
    "Enemy_TrickyDoor_SpiritTemple": "A Spirit Temple door that is really a monster.",
    "Enemy_Tentacle_Blue": "A blue tentacle that grabs from the walls.",
    "Enemy_Tentacle_Red": "A red tentacle that grabs from the walls.",
    "Enemy_Poe_Beth": "The blue Poe sister of the Forest Temple.",
    "Enemy_Poe_Joelle": "The red Poe sister of the Forest Temple.",
    "Enemy_Scrub_ForestStage_Elder": "The old scrub of the forest stage.",
    "Enemy_Stalchild": "A small skeleton that rises from the ground at night.",
    "Enemy_Stalchild_Big": "A big skeleton that rises from the ground at night.",
    "Enemy_Leever_Big": "A big cactus that burrows through the sand.",
    "Enemy_Guay_Boss": "A differently coloured crow that appears with a flock.",
    "Enemy_Floormaster_Little": "A small hand left when a Floormaster splits.",
    "Enemy_Gohma_Larva": "A baby spider that hatches from a Gohma egg.",
}
# Where a kind does not need its family's spot (the family's `needs` are taken otherwise)
NEEDS = {"Enemy_Gohma_Larva": []}      # (the larva walks the floor; its egg is what hangs on a wall)
NOT_PLACED = "The game never places it in an area: it makes it while you play (a spawner, an egg, a split). Placed on its own, it has not been tried in the game yet."


def _parts(t): return str(t).split("_")


def _shared(a, b):
    """how many `_` parts the two types share from the start"""
    n = 0
    for x, y in zip(_parts(a), _parts(b)):
        if x != y: break
        n += 1
    return n


def _words(s):
    """a type's ending in plain words: ShadowTemple -> Shadow Temple, 02 -> 02"""
    return " ".join(re.sub(r"([a-z])([A-Z])", r"\1 \2", x) for x in s.split("_") if x)


def look_of(game, t):
    """(model project, model, colour frames) of a kind: two kinds with the same look are drawn the same (oot/variant.py); None when unreadable"""
    from . import variant
    try: mi = variant.model_info(game, t) or {}
    except Exception: return None
    if not mi.get("ModelProjectName"): return None
    frames = tuple(sorted((str(a.get("Fmab", "")), float(a.get("Frame", 0.0))) for a in (mi.get("ModelVariationAnims") or []) if isinstance(a, dict)))
    return (mi["ModelProjectName"], mi.get("FmdbName", ""), frames)


def _layouts(game):
    """{type: {area: placements}} of every Enemy_ actor in every layout, and [(dictionary type, nearest pedestal type)] of the monster museum"""
    where, statues = {}, []
    for a in level.areas(game):
        for s in a["sets"]:
            acts = []
            for rel in s["files"]:
                acts += byml.read(game.read(rel)[0])[1].get("Actors", [])
            peds = [x for x in acts if "Pedestal" in str(x["Gyaml"])] if a["name"] == MUSEUM else []
            for x in acts:
                t = str(x["Gyaml"])
                if not t.startswith("Enemy_"): continue
                w = where.setdefault(t, {})
                w[a["name"]] = w.get(a["name"], 0) + 1
                if peds and BOOK in t:
                    p = [float(v) for v in x.get("Translate", [0, 0, 0])]
                    near = min(peds, key=lambda y: math.dist(p, [float(v) for v in y.get("Translate", [0, 0, 0])]))
                    statues.append((t, str(near["Gyaml"])))
    return where, statues


def scan(game, kit_pieces):
    """{kind: {"placed", "areas": {area: n}, "book", "how", "by"?, "why"?}} for every creature kind (module doc). `how`: piece | option | comes back | twin
    (offered: `by` is the piece id) | leaf | boss part | dummy | performer (left out: `why`) | missing"""
    from . import options
    cat = level.catalog(game)
    _, rows, _ = byml.read(game.read("RSDB/ActorInfo.Product.111.rstbl.byml.zs")[0])
    info = {str(r["__RowId"]): r for r in rows}
    where, statues = _layouts(game)
    piece_of = {}
    for p in kit_pieces: piece_of.setdefault(p["type"], p["id"])
    bosses = {p["type"] for p in kit_pieces if p.get("kind") in ("boss", "miniboss")}
    on_boss = {t[: t.index(BOOK)] for t, ped in statues if ped.startswith(BOSS_PEDESTAL)}
    name_of = lambda t: str((info.get(t) or {}).get("ActorName") or t)
    looks = {}
    look = lambda t: looks[t] if t in looks else looks.setdefault(t, look_of(game, t))
    kinds = sorted(t for t in info if t.startswith("Enemy_") and BOOK not in t and t in cat.model)
    out = {}
    for t in kinds:
        areas = {a: n for a, n in where.get(t, {}).items() if a != MUSEUM}
        book = (t + BOOK) in info
        if not areas and not book: continue      # (not a creature: a manager, a lock-on helper, a shot, a template)
        row = {"placed": sum(areas.values()), "areas": dict(sorted(areas.items())), "book": book}
        out[t] = row
        g = options.INDEX.get(t)
        back = next((b for b, r in options.RESPAWN_ACTORS.items() if r == t and b in piece_of), None)
        if t in piece_of: row.update(how="piece", by=piece_of[t])
        elif g and g["piece"] in piece_of: row.update(how="option", by=piece_of[g["piece"]])
        elif back: row.update(how="comes back", by=piece_of[back])
    # (twins after: an offered kind is any of the above)
    offered = {t: r["by"] for t, r in out.items() if "by" in r}
    for t, row in out.items():
        if "how" in row: continue
        twin = next((o for o in sorted(offered) if name_of(o) == name_of(t) and look(t) is not None and look(o) == look(t)), None)
        boss = next((b for b in sorted(bosses) if t.startswith(b + "_") or (name_of(t) == b != t)), None)
        same = [o for o in sorted(offered) if name_of(o) == name_of(t) and look(t) and look(o) and look(o)[:2] == look(t)[:2] and out[o]["placed"]]
        if twin: row.update(how="twin", by=offered[twin], why=f"Looks the same as {twin} and shares its name: only its numbers differ.")
        elif same and not row["placed"]: row.update(how="book entry", by=offered[same[0]], why=f"The monster book's entry for {', '.join(same)}: the game places only those.")
        elif t.endswith(LEAF) and t[: -len(LEAF)] in out: row.update(how="leaf", why=f"The leaf {t[: -len(LEAF)]} hides in: part of that scrub.")
        elif boss or t in on_boss: row.update(how="boss part", why=f"Part of {boss or 'a boss'}: the boss makes it in its fight.")
        elif DUMMY in t and name_of(t) == t: row.update(how="dummy", why="A dummy figure (the game's word: Haribote), with no name of its own.")
        elif t.startswith(PERFORMER): row.update(how="performer", why="An actor of the Forest Temple's paintings, not a creature.")
        else: row["how"] = "missing"
    return out


def family(t, kit_pieces, name_of=None):
    """the kit piece a new kind belongs with (module doc), or None"""
    if name_of:
        p = next((p for p in kit_pieces if p["type"] == name_of(t) and p["type"] != t), None)
        if p: return p
    best = max(((p, _shared(t, p["type"])) for p in kit_pieces if str(p.get("type", "")).startswith("Enemy_") and p["type"] != t),
               key=lambda x: x[1], default=(None, 0))
    return best[0] if best[1] >= 2 else None


def name_for(t, fam, names, kit_names, same_model):
    """the piece's name (module doc)"""
    own = names.get(t) if isinstance(names, dict) else None
    if own and own not in kit_names and not same_model: return own
    if fam:
        end = t[len(fam["type"]):] if t.startswith(fam["type"]) else "_".join(_parts(t)[_shared(t, fam["type"]):])
        end = end.strip("_")
        if end in SIZE_WORDS: return f"{SIZE_WORDS[end]} {fam['name']}"
        if end: return f"{fam['name']} ({_words(end)})"
    return own or level.tidy(t)


def make(game, table, kit_pieces):
    """-> (new pieces for the table's missing kinds, [(type, why not)])"""
    from . import build, kitgen
    cat = level.catalog(game)
    idx = build.Builder(game).index
    _, rows, _ = byml.read(game.read("RSDB/ActorInfo.Product.111.rstbl.byml.zs")[0])
    info = {str(r["__RowId"]): r for r in rows}
    name_of = lambda t: str((info.get(t) or {}).get("ActorName") or t)
    names = level.text_names(game)
    have = list(kit_pieces)
    out, skipped = [], []
    # (bases before their endings: Enemy_Stalchild names Enemy_Stalchild_Big's family)
    for t in sorted((t for t, r in table.items() if r["how"] == "missing"), key=lambda t: (len(_parts(t)), t)):
        fam = family(t, have, name_of)
        same_model = bool(fam) and (look_of(game, t) or ("",))[0] == (look_of(game, fam["type"]) or ("-",))[0]
        name = name_for(t, fam, names, {p.get("name") for p in have}, same_model)
        pid = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", t[len("Enemy_"):]).lower()
        while pid in {p["id"] for p in have}: pid += "_kind"      # (an id the kit already uses for another type)
        section = (fam or {}).get("section", "Enemies")
        hint = HINTS.get(t) or (fam or {}).get("hint") or "An enemy from the game."
        try:
            p = kitgen.piece(game, cat, idx, t, pid, name, "Enemies", hint=hint)
        except ValueError as e:
            skipped.append((t, str(e)))
            continue
        p["section"] = section
        p["internalName"] = name
        p["offers"] = {"contents": {"keys": ["Drop__DropActor", "Drop__DropTable"], "proven": "files", "label": "Drops"}}
        needs = NEEDS[t] if t in NEEDS else (fam or {}).get("needs") or []
        if needs: p["needs"] = list(needs)
        if "DungeonBoss" in t: p["kind"] = "boss"
        elif "MiddleBoss" in t: p["kind"] = "miniboss"
        if not table[t]["placed"]: p["note"], p["notPlaced"] = NOT_PLACED, True      # (no game placement to copy: the build writes the basic fields)
        p["foundBy"] = "enemykinds"      # (added by this rule, 2026-11-16: tasks/RESEARCH.md "Missing enemies")
        out.append(p)
        have.append(p)
    return out, skipped


def load():
    """the table kit/enemy_kinds.json ({} when not written yet)"""
    try:
        with open(TABLE, encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError): return {}


def summary(table, kit_pieces):
    """{kind: {"how", "by"?, "placed"}} for GET /api/kit (`enemyKinds`): what the Toolbox offers for each creature kind (a kind with a kit piece of its
    own reads "piece" whatever the table says)"""
    have = {p["type"]: p["id"] for p in kit_pieces}
    out = {}
    for t, r in table.items():
        row = {"how": r["how"], "placed": r.get("placed", 0)}
        if r.get("by"): row["by"] = r["by"]
        if t in have: row.update(how="piece", by=have[t])
        out[t] = row
    return out


def main():
    from . import kit, kitgen
    from .files import Game
    game = Game()
    pieces = kit.load()["pieces"]
    table = scan(game, pieces)
    new, skipped = make(game, table, pieces)
    for p in new: table[p["type"]].update(how="piece", by=p["id"], added="2026-11-16" if p["type"] in HINTS else "by the rule")
    with open(TABLE, "w", encoding="utf-8", newline="\n") as f: json.dump(table, f, indent=1, ensure_ascii=False)
    for t, r in table.items():
        if r["how"] not in ("piece", "option"): print(f"{r['how']:>10}  {t}  {r.get('by', '')}")
    print("adding", [(p["id"], p["name"]) for p in new], "skipped", skipped)
    print("added", kitgen.add_to_kit(new))


if __name__ == "__main__":
    if "--dry" in sys.argv:
        from . import kit
        from .files import Game
        g = Game()
        ps = kit.load()["pieces"]
        tb = scan(g, ps)
        for t, r in tb.items(): print(f"{r['how']:>10}  {t}  {r.get('by', '')}  {r['placed']}  {r.get('why', '')}")
        new, sk = make(g, tb, ps)
        for p in new: print("NEW", p["id"], "|", p["name"], "|", p["section"], p.get("needs"), "|", p["hint"], "|", p["note"])
        print("skipped", sk)
    else:
        main()

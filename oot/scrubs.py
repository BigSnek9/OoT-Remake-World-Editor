"""A scrub comes with its leaf (a design decision, 2026-11-15).

WHAT THE GAME DOES, read from every layout (`scan`, kept in kit/scrubs.json): a scrub is never placed alone. Each of the 51 Business Scrubs, and each Deku and
Mad Scrub, stands on a second piece, its leaf (`<scrub>_Leaf`: what it hides under), at the same place and turn. The leaf has a link `Reference` to the scrub,
and one logic group of the layout names both: for the plain ones the group's module is the game's own small "set" (`Enemy_Scrub_Business_Set_01_d7f2`), with
one slot for the scrub and one for the leaf. The level editor's tile placed the scrub alone, with the editor's generic enemy controller: not what the game does.

THE RULE (`pair_the_rest`, called by the build after the wires and before oot/brain.py's controller): every scrub the level adds that no group holds yet gets
its leaf (same place, same turn, the link) and the game's own set group. Nothing is typed in per kind: the leaf's type, the module and the two slot names are
the ones the game uses most for that kind (`scan`). A scrub a wire already put in a group keeps that group; it still gets its leaf, and the build says that
a wired scrub is not what the game does.

Not seen in the game."""
import collections
import copy
import hashlib
import json
import os

from . import byml
from .build import W, hexh

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE = os.path.join(HERE, "kit", "scrubs.json")
SELLS = ("ScrubBusiness_ShopItemActorName0", "ScrubBusiness_ShopItemActorName1", "ScrubBusiness_ShopItemActorName2")      # (a Business Scrub's three goods)
_table = None


def scan(game):
    """{scrub type: {"leaf", "module", "scrub_id", "leaf_id", "placed": how many the game places, "plain": how many of them in exactly this group,
    "goods": [{"actor", "name", "n"}] what the game's scrubs of this kind sell (their `ScrubBusiness_ShopItemActorName0..2`), most used first,
    "talks": [{"event", "n", "sells": [[actor, ...], ...]}] the talks they have (`TalkEventName`) and what the scrubs with each talk sell}} from the
    game's layouts: a group whose only pieces are a scrub and the leaf linked to it (a nested set is counted as that set)"""
    import glob
    from . import level
    seen = {}
    goods, talks = {}, {}
    for p in sorted(glob.glob(os.path.join(game.romfs, "Banc", "**", "*.zs"), recursive=True)):
        rel = os.path.relpath(p, game.romfs).replace(os.sep, "/")
        try: root = byml.read(game.read(rel)[0])[1]
        except Exception: continue
        if not isinstance(root, dict): continue
        acts = {int(a["Hash"]): a for a in root.get("Actors") or [] if "Hash" in a}
        leaf_of = {}      # scrub hash -> its leaf (the piece named <scrub type>_Leaf that links to it)
        for a in acts.values():
            for l in a.get("Links") or []:
                d = acts.get(int(l.get("Dst", 0)))
                if d is not None and str(a["Gyaml"]) == str(d["Gyaml"]) + "_Leaf": leaf_of[int(d["Hash"])] = a
        for h in leaf_of:
            t = str(acts[h]["Gyaml"])
            seen.setdefault(t, {"placed": 0, "groups": collections.Counter()})["placed"] += 1
            d = acts[h].get("Dynamic") or {}
            sold = [str(d[k]) for k in SELLS if d.get(k) not in (None, "", "None")]
            for x in sold: goods.setdefault(t, collections.Counter())[x] += 1
            if d.get("TalkEventName"): talks.setdefault(t, {}).setdefault(str(d["TalkEventName"]), collections.Counter())[tuple(sold)] += 1
        for g in root.get("AiGroups") or []:
            refs = g.get("References") or []
            nested = [r for r in refs if r.get("Logic")]
            mine = [r for r in refs if not r.get("Logic") and int(r.get("Reference", 0)) in acts]
            if len(mine) != 2 or len(nested) > 1: continue
            s = next((r for r in mine if int(r["Reference"]) in leaf_of), None)
            if s is None: continue
            leaf = leaf_of[int(s["Reference"])]
            l = next((r for r in mine if int(r["Reference"]) == int(leaf["Hash"])), None)
            if l is None: continue
            module = str(nested[0]["Logic"]) if nested else str(g.get("Logic"))
            seen[str(acts[int(s["Reference"])]["Gyaml"])]["groups"][(str(leaf["Gyaml"]), module, str(s["Id"]), str(l["Id"]))] += 1
    out = {}
    names = level.text_names(game)
    for t, r in sorted(seen.items()):
        if not r["groups"]: continue
        (leaf, module, sid, lid), n = r["groups"].most_common(1)[0]
        out[t] = {"leaf": leaf, "module": module, "scrub_id": sid, "leaf_id": lid, "placed": r["placed"], "plain": n}
        if t in goods:
            out[t]["goods"] = [{"actor": a, "name": level.friendly(a, names)[0], "n": c} for a, c in sorted(goods[t].items(), key=lambda x: (-x[1], x[0]))]
        if t in talks:
            out[t]["talks"] = [{"event": e, "n": sum(c.values()), "sells": [list(k) for k, _ in c.most_common()]} for e, c in sorted(talks[t].items(), key=lambda x: (-sum(x[1].values()), x[0]))]
    return out


def load(game=None, refresh=False):
    """the table (kit/scrubs.json; written from the game the first time, or when `refresh`)"""
    global _table
    if _table is not None and not refresh: return _table
    if not refresh:
        try:
            with open(TABLE, encoding="utf-8") as f: _table = json.load(f)
            return _table
        except (OSError, ValueError):
            pass
    if game is None:
        from .files import Game
        game = Game()
    _table = scan(game)
    try:
        with open(TABLE, "w", encoding="utf-8", newline="\n") as f: json.dump(_table, f, indent=1, sort_keys=True)
    except OSError:
        pass
    return _table


def kind_of(t, table):
    """the scrub kind a placed type is (a variant copy of a scrub is still that scrub), or None"""
    if t in table: return t
    from . import enemyset
    base = enemyset.base_of(t)
    return base if base in table else None


def pair_the_rest(b, lay, touched, made, warn):
    """after the wires: every scrub the document added gets its leaf, and the game's own set group when no group holds it yet. (log lines)"""
    from .logic_general import _in_group, _to_static
    table = load(b.game)
    out = []
    if not table or "Static" not in lay.root: return out
    for h, what in list(touched.items()):
        if what != "add": continue
        w, scrub = lay.find(h)
        if scrub is None: continue
        kind = kind_of(str(scrub["Gyaml"]), table)
        if kind is None: continue
        row = table[kind]
        if any(str(a["Gyaml"]) == row["leaf"] and any(int(l.get("Dst", 0)) == h for l in a.get("Links") or []) for _, a in lay.actors()): continue      # (it has one)
        # a scrub placed with no answer given sells and says what its options start at (the tile's own settings are empty: oot/options.py, the Deku merchant)
        from . import options
        g = options.group_of(kind)
        if g is not None and any(x.get("dyn") for o in g["options"] for x in o["values"]):
            d = scrub.get("Dynamic") or {}
            if not any(k in d for o in g["options"] for x in o["values"] for k in (x.get("dyn") or {})):
                from .build import to_byml
                on = options.resolve(g, {})[1]
                if on:
                    d = scrub.setdefault("Dynamic", {})
                    for k, v in on.items(): d[k] = to_byml(v, d.get(k))
        cid = f"scrub/{hexh(h)}"
        lh = b.fresh_hash(lay, f"{cid}#leaf", made)
        made[f"{cid}#leaf"] = lh
        tmpl = b.index.first[row["leaf"]][2] if row["leaf"] in b.index.first else None
        leaf = copy.deepcopy(tmpl) if tmpl is not None else {"Gyaml": row["leaf"]}
        for k in ("Hash", "SRTHash", "Name", "Links", "Rails", "Presence", "Dynamic", "Translate", "Rotate", "Scale"): leaf.pop(k, None)
        leaf["Gyaml"] = row["leaf"]
        leaf["Hash"] = byml.U64(lh)
        leaf["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(lh.to_bytes(8, "little"), digest_size=4).digest(), "little"))
        leaf["Phive"] = {"Placement": {"ID": byml.U64(lh)}}
        leaf["Translate"] = [float(v) for v in scrub["Translate"]]
        if scrub.get("Rotate"): leaf["Rotate"] = [float(v) for v in scrub["Rotate"]]
        room = (scrub.get("Dynamic") or {}).get("DefaultDungeonRoomIndex")
        if room is not None: leaf["Dynamic"] = {"DefaultDungeonRoomIndex": room}      # (the game's leaves in a dungeon carry their scrub's room)
        leaf["Links"] = [{"Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(lh), "Dst": byml.U64(h)}]
        lay.root["Static"].setdefault("Actors", []).append(leaf)
        touched[lh] = "add"
        if _in_group(lay, h):
            warn.append(W("info", "scrub-wired", "this scrub is set off by a wire, so it is run by the editor's own controller and not by the game's scrub set: "
                          "its leaf is placed, but whether it hides under it and pops up has not been seen", set=lay.id, hash=h))
            out.append(f"{scrub['Gyaml']} {hexh(h)}: its leaf {hexh(lh)} (a wire's group holds the scrub: no set group)")
            continue
        _to_static(lay, [(h, w, scrub)], touched)
        group = b.fresh_hash(lay, f"{cid}#group", made)
        made[f"{cid}#group"] = group
        refs = [{"Id": row["scrub_id"], "Path": row["scrub_id"], "Reference": byml.U64(h)}, {"Id": row["leaf_id"], "Path": row["leaf_id"], "Reference": byml.U64(lh)}]
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": row["module"], "References": refs})
        out.append(f"{scrub['Gyaml']} {hexh(h)}: its leaf {hexh(lh)} and the game's own set ({row['module'].rsplit('/', 1)[-1]}, group {hexh(group)})")
    return out

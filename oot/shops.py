"""THE GAME'S SHOPS, as its files have them (a design decision, 2026-11-15: every shop found, what it sells changeable to anything
it can sell, and its prices; the shelves show the real item models). Files only: nothing here was seen in the game.

HOW A SHOP IS PUT TOGETHER (read from every layout):
  the keeper      an NPC of a shop kind (`Npc_Kokiri_001_Shop_Child`, `Npc_Hylia_018_Shop_Adult`, the Goron and Zora ones ...: 17 kinds). It links `ForSale` (and
                  `Reference`) to every item on its shelves, and `Reference` to their boards.
  a shelf item    its own placed piece, one kind per thing sold (`Shop_Heart`, `Shop_DekuNutBundle_01` ...). One setting, `ShopItemIndex`: its place in the shop's
                  menu. Its model is the item's; its price is in the KIND's own file (`GameParameter/PriceParam`: `BuyingPrice`), not on the placed piece.
  its board       the little sign under it: `Shop_Board_Bundle_NN` ("x NN", for a bundle) and / or `Shop_Board_SoldOut`. The item links (`Reference`) to it.
The age versions of a shop are separate keepers and separate shelves in the child and the adult layout.

`python -X utf8 -I -c "from oot import shops; from oot.files import Game; shops.write(Game())"` reads every layout once and writes `kit/shops.json`:
  {"goods":  [{"actor", "name", "price", "board" (the bundle board the game puts under this kind, or null), "placed"}]   every kind the game sells, by name
   "shops":  [{"area", "set", "keeper" (type), "hash", "name", "p", "items": [{"hash", "actor", "index"}]}]               every keeper with something for sale}
The game's files do not change, so the table is written once and read from the kit folder.

CHANGING WHAT A SHELF SELLS is a retype of the shelf piece to another kind (oot/options.py: the "Sells" list, one answer per kind), and the board under it follows
(`fix_boards`: the kind's own bundle board; none for a kind that has none). A price of the user's own is not built: it needs a copy of the kind with its own PriceParam."""
import collections
import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(HERE, "kit", "shops.json")
ITEM, BOARD, SOLD_OUT = "Shop_", "Shop_Board_Bundle_", "Shop_Board_SoldOut"
NAMES = {"Shop_Armor_Goron": "Goron Tunic", "Shop_Armor_Zora": "Zora Tunic", "Shop_BombchuBundle_03": "One Bombchu"}      # (the three the game's name table has no plain name for)
FOLK = {"Kokiri": "Kokiri", "Goron": "Goron", "Zora": "Zora"}      # (three shops share the game's name "Shop Owner": said with whose shop it is)
FOR_SALE = "ForSale"
# A PRICE OF THE USER'S OWN. The price is the KIND's (its file's BuyingPrice), so one shelf with another price is a copy of the kind under a
# new name with its own price file: `enemyset.variant_pack` key {"price": N}, the route an enemy with its own health takes (the tune change's `price`).
PRICE_MAX = 9999
PRICE_NOTE = "This shelf has a price of its own: it is a copy of the item with its own price file, built from the game's own files, not yet seen in the game."
_cache = None


def is_item(t):
    t = str(t)
    return t.startswith(ITEM) and not t.startswith("Shop_Board")


def is_board(t): return str(t).startswith(BOARD)


def load():
    global _cache
    if _cache is None:
        try:
            with open(FILE, encoding="utf-8") as f: _cache = json.load(f)
        except (OSError, ValueError): _cache = {"goods": [], "shops": []}
    return _cache


def goods():
    """{kind: its row} of everything the game sells"""
    return {g["actor"]: g for g in load()["goods"]}


def price_of(game, actor):
    """(BuyingPrice, SellingPrice) of a kind, from its own pack: the PriceParam its GameParameterTable names, through the table's parents (all inside the pack)"""
    from . import byml
    from .files import sarc_read
    arc = sarc_read(game.read(f"Pack/Actor/{actor}.pack.zs")[0])
    files = {n: d for n, d in arc.items() if n.endswith(".bgyml")}

    def read(work):      # "Work/X/Y.gyml" or "?X/Y.bgyml" -> the file in the pack
        rel = str(work).lstrip("?")
        if rel.startswith("Work/"): rel = rel[5:]
        if rel.endswith(".gyml"): rel = rel[:-5] + ".bgyml"
        return byml.read(files[rel])[1] if rel in files else None

    top = read(f"Actor/{actor}.engine__actor__ActorParam.bgyml")
    seen = 0
    while top is not None and seen < 8:      # (the actor's own table, else its parent actor's)
        seen += 1
        ref = (top.get("Components") or {}).get("GameParameterTableRef")
        table = read(ref) if ref else None
        steps = 0
        while table is not None and steps < 8:      # (the table's own price, else its parent table's)
            steps += 1
            pr = (table.get("Components") or {}).get("PriceParam")
            if pr:
                v = read(pr) or {}
                if "BuyingPrice" in v: return int(v["BuyingPrice"]), int(v.get("SellingPrice", 0))
            table = read(table["$parent"]) if table.get("$parent") else None
        top = read(top["$parent"]) if top.get("$parent") else None
    return None, None


# ---------------------------------------------------------------------------------------------------------------- the board under a shelf item
BOARD_UNDER = (0.0, -0.02, 0.0)      # (where a board goes when the shop has no other board to copy the place from: at the item's foot)


def fix_boards(b, lay, touched, made, warn):
    """after the options: every shelf item the document touched has the board its kind has in the game. A bundle's board is retyped ("x 5" -> "x 30"), taken away
    for a kind that has none (a heart, a shield), or added for a kind that has one where the shelf had none: at the same step from its item as the nearest other
    board of this shop stands from its own. (log lines)"""
    from . import byml
    from .build import hexh, parse_hash
    table = goods()
    out = []
    acts = {int(a["Hash"]): (w, a) for w, a in lay.actors()}
    for h in list(touched):
        if h not in acts or not is_item(acts[h][1]["Gyaml"]): continue
        w, item = acts[h]
        from . import enemyset
        row = table.get(enemyset.base_of(str(item["Gyaml"])) or str(item["Gyaml"]))      # (a shelf with its own price is a copy of its kind: the kind's board)
        if row is None: continue
        want = row.get("board")
        mine = [int(l["Dst"]) for l in item.get("Links", []) or [] if int(l.get("Dst", 0)) in acts and is_board(acts[int(l["Dst"])][1]["Gyaml"])]
        if mine and want:
            for bh in mine:
                if str(acts[bh][1]["Gyaml"]) != want:
                    out.append(f"{item['Gyaml']} {hexh(h)}: its board {hexh(bh)} is a {want} now (was {acts[bh][1]['Gyaml']})")
                    acts[bh][1]["Gyaml"] = want
                    touched.setdefault(bh, "set")
        elif mine and not want:
            for bh in mine:
                bw, board = acts[bh]
                lay.root[bw]["Actors"] = [x for x in lay.root[bw]["Actors"] if x is not board]
                for _, x in lay.actors():      # (the item's link and the keeper's)
                    if x.get("Links"): x["Links"] = [l for l in x["Links"] if int(l.get("Dst", 0)) != bh]
                touched[bh] = "delete"
                out.append(f"{item['Gyaml']} {hexh(h)}: its board {hexh(bh)} is gone (this kind has none)")
        elif want and not mine:
            pos = [float(v) for v in item["Translate"]]
            step, rot, best = BOARD_UNDER, [float(v) for v in (item.get("Rotate") or [0.0, 0.0, 0.0])], None
            for oh, (_, other) in acts.items():      # (the nearest other shelf item with a board: the same step, the same turn)
                if oh == h or not is_item(other["Gyaml"]): continue
                ob = next((acts[int(l["Dst"])][1] for l in other.get("Links", []) or [] if int(l.get("Dst", 0)) in acts and is_board(acts[int(l["Dst"])][1]["Gyaml"])), None)
                if ob is None: continue
                far = sum((float(other["Translate"][i]) - pos[i]) ** 2 for i in range(3))
                if best is None or far < best:
                    best = far
                    step = tuple(float(ob["Translate"][i]) - float(other["Translate"][i]) for i in range(3))
                    rot = [float(v) for v in (ob.get("Rotate") or [0.0, 0.0, 0.0])]
            key = f"shopboard{h:x}"
            b._one(lay, {"op": "add", "type": want, "translate": [round(pos[i] + step[i], 4) for i in range(3)], "rotate": rot, "file": w}, key, made, warn, touched)
            bh = parse_hash(made[key], made)
            item.setdefault("Links", []).append({"Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h), "Dst": byml.U64(bh)})
            for kh, (_, keeper) in acts.items():      # (the keeper links to its boards too)
                if any(l.get("Name") == FOR_SALE and int(l.get("Dst", 0)) == h for l in keeper.get("Links", []) or []):
                    keeper["Links"].append({"Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(kh), "Dst": byml.U64(bh)})
            out.append(f"{item['Gyaml']} {hexh(h)}: a {want} added under it ({hexh(bh)})")
    return out


def family(t):
    """a keeper's shop, whatever its version: `Npc_Kokiri_001_Shop_Child_ShortStock` -> `Npc_Kokiri_001_Shop`"""
    import re
    return re.sub(r"_(Adult|Child)(_ShortStock)?$", "", str(t))


def scan(game):
    from . import byml, level
    names = level.text_names(game)
    kinds = collections.Counter()
    boards = collections.defaultdict(collections.Counter)
    out = []
    for a in level.areas(game):
        for s in a["sets"]:
            acts = {}
            for rel in s["files"]:
                root = byml.read(game.read(rel)[0])[1]
                for x in root.get("Actors", []): acts[int(x["Hash"])] = x
            for h, x in acts.items():
                t = str(x["Gyaml"])
                if is_item(t):
                    kinds[t] += 1
                    mine = [str(acts[int(l["Dst"])]["Gyaml"]) for l in x.get("Links", []) or [] if int(l.get("Dst", 0)) in acts]
                    b = [m for m in mine if is_board(m)]
                    boards[t][b[0] if b else None] += 1
                sale = [int(l["Dst"]) for l in x.get("Links", []) or [] if l.get("Name") == FOR_SALE and int(l.get("Dst", 0)) in acts]
                if not sale: continue
                items = [{"hash": f"0x{d:016x}", "actor": str(acts[d]["Gyaml"]), "index": int((acts[d].get("Dynamic") or {}).get("ShopItemIndex", 0))} for d in sale]
                items.sort(key=lambda i: (i["index"], i["actor"]))
                out.append({"area": a["name"], "set": s["name"], "keeper": t, "hash": f"0x{h:016x}", "name": level.friendly(t, names)[0], "named": level.friendly(t, names)[1] == "game",
                            "age": "Adult" if "_Adult" in t else "Child" if "_Child" in t else "", "version": "short stock" if t.endswith("_ShortStock") else "",
                            "p": [round(float(v), 2) for v in x.get("Translate", [0, 0, 0])], "items": items})
    rows = []
    for t, n in kinds.items():
        price, sell = price_of(game, t)
        rows.append({"actor": t, "name": NAMES.get(t) or level.friendly(t, names)[0], "price": price, "sells": sell, "board": boards[t].most_common(1)[0][0], "placed": n})
    rows.sort(key=lambda r: (r["name"], r["actor"]))
    # a shop's name: the game's own name of any version of its keeper ("Bazaar Owner", "Potion Shopkeeper"); the three plain "Shop Owner"s say whose shop
    best = {}
    for s in out:
        if s["named"]: best.setdefault(family(s["keeper"]), s["name"])
    for s in out:
        n = best.get(family(s["keeper"])) or s["name"]
        folk = next((v for k, v in FOLK.items() if f"Npc_{k}_" in s["keeper"]), "")
        s["shop"] = f"{folk} {n}".strip() if n == "Shop Owner" else n
        s.pop("named")
    out.sort(key=lambda s: (s["area"], s["set"], s["keeper"]))
    return {"goods": rows, "shops": out}


def write(game):
    global _cache
    data = scan(game)
    with open(FILE, "w", encoding="utf-8", newline="\n") as f: json.dump(data, f, indent=1, sort_keys=True)
    _cache = data
    return data

r"""What the game's own data says: one index of every layout (types, settings keys, their values, placements,
arrival points) and the actor database, for the editor's settings, pickers and catalogue (tasks/README.md 2.2).

Built once in a background thread (about 15 s), kept on disk in map_editor\cache\index\ under a fingerprint of the
game files' sizes and times, so later starts load it in a second or two. Routes wait for it up to WAIT seconds, then
answer 503 "indexing" (try again) instead of blocking; nothing else in the server waits for it.

Kinds (what the files show): bool, int (int32), float (float32), string, u32, i64, u64, f64, vec3 (a list of three
numbers), list, dict, binary, null. `unsure`: a number whose meaning is not known (no picker for it).
Pickers, by key name (PICKERS): item, event, area, arrival, flag, room.
"""
import collections
import gzip
import hashlib
import json
import os
import re
import threading
import time

from . import byml, level

INDEX_VERSION = 3   # (2: labels with plain names; 3: the game's effects and model-less characters are no longer Logic, level.role 2026-11-23)
WAIT = 20   # (seconds a route waits for the index before answering 503)
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(HERE, "cache", "index")
RSDB = "RSDB/ActorInfo.Product.111.rstbl.byml.zs"
TEXT = "Mals/USen.Product.110.sarc.zs"
NAME_FILES = ("ActorMsg/Enemy.msbt", "ActorMsg/Npc.msbt", "ActorMsg/PouchContent.msbt")
TOP_SKIP = {"Gyaml", "Hash", "SRTHash", "Phive", "Translate", "Rotate", "Scale", "Dynamic", "Links"}
TOP_VALUES = 30   # (values kept per key and type, most used first)

# the hand-kept table: which settings get a picker (by key name; checked against the game's keys)
PICKERS = (
    ("item", re.compile(r"Drop__DropActor(_Substitute)?|Drop__CheckActor|DropViewActor|ScrubBusiness_ShopItemActorName\d")),
    ("area", re.compile(r"NextBancParamName(Child|Adult)?")),
    ("arrival", re.compile(r"NextStartPosName")),
    ("room", re.compile(r"DefaultDungeonRoomIndex|RoomID|RoomNum")),
    ("event", re.compile(r".*EventName(FromInstanceParam|Indoor)?|NomralEvent|OpenChainEvent|ShutterEvent|OpenChainShutterEvent")),
    ("flag", re.compile(r".*(GameData|Flag).*")),
)
ITEM_KEYS = PICKERS[0][1]


def picker(key, kind):
    for name, rx in PICKERS:   # (rooms are numbers; every other picker chooses a name)
        if rx.fullmatch(key) and kind == ("int" if name == "room" else "string"): return name
    return None


def kind(v):
    if isinstance(v, bool): return "bool"
    if isinstance(v, byml.U32): return "u32"
    if isinstance(v, byml.I64): return "i64"
    if isinstance(v, byml.U64): return "u64"
    if isinstance(v, int): return "int"
    if isinstance(v, byml.F64): return "f64"
    if isinstance(v, float): return "float"
    if isinstance(v, str): return "string"
    if isinstance(v, (bytes, bytearray)): return "binary"
    if isinstance(v, list):
        return "vec3" if len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v) else "list"
    if isinstance(v, dict): return "dict"
    return "null" if v is None else type(v).__name__


def canon(v):
    return json.dumps(level.jsonable(v), sort_keys=True, ensure_ascii=False)


def family(t):
    """a type without its variant ending: Obj_Pot_A_01 -> Obj_Pot, Land_Kokiri_Rock_A_07 -> Land_Kokiri_Rock"""
    f = re.sub(r"(_[A-Z])?_\d+$", "", t)
    return re.sub(r"_[A-Z]$", "", f) or t


def tidy(t):
    """a type ID made readable (oot.level.tidy)"""
    return level.tidy(t)


def fingerprint(game):
    h = hashlib.sha1(f"v{INDEX_VERSION}".encode())
    rels = [RSDB, TEXT]
    banc = game.path("Banc")
    for dp, _, fs in os.walk(banc):
        for f in fs:
            if f.endswith(level.SUFFIX): rels.append(os.path.relpath(os.path.join(dp, f), game.romfs).replace(os.sep, "/"))
    for rel in sorted(rels):
        try: st = os.stat(game.path(rel))
        except OSError: continue
        h.update(f"{rel}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()[:16]


def text_names(game):
    """{label without _Name: English name} from the game's actor text (enemies, characters, items)"""
    from . import msbt
    from .files import sarc_read
    out = {}
    try:
        arc = sarc_read(game.read(TEXT)[0])
    except OSError:
        return out
    for f in NAME_FILES:
        if f not in arc: continue
        m = msbt.read(arc[f])
        for k in m.messages:
            if k.endswith("_Name"):
                name = m.plain(k).strip()
                if name: out[k[:-5]] = name
    return out


def name_of(t, names):
    """(friendly name, where it came from: "game", "table" (oot.level.FAMILY_NAMES), "guess", "id"): oot.level.friendly"""
    return level.friendly(t, names)


def build_index(game):
    """the whole-game index as one JSON-able dict (see Knowledge)"""
    t0 = time.time()
    cat = level.Catalog(game)
    names = text_names(game)
    _, rows, _ = byml.read(game.read(RSDB)[0])
    rsdb = sorted({r["__RowId"] for r in rows})
    types = {}
    gkeys = {}
    arrivals = collections.defaultdict(list)
    for a in level.areas(game):
        for s in a["sets"]:
            sid = f"{a['name']}/{s['name']}"
            for rel in s["files"]:
                w = "Static" if rel.endswith("_Static" + level.SUFFIX) else "Dynamic"
                _, root, _ = byml.read(game.read(rel)[0])
                for act in root.get("Actors", []):
                    t = act["Gyaml"]
                    h = f"0x{int(act.get('Hash', 0)):016x}"
                    e = types.get(t)
                    if e is None:
                        e = types[t] = {"n": 0, "files": {"Static": 0, "Dynamic": 0}, "sets": collections.Counter(),
                                        "roles": collections.Counter(), "keys": {}, "dyn": collections.Counter(),
                                        "dynFirst": {}, "placements": []}
                    e["n"] += 1
                    e["files"][w] += 1
                    e["sets"][sid] += 1
                    e["roles"][level.role(act, cat)] += 1
                    e["placements"].append([a["name"], s["name"], h, level.label(act, names)])
                    dyn = act.get("Dynamic", {}) or {}
                    c = canon(dyn)
                    e["dyn"][c] += 1
                    e["dynFirst"].setdefault(c, [sid, h])
                    fields = [("Dynamic", k, v) for k, v in dyn.items()] + \
                             [("", k, v) for k, v in act.items() if k not in TOP_SKIP]
                    for where, k, v in fields:
                        kk = (where, k)
                        ks = e["keys"].get(kk)
                        if ks is None: ks = e["keys"][kk] = {"n": 0, "kinds": collections.Counter(), "values": collections.Counter()}
                        kd = kind(v)
                        ks["n"] += 1
                        ks["kinds"][kd] += 1
                        ks["values"][canon(v)] += 1
                        g = gkeys.get(kk)
                        if g is None: g = gkeys[kk] = {"n": 0, "kinds": collections.Counter(), "types": set()}
                        g["n"] += 1
                        g["kinds"][kd] += 1
                        g["types"].add(t)
                    if t == "StartPos":
                        arrivals[sid].append({"name": act.get("Name", ""), "hash": h, "file": w,
                                              "p": [float(x) for x in act.get("Translate", [0, 0, 0])],
                                              "r": [float(x) for x in act.get("Rotate", [0, 0, 0])]})
    out_types = {}
    for t, e in types.items():
        dc, dn = e["dyn"].most_common(1)[0]
        keys = []
        for (where, k), ks in sorted(e["keys"].items(), key=lambda kv: (-kv[1]["n"], kv[0])):
            kd = ks["kinds"].most_common(1)[0][0]
            keys.append({"key": k, "in": where, "kind": kd, "kinds": dict(ks["kinds"]), "onType": ks["n"],
                         "values": [[json.loads(v), n] for v, n in ks["values"].most_common(TOP_VALUES)],
                         "distinct": len(ks["values"])})
        out_types[t] = {"n": e["n"], "files": e["files"], "sets": dict(e["sets"]), "role": e["roles"].most_common(1)[0][0],
                        "keys": keys, "typical": {"set": e["dynFirst"][dc][0], "hash": e["dynFirst"][dc][1],
                                                  "dynamic": json.loads(dc), "share": round(dn / e["n"], 3)},
                        "placements": e["placements"]}
    out_keys = {f"{w}|{k}": {"key": k, "in": w, "n": g["n"], "kinds": dict(g["kinds"]), "types": len(g["types"])}
                for (w, k), g in gkeys.items()}
    models = {t: ("ok" if t in cat.model else "box" if t in cat.bounds else "none") for t in set(rsdb) | set(types)}
    return {"version": INDEX_VERSION, "builtIn": round(time.time() - t0, 1), "types": out_types, "keys": out_keys,
            "rsdb": rsdb, "names": names, "models": models, "arrivals": dict(arrivals)}


class Knowledge:
    """The index, built or loaded in the background; wait() hands out the finished dict (never a half-built one)."""

    def __init__(self, game, cache=None):
        self.game, self.cache = game, cache or CACHE
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._data, self._error, self._thread = None, None, None
        self.source = None

    def start(self):
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="game-index", daemon=True)
                self._thread.start()
        return self

    def _run(self):
        try:
            fp = fingerprint(self.game)
            path = os.path.join(self.cache, f"index-{fp}.json.gz")
            data = None
            if os.path.exists(path):
                try:
                    with gzip.open(path, "rt", encoding="utf-8") as f: data = json.load(f)
                    if data.get("version") != INDEX_VERSION: data = None
                    else: self.source = "disk"
                except (OSError, ValueError):
                    data = None
            if data is None:
                data = build_index(self.game)
                self.source = "built"
                os.makedirs(self.cache, exist_ok=True)
                tmp = f"{path}.{os.getpid()}.part"
                with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=3) as f: json.dump(data, f)
                os.replace(tmp, path)
                for f in os.listdir(self.cache):   # (older indexes: the game's files changed since)
                    if f.startswith("index-") and f != os.path.basename(path) and f.endswith(".json.gz"):
                        try: os.remove(os.path.join(self.cache, f))
                        except OSError: pass
            data["fingerprint"] = fp
            self._data = data
        except Exception as e:
            self._error = e
        finally:
            self._ready.set()

    def wait(self, timeout=WAIT):
        """the index, or None if it is not ready within `timeout` seconds; raises if building it failed"""
        self.start()
        if not self._ready.wait(timeout): return None
        if self._error is not None: raise RuntimeError(f"the game index could not be built: {self._error}")
        return self._data


# ------------------------------------------------------------------------------------------------------ queries
def schema(ix, t):
    e = ix["types"].get(t)
    if e is None:
        if t in set(ix["rsdb"]): return {"type": t, "placements": 0, "keys": [], "neverPlaced": True}
        return None
    keys = []
    for k in e["keys"]:
        g = ix["keys"].get(f"{k['in']}|{k['key']}", {})
        p = picker(k["key"], k["kind"]) if k["in"] == "Dynamic" else None
        keys.append({"key": k["key"], "in": k["in"], "kind": k["kind"], "kinds": k["kinds"], "onType": k["onType"],
                     "inGame": g.get("n", k["onType"]), "values": k["values"], "distinct": k["distinct"], "picker": p,
                     "unsure": k["kind"] in ("int", "float", "u32", "i64", "u64", "f64") and p is None})
    return {"type": t, "placements": e["n"], "files": e["files"], "keys": keys, "typical": e["typical"]}


def keys(ix, q=""):
    q = (q or "").lower()
    out = []
    for g in ix["keys"].values():
        if q and q not in g["key"].lower(): continue
        kd = max(g["kinds"], key=g["kinds"].get)
        p = picker(g["key"], kd) if g["in"] == "Dynamic" else None
        out.append({"key": g["key"], "in": g["in"], "kind": kd, "kinds": g["kinds"], "inGame": g["n"], "types": g["types"],
                    "picker": p, "unsure": kd in ("int", "float", "u32", "i64", "u64", "f64") and p is None})
    return sorted(out, key=lambda k: (-k["inGame"], k["key"]))


# the two small keys, in a player's words: the dungeon's key counts for the real dungeon of the area it is picked up in (tasks/STATUS_D.md
# "MAKER 18 item 1"), the shop's key has a counter of its own that starts at 0 on every load, so a level's keys never mix with a dungeon's
KEY_NAMES = {"Obj_MiniGame_SmallKey": "Market Key (the shop's game)", "Item_Dungeon_SmallKey": "Small Key", "Obj_Dungeon_SmallKey": "Small Key"}      # (the level's key is the dungeon's own since 2026-11-14)


def items(ix):
    """every value seen in a "what it gives" key, with a friendly name and how often each key uses it"""
    seen = {}
    for t, e in ix["types"].items():
        for k in e["keys"]:
            if k["in"] != "Dynamic" or not ITEM_KEYS.fullmatch(k["key"]): continue
            for v, n in k["values"]:
                if not isinstance(v, str) or not v: continue
                r = seen.setdefault(v, {"value": v, "uses": 0, "keys": collections.Counter()})
                r["uses"] += n
                r["keys"][k["key"]] += n
    out = []
    for v, r in seen.items():
        name, src = name_of(v, ix["names"])
        if v in KEY_NAMES: name, src = KEY_NAMES[v], "table"
        out.append({"value": v, "name": name, "nameFrom": src, "uses": r["uses"], "keys": dict(r["keys"]),
                    "isType": v in ix["models"]})
    return sorted(out, key=lambda r: (-r["uses"], r["value"]))


def arrivals(ix, sid):
    return ix["arrivals"].get(sid, [])


def placements(ix, t):
    e = ix["types"].get(t)
    return [{"area": a, "set": f"{a}/{s}", "hash": h, "label": lb} for a, s, h, lb in (e["placements"] if e else [])]


def routes(ApiError, know):
    """the knowledge routes for server.py"""
    def ready():
        ix = know.wait()
        if ix is None:
            err = ApiError(503, "indexing", "the game index is still being built (the first start takes about 15 s): try again shortly")
            err.extra = {"retryAfter": 3}
            raise err
        return ix

    def need(q, k):
        if not q.get(k): raise ApiError(400, "missing", f"the query needs {k}=")
        return q[k]

    def r_schema(q, body):
        s = schema(ready(), need(q, "type"))
        if s is None: raise ApiError(404, "no-type", f"{q['type']} is not placed in any layout nor in the actor database")
        return 200, s

    def r_keys(q, body): return 200, keys(ready(), q.get("q", ""))

    def r_items(q, body): return 200, items(ready())

    def r_arrivals(q, body):
        ix = ready()
        sid = need(q, "set")
        if "/" not in sid:   # (a bare set name: its area found)
            hits = [k for k in ix["arrivals"] if k.split("/", 1)[1] == sid]
            sid = hits[0] if len(hits) == 1 else sid
        return 200, arrivals(ix, sid)

    def r_placements(q, body): return 200, placements(ready(), need(q, "type"))

    return {("GET", "/api/schema"): r_schema, ("GET", "/api/keys"): r_keys, ("GET", "/api/items"): r_items,
            ("GET", "/api/arrivals"): r_arrivals, ("GET", "/api/placements"): r_placements}

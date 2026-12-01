"""LIVE LIGHTS THAT COME WITH A COPY (a design decision, 2026-11-24).

The game's live lights carried by pieces are its light rigs (files, tasks/atlas/look.md "Local lights"):
System/GameGraphics/LocationalLightRigGroupSetting/<group>.game__gfx__LocationalLightRigGroupSetting.bgyml (17 groups, all named by
LocationalLightRigSettingList/Main), each {LightRigSettingList: [entry]}; an entry names a spot, point or amplifier setting and binds it
  - to an actor TYPE by "Actor": "Work/Actor/<type>.engine__actor__ActorParam.gyml" (the Forest Temple lamps B, C and D, candlesticks, the
    ghost paintings, switch lamps ...), on a bone ("BonePrefix", "IsExactMatchBoneName");
  - or to one placed piece by "InstanceID" = its layout Hash (with or without an Actor).
A copy the build makes is a type of its own (solid <base>_MkS: oot/solid.py; cut <base>_MkC<key>: oot/cut.py; an enemy with its own stats:
oot/enemyset.py), so a type entry for its base does not reach it, and a placed Full Room's part has a new Hash, so an entry for its home piece's
Hash does not reach it either. This writes, into the same group file as the game's entry, a copy of that entry
  - for each copy type placed: "Actor" its own ActorParam;
  - for each placed room part (oot/roomlight.py match) whose home piece has an InstanceID entry: "InstanceID" its new Hash (and "Actor" the type
    it is placed as, when the entry names one).
Every other key stays the game's. Each group file is written once with all of them (and on top of what another part of the build wrote to it).

MEMORY (files: the size table's rows of all 17 group files, within 16 bytes): row = bytes + ENTRY_MEMORY a list entry + 5,110. The size table
script gives a changed file its old row plus what its bytes grew, so each new entry's ENTRY_MEMORY goes in size_extra.json. Without it the game
crashed at start, just after reading Gimmick0 with one entry more (seen in testing, 2026-11-24, a crash at once: crash record 20261124T160148Z,
BootupBackgroundWorkThread).
"""
import copy
import glob
import os

from . import byml

DIR = "System/GameGraphics/LocationalLightRigGroupSetting"
ENTRY_MEMORY = 160      # bytes a list entry takes beyond its own (MEMORY)
SLACK = 32
ACTOR = "Work/Actor/{}.engine__actor__ActorParam.gyml"
LIST = "LightRigSettingList"


def _base(b, t):
    """the type a copy was made of, following copies of copies; None for a type of the game's own"""
    from . import solid, cut, standin
    seen, out = 0, None
    while t and seen < 6:
        nxt = solid.base_of(t) or cut.base_of(t) or standin.base_of(t) or ((getattr(b, "variants", {}) or {}).get(t) or (None,))[0]
        if not nxt or nxt == t: break
        out, t, seen = nxt, nxt, seen + 1
    return out


def files(game, b, layouts, wanted):
    """-> ([{path, data, dict_id, original_size}], {"types": n, "pieces": n})"""
    placed = {}      # type placed -> its base
    parts = {}       # home Hash -> [(new Hash, type placed)]
    room = getattr(b, "room_parts", None) or {}
    for sid, lay in layouts.items():
        adds = {h for h, w in (getattr(b, "touched_all", {}) or {}).get(sid, {}).items() if w == "add"}
        if not adds: continue
        for _w, a in lay.actors():
            try: h = int(a.get("Hash", 0))
            except (TypeError, ValueError): continue
            if h not in adds: continue
            t = str(a.get("Gyaml", ""))
            if t not in placed: placed[t] = _base(b, t)
            home = room.get((sid, h))
            if home is not None: parts.setdefault(int(home[2]["Hash"]), []).append((h, t))
    copies = {ACTOR.format(base): [] for base in set(placed.values()) if base}
    for t, base in placed.items():
        if base: copies[ACTOR.format(base)].append(ACTOR.format(t))
    if not copies and not parts: return [], None
    out, n_types, n_pieces = [], set(), 0
    for f in sorted(glob.glob(game.path(DIR + "/*.bgyml"))):
        rel = DIR + "/" + os.path.basename(f)
        raw = wanted[rel][0] if rel in wanted else game.read(rel)[0]
        v, root = byml.read(raw)[:2]
        lst = root.get(LIST) or []
        add = []
        for e in lst:
            iid = e.get("InstanceID")
            if iid is None and e.get("Actor") in copies:
                for act in copies[e["Actor"]]:
                    if any(x.get("Actor") == act and x.get("InstanceID") is None for x in lst + add): continue
                    c = copy.deepcopy(e)
                    c["Actor"] = act
                    add.append(c)
                    n_types.add(act)
            elif iid is not None and int(iid) in parts:
                for nh, t in parts[int(iid)]:
                    c = copy.deepcopy(e)
                    c["InstanceID"] = byml.U64(nh)
                    if "Actor" in c: c["Actor"] = ACTOR.format(t)
                    add.append(c)
                    n_pieces += 1
        if not add: continue
        root[LIST] = list(lst) + add
        out.append({"path": rel, "data": byml.write(root, v, False), "dict_id": None, "original_size": len(game.read(rel)[0]),
                    "extra": ENTRY_MEMORY * (len(root[LIST]) - len(byml.read(game.read(rel)[0])[1].get(LIST) or [])) + SLACK})
    return out, {"types": len(n_types), "pieces": n_pieces}

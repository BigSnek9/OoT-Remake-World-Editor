"""Animation state graphs: AS/<name>.root.asb.zs (magic "ASB ", version 0x41B), and what an actor can play.

The game picks animations by *command* name (event flows' ASName, schedules' ArrivalAS / WaitArrivalAS, ASInfo's
AutoPlayASName). Each command is the entry point of a node graph whose leaves name clips in the actor's anim BFRES
files (Model/<AnimationResources name>.anim.bfres.zs). Layout found from this game's 919 files; close to Tears of the
Kingdom's ASB (0x417) but not identical. All offsets below are absolute file offsets unless said otherwise.

  header: "ASB ", u32 version, then u32 fields:
    +0x08 file name (string)        +0x0C command count     +0x10 commands (0x30 each)
    +0x14 node count                +0x18 nodes (0x24 each) +0x1C event node count (= nodes of type 10)
    +0x20 first node body           +0x24 slot count        +0x28 slots (0x10 each: name, index, root bone, flag)
    +0x38 blackboard                +0x3C string pool       +0x50 bone group count, +0x54 bone groups (0x10 each)
    +0x58 partial count, +0x5C partials (Lower / Upper / Face ...)    +0x6C tag table (u32 count, string offsets)
  strings: offsets relative to the string pool, zero-terminated UTF-8 (a few Japanese labels such as "その他" = other).
  command (0x30): u32 name, u32 tag list (0 = none), u32 0, f32 blend frames (-1 = default), u32 x3, 16-byte GUID,
    u16 root node, u16 (0). A tag list is u32 count + that many string offsets; most commands carry "cmd_<name>".
  node (0x24): u16 type, u8, u8, u32 tag list, u32 body, u32, u32, 16-byte GUID. Each node has its own body.
  node body: type-specific fields, then at a fixed word for each type (CONNECTIONS) an 8-byte connection header:
    four (u8 count, u8 start) pairs, one per connection kind; then one u32 pointer per connection to its entry. An
    entry's last u32 is the child node index; the words before it are the key (selector value, range, weight, tag).
  blackboard: 7 x (u16 count, u16 first index, u32 value offset) for string, int, (unused), float, bool, vec3f, ptr;
    then u32 name offsets (low 22 bits) in that order. A selector's parameter word: bit 31 set = reference;
    flags 0x80/0x90/0xA0 then the low 16 bits index that type's names (other flags: a source not decoded).

Anim BFRES (v10): +0x58 skeletal anims (FSKA, 0x50 each; count u16 +0xE2), +0x68 material anims (FMAA, 0x70 each;
count u16 +0xE4). FSKA/FMAA: +0x04 u16 flags (bit 2 = loops), +0x08 name; frames i32 at +0x40 (FSKA) / +0x58 (FMAA).
"""
import struct

NODE_TYPES = {   # names: found from bodies and usage; "?" = a guess
    1: "FloatSelector", 2: "StringSelector", 3: "SkeletalAnimation", 4: "Unknown4", 6: "Blender1D?",
    7: "Sequential", 8: "IntSelector", 9: "Simultaneous", 10: "Event?", 11: "MaterialAnimation",
    12: "FrameController", 13: "Unknown13", 14: "RandomSelector", 16: "PreviousTagSelector",
    17: "BonePositionSelector", 18: "NamedAnimation18", 19: "BoneModifier19?", 20: "BoneBlend?",
    21: "BoolSelector", 22: "Alert", 23: "Unknown23", 26: "Blender2D?", 27: "PartialBody",
}
# word index of the connection header inside the body, by node type (leaf types 10, 12, 19 have none)
CONNECTIONS = {1: 6, 2: 6, 3: 9, 4: 0, 6: 4, 7: 7, 8: 6, 9: 2, 11: 6, 13: 5, 14: 9, 16: 2, 17: 9, 18: 9,
               20: 8, 21: 6, 23: 1, 26: 7, 27: 7}
# entry size in bytes of kind-0 connections, by node type (kinds 1: 8 bytes, 2 and 3: 4 bytes)
ENTRY = {1: 20, 2: 12, 6: 20, 7: 4, 8: 12, 9: 4, 14: 12, 16: 8, 17: 20, 20: 4, 21: 4, 23: 4, 26: 4, 27: 4, 4: 4}
KINDS = ("child", "kind1", "event", "frame")   # kind 2 always leads to type 10, kind 3 to 12 (or 19)
NAME_WORD = {3: 1, 11: 2, 18: 1, 22: 1}         # the word holding a clip/animation name (22: an alert message)
HEADER_GAP = {4: 1}                             # words between the connection header and its pointers
PARAM_TYPE = {2: 0, 8: 1, 1: 3, 6: 3, 17: 3, 21: 4, 3: 0}   # selector -> blackboard value type it reads
BB_TYPES = ("string", "int", "unused", "float", "bool", "vec3f", "ptr")
SELECTORS = {1, 2, 6, 8, 14, 16, 17, 21, 26}


class ASBError(ValueError):
    pass


class Node:
    __slots__ = ("index", "type", "flags", "tags", "body", "unk", "guid", "children", "name", "param", "words",
                 "undecoded")

    @property
    def type_name(self):
        return NODE_TYPES.get(self.type, "Type%d" % self.type)

    def __repr__(self):
        return "<Node %d %s%s>" % (self.index, self.type_name, " " + self.name if self.name else "")


class Command:
    __slots__ = ("name", "tags", "blend", "unk", "guid", "node")

    def __repr__(self):
        return "<Command %s -> %d>" % (self.name, self.node)


class ASB:
    def __init__(self):
        self.version = 0
        self.name = ""
        self.commands = []
        self.nodes = []
        self.blackboard = {}   # type name -> [names]
        self.partials = []
        self.tags = []

    def command(self, name):
        for c in self.commands:
            if c.name == name: return c
        return None

    def reachable(self, start, kinds=(0, 1, 3)):
        """node indices reachable from `start` along those connection kinds"""
        seen, todo = set(), [start]
        while todo:
            i = todo.pop()
            if i in seen or not 0 <= i < len(self.nodes): continue
            seen.add(i)
            todo.extend(c for k, c, _ in self.nodes[i].children if k in kinds)
        return seen

    def clips(self, start):
        """(skeletal clip names, other animation names) a node can play, in graph order"""
        skel, other, seen = [], [], set()

        def walk(i):
            if i in seen or not 0 <= i < len(self.nodes): return
            seen.add(i)
            n = self.nodes[i]
            if n.name and n.type != 22:
                (skel if n.type == 3 else other).append(n.name)
            for k, c, _ in n.children:
                if k in (0, 1, 3): walk(c)
        walk(start)
        return list(dict.fromkeys(skel)), list(dict.fromkeys(other))

    def final_clips(self, start):
        """skeletal clips a node can end on (the last step of sequences): these decide whether it keeps looping"""
        out, seen = [], set()

        def walk(i):
            if i in seen or not 0 <= i < len(self.nodes): return
            seen.add(i)
            n = self.nodes[i]
            if n.type == 3:
                out.append(n.name)
                return
            kids = [c for k, c, _ in n.children if k in (0, 1)]
            for c in (kids[-1:] if n.type == 7 else kids): walk(c)
        walk(start)
        return list(dict.fromkeys(out))

    def typical(self, start, loops=None):
        """what a node plays in the plain case: every selector takes its default branch (else / その他 / any
        earlier command / 0 / false / the range centred nearest 0), falling back to the next branch that plays
        anything, except after a PreviousTagSelector (its other branches are transitions from other commands).
        Same notation and `loops` as summary()."""
        def score(n, key, j):
            if key in ("else", "その他") or key == ["any"] or key == 0: return 0
            if n.type == 21: return 0 if j == 1 else 1          # children look like (true, false)
            if isinstance(key, tuple) and all(isinstance(x, float) for x in key):
                return abs(key[0] + key[1]) / 2 / 1e6           # nearer the middle first, all before non-defaults
            return 1

        def go(i, seen):
            if not 0 <= i < len(self.nodes) or i in seen: return ""
            n = self.nodes[i]
            seen = seen | {i}
            kids = [(c, key) for k, c, key in n.children if k in (0, 1)]
            if n.type == 3:
                if loops is not None and n.name not in loops: return ""
                return (n.name or "?") + (" (loop)" if loops and loops.get(n.name) else "")
            if n.type in (11, 18): return "[%s]" % n.name
            if n.type == 22 or not kids: return ""
            if n.type in SELECTORS and n.type != 14:
                order = sorted(range(len(kids)), key=lambda j: score(n, kids[j][1], j))
                if n.type == 16 and any(k == ["any"] for _, k in kids):
                    order = [j for j in order if kids[j][1] == ["any"]]
                for j in order:
                    p = go(kids[j][0], seen)
                    if p: return p
                return ""
            s = [p for p in (go(c, seen) for c, _ in kids) if p]
            if not s: return ""
            if n.type == 7: return " -> ".join(s)
            if len(s) == 1: return s[0]
            if n.type == 14: return "random(" + " | ".join(s) + ")"
            return "(" + " + ".join(s) + ")"
        return go(start, frozenset())

    def summary(self, start, loops=None, limit=6, depth=5):
        """a short text of what a node plays: "A -> B", "(A + B)", "random(A | B)", "{by Param: k= X; else= Y}".
        loops: {clip name: loops?} for the actor's clips: marks looping ones "(loop)" and, when given, drops clips
        the actor doesn't have (shared NPC graphs name many). A PreviousTagSelector (which variant to play after
        which earlier command) is shown as its default branch plus "[+N after other commands]"."""
        def go(i, d, seen):
            if not 0 <= i < len(self.nodes): return "?"
            n = self.nodes[i]
            if i in seen: return "..."
            seen = seen | {i}
            kids = [(c, key) for k, c, key in n.children if k in (0, 1)]
            if n.type == 3:
                if loops is not None and n.name not in loops: return ""
                return (n.name or "?") + (" (loop)" if loops and loops.get(n.name) else "")
            if n.type in (11, 18):
                return "[%s]" % n.name
            if n.type == 22 or not kids: return ""
            if d >= depth: return "..."
            if n.type == 16:
                parts = [(go(c, d + 1, seen), key) for c, key in kids]
                dflt = [p for p, key in parts if key == ["any"] and p]
                others = sum(1 for p, key in parts if key != ["any"] and p)
                if dflt:
                    return dflt[0] + (" [+%d after other commands]" % others if others else "")
                parts = parts[:limit]
            else:
                parts = [(go(c, d + 1, seen), key) for c, key in kids[:limit]]
            more = " ..." if len(kids) > limit else ""
            s = [p for p, _ in parts if p]
            if not s: return ""
            if n.type == 7:
                return " -> ".join(s) + more
            if n.type == 14:
                return s[0] if len(s) == 1 else "random(" + " | ".join(s) + more + ")"
            if n.type in SELECTORS:
                if len(s) == 1: return s[0]
                head = "by %s: " % n.param if n.param else "choose: "
                if n.type == 16: head = "after: "
                if n.type in (6, 26): head = "blend by %s: " % n.param if n.param else "blend: "
                return "{" + head + "; ".join(("%s= %s" % (_key(key), p)) if key is not None else p
                                              for p, key in parts if p) + more + "}"
            return s[0] if len(s) == 1 else "(" + " + ".join(s) + more + ")"
        return go(start, 0, frozenset())


def _key(k):
    if isinstance(k, tuple): return "%s..%s" % tuple(_key(x) for x in k)
    if isinstance(k, float): return ("%g" % k)
    if isinstance(k, list): return "/".join(k) or "any"
    return str(k)


def read(data):
    b = bytes(data)
    if b[:4] != b"ASB ": raise ASBError("not an ASB")
    a = ASB()
    H = struct.unpack_from("<I30I", b, 4)
    h = lambda off: H[(off - 4) // 4]
    a.version = H[0]
    sp = h(0x3C)
    if not 0 < sp <= len(b): raise ASBError("bad string pool offset")

    def s(o):
        o &= 0x3FFFFF
        e = b.find(b"\0", sp + o)
        if e < 0: raise ASBError("string %#x outside the pool" % o)
        return b[sp + o: e].decode("utf-8", "replace")

    def taglist(off):
        if not off or off == 0xFFFFFFFF: return []
        n = struct.unpack_from("<I", b, off)[0]
        if n > 256: raise ASBError("tag list at %#x: %d tags" % (off, n))
        return [s(x) for x in struct.unpack_from("<%dI" % n, b, off + 4)]

    a.name = s(h(0x08))
    # blackboard
    bb = h(0x38)
    names = []
    if bb:
        heads = [struct.unpack_from("<HHI", b, bb + 8 * k) for k in range(7)]
        total = max(st + c for c, st, _ in heads)
        names = [s(x) for x in struct.unpack_from("<%dI" % total, b, bb + 0x38)] if total else []
        for k, (c, st, _) in enumerate(heads):
            a.blackboard[BB_TYPES[k]] = names[st: st + c]
    # partials (Lower / Upper / Face ...)
    if h(0x5C):
        for k in range(h(0x58)):
            a.partials.append(s(struct.unpack_from("<I", b, h(0x5C) + 12 * k + 4)[0]))
    if h(0x6C):
        n = struct.unpack_from("<I", b, h(0x6C))[0]
        a.tags = [s(x) for x in struct.unpack_from("<%dI" % n, b, h(0x6C) + 4)]

    def param(word, vtype):
        if not word & 0x80000000: return None
        fl, idx = word >> 24, word & 0xFFFF
        if fl in (0x80, 0x90, 0xA0, 0x98) and vtype is not None:
            lst = a.blackboard.get(BB_TYPES[vtype], [])
            if idx < len(lst): return lst[idx]
        return "param<%08x>" % word

    nn, no = h(0x14), h(0x18)
    if no + nn * 0x24 > len(b): raise ASBError("node table past the end")
    raw = [struct.unpack_from("<HBBIIII16s", b, no + i * 0x24) for i in range(nn)]
    starts = sorted(r[4] for r in raw)
    after = [v for v in H if starts and starts[-1] < v <= len(b)]
    end_of_last = min(after) if after else len(b)
    ends = {o: (starts[i + 1] if i + 1 < len(starts) else end_of_last) for i, o in enumerate(starts)}
    for i, (t, f1, f2, tag, body, u1, u2, guid) in enumerate(raw):
        n = Node()
        n.index, n.type, n.flags, n.body, n.unk, n.guid = i, t, (f1, f2), body, (u1, u2), guid.hex()
        n.tags = taglist(tag)
        nw = max(0, (ends[body] - body) // 4)
        n.words = struct.unpack_from("<%dI" % nw, b, body) if body + 4 * nw <= len(b) else ()
        n.children, n.name, n.param, n.undecoded = [], None, None, False
        if t in NAME_WORD and NAME_WORD[t] < nw:
            n.name = s(n.words[NAME_WORD[t]])
        if t in PARAM_TYPE and nw:
            n.param = param(n.words[0], PARAM_TYPE[t]) if t != 3 or n.words[0] else None
        if t == 26 and nw > 2:
            px, py = param(n.words[0], 3), param(n.words[2], 3)
            n.param = "%s,%s" % (px, py) if px or py else None
        k = CONNECTIONS.get(t)
        if k is not None and k + 2 <= nw:
            hb = struct.pack("<II", n.words[k], n.words[k + 1])
            counts = [hb[0], hb[2], hb[4], hb[6]]
            T = sum(counts)
            gap = HEADER_GAP.get(t, 0)
            ok = T and k + 2 + gap + T <= nw and hb[1] == 0 and hb[3] == hb[0] and hb[5] == hb[3] + hb[2] \
                and hb[7] == hb[5] + hb[4]
            if T and not ok: n.undecoded = True
            if ok:
                ptrs = n.words[k + 2 + gap: k + 2 + gap + T]
                kinds = [kk for kk in range(4) for _ in range(counts[kk])]
                for p, kind in zip(ptrs, kinds):
                    size = ENTRY.get(t, 4) if kind == 0 else (8 if kind == 1 else 4)
                    if not (body <= p and p + size <= len(b)):
                        n.undecoded = True
                        continue
                    ew = struct.unpack_from("<%dI" % (size // 4), b, p)
                    child = ew[-1]
                    if child == 0xFFFF: continue   # an empty event slot
                    if child >= nn:
                        n.undecoded = True
                        continue
                    n.children.append((kind, child, _entry_key(t, kind, ew[:-1], s, taglist)))
        a.nodes.append(n)

    nc, co = h(0x0C), h(0x10)
    if co + nc * 0x30 > len(b): raise ASBError("command table past the end")
    for i in range(nc):
        name, tag, u0, blend, x1, x2, x3 = struct.unpack_from("<IIIfIII", b, co + i * 0x30)
        c = Command()
        c.name, c.tags, c.blend, c.unk = s(name), taglist(tag), blend, (u0, x1, x2, x3)
        c.guid = b[co + i * 0x30 + 0x1C: co + i * 0x30 + 0x2C].hex()
        c.node = struct.unpack_from("<H", b, co + i * 0x30 + 0x2C)[0]
        if c.node >= nn: raise ASBError("command %s: node %d of %d" % (c.name, c.node, nn))
        a.commands.append(c)
    return a


def _f(w):
    return struct.unpack("<f", struct.pack("<I", w))[0]


def _entry_key(t, kind, w, s, taglist):
    """the key words of a connection entry, decoded for the parent's type"""
    try:
        if kind != 0 or not w: return None
        if t == 2 and len(w) >= 2: return s(w[1])
        if t == 8 and len(w) >= 2: return struct.unpack("<i", struct.pack("<I", w[1]))[0]
        if t == 14 and len(w) >= 2: return _f(w[1])
        if t in (1, 6, 17) and len(w) >= 4:
            # a value below 2^23 that isn't 0 is a string (the "その他" = other / default case), else a float
            v = lambda x: s(x) if 0 < x < 0x800000 else _f(x)
            lo, hi = v(w[1]), v(w[3])
            return "else" if isinstance(lo, str) else (lo, hi)
        if t == 16: return ["any"] if w[0] == 0xFFFFFFFF else taglist(w[0])
    except (ASBError, struct.error):
        return None
    return None


# ---- anim BFRES: the clips themselves ------------------------------------------------------------------------------

def anim_clips(d):
    """[(name, kind, frames, loops)] in an anim BFRES; kind "skeletal" (FSKA) or "material" (FMAA)"""
    if d[:4] != b"FRES": raise ValueError("not a BFRES")
    q = lambda o: struct.unpack_from("<Q", d, o)[0]

    def name(o):
        n = struct.unpack_from("<H", d, o)[0]
        return d[o + 2: o + 2 + n].decode("utf-8", "replace")
    out = []
    for arr_at, count_at, stride, frames_at, kind, magic in ((0x58, 0xE2, 0x50, 0x40, "skeletal", b"FSKA"),
                                                             (0x68, 0xE4, 0x70, 0x58, "material", b"FMAA")):
        arr, n = q(arr_at), struct.unpack_from("<H", d, count_at)[0]
        for i in range(n if arr else 0):
            a = arr + i * stride
            if d[a: a + 4] != magic: break
            flags = struct.unpack_from("<H", d, a + 4)[0]
            out.append((name(q(a + 8)), kind, struct.unpack_from("<i", d, a + frames_at)[0], bool(flags & 4)))
    return out


# ---- actors --------------------------------------------------------------------------------------------------------

def _bgyml_name(ref):
    """'?Component/X.bgyml' or 'Work/Component/X.gyml' -> 'Component/X.bgyml'"""
    ref = ref.lstrip("?")
    if ref.startswith("Work/"): ref = ref[5:]
    if ref.endswith(".gyml"): ref = ref[:-5] + ".bgyml"
    return ref


def _load_byml(game, pack, rel):
    from . import byml
    import os
    if rel in pack: return byml.read(pack[rel])[1]
    for cand in (rel, rel + ".zs"):
        if os.path.exists(game.path(cand)): return byml.read(game.read(cand)[0])[1]
    return None


def _resolved(game, pack, rel, depth=0):
    """a BYML parameter file merged over its $parent chain"""
    doc = _load_byml(game, pack, rel)
    if not isinstance(doc, dict) or depth > 8: return doc or {}
    parent = doc.get("$parent")
    base = _resolved(game, pack, _bgyml_name(parent), depth + 1) if parent else {}
    out = dict(base)
    for k, v in doc.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict): out[k] = {**out[k], **v}
        else: out[k] = v
    return out


def actor_animations(game, actor):
    """What an actor type can play, for an editor's animation picker:
    {actor, asb (romfs path), anim_files [romfs paths],
     commands [{name, clips [skeletal clip names], other [material / other anim names], available ("yes": the
                actor has every clip the command can reach; "partly": the plain case plays, some branches name clips
                it lacks; "no": the plain case plays none of its clips, so don't offer it for this actor; None: the
                command names no skeletal clip at all), loop (whether the clips it
                can end on loop: "loop", "once", "mixed", or None if none is in the anim files), frames (longest
                clip), plays (what it plays in the plain case: standing, nothing held, neutral emotion; see ASB.typical),
                detail (every branch, see ASB.summary), face (bool: a Face_ command, for the face partial), blend (frames or None)}],
     clips [{name, kind, frames, loop, file}],
     unresolved [clip names the ASB uses that no anim file has],
     retarget [the anim files the actor's list marks IsRetarget]}
    Commands are the names to use as ASName / ArrivalAS; clips are the raw BFRES animations."""
    import os
    from .files import sarc_read
    pack_rel = "Pack/Actor/%s.pack.zs" % actor
    pack = sarc_read(game.read(pack_rel)[0]) if os.path.exists(game.path(pack_rel)) else {}
    ap = _resolved(game, pack, "Actor/%s.engine__actor__ActorParam.bgyml" % actor)
    comps = ap.get("Components", {}) if isinstance(ap, dict) else {}
    out = {"actor": actor, "asb": None, "anim_files": [], "commands": [], "clips": [], "unresolved": [], "retarget": []}
    files = []
    anim = _resolved(game, pack, _bgyml_name(comps["AnimationRef"])) if comps.get("AnimationRef") else {}
    for r in anim.get("AnimationResources", []) or []:
        if isinstance(r, dict) and r.get("ModelProjectName"):
            files.append(r["ModelProjectName"])
            # (IsRetarget: a set made on another skeleton, the game fits it to this actor's: 19 actors, Nabooru with the Gerudo's shared set,
            # a foal with a horse's, the big Stalchild with the Stalchild's. oot/anim.py clip_bytes does the fitting)
            if r.get("IsRetarget") is True: out["retarget"].append("Model/%s.anim.bfres.zs" % r["ModelProjectName"])
    mi = _resolved(game, pack, _bgyml_name(comps["ModelInfoRef"])) if comps.get("ModelInfoRef") else {}
    if mi.get("ModelProjectName"): files.append(mi["ModelProjectName"])
    loops, frames = {}, {}
    for f in dict.fromkeys(files):
        rel = "Model/%s.anim.bfres.zs" % f
        if not os.path.exists(game.path(rel)): continue
        out["anim_files"].append(rel)
        for name, kind, n, lp in anim_clips(game.read(rel)[0]):
            out["clips"].append({"name": name, "kind": kind, "frames": n, "loop": lp, "file": rel})
            loops.setdefault(name, lp)
            frames.setdefault(name, n)
    asref = comps.get("ASRef")
    if not asref: return out
    rel = asref.lstrip("?").replace("Work/", "", 1)
    rel = rel if rel.endswith(".zs") else rel + ".zs"
    out["asb"] = rel
    a = read(game.read(rel)[0])
    used = set()
    for c in a.commands:
        skel, other = a.clips(c.node)
        used.update(skel)
        used.update(other)
        plain = a.typical(c.node, loops)
        lp = [loops[x] for x in a.final_clips(c.node) if x in loops]
        out["commands"].append({
            "name": c.name, "clips": skel, "other": other,
            "loop": None if not lp else "loop" if all(lp) else "once" if not any(lp) else "mixed",
            "frames": max((frames[x] for x in skel if x in frames), default=None),
            "available": None if not skel else "no" if not any(x in plain for x in skel if x in loops) else
                         "yes" if all(x in loops for x in skel) else "partly",
            "plays": plain, "detail": a.summary(c.node, loops),
            "face": c.name.startswith("Face_"),
            "blend": None if c.blend < 0 else c.blend})
    out["unresolved"] = sorted(x for x in used if x not in loops)
    return out

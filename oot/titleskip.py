"""Play's title skip: the game starts straight into a save slot, with no title menu, load list or "load this file?" check.

A design decision, 2026-11-18: skip the title screen and load straight in, without relying on a recomp's cheats (not every player uses
the same recomp), so this uses the game's own
files only: a changed copy of the title's sequence module, romfs/Sequence/NormalTitle.module.ainb, in the play-test mod (tasks/LOAD_ZONES.md
Part 5). No runner switch, no pressed buttons.

The change (read from the files; nodes by index in the game's module):
- node 8 (does any save exist?) "True" went to node 3, the title menu with Continue: it goes to node 50 (the Continue button's end step);
- node 50 jumped to node 49 (hide the title, then the load list): it jumps to node 42, the step the load list's "Yes" leads to
  (node 41: pause for the change, then node 10: TitleToMainWithLoadSave.module, which loads the save and changes map);
- a new node, first in node 42's sequence: SeqOneShotSetNonStructGameDataInt CaptionData.SelectedSavePathIndex = the slot (the load list
  sets it today; it starts at -1). OnLoadGameSaveData loads slot_%02d/progress.sav of that index.
With no save at all node 8 says False and the normal title (New Game) shows.

build(game, slot) -> bytes of the changed module; it refuses (TitleSkipError) when the game's module is not the one this was made for.
"""
import hashlib
import struct

from . import ainb
from .ainb_edit import Spec, decompose, compose

PATH = "Sequence/NormalTitle.module.ainb"
SETTER = "SeqOneShotSetNonStructGameDataInt"
SETTER_HASH = 0xde78ff29         # (the name's hash in the element header, as ConfirmationLoad.module's own setter has it)
FIELD = "CaptionData.SelectedSavePathIndex"


class TitleSkipError(Exception):
    pass


def _name(a, spec):
    return a.s(struct.unpack_from("<I", spec.head, 8)[0])


def _in(a, spec, k, name):
    for ent in spec.ins[k]:
        if a.s(struct.unpack_from("<I", ent, 0)[0]) == name: return ent
    return None


def build(game, slot):
    """the title module that loads slot_NN (slot = N, 0..) at once"""
    if not isinstance(slot, int) or isinstance(slot, bool) or not 0 <= slot < 100: raise TitleSkipError("bad slot")
    raw = game.read(PATH)
    b = raw[0] if isinstance(raw, tuple) else raw
    a = ainb.parse(b)
    sp = decompose(a)
    # (the module this was made for: refuse anything else rather than guess)
    try:
        ok = (len(sp) == 74 and _name(a, sp[10]) == "TitleToMainWithLoadSave.module" and _name(a, sp[50]) == "SeqOneShotEnd"
              and _name(a, sp[36]) == "SeqOneShotSetNonStructGameDataBool"
              and [struct.unpack_from("<I", p, 0)[0] for p in sp[42].plugs[2]] == [41, 10]
              and [struct.unpack_from("<I", p, 0)[0] for p in sp[8].plugs[2]] == [3, 7]
              and a.s(struct.unpack_from("<I", sp[8].plugs[2][0], 4)[0]) == "True"
              and struct.unpack_from("<I", sp[50].plugs[3][0], 0)[0] == 49)
    except (IndexError, ValueError, struct.error):
        ok = False
    if not ok: raise TitleSkipError("the game's title module is not the one the title skip was made for")
    # 1. a save exists: on to the Continue button's end step, and from there to the load step
    p = bytearray(sp[8].plugs[2][0]); struct.pack_into("<I", p, 0, 50); sp[8].plugs[2][0] = bytes(p)
    p = bytearray(sp[50].plugs[3][0]); struct.pack_into("<I", p, 0, 42); sp[50].plugs[3][0] = bytes(p)
    # 2. the slot: a copy of node 36 (the title's own Bool setter) made the Int setter
    t = sp[36]
    n = Spec()
    n.head = bytearray(t.head)
    struct.pack_into("<I", n.head, 8, a.add_string(SETTER))
    struct.pack_into("<I", n.head, 0xc, SETTER_HASH)
    n.head[0x2c:0x3c] = hashlib.md5(b"ZeldaMaker title skip " + PATH.encode()).digest()   # (its own GUID, the same every build)
    n.props = [list(x) for x in t.props]
    idx, val = _in(a, t, 0, "GameDataIndex"), _in(a, t, 1, "Value")
    if idx is None or val is None or len(t.ins[0]) != 1 or len(t.ins[1]) != 1 or len(t.ins[3]) != 1: raise TitleSkipError("setter template differs")
    v = bytearray(val)
    struct.pack_into("<i", v, 12, slot)
    fld = bytearray(t.ins[3][0])
    struct.pack_into("<I", fld, 12, a.add_string(FIELD))
    n.ins = [[bytearray(idx), v], [], [], [fld], [], []]
    n.outs = [[] for _ in range(6)]
    sp.append(n)
    new = len(sp) - 1
    first = bytearray(sp[42].plugs[2][0]); struct.pack_into("<I", first, 0, new)
    sp[42].plugs[2].insert(0, bytes(first))
    compose(a, sp)
    return a.build()


def slot_number(key):
    """"<id>/slot_NN" -> NN"""
    try:
        s = str(key).rsplit("/", 1)[1]
        return int(s[5:]) if s.startswith("slot_") else None
    except (IndexError, ValueError):
        return None

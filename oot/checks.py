"""LINK'S STATE: Whens with no object that are on while something about Link or the world is so (2026-11-25).
Joined with other Whens (ALL / ANY) they are the Logic's checks: "the gate opens when the
switch is hit AND Link is an adult", "a cutscene heals Link when he has fewer than 2 hearts".

The document: a trigger change's When {"kind": "check", "on": [], "flag": "<check>", "not"?: true}. The check rides in `flag`, the key every When with no object
already carries through the editor (a story's terms, a cutscene's more Whens, undo), as a flag When's name does; `not` turns it round as it turns a flag round.

Each check is the game's own nodes, read off the module that uses them (scratchpad probe_nodes.py, 2026-11-25; uses counted in the game's 1,822 logic modules):
  hearts:N    Link has fewer than N hearts. HoldGameDataGetIntSimple "PlayerStatus.Life" -> OperateCompareInt (Int_B 4N) -> A_Smaller: the game's pair in
              DodongoCavern_Level_Room_21_Prefab_e7c2 el 7, 8 (3 of the game's readers read PlayerStatus.Life). The unit is a quarter heart [files]: the
              save's Life is 4 a heart (oot/savegame.py, read off real saves), a fairy heals 32 (FairySpirit_AppearPoint Event59), OoT's 8 hearts
  rupees:N    Link has N rupees or more: the same pair on "PlayerStatus.CurrentRupee", A_Smaller turned round (OperateInvertBool). No module of the game reads
              this Int [files]; that the reader reads any Int of the table is [guess] from its 60 uses on 20 names
  tokens:N    Link has N Gold Skulltula tokens or more: the pair on "PouchData.Item_Token_Gold.StockNum" (KakarikoVillage_Common_17c6 el 8, 9: Int_B 10, the
              Skulltula house's ten-token reward), A_Smaller turned round
  has:<ammo>  Link has some: HoldHasStockItem ActorName -> HasMoreThanZero (15 uses; BottomOfTheWell_Level_Room_10_Prefab_0b3c el 2 on Item_Bomb). The five
              names the game's modules read: Item_Bomb (8), Item_Bombchu (4), Item_Arrow_Normal, Item_DekuSeed, Item_DekuStick (1 each)
  child       HoldIsChildhoodOrAdulthood Childhood (45 uses; DeathMountainTrail_Common_585b el 3); adult: its Adulthood
  day         HoldWmGetTimeDiv Day (13 uses; Enemy_Guay_NightOnly_b8e8 el 1); night: its Night
  iron        Link wears the Iron Boots: HoldPlayerCheckBoots Boots 1 -> IsState (3 uses, all Boots 1). 1 is the Iron Boots [files + reasoning]: Lake Hylia's
              switch by the Water Temple gate takes its ForceControl only while Boots 1 is on (HyruleField_LakeHylia_Common_Prefab_6a9d el 11 <- el 14 <- el 15),
              where Link sinks in the Iron Boots, and the Water Temple room 14 reads it twice (el 46, 61)
NOT SEEN IN THE GAME: built from the files, as the flag Trigger is. A check is a level: it follows Link, so a wire that "resets" follows it and one that stays
done keeps it. A cutscene starts when it turns on after the area has loaded (as every When with no object), never at the load."""
import re

KIND = "check"
AMMO = {"bombs": ("Item_Bomb", "bombs"), "bombchus": ("Item_Bombchu", "bombchus"), "arrows": ("Item_Arrow_Normal", "arrows"), "seeds": ("Item_DekuSeed", "Deku Seeds"),
        "sticks": ("Item_DekuStick", "Deku Sticks")}
COUNTS = {"hearts": (1, 20, "PlayerStatus.Life", 4), "rupees": (1, 999, "PlayerStatus.CurrentRupee", 1), "tokens": (1, 100, "PouchData.Item_Token_Gold.StockNum", 1)}
STATES = ("child", "adult", "day", "night", "iron")
SPEC = re.compile(r"^(?:(hearts|rupees|tokens):(\d{1,3})|has:(bombs|bombchus|arrows|seeds|sticks)|(child|adult|day|night|iron))$")
# the game's elements copied: (module, element, class)
INT_FROM = ("DodongoCavern_Level_Room_21_Prefab_e7c2.logic.module.ainb", 7, "HoldGameDataGetIntSimple")
CMP_FROM = ("DodongoCavern_Level_Room_21_Prefab_e7c2.logic.module.ainb", 8, "OperateCompareInt")
AGE_FROM = ("DeathMountainTrail_Common_585b.logic.module.ainb", 3, "HoldIsChildhoodOrAdulthood")
TIME_FROM = ("Enemy_Guay_NightOnly_b8e8.logic.module.ainb", 1, "HoldWmGetTimeDiv")
STOCK_FROM = ("BottomOfTheWell_Level_Room_10_Prefab_0b3c.logic.module.ainb", 2, "HoldHasStockItem")
BOOTS_FROM = ("HyruleField_LakeHylia_Common_Prefab_6a9d.logic.module.ainb", 15, "HoldPlayerCheckBoots")


def parse(spec):
    """(name, value) of a check: ("hearts", 3), ("has", "bombs"), ("child", None) ...; ValueError when it is not one"""
    m = SPEC.match(spec) if isinstance(spec, str) else None
    if not m: raise ValueError("a check is hearts:N, rupees:N, tokens:N, has:bombs|bombchus|arrows|seeds|sticks, child, adult, day, night or iron")
    if m.group(1):
        lo, hi = COUNTS[m.group(1)][:2]
        n = int(m.group(2))
        if not lo <= n <= hi: raise ValueError(f"{m.group(1)} is {lo} to {hi}")
        return m.group(1), n
    if m.group(3): return "has", m.group(3)
    return m.group(4), None


def label(spec, not_=False):
    """the check in the player's words"""
    k, v = parse(spec)
    if k == "hearts": return f"Link has {v} {'heart' if v == 1 else 'hearts'} or more" if not_ else f"Link has fewer than {v} {'heart' if v == 1 else 'hearts'}"
    if k == "rupees": return f"Link has fewer than {v} {'rupee' if v == 1 else 'rupees'}" if not_ else f"Link has {v} {'rupee' if v == 1 else 'rupees'} or more"
    if k == "tokens": return f"Link has fewer than {v} Gold Skulltula {'token' if v == 1 else 'tokens'}" if not_ else f"Link has {v} Gold Skulltula {'token' if v == 1 else 'tokens'} or more"
    if k == "has": return f"Link has no {AMMO[v][1]}" if not_ else f"Link has {AMMO[v][1]}"
    say = {"child": ("Link is a child", "Link is not a child"), "adult": ("Link is an adult", "Link is not an adult"), "day": ("It is day", "It is not day"),
           "night": ("It is night", "It is not night"), "iron": ("Link wears the Iron Boots", "Link doesn't wear the Iron Boots")}[k]
    return say[1 if not_ else 0]


def _copy(game_logic, new, specs, proto):
    """the game's element `proto` (module, index, class) copied into `new`, its wired inputs made constants -> its index in `specs`"""
    from . import ainb, ainb_edit as ed, ainb_gen
    fn, idx, cls = proto
    src = ainb_gen._read(game_logic, fn)
    s = ainb_gen.import_spec(new, src, ed.decompose(src)[idx])
    if ed.element_name(new, s) != cls: raise ainb.AinbError("proto of %s is %s" % (cls, ed.element_name(new, s)))
    ainb_gen._strip(new, s, None)
    specs.append(s)
    return len(specs) - 1


def _int_into(new, specs, dst, in_name, src, out_name):
    """wire specs[dst].<in_name> (s32) to specs[src].<out_name> (s32), with the s32 plug the game's files list for it (plug type 5: the source and the input's
    name, as OperateCompareInt's Int_A has it in DodongoCavern_Level_Room_21_Prefab_e7c2 el 8)"""
    from . import ainb_edit as ed
    from .ainb import U32
    ed.connect(new, specs, dst, in_name, src, out_name, 0, 0)
    d = specs[dst]
    nm = U32.unpack_from(d.ins[0][ed.input_index(new, d, in_name, 0)], 0)[0]
    d.plugs[5] = [U32.pack(src) + U32.pack(nm)]


def read(game_logic, new, specs, spec):
    """append the game's nodes of the check `spec` to `specs` -> (element, output) that is on while it is so (oot/ainb_gen.py add_source, kind "check:<spec>")"""
    from . import ainb_edit as ed, ainb_gen
    k, v = parse(spec)
    if k in COUNTS:
        _, _, name, unit = COUNTS[k]
        g = _copy(game_logic, new, specs, INT_FROM)
        ed.set_input_string(new, specs[g], "GameDataNameInt", name)
        c = _copy(game_logic, new, specs, CMP_FROM)
        ed.set_const(new, specs[c], "Int_B", v * unit, k=0)
        _int_into(new, specs, c, "Int_A", g, "Int")
        return (c, "A_Smaller") if k == "hearts" else ainb_gen.invert(game_logic, new, specs, (c, "A_Smaller"))      # (N or more: not fewer than N)
    if k == "has":
        e = _copy(game_logic, new, specs, STOCK_FROM)
        ed.set_input_string(new, specs[e], "ActorName", f"Work/Actor/{AMMO[v][0]}.engine__actor__ActorParam.gyml")
        return e, "HasMoreThanZero"
    if k in ("child", "adult"): return _copy(game_logic, new, specs, AGE_FROM), "Childhood" if k == "child" else "Adulthood"
    if k in ("day", "night"): return _copy(game_logic, new, specs, TIME_FROM), "Day" if k == "day" else "Night"
    return _copy(game_logic, new, specs, BOOTS_FROM), "IsState"      # (iron: Boots stays the game's 1)


def menu():
    """the checks the editor offers, in its order: [{"id", "label", "arg": (least, most, the default) or None, "values": {value: words} or None}]"""
    out = [{"id": "hearts", "label": "Link has fewer than … hearts", "arg": (1, 20, 3), "values": None},
           {"id": "rupees", "label": "Link has … rupees or more", "arg": (1, 999, 100), "values": None},
           {"id": "tokens", "label": "Link has … Gold Skulltula tokens or more", "arg": (1, 100, 10), "values": None},
           {"id": "has", "label": "Link has …", "arg": None, "values": {k: v[1] for k, v in AMMO.items()}}]
    out += [{"id": s, "label": label(s), "arg": None, "values": None} for s in STATES]
    return out


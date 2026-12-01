"""THE GAME'S OWN TIES, IN PLAIN WORDS (a design decision, 2026-11-17).

A game piece is tied to others in two ways (read from all 160 layout files):
  - LINKS: a piece's own list of pointers (`Links`). 11,340 of the about 12,000 are named "Reference", so the name says nothing: what a link is FOR
    comes from the two pieces it joins, and from the spot's own `Name` when it points at a `DestinationAnchor` (FieldDungeonEntranceGo, HorsePos...).
  - LOGIC GROUPS: `AiGroups` (3,803), one logic module run on a few pieces at once, each piece under a slot name. This is where "when this, then
    that" lives. The exit's walk-in box and the exit piece are tied ONLY this way (151 of the game's 161 exits), so with links alone the box
    that sets an exit off looks tied to nothing.

link_words(), anchor_name() and group_words() give the editor a few words for each. `sure` is True only where the files show what it does (the
exit set: oot/loadzone.py; the enemy and Silver Rupee counters: oot/signals.py); the rest is read from the names and says so."""
import re

# (the source type, the link's name, the target type, the target spot's own Name) -> words, first match wins; None in a place matches anything
LINKS = [
    (r"FieldAndDungeonEntranceEventRequestActor", "Reference", r"DestinationAnchor", r"FieldDungeonEntranceGo", "Link walks out here"),
    (r"FieldAndDungeonEntranceEventRequestActor", "Reference", r"DestinationAnchor", r"HorsePos", "Epona's spot"),
    (r"ChangeBancBeforehandAnchor", None, r"FieldAndDungeonEntranceEventRequestActor", None, "Loads the next map early"),
    (r"Obj_EnemyCounter", None, r"Enemy_", None, "Opens when this is beaten"),
    (r"Obj_silverRupeeCounter", None, r"Obj_RupeeToken_Silver", None, "Counts this Silver Rupee"),
    (r"Obj_GossipStone", None, r"Obj_FairySpirit", None, "Its fairy"),
    (r"", None, r"DestinationAnchor", r"FairySpirit_AppearPoint", "Where the fairy appears"),
    (r"", None, r"DestinationAnchor", r"PlayerPos", "Where Link stands"),
    (r"EventProxyRequestActor", "EventProxyRequestLink", None, None, "Plays the scene for this"),
    (r"SwitchShutter", None, r"Obj_SwitchShutter_A", None, "Its bars"),
    (r"", None, r"PushAirWall_DoorFront", None, "Pushes Link out of the doorway"),
    (r"", None, r"DestinationAnchor", r"Camera(Plus|Minus)Z|WhirlpoolCamera|focus", "A camera spot"),
    (r"Enemy_Scrub_Business_Leaf", None, r"Enemy_Scrub_Business", None, "Its scrub"),
    (r"Obj_Gerudo_PalmTree", None, r"Obj_Gerudo_PalmFruit", None, "Its fruit"),
    (r"SoundSettingActor", None, r"Area", None, "Plays its sound in this box"),
    (r"CameraChangeAreaBox", None, r"ShowToCameraPoint", None, "The camera looks here"),
    (r"Obj_MovableBox", None, r"Obj_Gimmick_AnswerPosAnchor", None, "Where this block must go"),
    (r"TombstoneDropManagementActor", None, r"Obj_Tombstone", None, "Drops for this grave"),
    (r"Obj_SongOfTimeSign", None, r"Obj_SongOfTimeBlock", None, "Its Song of Time block"),
    (r"SupplyItemResetSystemActor", None, None, None, "Puts this back when Link runs short"),
    (r"EventRequestActor|EventProxyRequestActor", None, r"DestinationAnchor", None, "A spot its scene uses"),
    (r"EventRequestActor|EventProxyRequestActor", None, None, None, "Its scene uses this"),
]
_LINKS = [(re.compile(s), n, re.compile(d) if d else None, re.compile(a) if a else None, w) for s, n, d, a, w in LINKS]
NAMED = {"ForSale": "Sold here", "Scaffold": "Stands on this", "BreakTarget": "Breaks this", "FloorOmen": "The next tile to fly", "Plant": "Its plant",
         "RespawnFlagSyncLink": "Comes back with this", "AroundStagePos": "A spot it moves around", "AroundElderPos": "A spot it moves around",
         "FrozenInIce": "Frozen in this ice", "FairyMoveTarget": "Where the fairy flies"}
SURE_LINKS = {"Link walks out here", "Loads the next map early", "Opens when this is beaten", "Counts this Silver Rupee"}

# a DestinationAnchor's own Name -> what the spot is
ANCHORS = [(r"FieldDungeonEntranceGo", "Exit walk-out spot"), (r"HorsePos", "Epona's spot"), (r"Camera(Plus|Minus)Z|WhirlpoolCamera|focus", "Camera spot"),
           (r"SwapRestartPosAnchor", "Restart point"), (r"FairySpirit_AppearPoint", "Fairy spot"), (r"PlayerPos", "Link's spot"),
           (r"HidingHole_", "Hidden hole spot"), (r"^TBox$", "Chest spot"), (r"ReturnHome", "Way-home spot"), (r"^(PL_)?Point\d+$|^\d+$|WayPoint", "Scene spot")]
_ANCHORS = [(re.compile(p), w) for p, w in ANCHORS]

# a logic module's name (its hash tail cut off) -> (title, what it does, sure)
GROUPS = [
    (r"^Common_FieldDungeonEntranceSet", "Walk-in exit", "Link walks into the box, and the exit takes Link to the next map.", True),
    (r"_Prefab|_Common$|_Level_|^Logic/Root/", "Map logic", "Logic written for this map alone. The editor can't read what it does yet.", False),
    (r"^Gimmick_AreaContact_FallDown_Item", "Fall-out box (items)", "What falls in here comes back (read from its name).", False),
    (r"^Gimmick_AreaContact_FallDown", "Fall-out box", "Link falling in here is put back on solid ground (read from its name).", False),
    (r"^InvalidateRestartArea", "No restart here", "Link is not put back here after a fall (read from its name).", False),
    (r"^SwapRestartPos", "Restart point swap", "Changes where Link is put back after a fall (read from its name).", False),
    (r"^GossipStoneWithFairySpirit", "Gossip Stone fairy", "The Gossip Stone and the fairy that comes out of it (read from its name).", False),
    (r"Skulltula", "Gold Skulltula", "When the Gold Skulltula shows (read from its name).", False),
    (r"^Gimmick_AutoSave", "Auto-save", "The game saves when Link gets here (read from its name).", False),
    (r"SignBoard|Signboard|^Obj_GuidePost", "Sign", "Reading the sign (read from its name).", False),
    (r"SwitchShutterSet", "Switch opens bars", "A switch opens the bars (read from its name).", False),
    (r"MagicBean", "Magic bean", "The magic bean patch and its leaf (read from its name).", False),
    (r"^HorseMoveSafety", "Epona safety", "Keeps Epona out of trouble here (read from its name).", False),
    (r"^Common_LinkBedSet", "Link's bed", "Link's bed (read from its name).", False),
    (r"MiniGame", "Minigame", "A minigame's parts (read from its name).", False),
    (r"^Enemy_Scrub", "Deku Scrub", "A Deku Scrub and its parts (read from its name).", False),
    (r"FireWallTrap", "Fire wall trap", "A wall of fire (read from its name).", False),
    (r"Whirlpool", "Whirlpool", "A whirlpool (read from its name).", False),
]
_GROUPS = [(re.compile(p), t, e, s) for p, t, e, s in GROUPS]


def words(name):
    """a game name in words: FieldDungeonEntranceGo -> Field Dungeon Entrance Go"""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(name)).replace("_", " ").strip()


def link_words(src, name, dst=None, dst_name=None):
    """what one link is for, said from the piece that has it: (words, sure)"""
    dst, dst_name = dst or "", dst_name or ""
    for s, n, d, a, w in _LINKS:
        if not s.search(src): continue
        if n and n != name: continue
        if d and not d.search(dst): continue
        if a and not a.search(dst_name): continue
        return w, w in SURE_LINKS
    if name in NAMED: return NAMED[name], False
    if name in ("Reference", "", None): return "Linked", False
    return words(name), False


def anchor_name(name):
    """a DestinationAnchor's plain name from its own Name, or None"""
    if not isinstance(name, str) or not name: return None
    for p, w in _ANCHORS:
        if p.search(name): return w
    return None


def module_stem(logic):
    """Logic/Module/<Folder>/<Name>_3b74.logic.module.ain -> <Name>"""
    s = str(logic or "")
    if s.startswith("Logic/Root/"): return re.sub(r"\.logic.*$", "", s)
    s = s.rsplit("/", 1)[-1]
    s = re.sub(r"\.logic.*$", "", s)
    return re.sub(r"_[0-9a-f]{4}$", "", s)


def group_words(logic):
    """(title, what it does, sure) for a logic group's module"""
    stem = module_stem(logic)
    for p, t, e, s in _GROUPS:
        if p.search(stem): return t, e, s
    return words(stem), "The game's own logic named %s. What it does is not read yet." % stem, False


def groups_of(root, file):
    """the logic groups of one layout file: [{id, logic, title, explain, sure, members: [{hash, slot}]}]"""
    out = []
    for g in (root.get("AiGroups") or []):
        if not isinstance(g, dict): continue
        logic = g.get("Logic") or g.get("Meta") or ""
        t, e, s = group_words(logic)
        mem = [{"hash": f"0x{int(r.get('Reference', 0)):016x}", "slot": str(r.get("Id") or "")} for r in (g.get("References") or []) if isinstance(r, dict)]
        if not mem: continue
        out.append({"id": f"{file}:{int(g.get('Hash', len(out))):x}", "logic": module_stem(logic), "title": t, "explain": e, "sure": s, "members": mem})
    return out

"""The Maker controller: every placed enemy goes through one small generated logic module, the same way (MAKER.md 29). NOT run in game: everything here is untested until a game test proves it.

The brain map (tasks/ENEMIES.md "Brain map", from the files) shows that everything that reaches an enemy's fighting brain from outside is: creation (the slot's `Logic_Create`),
the slot's class inputs (`IsActive`, `IsWait`, ...), five placement keys, a rail, a room, and which actor it is. The game does exactly this itself: every group module of a room is a
few nodes feeding the enemy slot's named inputs and nothing inside the brain. So each enemy the editor adds is given a module and a group like the game's:

    [sources: When pieces, or a Link-near zone]  ->  AND  ->  its slot `Logic_Create`        (created: always / when ... / when Link comes near)
    the slot's class inputs driven to the values a placed enemy needs (DRIVES)                (awake: the Wallmaster's IsActive, the Poe's IsBoot, ...)
    a room policy on the placement (`DefaultDungeonRoomIndex`, or `IsDungeonRoomCheckDisable`; Builder.place_in_rooms)
    its rail (oot/rail.py, the Moblin always), its guard range and size (oot/enemyset.py `tune`), visible / Lens-only (the option that picks `Enemy_X_Truth`)

The slot is the one of the enemy's own logic class (`ActorParam.Components.ActorLogicNodeRef`: `ActorLogicEnemyKeese`, `ActorLogicWallmaster`, ... 23 classes; an actor
with none is a `ActorLogicSimpleActor`), copied from the smallest game module that has one (`CLASS_PROTOS`), with every input that was wired there made a constant: created (1), deleted
(0), respawn (0), the class inputs 0, then the ones in `DRIVES`. The module is written plain to `Logic/MkEnemy_<id>.logic.module.ainb` (or `MkTrig_<id>` when a trigger made it) and the
enemy goes into the Static layout with one `AiGroups` entry (`Id` = the slot's InstanceName): where the game keeps every grouped enemy (795 of 795).

Switch it off for one enemy with `"controller": false` on its `add`; `ENABLED = False` turns it off everywhere (the enemies are then placed free in Dynamic as before).
`GET /api/enemybrain[?type=Enemy_X]` serves the per-enemy table: class, what is driven, what the controller creates it from, and the notes.
"""
import hashlib

from . import byml, enemyset
from .build import W, hexh, mod_key

ENABLED = True
CLASS_PROTOS = {   # logic class -> (the smallest game module that has a slot of it, the element's index): read from every module of the game
    "ActorLogicAnubis": ("Enemy_Anubis_Set_4d6e.logic.module.ainb", 2),
    "ActorLogicBongoBongoHand": ("Enemy_DungeonBoss_BongoBongo_Prefab_c62d.logic.module.ainb", 0),      # (Bongo Bongo's two hands: his prefab only)
    "ActorLogicEnemyAmos": ("SpiritTemple_Level_Room_02_Prefab_7258.logic.module.ainb", 9),
    "ActorLogicEnemyBubbleBase": ("ForestTemple_Level_Room_08_Prefab_b1a4.logic.module.ainb", 0),
    "ActorLogicEnemyDungeonBossGohma": ("Enemy_DungeonBoss_Gohma_Prefab_b75b.logic.module.ainb", 0),      # (the bosses' own classes: each in ONE game module, its prefab; 2026-11-28, tasks/atlas/bosses.md)
    "ActorLogicEnemyDungeonBossPhantomGanon": ("EnemyDungeonBossPhantomGanondorf_0ece.logic.module.ainb", 0),
    "ActorLogicEnemyDungeonBossVolvagia": ("Enemy_DungeonBoss_Volvagia_Main_e0cf.logic.module.ainb", 0),
    "ActorLogicEnemyDungeonBossGanondorf": ("Enemy_DungeonBoss_Ganondorf_Prefab_f52a.logic.module.ainb", 0),      # (Ganondorf, Ganon, Big Octo: each class in its prefab only; Nabooru, Meg: the dungeon room's module, the smaller one is the Dream stage's root)
    "ActorLogicEnemyGanon": ("Enemy_DungeonBoss_Ganon_Prefab_4524.logic.module.ainb", 1),
    "ActorLogicEnemyMiddleBossBigOcto": ("Enemy_MiddleBoss_BigOcto_Prefab_076e.logic.module.ainb", 0),
    "ActorLogicEnemyMiddleBossIronKnuckleNabooru": ("SpiritTemple_Level_Room_33_Prefab_b8ec.logic.module.ainb", 3),
    "ActorLogicPoeMeg": ("ForestTemple_Level_Room_02_Prefab_7182.logic.module.ainb", 8),
    "ActorLogicEnemyGuayFixed": ("Enemy_Guay_NightOnly_b8e8.logic.module.ainb", 0),
    "ActorLogicEnemyJabuTentacle":("InsideJabuJabuBelly_Level_Room_10_Prefab_5540.logic.module.ainb", 4),
    "ActorLogicEnemyKeese": ("IceCavern_Level_Room_10_Prefab_de1c.logic.module.ainb", 3),
    "ActorLogicEnemyKotakeKoumeTwinrova": ("Enemy_DungeonBoss_Twinrova_Prefab_6165.logic.module.ainb", 0),
    "ActorLogicEnemyReDead": ("ShadowTemple_Level_Room_B2F_B_Prefab_3238.logic.module.ainb", 4),
    "ActorLogicEnemyShellBlade": ("WaterTemple_Level_Room_03_Prefab_59e7.logic.module.ainb", 0),
    "ActorLogicEnemySkulltula": ("HidingHole_Level_Hole_06_Prefab_595b.logic.module.ainb", 1),
    "ActorLogicEnemySkulltulaGold": ("Gimmick_AllDay_Skulltula_115c.logic.module.ainb", 1),
    "ActorLogicEnemySpike": ("WaterTemple_Level_Room_18_Prefab_944d.logic.module.ainb", 0),
    "ActorLogicEnemyStingerUnderWater": ("WaterTemple_Level_Room_04_Prefab_fb64.logic.module.ainb", 0),
    "ActorLogicEnemyTektite": ("HidingHole_Level_Hole_03_Prefab_596b.logic.module.ainb", 1),
    "ActorLogicEnemyTrickyDoor": ("SpiritTemple_Level_Room_30_Prefab_21e0.logic.module.ainb", 5),
    "ActorLogicFloorTile": ("FireTemple_Level_Room_18_Prefab_37dc.logic.module.ainb", 1),
    "ActorLogicMoblin": ("SacredForestMeadow_Adult_Prefab_3bb0.logic.module.ainb", 0),
    "ActorLogicPoeBase": ("Graveyard_Common_c423.logic.module.ainb", 2),
    "ActorLogicPoeSisters": ("ForestTemple_Level_Room_12_Prefab_5266.logic.module.ainb", 2),
    "ActorLogicScrubDekuBrothers": ("HidingHole_Level_Hole_01_Prefab_8f2e.logic.module.ainb", 0),
    "ActorLogicSimpleActor": ("DodongoCaven_LavaSet_599f.logic.module.ainb", 0),
    "ActorLogicSimpleEnemy": ("Enemy_Scrub_Business_Set_01_d7f2.logic.module.ainb", 0),
    "ActorLogicWallmaster": ("ForestTemple_Level_Room_26_Prefab_2214.logic.module.ainb", 1),
}
FALLBACK = "ActorLogicSimpleActor"
DRIVES = {   # class -> {slot input: value}: what a placed enemy needs (the brain map: the inputs nothing drives in our builds, 2026-11-12). All untested.
    "ActorLogicWallmaster": {"IsActive": 1},         # never leaves the ceiling without it
    "ActorLogicEnemySpike": {"IsActive": 1},         # the spike ball is inactive until a module says so
    "ActorLogicPoeBase": {"IsBoot": 1},              # the Poe is "booted" by its room's module
    "ActorLogicEnemyGuayFixed": {"IsAppear": 1},     # the crow is shown by its room's module
    "ActorLogicEnemyBubbleBase": {"IsEnable": 1},    # the bubbles are enabled by their room's areas
    "ActorLogicFloorTile": {"IsActivate": 1},        # the floor tile is activated by its room
    "ActorLogicMoblin": {"IsWait": 0},               # not waiting: its patrol runs (it needs a rail: Builder.place_in_rooms)
    "ActorLogicEnemyMiddleBossIronKnuckleNabooru": {"IsStartBattle": 1},      # she leaves her throne only on it (Spirit Temple: her intro event played; Dream stage: Link stepped into the arena)
    "ActorLogicPoeMeg": {"IsStartForceBattle": 1},      # the Dream stage's constant (the Forest Temple drives it from its candle puzzle)
    "ActorLogicEnemyDungeonBossGohma": {"EntryBossRoom": 1},      # her brain leaves its first wait only on it (QueryLogicGetBool EntryBossRoom; her prefab drives it from the shut-in box)
}
NOTES = {
    "ActorLogicWallmaster": "IsActive is driven true: without it the Wallmaster never leaves the ceiling.",
    "ActorLogicMoblin": "The spear Moblin's brain is its patrol: it needs a drawn path (a rail), and IsWait stays false.",
    "ActorLogicEnemySpike": "IsActive is driven true.",
    "ActorLogicPoeBase": "IsBoot is driven true.",
    "ActorLogicEnemyGuayFixed": "IsAppear is driven true.",
    "ActorLogicEnemyBubbleBase": "IsEnable is driven true; the game's room areas drive IsAppearAction and the rest, which are left off.",
    "ActorLogicEnemyAmos": "No class input is driven: the Armos wakes when Link comes near, as in the game.",
    "ActorLogicEnemyTektite": "No class input is driven (the game drives ActiveGimic and AreaHit_01..08 from room areas).",
    "ActorLogicEnemyReDead": "No class input is driven (a coffin wait is not used).",
    "ActorLogicEnemyKeese": "IsSpJumpOut stays off.",
    "ActorLogicEnemyMiddleBossIronKnuckleNabooru": "IsStartBattle is driven true (Link is in her arena from the start), as the Dream stage drives it when Link steps in.",
    "ActorLogicPoeMeg": "IsStartForceBattle is driven true, as in the Dream stage. IsLeaveBattleArea (Link left her arena) stays off.",
    "ActorLogicEnemyDungeonBossGanondorf": "No class input is driven. His outputs (IsLightArrowChanceTime, ...) drive his prefab's floor and pots; nothing takes them here yet.",
    "ActorLogicEnemyGanon": "IsStartSecondHalfBattle stays off, as in his prefab.",
    "ActorLogicEnemyMiddleBossBigOcto": "No class input is driven. His Rotate / ReverseRotate outputs turn the game's lift under him; nothing takes them here yet.",
    "ActorLogicBongoBongoHand": "No class input is driven. Each hand's IsBeatDrum output makes the game's drum floor bounce Link; nothing takes it here yet.",
    "ActorLogicEnemyDungeonBossGohma": "EntryBossRoom is driven true (Link is in her room from the start): she then waits on her ceiling until Link looks at her eye, as in the game.",
    "ActorLogicEnemyDungeonBossVolvagia": "No class input is driven. Her outputs FallRockActivate / FallRockEffectActivate drive the game's falling-rock manager; nothing takes them here yet.",
    "ActorLogicEnemyDungeonBossPhantomGanon": "No class input is driven. His IsFlyingBattleEnv output drives his paintings and the second-half look; nothing takes it here yet.",
}
_classes = {}


def logic_class(game, t):
    """the logic class of enemy `t`'s slot (its actor's own `ActorLogicNodeRef`), the plain slot when the game has no module with one"""
    base = enemyset.base_of(t) or t
    if base not in _classes:
        cls = None
        try:
            files = enemyset._files(game, base)
            if files is not None:
                comps, _ = enemyset._components(files, base)
                ref = (comps or {}).get("ActorLogicNodeRef")
                if ref: cls = str(ref).rsplit("/", 1)[-1].rsplit(".", 1)[0]
        except Exception:
            cls = None
        _classes[base] = cls if cls in CLASS_PROTOS else FALLBACK
    return _classes[base]


def record(game, t):
    """the controller's table row for enemy `t` (GET /api/enemybrain)"""
    cls = logic_class(game, t)
    return {"type": t, "slot": cls, "drives": dict(DRIVES.get(cls, {})), "created": ["always", "when", "near"], "room": "DefaultDungeonRoomIndex or IsDungeonRoomCheckDisable",
            "rail": enemyset.patrol_ok(game, enemyset.base_of(t) or t), "needsPath": (enemyset.base_of(t) or t) in enemyset.ALWAYS_PATROL,
            "note": NOTES.get(cls, "Only created / deleted / respawn are driven."), "proven": "no"}


def routes(ApiError, game):
    """GET /api/enemybrain[?type=Enemy_X]: the controller's table row of an enemy, or of every kit enemy"""
    def get(q, body):
        t = q.get("type")
        if t:
            if not enemyset.is_enemy(t) or not enemyset.facts(game, t)["pack"]: raise ApiError(404, "no-enemy", f"{t} is not an enemy the game has")
            return 200, record(game, t)
        from . import kit
        types = sorted({p["type"] for p in kit.load()["pieces"] if enemyset.is_enemy(p["type"])})
        return 200, {"enabled": ENABLED, "enemies": {x: record(game, x) for x in types}}
    return {("GET", "/api/enemybrain"): get}


def module(b, name, t, enemy_id, sources, combine="and", latch=False, extra=None):
    """the controller module of enemy `t` -> (bytes, 'Logic/<name>.logic.module.ainb'); `sources` [(kind, id)] make it appear (none: always)"""
    from . import ainb_gen
    import os
    cls = logic_class(b.game, t)
    return ainb_gen.make_enemy_module(os.path.join(b.game.folder, "romfs", "Logic"), name, cls, CLASS_PROTOS[cls], enemy_id, sources, {**DRIVES.get(cls, {}), **(extra or {})}, combine, latch)


def attach(b, lay, h, w, a, sources, cid, made, touched, name, warn=None, combine="and", latch=False):
    """give the placed enemy `a` (hash h, in layout file w) its controller: the module (written plain), the group (Static layout) naming the enemy's slot and the sources' slots.
    `sources` [(hash, kind, file, actor)] (kind: the slot kinds of oot.ainb_gen; their pieces are moved to Static with it). -> the group's hash"""
    if "Static" not in lay.root: raise ValueError(f"{lay.id} has no Static layout to put the group in")
    from .logic_general import _to_static
    pieces = [(sh, sw, sa) for sh, _, sw, sa in sources] + [(h, w, a)]
    _to_static(lay, pieces, touched)
    ids = [f"Src{i:02d}_{hexh(sh)[-6:]}" for i, (sh, _, _, _) in enumerate(sources)]
    tid = f"Target_{hexh(h)[-6:]}"
    data, rel = module(b, name, str(a["Gyaml"]), tid, [(k, i) for (_, k, _, _), i in zip(sources, ids)], combine, latch, getattr(b, "extra_drives", {}).get((lay.id, h)))
    b.extra_files[rel] = (data, None, None)
    group = b.fresh_hash(lay, f"{cid}#group", made)
    made[f"{cid}#group"] = group
    refs = [{"Id": i, "Path": i, "Reference": byml.U64(sh)} for i, (sh, _, _, _) in zip(ids, sources)]
    refs.append({"Id": tid, "Path": tid, "Reference": byml.U64(h)})
    lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (name, name), "References": refs})
    return group


def control_the_rest(b, lay, touched, skip, made):
    """after all changes: every enemy the document added that no group controls yet gets its controller ("always created"); `skip`: hashes opted out. (log lines)"""
    from .logic_general import _in_group
    out = []
    if not ENABLED: return out
    for h, what in list(touched.items()):
        if what != "add" or h in skip: continue
        w, a = lay.find(h)
        if a is None or not str(a["Gyaml"]).startswith("Enemy_") or "Static" not in lay.root: continue
        if _in_group(lay, h): continue
        name = "MkEnemy_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{h}".encode(), digest_size=4).hexdigest()
        attach(b, lay, h, w, a, [], f"brain{h:x}", dict(made), touched, name)   # (a copy: the controller's group is not one of the hashes the editor is told about)
        out.append(f"{a['Gyaml']} {hexh(h)}: its controller {name}")
    return out

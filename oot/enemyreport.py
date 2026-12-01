"""Enemy reports and orders: a placed enemy that a Logic wire listens to (a Trigger) or gives orders to (an Action) talks with the Logic through saved Bools
that its own AI sets and reads.

The game's room logic can only ask an enemy whether it is dead, alive or fighting (the enemy slots ActorLogicSimpleEnemy etc. have no other outputs: all 1,822
logic modules of the game checked). Whether it was hit, hurt, stunned, how much life it has left, what hit it, whether it has noticed Link, are known only
inside the enemy's own AI; and only its own AI can change its life, stun it or calm it. So an enemy a wire uses is built as its own copy (oot/enemyset.py
variant_pack, key "report") whose AI files gain the few nodes each check or order needs. Not intrusive (a design decision, 2026-11-19): the copy only
ADDS nodes; nothing the enemy did before changes, only what a wire asks for is written, and enemies no wire uses are not touched.

THE FILES [files] (every enemy kind of the kit surveyed 2026-11-25; `scan`): Actor -> BSARef (BSAParam, fields may sit on its $parent) ->
  - SchedulerParamPath -> InterruptSeqParam -> InterruptSeqAinPath: the hit-reaction file (`Work/AI/Root/X.ain` = pack path `AI/X.ainb`; in the actor's pack or,
    for most kinds, the shared `AI/EnemyCommon.interruptseq.root.ainb` of Pack/AI.Global.Product.111.pack.zs). Its root picks a reaction
    (SelectorBSAInterruptAction: children YesInterrupt / NoInterrupt, its s32 output the ActionVerb picked) and runs a state (t500) whose Enter (a t3) starts the
    reaction. The Stalfos: pick 19, state 20, Enter 28; EnemyCommon: 7, 8, 0; the Wolfos's state sits under a Sequential (pick 15, state 16, Enter 24).
  - UtilityAinPath: the enemy's always-running file (its "utility" root, one command; the Stalfos's root is a t3 of ten always-running branches).
  - ActionSlotMainAin: the action file, whose commands are every move the kind can do ("InterruptFrozen", "BasicAttack:Chance" ...): which reactions it has.
TRIGGERS (`want`; the hit-reaction file, one t3 (its children all at once: the Stalfos's own element 17) appended to the reaction's Enter, so it
  runs at the start of every reaction):
  hit          _Hit          every reaction (a block with the shield too)
  damaged      _Damaged      it lost life (QueryLifeIsExternalDamaged)
  hp:N         _HpBelow_N    after a hit its life is N or less
  hp%:P        _HpPct_P      after a hit its life is P% of its full life or less (N worked out from the copy's own full life at build: Logic's percent)
  el:n / ty:n  _El_n / _Ty_n the hit's element / damage type (tasks/DAMAGE_PROBE.md), only on a hit that hurts (QueryDamageCalculatorGetDamage IsHit)
  reactions: the ActionVerb the reaction picked (the game's ActionVerb table [program], names in VERBS); only kinds whose action file has one of them:
  stunned (InterruptParalyze 149, InterruptSleepParalysis 239, InterruptLightChemical 152: the Deku Nut's flash, the Scrub's own hit file forces 152 on a
  Deku Nut hit), frozen (148), burning (Combust 147), shocked (222), down (Down 165, DownDamage 224), guard (it blocked: Guard 142, GuardAndRiposte 143,
  CrouchGuard 81, GuardJustRepelled 145), guardbreak (144), repelled (it bounced off: 146), smash (knocked flying: Smash 137, HugeHit 136),
  weakpoint (WeakPointHit 139, CriticalHit 140).
  aware / calm (the always-running file): its brain state has the Battle attribute (QueryBSAIsBrainVerbAttribute Attribute 0: the brain-verb attribute
  bit 0 is 'Battle', hashnames; the Tentacle's and Bubble's own files ask it the same way). aware = it starts fighting (SelectorBoolTrigger on it), calm =
  it stops after fighting (a SelectorBoolTrigger on the inverse, only once it was fighting: our own flag _InFight remembers that).
ORDERS (`order`; the Logic turns ZelMk_En_<id>_Do_<X> on, the enemy does it once and turns it off):
  in the always-running file, one branch each, the game's own pattern (the Stalfos's element 15: SelectorBoolTrigger -> its one-shots, else a dummy that
  never ends): dmg:N (heal -N; the death request when that reaches 0), heal:N (heal N; the game stops at the full life), life:N (heal N - life),
  full (full life), kill (OneShotDeathRequestDeath 1 LifeDepleted_Normal: the enemy's own death procedure; life 0 does not kill), guard_on / guard_off (OneShotLifeSetInvincible: hits do nothing), blind / see (OneShotPerceptionSetEnableOrDisable, its senses only: it can't see Link),
  calm (OneShotBSABrainVerbSetter ReturnToHomePosition: it goes home), angry (Common.MinimumPerceptionSetTarget.module, as BossCommon.TargetBaseProcCheck
  calls it: it takes Link as its target and fights).
  in the hit-reaction file: stun, down, freeze, burn, shock, flinch, smash: the reaction asked for (the ScrubDeku's own way: the pick's NoInterrupt child,
  a selector that keeps its busy child, runs ExecuteBSASetInterruptActionVerb until the pick plays it); the order's flag goes off at that reaction's
  Enter. Only a reaction the kind has.
  The life: OneShotLifeSetOwnLife's SetType as the game's own event commands use it (NpcCommon.event.root): 0 heals by SetValue (EventTriggerHealLife),
  1 fills (HealLifeMax), 2 / 3 raise / lower the full life (SetMaxLife). There is no "set to" (seen 2026-11-25: life 3 built as SetType 0 healed 3).
Flags: ZelMk_En_<8 hex>_<name>; the id is blake2b of savedflags key / layout id / hash (`placed_id`). A check's flag only ever turns true here: the Logic
reads and clears it. Reset 1 (cleared when Link leaves the map) or 8 when the wire stays done.
Nodes are copies of the game's own (PROTOS: file and element of each). New query nodes get the game's query ids (oot/ainb_edit.py relink).
Built from the files; what is seen in the game is in tasks/atlas/areas/ai_brains.md."""
import hashlib
import struct

from . import ainb, ainb_edit as ed, byml
from .ainb import U32

# the kinds whose hit reaction is laid out as the game's (a pick, a state, its Enter) and rebuilds byte for byte: `scan` over the kit, 2026-11-25
# (test_enemyreport checks it against the files). Not here: the kinds with no AI of their own (Beamos, Anubis, the flying pots, the Spike, the Shabom,
# Gohma's egg, the Tailpasaran, the Tricky Doors, the Crazy Floor Tile, the flat Poe, the forest-stage Scrubs).
KINDS = frozenset((
    "Enemy_Amos", "Enemy_BabyDodongo", "Enemy_Bari", "Enemy_Biri", "Enemy_Bubble_Blue", "Enemy_Bubble_Green", "Enemy_Bubble_Red", "Enemy_Bubble_White",
    "Enemy_DeadHand", "Enemy_DeadHand_Hand", "Enemy_Dekubaba", "Enemy_Dekubaba_Withered", "Enemy_Dinolfos", "Enemy_Dodongo", "Enemy_DungeonBoss_BongoBongo",
    "Enemy_DungeonBoss_Barinade", "Enemy_DungeonBoss_Dodongo", "Enemy_DungeonBoss_Ganon", "Enemy_DungeonBoss_Ganondorf", "Enemy_DungeonBoss_Gohma", "Enemy_DungeonBoss_Kotake",
    "Enemy_DungeonBoss_Koume", "Enemy_DungeonBoss_Morpha", "Enemy_DungeonBoss_PhantomGanon", "Enemy_DungeonBoss_Twinrova", "Enemy_DungeonBoss_Volvagia",
    "Enemy_Floormaster", "Enemy_Floormaster_Little", "Enemy_Freezard", "Enemy_Gibdo", "Enemy_Gohma_Larva", "Enemy_Guay_Boss", "Enemy_Guay_Fixed",
    "Enemy_IronKnuckle_Black", "Enemy_IronKnuckle_Silver", "Enemy_IronKnuckle_White", "Enemy_Keese", "Enemy_Keese_Fire", "Enemy_Keese_Ice", "Enemy_Leever_Big", "Enemy_Leever_Fixed", "Enemy_LikeLike", "Enemy_Lizalfos",
    "Enemy_MiddleBoss_BigOcto", "Enemy_MiddleBoss_DarkLink", "Enemy_MiddleBoss_FlareDancer", "Enemy_MiddleBoss_GerudoThief",
    "Enemy_MiddleBoss_IronKnuckle_Nabooru", "Enemy_MiddleBoss_Lizalfos", "Enemy_MiddleBoss_Poe_Meg", "Enemy_Moblin", "Enemy_Moblin_Club", "Enemy_Octorok",
    "Enemy_Peahat", "Enemy_Peahat_Larva_Independent", "Enemy_Poe", "Enemy_Poe_Amy", "Enemy_Poe_Beth", "Enemy_Poe_Big", "Enemy_Poe_Hyrule", "Enemy_Poe_Joelle",
    "Enemy_Poe_Sharp", "Enemy_ReDead", "Enemy_Scrub_Business", "Enemy_Scrub_Deku", "Enemy_Scrub_Mad", "Enemy_ShellBlade", "Enemy_SkullKid", "Enemy_Skulltula",
    "Enemy_Skulltula_Gold", "Enemy_Skullwalltula", "Enemy_Stalchild", "Enemy_Stalchild_Big", "Enemy_Stalfos", "Enemy_Stinger", "Enemy_Tektite_Blue",
    "Enemy_Tektite_Red", "Enemy_Tentacle_Blue", "Enemy_Tentacle_Green", "Enemy_Tentacle_Red", "Enemy_TorchSlug", "Enemy_Wallmaster", "Enemy_Wolfos",
    "Enemy_Wolfos_White"))
NOT_YET = "This enemy can't tell the Logic what happens to it yet: its hit reaction is laid out differently."
NO_AI = "This enemy has no AI file of its own to tell the Logic what happens to it."
NO_UTIL = "This enemy's always-running AI file is laid out differently, so it can't take orders or say when it notices Link."
RESET_MAP, RESET_STAYS = 1, 8
ELEMENTS, TYPES = 15, 18      # (the highest element and damage type numbers: tasks/DAMAGE_PROBE.md)

# ActionVerb numbers [program: the ActionVerb table, image.bin 0x3eeb290] of the reactions used here
VERBS = {81: "InterruptCrouchGuard", 134: "InterruptSmallHit", 136: "InterruptHugeHit", 137: "InterruptSmash", 139: "InterruptWeakPointHit",
         140: "InterruptCriticalHit", 142: "InterruptGuard", 143: "InterruptGuardAndRiposte", 144: "InterruptGuardBreak", 145: "InterruptGuardJustRepelled",
         146: "InterruptRepelled", 147: "InterruptCombust", 148: "InterruptFrozen", 149: "InterruptParalyze", 152: "InterruptLightChemical",
         165: "InterruptDown", 222: "InterruptShock", 224: "InterruptDownDamage", 239: "InterruptSleepParalysis"}
# check -> (flag tail, the verbs that mean it, the plain words of a refusal)
VERB_CHECKS = {
    "stunned": ("Stunned", (149, 239, 152), "be stunned"), "frozen": ("Frozen", (148,), "be frozen"), "burning": ("Burning", (147,), "catch fire"),
    "shocked": ("Shocked", (222,), "be shocked"), "down": ("Down", (165, 224), "be knocked down"),
    "guard": ("Guard", (142, 143, 81, 145), "block"), "guardbreak": ("GuardBreak", (144,), "have its guard broken"),
    "repelled": ("Repelled", (146,), "bounce off"), "smash": ("Smash", (137, 136), "be knocked flying"),
    "weakpoint": ("WeakPoint", (139, 140), "be hit on a weak point")}
PLAIN = {"hit": "Hit", "damaged": "Damaged", "aware": "Aware", "calm": "Calm"}
UTIL_CHECKS = ("aware", "calm")
# order -> flag tail (N added for the numbered ones); the forced reactions: order -> (verbs, first the kind has, words)
ORDERS = {"full": "Full", "kill": "Kill", "guard_on": "GuardOn", "guard_off": "GuardOff", "blind": "Blind", "see": "See", "calm": "Calm", "angry": "Angry"}
NUM_ORDERS = {"dmg": "Dmg_", "heal": "Heal_", "life": "Life_"}
FORCE = {"stun": ("Stun", (149, 152, 239), "be stunned"), "down": ("Down", (165,), "be knocked down"), "freeze": ("Freeze", (148,), "be frozen"),
         "burn": ("Burn", (147,), "catch fire"), "shock": ("Shock", (222,), "be shocked"), "flinch": ("Flinch", (134,), "flinch"),
         "smash": ("Smash", (137,), "be knocked flying")}
BRAIN_HOME, BRAIN_BATTLE = "ReturnToHomePosition", "LandBattle"      # (brain verbs, by name: the scheduler's rows are murmur3 of these)
MAX_N = 9999

# the game's own nodes copied: name -> (pack: an actor pack or "@global", file, element, the node's name)
PROTOS = {
    "write": ("Enemy_Scrub_Deku_Brothers", "AI/Scrub_Deku_Brothers.action.interruptsmallhit.module.ainb", 47, "OneShotSetNonStructGameDataBool"),
    "yes_no": ("Enemy_Scrub_Deku_Brothers", "AI/Scrub_Deku_Brothers.action.interruptsmallhit.module.ainb", 30, ""),
    "dmg_type": ("Enemy_Scrub_Deku_Brothers", "AI/Scrub_Deku_Brothers.action.interruptsmallhit.module.ainb", 34, "QueryGetLastDamageTypeFromExternalDamageCalculator"),
    "is_hit": ("Enemy_Tektite_Red", "AI/Enemy_Tektite.action.InterruptHammer.module.ainb", 20, "QueryDamageCalculatorGetDamage"),
    "verb_sel": ("Enemy_Stalfos", "AI/Enemy_Stalfos.interruptseq.root.ainb", 0, ""),
    "life_sel": ("Enemy_Stalfos", "AI/Enemy_Stalfos.interruptseq.root.ainb", 1, "SelectorMathLessOrEqualS32"),
    "life": ("Enemy_Stalfos", "AI/Enemy_Stalfos.interruptseq.root.ainb", 2, "QueryGetLife"),
    "element": ("Enemy_Stalfos", "AI/Enemy_Stalfos.interruptseq.root.ainb", 3, "QueryGetLastDamageIsOnDamageElementFromExternalDamageCalculator"),
    "damaged": ("Enemy_Stalfos", "AI/Enemy_Stalfos.interruptseq.root.ainb", 8, "QueryLifeIsExternalDamaged"),
    "seq": ("Enemy_Stalfos", "AI/Enemy_Stalfos.interruptseq.root.ainb", 17, ""),
    "ok": ("Enemy_Stalfos", "AI/Enemy_Stalfos.interruptseq.root.ainb", 31, "ExecuteGenericSetResultSuccess"),
    "all": ("@global", "AI/Enemy_Stalfos.utility.root.ainb", 0, ""),
    "trigger": ("@global", "AI/Enemy_Stalfos.utility.root.ainb", 15, "SelectorBoolTrigger"),
    "dummy": ("@global", "AI/Enemy_Stalfos.utility.root.ainb", 17, "ExecuteGenericDummyAction"),
    "read": ("@global", "AI/Kokko.action.getangry.module.ainb", 128, "QueryGetNonStructGameDataBool"),
    "set_life": ("@global", "AI/NpcCommon.event.root.ainb", 249, "OneShotLifeSetOwnLife"),
    "sub": ("@global", "AI/DungeonBossCommon.action.interruptchancetime.module.ainb", 44, "QueryMathSubS32"),
    "add": ("@global", "AI/NpcCommon.AddDamageCount.module.ainb", 1, "QueryMathAddS32"),
    "invincible": ("@global", "AI/Scrub_Deku.action.interruptsmallhit.module.ainb", 22, "OneShotLifeSetInvincible"),
    "senses": ("@global", "AI/Enemy_Guay_Flock.utility.root.ainb", 5, "OneShotPerceptionSetEnableOrDisable"),
    "brain": ("@global", "AI/Common.MinimumPerceptionSetTarget.module.ainb", 3, "OneShotBSABrainVerbSetter"),
    "target": ("@global", "AI/BossCommon.TargetBaseProcCheck.module.ainb", 2, "Common.MinimumPerceptionSetTarget.module"),
    "battle": ("@global", "AI/Enemy_Freezard.sub.action.root.ainb", 20, "QueryBSAIsBrainVerbAttribute"),
    "invert": ("@global", "AI/ElevatorLiftMove.module.ainb", 104, "QueryInvertBool"),
    "force": ("@global", "AI/Enemy_ScrubDeku.interruptseq.root.ainb", 2, "ExecuteBSASetInterruptActionVerb"),
    "death": ("@global", "AI/DgnObj_RollingRock.root.ainb", 12, "OneShotDeathRequestDeath"),
}
# The reaction orders (FORCE) are built but not offered: in the game the ask did nothing (2026-11-25, runs/enemy/baba_stun, twice: the flag stayed on, no
# stun). The Scrub's own ask runs only on the frame its hit sensor fires with a Deku Nut, so it seems to re-route a hit as it lands rather than start a
# reaction (a guess until the program's ExecuteBSASetInterruptActionVerb is read). report_root still builds them for that work.
FORCE_WORKS = False
FORCE_NOT_YET = "Making an enemy react without a hit doesn't work in the game yet."
DEATH_LIFE_DEPLETED = 1      # (DeathReason 1 LifeDepleted_Normal [program, enums]: the enemy's own DeathReasonProcedures say what it does, as when Link beats it)


# ---------------------------------------------------------------------------------------------------------------- names
def base_kind(t):
    from .enemyset import base_of
    return base_of(t) or str(t)


_G = None


def _game():
    global _G
    if _G is None:
        from .files import Game
        _G = Game()
    return _G


def why_not(t):
    """None when an enemy of kind `t` can tell the Logic about its hits, else the reason in plain words"""
    k = base_kind(t)
    if k in KINDS: return None
    from .enemyset import _files
    try: fl = _files(_game(), k)
    except Exception: fl = None
    return NOT_YET if fl and any(p.endswith(".ainb") for p in fl) else NO_AI


def check_ok(check):
    """a check as kept: 'hit' | 'damaged' | 'aware' | 'calm' | a reaction ('stunned', 'frozen' ...) | 'hp:N' | 'hp%:P' | 'el:n' | 'ty:n', else ValueError"""
    c = str(check)
    head, sep, n = c.partition(":")
    if (head in PLAIN or head in VERB_CHECKS) and not sep: return head
    if head in ("hp", "hp%", "el", "ty") and n.isdigit():
        v = int(n)
        lo, hi = {"hp": (1, MAX_N), "hp%": (1, 99), "el": (0, ELEMENTS), "ty": (0, TYPES)}[head]
        if lo <= v <= hi: return f"{head}:{v}"
    raise ValueError(f"no such enemy check: {c}")


def order_ok(cmd):
    """an order as kept: 'full' | 'kill' | 'guard_on' | 'guard_off' | 'blind' | 'see' | 'calm' | 'angry' | a forced reaction ('stun', 'down', 'freeze',
    'burn', 'shock', 'flinch', 'smash') | 'dmg:N' | 'heal:N' | 'life:N' (1 to 9999), else ValueError"""
    c = str(cmd)
    head, sep, n = c.partition(":")
    if (head in ORDERS or head in FORCE) and not sep: return head
    if head in NUM_ORDERS and n.isdigit() and 1 <= int(n) <= MAX_N: return f"{head}:{int(n)}"
    raise ValueError(f"no such enemy order: {c}")


def flag_of(pid, check):
    """the saved flag of check `check` of the placed enemy `pid` (8 hex)"""
    c = check_ok(check)
    head, _, n = c.partition(":")
    if head in PLAIN: tail = PLAIN[head]
    elif head in VERB_CHECKS: tail = VERB_CHECKS[head][0]
    else: tail = {"hp": "HpBelow_", "hp%": "HpPct_", "el": "El_", "ty": "Ty_"}[head] + n
    return f"ZelMk_En_{pid}_{tail}"


def order_flag(pid, cmd):
    """the saved flag the Logic turns on to give order `cmd` to the placed enemy `pid`"""
    c = order_ok(cmd)
    head, _, n = c.partition(":")
    tail = ORDERS.get(head) or (FORCE[head][0] if head in FORCE else NUM_ORDERS[head] + n)
    return f"ZelMk_En_{pid}_Do_{tail}"


def _in_fight(pid):
    return f"ZelMk_En_{pid}_InFight"      # (our own: the enemy was fighting; `calm` is only told after it)


def placed_id(b, lay, h):
    """8 hex naming one placed enemy: the level's key (its Start fresh count too, oot/savedflags.py key), the area and the piece"""
    from . import savedflags
    return hashlib.blake2b(f"{savedflags.key(b)}/{lay.id}/{int(h):016x}".encode(), digest_size=4).hexdigest()


# ---------------------------------------------------------------------------------------------------------------- what a kind has
_GLOBAL = {}


def _global(game):
    """the shared AI pack {path: bytes} (11 MB, read once)"""
    if not _GLOBAL:
        from .files import sarc_read
        _GLOBAL.update(sarc_read(game.read("Pack/AI.Global.Product.111.pack.zs")[0]))
    return _GLOBAL


def _rd(files, p, key):
    """field `key` of the BYML file `p`, or of the $parent it sits on"""
    from .enemyai import _bg
    hops = 0
    while p in files and hops < 8:
        r = byml.read(files[p])[1]
        if key in r: return r[key]
        p, hops = _bg(r.get("$parent")), hops + 1
    return None


def _ain(files, game, ref):
    """(pack path, bytes) of an AI reference 'Work/AI/Root/[Enemy/]X.ain': the actor's own pack first, else the shared AI pack; (path, None) if neither"""
    path = "AI/" + str(ref).rsplit("/", 1)[-1] + "b"
    if path in files: return path, bytes(files[path])
    g = _global(game)
    return path, (bytes(g[path]) if path in g else None)


def _chain(files, comps):
    """(BSAParam path, SchedulerParam path, InterruptSeqParam path) of an actor, any of them None when missing"""
    from .enemyai import _bg
    bsa = _bg(comps.get("BSARef"))
    if not bsa or bsa not in files: return None, None, None
    sch = _bg(_rd(files, bsa, "SchedulerParamPath"))
    if sch not in files: return bsa, None, None
    ip = _bg(_rd(files, sch, "InterruptSeqParam"))
    return bsa, sch, (ip if ip in files else None)


def hit_layout(a, sp):
    """(pick, Enter, NoInterrupt child index in the pick's list) of a hit-reaction file, or None: the one SelectorBSAInterruptAction, the first state (t500)
    under its YesInterrupt child whose Enter is a t3"""
    picks = [i for i, s in enumerate(sp) if ed.element_name(a, s) == "SelectorBSAInterruptAction"]
    if len(picks) != 1: return None
    pick = picks[0]
    kids = {a.s(U32.unpack_from(p, 4)[0]): (j, U32.unpack_from(p, 0)[0]) for j, p in enumerate(sp[pick].plugs[2])}
    if "YesInterrupt" not in kids or "NoInterrupt" not in kids: return None
    todo, seen = [kids["YesInterrupt"][1]], set()
    while todo:
        e = todo.pop(0)
        if e in seen or e >= len(sp): continue
        seen.add(e)
        if _ty(sp[e]) == 500:
            for p in sp[e].plugs[2]:
                c = U32.unpack_from(p, 0)[0]
                if a.s(U32.unpack_from(p, 4)[0]) == "Enter" and _ty(sp[c]) == 3: return pick, c, kids["NoInterrupt"][0]
            continue
        todo += [U32.unpack_from(p, 0)[0] for p in sp[e].plugs[2]]
    return None


def _ty(s):
    return struct.unpack_from("<H", s.head, 0)[0]


def _rebuilds(raw):
    a = ainb.parse(raw)
    ed.compose(a, ed.decompose(a))
    return a.build() == raw


_CAN = {}


def can(t, game=None):
    """what the enemy kind `t` can do with the Logic, read from its files (kept per kind) -> {"checks": [...], "orders": [...], "why": {check or order:
    plain reason it can't}, "life": its full life or None, "verbs": the reactions (VERBS) its action file has}. The numbered ones are listed bare ("hp", "hp%", "el", "ty", "dmg", "heal", "life")."""
    k = base_kind(t)
    if k in _CAN: return _CAN[k]
    from .enemyai import mm3
    from .enemyset import _components, _files, _life
    game = game or _game()
    files = _files(game, k)
    out = {"checks": [], "orders": [], "why": {}, "life": None, "verbs": []}
    _CAN[k] = out
    comps = _components(files, k)[0] if files else None
    bsa, sch, ip = _chain(files, comps) if comps else (None, None, None)
    if not ip:
        out["why"]["*"] = NO_AI
        return out
    lf = _life(files, comps)
    out["life"] = lf["default"] if lf else None
    verbs, brain = set(), set()
    act = _rd(files, bsa, "ActionSlotMainAin")
    if act:
        _p, raw = _ain(files, game, act)
        if raw:
            a = ainb.parse(raw)
            names = {a.s(U32.unpack_from(c, 0)[0]).split(":")[0] for c in a.commands}
            verbs = {v for v, n in VERBS.items() if n in names}
            out["verbs"] = sorted(verbs)
    for row in byml.read(files[sch])[1].get("BrainVerbs") or []:
        brain.add(int(row.get("BrainVerb", 0)))
    hit = None
    ain = _rd(files, ip, "InterruptSeqAinPath")
    if ain:
        _p, raw = _ain(files, game, ain)
        if raw:
            a = ainb.parse(raw)
            if hit_layout(a, ed.decompose(a)) and _rebuilds(raw): hit = True
    util = None
    u = _rd(files, bsa, "UtilityAinPath")
    if u:
        _p, raw = _ain(files, game, u)
        if raw:
            a = ainb.parse(raw)
            if len(a.commands) == 1 and _rebuilds(raw): util = True
    if hit:
        out["checks"] += ["hit", "damaged", "el", "ty"] + (["hp", "hp%"] if out["life"] else [])
        for c, (_tail, vs, words) in VERB_CHECKS.items():
            if verbs & set(vs): out["checks"].append(c)
            else: out["why"][c] = f"This enemy can't {words} in the game (it has no such reaction)."
        for o, (_tail, vs, words) in FORCE.items():
            if not FORCE_WORKS: out["why"][o] = FORCE_NOT_YET
            elif verbs & set(vs): out["orders"].append(o)
            else: out["why"][o] = f"This enemy can't {words} in the game (it has no such reaction)."
        if not out["life"]: out["why"]["hp%"] = "This enemy's full life is not in its own files."
    else:
        for c in ["hit", "damaged", "el", "ty", "hp", "hp%"] + list(VERB_CHECKS) + list(FORCE): out["why"][c] = NOT_YET
    if util:
        out["checks"] += list(UTIL_CHECKS)
        out["orders"] += ["dmg", "life", "kill", "guard_on", "guard_off", "blind", "see", "heal", "full"]      # (the game caps a heal at the full life)
        if mm3(BRAIN_HOME) in brain: out["orders"].append("calm")
        else: out["why"]["calm"] = "This enemy has no going-home state to calm down into."
        if mm3(BRAIN_BATTLE) in brain: out["orders"].append("angry")
        else: out["why"]["angry"] = "This enemy has no fighting state of the kind to start."
    else:
        for c in list(UTIL_CHECKS) + list(ORDERS) + list(NUM_ORDERS): out["why"].setdefault(c, NO_UTIL)
    return out


def scan(game=None):
    """{kind: can(kind)} for every enemy kind of the kit (what KINDS is made from; tests compare)"""
    import json
    import os
    kit = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit", "kit.json"), encoding="utf-8"))
    types = sorted({str(p.get("type")) for p in kit["pieces"] if str(p.get("type", "")).startswith("Enemy_")})
    return {t: can(t, game) for t in types}


# ---------------------------------------------------------------------------------------------------------------- Logic's calls
def _ask(b, lay, h):
    from . import savedflags
    if not savedflags.enabled(): raise ValueError("Saved flags are switched off.")
    w, a = lay.find(h)
    if a is None: raise ValueError(f"no object {int(h):016x} in {lay.id}")
    return a, placed_id(b, lay, h)


def _remember(b, lay, h, name, stays, what, label):
    from . import savedflags
    if name not in b.saved_flags: b.saved_flags.append(name)
    resets = b.__dict__.setdefault("flag_reset", {})
    resets[name] = RESET_STAYS if stays or resets.get(name) == RESET_STAYS else RESET_MAP
    savedflags.note(b, name, "enemy", f"enemy/{lay.id}/{int(h):016x}/{what}", label, lay, h)


def want(b, lay, h, check, stays=False):
    """a wire listens to `check` of the enemy `h` in layout `lay` -> the saved flag's name, which the enemy's own copy sets (built at `finish`).
    ValueError (the reason in plain words) when that enemy can't. `stays`: the flag is kept in the save (reset 8), else cleared when Link leaves the map (1)."""
    a, pid = _ask(b, lay, h)
    c = check_ok(check)
    head = c.partition(":")[0]
    if head not in UTIL_CHECKS:
        why = why_not(a["Gyaml"])
        if why: raise ValueError(why)
    got = can(a["Gyaml"])
    if head not in got["checks"]: raise ValueError(got["why"].get(head) or got["why"].get("*") or NOT_YET)
    name = flag_of(pid, c)
    b.__dict__.setdefault("report_wanted", {}).setdefault((lay.id, int(h)), set()).add(c)
    _remember(b, lay, h, name, stays, c, f"{base_kind(a['Gyaml'])}: {c}")
    if c == "calm": _remember(b, lay, h, _in_fight(pid), False, "infight", f"{base_kind(a['Gyaml'])}: was fighting")
    return name


def order(b, lay, h, cmd):
    """a wire gives order `cmd` to the enemy `h` in layout `lay` -> the saved flag's name: the Logic turns it on, the enemy's own copy does the order once
    and turns it off (built at `finish`). ValueError (the reason in plain words) when that enemy can't. Cleared when Link leaves the map (reset 1)."""
    a, pid = _ask(b, lay, h)
    c = order_ok(cmd)
    got = can(a["Gyaml"])
    head = c.partition(":")[0]
    if head not in got["orders"]: raise ValueError(got["why"].get(head) or got["why"].get("*") or NO_UTIL)
    name = order_flag(pid, c)
    b.__dict__.setdefault("order_wanted", {}).setdefault((lay.id, int(h)), set()).add(c)
    _remember(b, lay, h, name, False, "do/" + c, f"{base_kind(a['Gyaml'])}: do {c}")
    return name


def finish(b, layouts):
    """every enemy a wire uses becomes its own copy with the report and orders in it (once, after all changes: its other settings, oot/enemyset.py, come
    first) -> log lines. A copy made for its other settings that no piece uses any more is dropped (no pack built for nothing)."""
    from .enemyset import variant_name
    wanted = dict(getattr(b, "report_wanted", None) or {})
    orders = getattr(b, "order_wanted", None) or {}
    for k in orders: wanted.setdefault(k, set())
    if not wanted: return []
    out, before = [], set()
    for (sid, h), checks in sorted(wanted.items()):
        lay = layouts.get(sid)
        w, a = lay.find(h) if lay is not None else (None, None)
        if a is None: continue
        t = str(a["Gyaml"])
        base, key = b.variants.get(t, (t, {}))
        if t in b.variants: before.add(t)
        key = dict(key)
        rep = {"id": placed_id(b, lay, h), "checks": sorted(checks)}
        if orders.get((sid, h)): rep["orders"] = sorted(orders[(sid, h)])
        key["report"] = rep
        new = variant_name(base, key)
        a["Gyaml"] = new
        b.variants[new] = (base, key)
        said = ", ".join(sorted(checks)) or "nothing"
        out.append(f"{sid}: {base} {int(h):016x} tells the Logic {said}" + (f", takes orders {', '.join(rep['orders'])}" if "orders" in rep else "")
                   + f" (its own copy {new})")
    if before:      # (one look over the pieces, once a build, only when an enemy had a copy already)
        used = {str(a.get("Gyaml")) for lay in layouts.values() for _w, a in lay.actors()}
        for t in before - used: b.variants.pop(t, None)
    return out


# ---------------------------------------------------------------------------------------------------------------- building a file
_PROTOS = {}


def _proto(game, key):
    """(file, its elements, element number) of a node copied from the game"""
    pack, path, i, name = PROTOS[key]
    if (pack, path) not in _PROTOS:
        if pack == "@global": raw = _global(game)[path]
        else:
            from .enemyset import _files
            raw = _files(game, pack)[path]
        a = ainb.parse(bytes(raw))
        _PROTOS[(pack, path)] = (a, ed.decompose(a))
    a, sp = _PROTOS[(pack, path)]
    if name and ed.element_name(a, sp[i]) != name: raise ValueError(f"the game's {path} has no {name} at {i}")
    return a, sp, i


class _File:
    """one AI file being added to: `take` copies a game node in (no children, no links), `wire` / `kids` / `const` set it up, `done` links every new node the
    way the game's AI files do (query ids by rank: ainb_edit.relink) and builds"""

    def __init__(self, data, game):
        self.a = ainb.parse(bytes(data))
        self.sp = ed.decompose(self.a)
        self.n0 = len(self.sp)
        self.game = game

    def take(self, key):
        from .ainb_gen import import_spec
        src, ssp, i = _proto(self.game, key)
        s = import_spec(self.a, src, ssp[i])
        if _ty(s) != 0: U32.pack_into(s.head, 8, self.a.add_string(src.s(U32.unpack_from(s.head, 8)[0])))
        s.plugs[2] = []
        s.qrank = s.mrank = None
        for k in range(5):      # (a constant bound to the source file's blackboard (flags 0x80000000 | entry) or EXB (0xc2000000 | function) means
            for e in s.ins[k]:  #  another entry here: it becomes a plain constant. The Scrub's flag name was its blackboard entry 1 and crashed the game.)
                if struct.unpack_from("<h", e, 4)[0] == -1 and U32.unpack_from(e, 8)[0] & 0x80000000: U32.pack_into(e, 8, 0x800000)
        self.sp.append(s)
        return len(self.sp) - 1

    def wire(self, dst, in_name, src, k):
        """input `in_name` (type k: 0 s32, 1 bool) of dst <- the first output of that type of src"""
        d = self.sp[dst]
        if not self.sp[src].outs[k]: raise ValueError(f"{ed.element_name(self.a, self.sp[src])} has no output of type {k}")
        ent = d.ins[k][ed.input_index(self.a, d, in_name, k)]
        off, poff = ed._src_at(k)
        struct.pack_into("<h", ent, off, src)
        struct.pack_into("<h", ent, poff, 0)
        struct.pack_into("<I", ent, 8, 0)
        struct.pack_into("<I", ent, 12, 0)

    def const(self, i, name, v, k):
        """an s32 / bool constant input set to `v`. A constant's flags are 0x800000 or 0x1800000 in the game's AI files whatever the value (0: 1,124 and 524
        s32, nonzero: 575 and 2,693): the copied node's own are kept; an input that was wired gets 0x800000, the most usual"""
        s = self.sp[i]
        ent = s.ins[k][ed.input_index(self.a, s, name, k)]
        off = ed._src_at(k)[0]
        if struct.unpack_from("<h", ent, off)[0] != -1 or U32.unpack_from(ent, 8)[0] not in (0x800000, 0x1800000): struct.pack_into("<I", ent, 8, 0x800000)
        struct.pack_into("<hh", ent, off, -1, 0)
        struct.pack_into("<i", ent, 12, int(v))

    def text(self, i, name, v):
        ed.set_input_string(self.a, self.sp[i], name, v)

    def prop(self, i, name, v):
        """an s32 / bool property (BrainVerb ...) set to `v`"""
        s = self.sp[i]
        for k in (0, 1):
            for j, p in enumerate(s.props[k]):
                if self.a.s(U32.unpack_from(p, 0)[0]) == name:
                    e = bytearray(p); struct.pack_into("<i", e, 8, int(v)); s.props[k][j] = bytes(e); return
        raise ValueError(f"no property {name}")

    def kids(self, i, kids):
        """children [(element, label)] or, on an S32 selector, [(element, case)] with the last one the default"""
        s = self.sp[i]
        out = []
        for j, (c, lab) in enumerate(kids):
            if _ty(s) == 1: out.append(struct.pack("<IIII", c, self.a.add_string(""), 0, 0 if j == len(kids) - 1 else lab))
            else: out.append(struct.pack("<II", c, self.a.add_string(lab or "")))
        s.plugs[2] = out

    def seq(self, kids):
        s = self.take("seq")
        self.kids(s, [(k, "") for k in kids])
        return s

    def write(self, flag, value=1):
        s = self.take("write")
        self.text(s, "GameDataFullName", flag)
        if not value: self.const(s, "Value", 0, 1)
        return s

    def read(self, flag):
        s = self.take("read")
        self.text(s, "GameDataFullName", flag)
        return s

    def append(self, parent, child):
        """child added as the last child of an existing t3 / t2 (its label as the others')"""
        p = self.sp[parent]
        lab = p.plugs[2][-1][4:8] if p.plugs[2] else U32.pack(self.a.add_string(""))
        p.plugs[2] = p.plugs[2] + [U32.pack(child) + lab]

    def done(self, new_name):
        for i in range(self.n0, len(self.sp)): ed.relink(self.a, self.sp, i)
        ed.compose(self.a, self.sp)
        self.a.words[1] = self.a.add_string(new_name)
        out = self.a.build()
        ainb.parse(out)      # (it reads back)
        return out


def _life_set(f, value=None, src=None, fill=False):
    """OneShotLifeSetOwnLife: life + value (or + src's s32; SetType 0, the game's HealLife), or full (SetType 1, HealLifeMax)"""
    s = f.take("set_life")
    f.const(s, "SetType", 1 if fill else 0, 0)
    if src is not None: f.wire(s, "SetValue", src, 0)
    else: f.const(s, "SetValue", 0 if fill else int(value), 0)
    return s


def report_root(data, new_name, spec, game, life=None):
    """the hit-reaction file `data` with the report for spec["checks"] at the end of its reaction's Enter, and the forced reactions of spec["orders"] under
    its pick's NoInterrupt, named `new_name` -> bytes. `life`: the copy's full life (for hp%)."""
    f = _File(data, game)
    lay = hit_layout(f.a, f.sp)
    if lay is None: raise ValueError(NOT_YET)
    pick, enter, no_i = lay
    pid = spec["id"]
    checks = [check_ok(c) for c in spec.get("checks") or []]
    forced = [o for o in (order_ok(c) for c in spec.get("orders") or []) if o in FORCE]
    has = set(spec.get("verbs") or VERBS)      # (the reactions the kind has: the first of a forced order's verbs it has is used)
    ok = f.take("ok")
    U32.pack_into(f.sp[ok].head, 4, 0)      # (flags 0: like the Scrub's own success node)

    def yes_no(query, yes, no=None):
        s = f.take("yes_no")
        f.wire(s, "Input", query, 1)
        f.kids(s, [(yes, "True"), (ok if no is None else no, "False")])
        return s

    blocks = []
    if "hit" in checks: blocks.append(f.write(flag_of(pid, "hit")))
    if "damaged" in checks: blocks.append(yes_no(f.take("damaged"), f.write(flag_of(pid, "damaged"))))
    for c in checks:
        head, _, n = c.partition(":")
        if head not in ("hp", "hp%"): continue
        n = int(n)
        if head == "hp%":
            if not life: raise ValueError("This enemy's full life is not in its own files.")
            n = int(life) * n // 100
        q = f.take("life")
        s = f.take("life_sel")
        f.wire(s, "S32", q, 0)
        f.const(s, "S32Base", n, 0)
        f.kids(s, [(f.write(flag_of(pid, c)), "if_true"), (ok, "if_false")])
        blocks.append(s)
    cases = [(f.write(flag_of(pid, c)), v) for c in checks if c in VERB_CHECKS for v in VERB_CHECKS[c][1]]
    if cases:
        s = f.take("verb_sel")
        f.wire(s, "Input", pick, 0)      # (the ActionVerb the pick chose: its s32 output, as the Stalfos's own element 0 reads it)
        f.kids(s, cases + [(ok, None)])
        blocks.append(s)
    what = [c for c in checks if c[:3] in ("el:", "ty:")]
    if what:
        inner = []
        for c in what:
            q = f.take("element" if c.startswith("el:") else "dmg_type")
            f.const(q, "DamageElement" if c.startswith("el:") else "DamageType", int(c[3:]), 0)
            inner.append(yes_no(q, f.write(flag_of(pid, c))))
        blocks.append(yes_no(f.take("is_hit"), f.seq(inner)))
    verb_of = {o: next(v for v in FORCE[o][1] if v in has) for o in forced}
    if forced:      # (the reaction the order asked for has started: its flag goes off, at the reaction's Enter, by the verb the pick chose)
        by_verb = {}
        for o in forced: by_verb.setdefault(verb_of[o], []).append(f.write(order_flag(pid, o), 0))
        s = f.take("verb_sel")
        f.wire(s, "Input", pick, 0)
        f.kids(s, [(w[0] if len(w) == 1 else f.seq(w), v) for v, w in sorted(by_verb.items())] + [(ok, None)])
        blocks.append(s)
    if blocks: f.append(enter, f.seq(blocks))
    if forced:
        # the pick's NoInterrupt child becomes: Do_Stun on? -> ask for the reaction : (Do_Down on? -> ... : the child it had). The Scrub's own hit file asks
        # for 152 this way (its NoInterrupt: a selector that keeps a busy child -> ExecuteBSASetInterruptActionVerb): the ask runs every frame until the pick
        # takes it and plays the reaction (whose Enter turns the flag off, above). A flag turned off by the same branch cut the ask after one frame (seen
        # 2026-11-25, runs/enemy/baba_stun: no stun).
        p = f.sp[pick].plugs[2][no_i]
        nxt = U32.unpack_from(p, 0)[0]
        for o in reversed(forced):
            go = f.take("force")
            f.const(go, "ActionVerb", verb_of[o], 0)
            nxt = yes_no(f.read(order_flag(pid, o)), go, nxt)
            f.prop(nxt, "IsNoSelectWhenChildBusy", 1)
        f.sp[pick].plugs[2][no_i] = U32.pack(nxt) + p[4:]
    if not blocks and not forced: raise ValueError("no checks")
    return f.done(new_name)


def utility_root(data, new_name, spec, game, life=None):
    """the always-running file `data` with a branch per order of spec["orders"] (not the forced reactions) and the aware / calm checks, named `new_name` ->
    bytes. Its root gains the branches (a t3 root as a child more; any other root is put under a new t3 beside them). `life`: the copy's full life."""
    f = _File(data, game)
    if len(f.a.commands) != 1: raise ValueError(NO_UTIL)
    pid = spec["id"]
    checks = [c for c in (check_ok(c) for c in spec.get("checks") or []) if c in UTIL_CHECKS]
    orders = [o for o in (order_ok(c) for c in spec.get("orders") or []) if o.partition(":")[0] not in FORCE]
    dummy = f.take("dummy")
    branches = []

    def when(query, then):
        """the game's once-per-rise branch: SelectorBoolTrigger(query) -> then, else the never-ending dummy"""
        s = f.take("trigger")
        f.wire(s, "Input", query, 1)
        f.kids(s, [(then, "Triggered"), (dummy, "NotTriggered")])
        return s

    if checks:
        battle = f.take("battle")
        first = []
        if "aware" in checks: first.append(f.write(flag_of(pid, "aware")))
        if "calm" in checks: first.append(f.write(_in_fight(pid)))
        branches.append(when(battle, f.seq(first)))
        if "calm" in checks:
            inv = f.take("invert")
            f.wire(inv, "Bool", battle, 1)
            ok = f.take("ok")
            U32.pack_into(f.sp[ok].head, 4, 0)
            was = f.take("yes_no")
            f.wire(was, "Input", f.read(_in_fight(pid)), 1)
            f.kids(was, [(f.seq([f.write(flag_of(pid, "calm")), f.write(_in_fight(pid), 0)]), "True"), (ok, "False")])
            branches.append(when(inv, was))
    for o in orders:
        head, _, n = o.partition(":")
        flag = order_flag(pid, o)
        steps = []
        # OneShotLifeSetOwnLife's SetType, from the game's own event commands (NpcCommon.event.root): EventTriggerHealLife -> 0 with the amount (life + it),
        # EventTriggerHealLifeMax -> 1 (full), EventTriggerSetMaxLife -> 2 / 3 (the full life up / down). There is no "set to": life 3 and damage 20 built
        # as SetType 0 with the value healed instead (seen 2026-11-25, runs/enemy/baba_life, baba_dmg).
        if head == "dmg":      # (life - N <= 0: the death request, as kill; else heal -N)
            q = f.take("life")
            m = f.take("sub")
            f.wire(m, "InputA", q, 0)
            f.const(m, "InputB", int(n), 0)
            sel = f.take("life_sel")
            f.wire(sel, "S32", m, 0)
            f.const(sel, "S32Base", 0, 0)
            die = f.take("death")
            f.const(die, "DeathReson", DEATH_LIFE_DEPLETED, 0)
            f.kids(sel, [(die, "if_true"), (_life_set(f, -int(n)), "if_false")])
            steps.append(sel)
        elif head == "heal": steps.append(_life_set(f, int(n)))
        elif head == "life":      # (N >= full: full; else heal N - life)
            if life and int(n) >= int(life): steps.append(_life_set(f, fill=True))
            else:
                q = f.take("life")
                m = f.take("sub")
                f.const(m, "InputA", int(n), 0)
                f.wire(m, "InputB", q, 0)
                steps.append(_life_set(f, src=m))
        elif head == "full": steps.append(_life_set(f, fill=True))
        elif head == "kill":      # (life 0 from the AI does not kill: seen 2026-11-25, runs/enemy/baba_kill. The game's own request, as the Poe's action file makes)
            s = f.take("death")
            f.const(s, "DeathReson", DEATH_LIFE_DEPLETED, 0)
            steps.append(s)
        elif head in ("guard_on", "guard_off"):
            s = f.take("invincible")
            f.const(s, "Bool", 1 if head == "guard_on" else 0, 1)
            steps.append(s)
        elif head in ("blind", "see"):
            s = f.take("senses")
            f.const(s, "IsEnable", 1 if head == "see" else 0, 1)
            steps.append(s)
        elif head == "calm":
            s = f.take("brain")
            f.prop(s, "BrainVerb", 16)      # (ReturnToHomePosition: the brain-verb table [program]; BrainVerb props hold the number, the Stalfos's 12 LandBattle)
            steps.append(s)
        elif head == "angry":
            s = f.take("target")
            ok = f.take("ok")
            U32.pack_into(f.sp[ok].head, 4, 0)
            f.kids(s, [(ok, "TargetNotFound")])
            steps.append(s)
        steps.append(f.write(flag, 0))
        branches.append(when(f.read(flag), f.seq(steps)))
    if not branches: raise ValueError("no orders")
    c = bytearray(f.a.commands[0])
    root = struct.unpack_from("<H", c, 20)[0]
    if _ty(f.sp[root]) == 3:
        for br in branches: f.append(root, br)
    else:
        top = f.take("all")
        f.kids(top, [(root, "")] + [(br, "") for br in branches])
        struct.pack_into("<H", c, 20, top)
        f.a.commands[0] = bytes(c)
    return f.done(new_name)


def edit(files, comps, base, new, spec, game=None):
    """write the report / orders `spec` {"id", "checks", "orders"?} into the copy `new` of enemy `base`: its pack `files` (in place) and Components `comps`
    -> [paths written]. Only the files a check or order needs are copied (the hit reaction, the always-running file), with the param files naming them."""
    from .enemyai import _gyml, _name
    from .enemyset import _life
    game = game or _game()
    bsa, sch, ip = _chain(files, comps)
    if not ip: raise ValueError(NO_AI)
    lf = _life(files, comps)
    life = lf["default"] if lf else None
    checks = [check_ok(c) for c in spec.get("checks") or []]
    orders = [order_ok(c) for c in spec.get("orders") or []]
    need_hit = any(c not in UTIL_CHECKS for c in checks) or any(o in FORCE for o in orders)
    need_util = any(c in UTIL_CHECKS for c in checks) or any(o.partition(":")[0] not in FORCE for o in orders)
    got = can(base, game)
    spec = dict(spec, verbs=got["verbs"])
    written = []
    taken = set(files)

    def own(p):
        """a file the copy already has of its own (enemyai made it) keeps its path; a file of the base gets a copy's"""
        return p if p.rsplit("/", 1)[-1].startswith(new) else _name(p, base, new, taken)

    bv, broot, bbe = byml.read(files[bsa])
    if need_hit:
        sv, sroot, sbe = byml.read(files[sch])
        iv, iroot, ibe = byml.read(files[ip])
        src, raw = _ain(files, game, _rd(files, ip, "InterruptSeqAinPath"))
        if raw is None: raise ValueError(NO_AI)
        stem_ = f"{new}.interruptseq.root"
        files[f"AI/{stem_}.ainb"] = report_root(raw, stem_, spec, game, life)
        iroot["InterruptSeqAinPath"] = f"Work/AI/Root/{stem_}.ain"
        ip2, sch2 = own(ip), own(sch)
        files[ip2] = byml.write(iroot, iv, ibe)
        sroot["InterruptSeqParam"] = _gyml(ip2)
        files[sch2] = byml.write(sroot, sv, sbe)
        broot["SchedulerParamPath"] = _gyml(sch2)
        written += [f"AI/{stem_}.ainb", ip2, sch2]
    if need_util:
        src, raw = _ain(files, game, _rd(files, bsa, "UtilityAinPath"))
        if raw is None: raise ValueError(NO_UTIL)
        stem_ = f"{new}.utility.root"
        files[f"AI/{stem_}.ainb"] = utility_root(raw, stem_, spec, game, life)
        broot["UtilityAinPath"] = f"Work/AI/Root/{stem_}.ain"
        written.append(f"AI/{stem_}.ainb")
    bsa2 = own(bsa)
    files[bsa2] = byml.write(broot, bv, bbe)
    comps["BSARef"] = "?" + bsa2
    return written + [bsa2]

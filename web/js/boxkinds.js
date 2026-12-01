// THE KINDS OF HIDDEN BOXES (a design decision, 2026-11-18). The status bar's Hidden Boxes & Wires button
// opens a list of the kinds this map has, each with its count and its own switch (maker/toolbar.js). A kind is a modder's word for a set of the game's
// Logic types. What draws a Logic piece stays its family's switch (S.logicShow, families.js, which the Logic page and the Graphics menu use too); a kind
// switched off is kept in `hide` and left out inside its family (logic.js logicDrawn, scene.js).
// REGROUPED, EACH KIND'S NAME CHECKED (a design decision, 2026-11-23). From the audit of every Logic type in the game (781 types,
// 23,647 placed on the 80 sets; side note hidden_boxes_audit.md): in groups with a heading and a (?) card each, every kind with a tip. Facts behind them:
// - A wall's kind is who it stops, read from its own body by the server (oot/markers.py stops: S.data.wallWho), never from its name. [files]
// - The game's `Area` box does nothing alone: what it is for is the logic group that takes it, or what links to it (areaUse). So each placed Area has its
//   own kind (exit, fall-out, autosave ...), worked out once per map load and again after an edit. [files: 4,820 Area boxes on 78 sets]
// - The game's effects (smoke, fire, light rays) and characters with no model are not hidden boxes: the server gives them their own role (oot/level.py role).
// Tips marked [guess] in the audit say only what the game's names say.
import { S, local, emit, on, groupsOf } from "./state.js";
import { familyOf } from "./families.js";
import { wallWho, wallShown } from "./walls.js";
import { requestDraw } from "./scene.js";

// the groups, in the list's order: a heading and its (?) card each (1-3 word headings)
export const GROUPS = [
  { id: "walls", name: "Walls", tip: "Unseen walls, each named by who it stops." },
  { id: "ways", name: "Ways in", tip: "Where Link arrives and leaves." },
  { id: "restarts", name: "Restarts", tip: "Falls, restarts and saves." },
  { id: "triggers", name: "Triggers", tip: "Boxes and spots that start something." },
  { id: "navi", name: "Navi", tip: "Where Navi helps." },
  { id: "map", name: "Map screen", tip: "What the pause map shows." },
  { id: "limits", name: "Limits", tip: "What can't happen here." },
  { id: "walk", name: "Walk map", tip: "How enemies find their way." },
  { id: "horse", name: "Horse", tip: "Where Epona goes and what she can do." },
  { id: "camera", name: "Camera", tip: "How the camera moves." },
  { id: "look", name: "Look", tip: "Fog, light and what is drawn." },
  { id: "sound", name: "Sound", tip: "Music and sound." },
  { id: "machines", name: "Machines", tip: "Hidden parts that move or hurt things." },
  { id: "spots", name: "Spots", tip: "Named places that scenes and characters use." },
  { id: "play", name: "Play area", tip: "Where Link can be, and where the map's ground is placed." },
  { id: "other", name: "Other", tip: "Hidden boxes that fit no other group." },
];
const GROUP_BY = new Map(GROUPS.map((g) => [g.id, g]));
export const groupById = (id) => GROUP_BY.get(id) || null;

// THE GAME'S AREA BOX, PER PLACEMENT: what it is for (first match wins; the audit's section 2.2, every rule seen in the game's maps). `mods`: the module
// names of the logic groups that take it (oot/ties.py module_stem), `from`: the types that link to it, `d`: its Dynamic, `name`: its Name
const AREA_RE = /^Area$|^Obj_Kakariko_Area_A_/;
const any = (xs, re) => { for (const x of xs) if (re.test(x)) return true; return false; };
export function areaUse(mods, from, d, name) {
  if (any(mods, /^Common_FieldDungeonEntranceSet/)) return "exit";
  if (any(mods, /^Gimmick_AreaContact_FallDown/)) return "fallout";
  if (any(mods, /^InvalidateRestartArea/)) return "norestart";
  if (any(mods, /^SwapRestartPos/)) return "restartswap";
  if (any(mods, /^Gimmick_AutoSave/) || (d && (d.IsNeedAutoSave || d.IsAlwaysAutoSaveWhenEnter))) return "autosave";
  if (any(from, /^(SoundSettingActor|BGM_|AreaBgmOverride|Sound)/)) return "sound";
  if (any(mods, /^UI_MapIconArea/) || /^MapPlayerPosArea/.test(name || "")) return "mapicon";
  if (any(mods, /Navi/)) return "navi";
  if (any(mods, /^GossipStoneWithFairySpirit/)) return "gossip";
  if (any(mods, /^MiniGame_/)) return "minigame";
  if (any(mods, /MagicBean/)) return "bean";
  if (any(mods, /Ocarina_Appearance/)) return "song";
  if (any(from, /^(EventRequestActor|EventProxyRequestActor)/)) return "scene";
  return "trigger";      // (the map's own puzzle, room or story logic; 62 of the game's 4,820 have no use at all, and are trigger boxes too)
}
// hash -> use for this map's Area boxes: made once when asked, made again after a load or an edit (one pass over the map's pieces, not one per piece)
let uses = null;
const forget = () => { uses = null; };
for (const ev of ["layout:loaded", "objects:changed", "object:changed", "changes:updated"]) on(ev, forget);
function useOf(a) {
  if (!uses) {
    uses = new Map();
    const from = new Map();
    for (const b of S.list) for (const l of b.links || []) { const f = from.get(l.to); if (f) f.push(b.type); else from.set(l.to, [b.type]); }
    for (const b of S.list) {
      if (!AREA_RE.test(b.type)) continue;
      const raw = b.raw || {}, mods = groupsOf(b.hash).map((g) => g.logic || "");
      uses.set(b.hash, areaUse(mods, from.get(b.hash) || [], raw.Dynamic, typeof raw.Name === "string" ? raw.Name : ""));
    }
  }
  return uses.get(a.hash) || "trigger";
}

// (first match wins. test(t, wall, who, use): `wall` the game's wall types (families.js "walls"), `who` what that wall stops (walls.js wallWho), `use` an Area's
// use (areaUse). Ids of the kinds before 2026-11-23 are kept where the kind is the same, so a kind switched off stays off)
const W = (who) => (t, wall, w) => wall && w === who;
const U = (use) => (t, wall, w, u) => u === use;
export const KINDS = [
  // ---- walls: who each stops, from its body [files]
  { id: "wall-link", group: "walls", name: "Link walls", tip: "Stop Link only. Enemies, people and animals pass.", test: W("link") },
  { id: "wall-all", group: "walls", name: "Walls for all", tip: "Stop everyone. Arrows, the hookshot and thrown things fly through.", test: W("all") },
  { id: "wall-push", group: "walls", name: "Push walls", tip: "Move out with a door or lift and push what is in the way.", test: W("push") },
  { id: "wall-climb", group: "walls", name: "Climb stops", tip: "Stop Link only while he climbs.", test: W("climb") },
  { id: "wall-crawl", group: "walls", name: "Crawl-hole plugs", tip: "Keep pots, bombs and cuccos out of a crawl hole. Link crawls through.", test: W("crawl") },
  { id: "wall-enemy", group: "walls", name: "Enemy walls", tip: "Stop enemies only.", test: W("enemy") },
  { id: "wall-npc", group: "walls", name: "People walls", tip: "Stop townspeople only.", test: W("npc") },
  { id: "wall-horse", group: "walls", name: "Horse walls", tip: "Stop Epona only.", test: W("horse") },
  { id: "wall-animal", group: "walls", name: "Animal walls", tip: "Stop animals and Epona, or only cuccos.", test: W("animal") },
  { id: "wall-objects", group: "walls", name: "Object walls", tip: "Stop pots, bombs and boulders, not Link.", test: W("objects") },
  { id: "wall-bomb", group: "walls", name: "Bomb walls", tip: "Stop bombs only.", test: W("bomb") },
  { id: "wall-hookshot", group: "walls", name: "Hookshot walls", tip: "Stop the hookshot only.", test: W("hookshot") },
  { id: "wall-fishing", group: "walls", name: "Fishing walls", tip: "Stop the lure and fishing line. Link and the fish pass.", test: W("fishing") },
  { id: "wall-camera", group: "walls", name: "Camera walls", tip: "Stop the camera only.", test: W("camera") },
  { id: "wall-sight", group: "walls", name: "Sight walls", tip: "Block who can see whom. They stop no one.", test: W("sight") },
  { id: "wall-lid", group: "walls", name: "Hole lids", tip: "Ground over a hidden hole, for Epona and Poes.", test: W("lid") },
  { id: "wall-shop", group: "walls", name: "Mini-game walls", tip: "Walls a mini-game uses.", test: W("shop") },
  { id: "wall-other", group: "walls", name: "Other walls", tip: "Walls whose body could not be read.", test: (t, wall) => wall },
  // ---- ways in
  { id: "arrivals", group: "ways", name: "Arrival points", tip: "Where Link appears when he enters.", test: (t) => t === "StartPos" },
  { id: "exits", group: "ways", name: "Exit boxes", tip: "Boxes that take Link to another map or start an exit scene.", test: (t, wall, w, u) => u === "exit" || t === "FieldAndDungeonEntranceEventRequestActor" },
  { id: "earlyload", group: "ways", name: "Early loads", tip: "Start loading the next map before Link gets there.", test: (t) => t === "ChangeBancBeforehandAnchor" },
  { id: "warpspot", group: "ways", name: "Warp spots", tip: "Where a warp puts Link back safe.", test: (t) => t === "WarpSafePosAnchor" },
  // ---- restarts
  { id: "fallout", group: "restarts", name: "Fall-out boxes", tip: "Falling in here puts Link back at the restart point.", test: U("fallout") },
  { id: "restarts", group: "restarts", name: "Restart points", tip: "Set where Link restarts, and may save.", test: (t) => t === "TemporarySaveArea" },
  { id: "restartswap", group: "restarts", name: "Restart swaps", tip: "Change which restart point is used.", test: U("restartswap") },
  { id: "norestart", group: "restarts", name: "No-restart zones", tip: "Link is never put back here after a fall.", test: U("norestart") },
  { id: "autosave", group: "restarts", name: "Autosave boxes", tip: "Save the game when Link enters.", test: U("autosave") },
  // ---- triggers
  { id: "areas", group: "triggers", name: "Trigger boxes", tip: "Run this map's own logic when Link enters.", test: U("trigger") },
  { id: "events", group: "triggers", name: "Scene starters", tip: "Start a cutscene or talk.", test: (t, wall, w, u) => u === "scene" || /^(EventRequestActor|EventProxyRequestActor)/.test(t) },
  { id: "songs", group: "triggers", name: "Song spots", tip: "Playing a song here does something.", test: (t, wall, w, u) => u === "song" || /^OcarinaPoint_|^Obj_TriForcePoint_A_/.test(t) },
  { id: "fairies", group: "triggers", name: "Fairy spots", tip: "Where a fairy appears for a song.", test: (t) => /^FairySpirit_AppearPoint_/.test(t) },
  { id: "gossip", group: "triggers", name: "Gossip Stones", tip: "The box a Gossip Stone uses for its song fairy.", test: U("gossip") },
  { id: "beans", group: "triggers", name: "Bean spots", tip: "Where a magic bean grows and its leaf flies.", test: U("bean") },
  { id: "minigames", group: "triggers", name: "Mini-games", tip: "Run a mini-game.", test: (t, wall, w, u) => u === "minigame" || /^MiniGame|^Obj_HrlCity_Shop_HitTarget/.test(t) },
  { id: "looks", group: "triggers", name: "Look spots", tip: "Spots Link looks at or can check.",
    test: (t) => /Attention/.test(t) || /^(Obj_GanonCastle_MasterSword_A_01|Obj_TimeTemple_MasterSword_A_01|Obj_Goron_SwitchShutterCheckActor|Obj_DesertColossus_RockPlace_A_01)$/.test(t) },
  { id: "onscreen", group: "triggers", name: "On-screen checks", tip: "Tell logic when a spot is on screen.", test: (t) => t === "CheckReflectedInCameraActor" },
  { id: "hitboxes", group: "triggers", name: "Hit boxes", tip: "Tell logic when something hits it.", test: (t) => t === "AtHitPerceiveAreaActor" },
  { id: "scarecrow", group: "triggers", name: "Scarecrow spots", tip: "Where Pierre the scarecrow can be called.", test: (t) => t === "AreaCanCallPierre" || t === "Obj_ScarecrowMarker_B_00" },
  // ---- Navi
  { id: "navi", group: "navi", name: "Navi spots", tip: "Where Navi flies to give a hint.", test: (t) => /^NaviAnchor/.test(t) },
  { id: "naviboxes", group: "navi", name: "Navi boxes", tip: "Navi talks when Link enters.", test: U("navi") },
  { id: "navihints", group: "navi", name: "Navi hints", tip: "This map's hint from Navi.", test: (t) => t === "NaviAreaHintEventActor" },
  // ---- the map screen
  { id: "places", group: "map", name: "Place names", tip: "Show the place's name when Link enters.", test: (t) => /^LocationArea/.test(t) },
  { id: "map", group: "map", name: "Map icons", tip: "Where an icon sits on the pause map.", test: (t, wall, w, u) => u === "mapicon" || /^MapIcon|^HeartPieceAnchor|^PlayerIconMapWarpPosAnchor/.test(t) },
  { id: "mapcentres", group: "map", name: "Map centres", tip: "Centre, zoom and floors of the pause map.", test: (t) => /^(Field|Dungeon)AreaCenterAnchor|^DungeonRoom(Center|Id)Anchor/.test(t) },
  { id: "rooms", group: "map", name: "Dungeon rooms", tip: "One room of a dungeon, for its map and its light.", test: (t) => t === "DungeonRoomArea" },
  // ---- limits
  { id: "nospawn", group: "limits", name: "No-spawn zones", tip: "The game spawns no Stalchildren, Leevers or Guay here, and keeps Poes out.",
    test: (t) => /^(ForbidAutoPlacementArea|ForbidStalchildDivingArea|ForbidPoeHyruleToEnterAreaBox)/.test(t) },
  { id: "spawns", group: "limits", name: "Spawn areas", tip: "Where the game spawns Stalchildren or Guay by itself.", test: (t) => /^(StalchildAutoPlacementArea|Guay(Boss)?SpawnPosAnchor|Enemy_FlockGuayManager)/.test(t) },
  { id: "nodrop", group: "limits", name: "No-drop zones", tip: "No items drop here.", test: (t) => /^(ForbiddenCreateDropArea|DropKeepAwayArea)/.test(t) },
  { id: "refills", group: "limits", name: "Refills", tip: "Put pots and grass back, or drop items when Link runs short.",
    test: (t) => /^(SupplyItemResetSystemActor|SpawnDropsPeriodically|TombstoneDropManagementActor|ShadowTemple_SkullPot_DropControlActor)/.test(t) },
  { id: "noescape", group: "limits", name: "No-escape zones", tip: "Link can't leave: boss rooms and story moments.", test: (t) => t === "NoEscapeRangeAreaBox" },
  { id: "nowarp", group: "limits", name: "No-warp zones", tip: "Farore's Wind can't be set here.", test: (t) => t === "ForbidSetWarpPointArea" },
  { id: "blocknogo", group: "limits", name: "Block no-go", tip: "Push blocks can't go here.", test: (t) => t === "ForbidMovableBoxAccessAreaBox" },
  { id: "abilities", group: "limits", name: "Ability zones", tip: "Change what Link can do here.",
    test: (t) => /^(PlayerAbilityChangeArea|AbilityChangeAreaForSceneChange|ForbidUseScrubBusinessSead|FallLiftedCuccoArea|BalloonMessageRestrictArea)/.test(t) },
  { id: "agony", group: "limits", name: "Agony spots", tip: "The Stone of Agony buzzes here.", test: (t) => t === "AgonyStoneReactArea" },
  { id: "rockfree", group: "limits", name: "Rock-free zones", tip: "No falling rocks land here.", test: (t) => /^FallingRockExclusionArea/.test(t) },
  // ---- the enemies' walk map
  { id: "navcuts", group: "walk", name: "Walk-map cuts", tip: "Cut holes in the enemies' walk map.", test: (t) => /^NavMeshCut/.test(t) },
  { id: "enemyfloor", group: "walk", name: "Enemy floor", tip: "A floor only enemies walk on.", test: (t) => t === "NavMeshDummyBox" },
  { id: "walkbox", group: "walk", name: "Walk Map Boxes", tip: "The walk map is made again inside them.", test: () => false },
  // ---- Epona
  { id: "horse", group: "horse", name: "Horse zones", tip: "Change how Epona behaves here, or keep her out.",
    test: (t) => /^(ForbidHorseToEnterAreaBox|Horse(InvalidateRestartPos|MoveToTarget|SpeedLimit|DisableLimitShiftAndTurn|ForbidToSlide)Area)/.test(t) },
  { id: "horsejumps", group: "horse", name: "Horse jumps", tip: "Where Epona can or can't jump.", test: (t) => /^Obj_HorseJump/.test(t) },
  { id: "horsespots", group: "horse", name: "Horse spots", tip: "Where Epona is put.", test: (t) => /^(HorseAnchor|OwnedHorse)/.test(t) },
  // ---- camera
  { id: "camera", group: "camera", name: "Camera boxes", tip: "Change the camera inside.", test: (t) => t === "CameraChangeAreaBox" },
  { id: "camtargets", group: "camera", name: "Camera targets", tip: "Where a camera box turns the view.", test: (t) => t === "ShowToCameraPoint" || t === "CameraAnchor" },
  { id: "campass", group: "camera", name: "Camera pass-under", tip: "The camera may pass under things here.", test: (t) => t === "CameraPassThroughUnderAreaBox" },
  { id: "indoor", group: "camera", name: "Indoor areas", tip: "Mark indoors, under a roof.", test: (t) => /^IndoorArea/.test(t) },
  { id: "shakes", group: "camera", name: "Screen shakes", tip: "Shake the screen and the pad.", test: (t) => t === "Obj_CameraShakeManager" },
  // ---- look
  { id: "fog", group: "look", name: "Fog boxes", tip: "Fog inside the box.", test: (t) => t === "VolumeFogArea" },
  { id: "light", group: "look", name: "Palette areas", tip: "Change the light colours or weather inside.",
    test: (t) => /^(EnvPaletteTimeTableChangeArea|FixedEnvPaletteChangeArea|WeatherPaletteChangeArea|AreaOverwriteEnvParam)/.test(t) },
  { id: "lights", group: "look", name: "Light changes", tip: "Change how bright a light is.", test: (t) => /^LocationalLight/.test(t) },
  { id: "dust", group: "look", name: "Dust zones", tip: "Sandstorm dust inside.", test: (t) => t === "DustArea" },
  { id: "thunder", group: "look", name: "Thunder", tip: "Where thunder strikes.", test: (t) => /^WorldMgrThunder/.test(t) },
  { id: "culling", group: "look", name: "Culling boxes", tip: "Hide or show objects by where the camera is.", test: (t) => /^AreaCulling/.test(t) },
  // ---- sound
  { id: "sound", group: "sound", name: "Music areas", tip: "Music for the boxes they link to.", test: (t) => /^(BGM_|AreaBgmOverrideActor_)/.test(t) },
  { id: "soundboxes", group: "sound", name: "Sound boxes", tip: "Boxes a music or sound setting uses.", test: U("sound") },
  { id: "ambient", group: "sound", name: "Ambient sounds", tip: "A placed sound, or its settings.", test: (t) => /^(SoundLocator_|SoundRailActor|SoundSettingActor|AutoPlaceLayerSoundSettingActor)/.test(t) },
  { id: "soundrooms", group: "sound", name: "Sound rooms", tip: "How sound passes between rooms.", test: (t) => t === "SoundOcclusionArea" || t === "SoundPortal" },
  // ---- machines
  { id: "movers", group: "machines", name: "Moving ground", tip: "Move or turn a piece of ground.", test: (t) => /^Gro(u)?ondControlActor|^GroundControlActor/.test(t) },
  { id: "pushfields", group: "machines", name: "Push fields", tip: "Push or throw Link and things.", test: (t) => /^(BeltConveyor_Hole|JumpField)/.test(t) },
  { id: "makers", group: "machines", name: "Hazard makers", tip: "Drop or roll rocks, send fire walls or float floors on a timer.",
    test: (t) => /^(Obj_(GanonCastle_)?FallingRockManager|RollingRockSpawnActor|Obj_WaterTemple_FloatFloorManager|MoveFireWallSpawnActor)/.test(t) },
  { id: "burns", group: "machines", name: "Burn boxes", tip: "An unseen box by a torch that burns what touches it.", test: (t) => /^Obj_ChemicalCollision_For_CandleStick/.test(t) },
  { id: "puzzles", group: "machines", name: "Puzzle helpers", tip: "Run a puzzle or a fight, or mark where a block must go.",
    test: (t) => /^(Obj_Gimmick_AnswerPosAnchor|Obj_MovableBox_BasePosAnchor|ForestTemple_MovableBox_Puzzle_Manager|MultipleGhostPicturesManager|BombFlowerChainExplosionManager|Obj_DreamWorldTimerManager|Scrub_(Deku_Brothers|ForestStage)_Manager|Enemy_KotakeKoumeBattleManager|TerrorEmitActor)/.test(t) },
  // ---- spots
  { id: "walk", group: "spots", name: "Scene spots", tip: "A spot a scene or an exit uses.", test: (t) => t === "DestinationAnchor" },
  { id: "charspots", group: "spots", name: "Character spots", tip: "Where a character stands, sleeps or walks to.", test: (t) => /^(Anchor(Action\d+|Sleep|GoBackHome|LookOnly)|FishAnchor|CrawlAnchor)/.test(t) },
  // ---- the play area: the build's own boxes (oot/bounds.py: found by their mark, not their type, kindOf) and the ground's own pieces
  { id: "safe", group: "play", name: "Safe Boxes", tip: "Where Link is safe to stand.", test: () => false },
  { id: "kill", group: "play", name: "Kill Boxes", tip: "Falling in here sends Link back.", test: () => false },
  // (the actors that place a scene of the map's ground: Terrain component, no model [files: the 17 such types, named for their scene])
  { id: "ground", group: "play", name: "Ground parts", tip: "Where a part of this map's ground is placed.", test: (t) => /^(?!.*Actor)[A-Z][A-Za-z]+(_Child|_Adult)?_(\d\d|1st|2nd|3rd)$/.test(t) },
  { id: "other", group: "other", name: "Other", tip: "Hidden boxes that fit no other group.", test: () => true },
];
const BY_ID = new Map(KINDS.map((k) => [k.id, k]));
export const kindById = (id) => BY_ID.get(id) || null;

const cache = new Map();
// SAFE AND KILL BOXES, SO THEY CAN BE HIDDEN (a design decision, 2026-11-19): a placed one is an Area, and on a map with no Area of its own it is not a Logic piece (shell.js guessRole): it was always drawn and,
// being big, always under the mouse. Its kind comes from its mark whatever its role; off, it is neither drawn nor picked (logic.js logicDrawn)
// (and a Walk Map Box, the same way: never placed, big, told by its walkBox mark, oot/navbake.py)
const isOob = (a) => !!a && (a.oob === "safe" || a.oob === "kill" || a.walkBox === true);
const oobId = (a) => (a.walkBox === true ? "walkbox" : a.oob);
const boxPiece = (a) => a.role === "Logic" || isOob(a);
let oobShown = local.get("boxOob", true) !== false;      // (the families' switch for the ones that are not Logic pieces: Hide all and the button's click)
// the kind of a type (t, without _MkS), what a wall stops and what an Area is for: cached by the three
export function kindFor(t, who = "", use = "") {
  const key = `${t}|${who}|${use}`;
  let k = cache.get(key);
  if (!k) { const wall = familyOf(t).id === "walls"; k = KINDS.find((x) => x.test(t, wall, who, use)) || KINDS[KINDS.length - 1]; cache.set(key, k); }
  return k;
}
// a Logic piece's kind, or a Safe / Kill Box's (null for any other piece)
export function kindOf(a) {
  if (isOob(a)) return BY_ID.get(oobId(a));
  if (!a || a.role !== "Logic") return null;
  const t = String(a.type || "").replace(/_MkS$/, "");
  return kindFor(t, familyOf(t).id === "walls" ? wallWho(a) : "", AREA_RE.test(t) ? useOf(a) : "");
}

// the kinds switched off (kept per browser, as S.logicShow is)
const hide = new Set(local.get("boxHide", []));
const save = () => { local.set("boxHide", [...hide]); local.set("logicShow", [...S.logicShow]); local.set("boxOob", oobShown); requestDraw(); emit("walls:changed", {}); emit("boxkinds:changed", {}); };
export const boxHidden = (a) => { const k = kindOf(a); return !!k && hide.has(k.id); };
// a piece's family switch is on (and, for a wall that does not stop Link, the other-walls switch)
const gateOpen = (a) => { if (a.role !== "Logic") return oobShown; const f = familyOf(a.type).id; return S.logicShow.has(f) && (f !== "walls" || wallShown(a)); };
const logicPieces = () => S.list.filter(boxPiece);
// a Safe / Kill Box that is not a Logic piece: drawn? (picked ones always are)
export const oobDrawn = (a) => !isOob(a) || (oobShown && !hide.has(oobId(a))) || S.selection.includes(a.hash);
// THE LIST'S NUMBERS IN ONE PASS over the map's pieces: [{kind, n, on}] in KINDS order (a kind shows when one of its pieces is drawn by its switch and
// the kind is not switched off). The list asks once per paint, not once per kind (6,000 pieces and 90 kinds would be half a million tests)
export function kindsHere() {
  const n = new Map(), open = new Set();
  for (const a of S.list) {
    if (!boxPiece(a)) continue;
    const k = kindOf(a);
    n.set(k, (n.get(k) || 0) + 1);
    if (!open.has(k) && gateOpen(a)) open.add(k);
  }
  return KINDS.filter((k) => n.has(k)).map((k) => ({ kind: k, n: n.get(k), on: open.has(k) && !hide.has(k.id) }));
}
export function kindOn(id) {
  if (hide.has(id)) return false;
  return logicPieces().some((a) => kindOf(a).id === id && gateOpen(a));
}
// one kind on or off. On: its pieces' family switches open, and any other kind that opening would show (and was not showing) is kept hidden
export function setKind(id, on) {
  if (!on) { hide.add(id); save(); return; }
  const here = kindsHere();
  const before = new Set(here.filter((x) => x.on).map((x) => x.kind.id));
  hide.delete(id);
  for (const a of logicPieces()) {
    if (kindOf(a).id !== id) continue;
    if (a.role !== "Logic") { oobShown = true; continue; }
    const f = familyOf(a.type).id;
    S.logicShow.add(f);
    if (f === "walls" && !wallShown(a)) S.logicShow.add("otherwalls");
  }
  for (const x of kindsHere()) if (x.kind.id !== id && !before.has(x.kind.id) && x.on) hide.add(x.kind.id);
  save();
}
// every family switch on or off. On keeps the kinds you switched off hidden (the button's click), unless `reset` (the list's Show all)
const FAMS = ["walls", "otherwalls", "triggers", "camera", "spawn", "env", "walk", "other"];
export function setAllKinds(on, { reset = false } = {}) {
  if (on) { for (const f of FAMS) S.logicShow.add(f); if (reset) hide.clear(); }
  else for (const f of FAMS) S.logicShow.delete(f);
  oobShown = !!on;
  save();
}
// a whole group on or off (its heading's switch): each kind of it this map has
export function setGroup(gid, on) {
  const ids = kindsHere().filter((x) => x.kind.group === gid).map((x) => x.kind.id);
  if (!ids.length) return;
  if (!on) { for (const id of ids) hide.add(id); save(); return; }
  for (const id of ids) hide.delete(id);
  const keep = new Set(ids);
  const before = new Set(kindsHere().filter((x) => x.on).map((x) => x.kind.id));
  for (const a of logicPieces()) {
    if (!keep.has(kindOf(a).id)) continue;
    if (a.role !== "Logic") { oobShown = true; continue; }
    const f = familyOf(a.type).id;
    S.logicShow.add(f);
    if (f === "walls" && !wallShown(a)) S.logicShow.add("otherwalls");
  }
  for (const x of kindsHere()) if (!keep.has(x.kind.id) && !before.has(x.kind.id) && x.on) hide.add(x.kind.id);
  save();
}
// OTHER LAYERS in the same list: a thing to show that is not a Logic piece (voxels.js: the game's voxel cubes). A layer is {id, name, tip, group,
// here() -> listed for this map, count() -> number or null, on() -> shown, set(shown)}; it says "boxlayers:changed" when its row should be painted
// again. It sits under its group's heading (the voxel cubes under Play area). The button's own click and Show all leave layers as they are (a layer
// can be heavy); Hide all hides them.
const layers = [];
export const addLayer = (l) => { layers.push(l); };
export const layersHere = () => layers.filter((l) => l.here());
export const hideLayers = () => { for (const l of layers) if (l.on()) l.set(false); };
export const allKindsOn = () => kindsHere().every((x) => x.on);
export const anyKindOn = () => kindsHere().some((x) => x.on);
export const _reset = () => { hide.clear(); cache.clear(); uses = null; oobShown = true; local.set("boxHide", []); local.set("boxOob", true); };

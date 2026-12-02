# <img src="docs/icons/options.svg" width="34" align="absmiddle"> OoT Remake World Editor

> [!WARNING]
> **VIBE CODED JUMPSCARE**
>
> This whole tool is 100% AI coded. I don't write the code, and I'm no professional developer. What I do is micromanage it. I decide what gets built, test everything by hand in the game for hours and hours, and send back whatever's wrong until it's right. So it's not zero effort, but it's not a professional's work either.

> [!CAUTION]
> **EXPECT BUGS**
>
> This is an early version and I haven't tested every little thing yet. Some features have never been tried in the game at all (there's a list further down), and the parts I have tested can still break in ways I haven't run into. Baking light and enemy walk maps are very experimental and most likely won't work correctly yet.

> [!CAUTION]
> **BACK UP YOUR SAVES**
>
> This tool will mess with your saves. Play can change where a save starts, the Save Manager edits them directly, and anything you save in the game while a mod is on stays in that save. The editor keeps a backup each time it writes to one, but don't count on that alone. Copy your recomp's save folder somewhere safe before you start, and use a spare save slot for testing.

This is a very early-stage mod tool for the Ocarina of Time remake. It isn't finished, but it works so far on recomps. I can confirm Hookshot, HeyListen and Longshot, and likely any other recomp too. I haven't tested it on emulators yet.

It lets you add, remove and move any object, NPC or piece of scenery in the entire game. It can wire up events and triggers between custom-placed switches, the death of enemies or even Link coming into contact with invisible trigger boxes, so you can build your own encounters and puzzles. Custom-placed NPCs can have custom dialogue with branching trees that rely on existing flags in vanilla or your own named ones, multiple-choice questions, and control over which expressions or animations they play while they talk.

When you're done, it just creates a mod for you. Your mod is basically a list of the changes you made to the base game and the things you added to it, built into the usual mods folder format. Export it, share it, and anyone can drop it in and play. The plan is for this to work on any version of the game.

I'm always wanting to improve it, so if something breaks or feels off, please let me know. There's a bit on that just below.

## Getting started

It's Windows only for now. That's all I've run it on.

1. Back up your saves first. Copy your recomp's save folder somewhere safe, because this tool changes saves.
2. Download this repo and run `Map Editor.bat`. It borrows the Python that comes with your recomp's builder (the Longshot Launcher, or Hookshot's or HeyListen's builder), so there's nothing extra to install. If it can't find one, it asks where your Longshot folder is.
3. The first time, it asks for your game folder. Paste it in. You can change it later with the button next to Play.
4. Load a map. There's a quick tour the first time, and each tab has its own. You can replay them from Options > Tours.
5. Hit Play to build your mod and boot straight into it.
6. When you're happy, go to Options and hit Export. That gives you a zip to share.

You need your own copy of the game. Nothing from the game comes with this.

The four `.dll` files in `oot/` are small helpers for the slow jobs, like baking light and working out where enemies can walk. Their source is in `native/`, with the scripts that build them, if you'd rather check or build them yourself.

## Found a bug?

Please tell me. I'd much rather know. Open an issue on this repo and pick Bug report. It's a short form.

Hey, it really helps if you can include:

- What you did, step by step, and what went wrong. Something like "I placed a Stalfos in the Deku Tree, hit Play, and the game closed while loading" is perfect.
- What you expected to happen instead.
- Which map you were in, and whether it happened in the editor or in the game.
- Which recomp you're on, and its version.
- Your mod, if you're happy to share it. Options > Export gives you a zip you can drag into the issue. Most bugs I can find in minutes with the mod, and can't find at all without it.
- A screenshot or a short clip, if it's something you can see.

To save you digging for half of that, the editor has Options > Report a Bug. It gathers the technical details for you (versions, the map you're in, the last errors), shows you exactly what it's going to share, and opens the form with them already filled in. Nothing is sent until you post it yourself.

Don't worry about getting it perfect. A rough report with those bits beats a tidy one without them, and it saves us both a load of back and forth.

## <img src="docs/icons/mod.svg" width="24" align="absmiddle"> Your mod

Everything you change goes into a mod. Pick New Mod from Options at the top left, or from the Mod button next to it, then pick a map and start editing. One mod can change as many maps as you like.

- **Save, Save As and Autosave** are in Options. Autosave is off until you turn it on.
- **Export** gives you a zip. Anyone can unzip it into their game's mods folder and play it, or Import it into their own editor to see how you built it.
- **My Mods** shows every mod in your game's mods folder. You can switch each one on or off and change the order they load in. If two mods change the same file, the editor mixes them into one where it can, and tells you which one wins where it can't.
- **Mods Folder** opens the game's mods folder for you.

## <img src="docs/icons/editor.svg" width="24" align="absmiddle"> Editor

The editor is your 3D view into the world. Once you've picked a map, you can fly around it with WASD and look around by holding the right mouse button. You can turn on your Gizmo at the bottom left, which is also where you'll find the filters for the overwhelming number of hidden boxes the maps use for various things. I would keep them off, but you can experiment by turning some on if you want.

<img src="docs/readme/editor.webp" alt="The editor: the Objects list on the left, the 3D view of Kokiri Forest, and the controls along the bottom">

Click any object and its settings show up in Properties on the right: what's in a chest, how a door starts, that sort of thing. Right-click an object for the quick stuff like Copy, Duplicate and Unlock. Undo and Redo are at the top.

The bottom bar shows your controls. If any of them bother you, you can rebind every key you see there from Options at the top left. On the right side of this bar is your save button or your last saved time, and after that the 3D Render & Camera controls. Camera is your WASD movement speed, your FOV and a resolution slider for those who might need it. 3D Render is where you can either cut back on the visuals for some performance if your device is struggling, or render the game's actual lighting (to an extent, at least) inside the editor's view. You can turn on animations for NPCs too, which is nicer to look at but completely optional.

Most outdoor places come as two maps, one for Child Link and one for Adult. They're separate, so something you add to one won't be in the other.

The Load number at the top tells you how much the busiest spot of your map is holding, against the heaviest map in the game (the Fire Temple, at 780). It isn't an exact limit, but the game has frozen in testing at around 890, so if it goes red, thin things out.

## <img src="docs/icons/objects.svg" width="24" align="absmiddle"> Objects

The Objects menu is where you'll find every NPC and object. You can add pretty much everything from here. Everything can be placed anywhere, but don't expect everything to work out of the box. Surprisingly, a lot of bosses actually work just fine when you place them on their own. Others don't yet, and I'm working through what each one needs.

To place something, drag it into the world, or click it and then double-click where it should go. There's a tab for each kind of thing (Enemies, Switches, Doors, Platforms, Treasure, Props, Structures, People and so on) and a search. By default everything is grouped by where the game uses it, and you can favourite the ones you use most.

<img src="docs/readme/objects.webp" alt="The Objects list: a tab for each kind of object, and the objects grouped by where the game uses them" width="340">

If you see something in the map you like, you can right-click it to Unlock it, then move it, duplicate it and so on. If any objects are missing from the menu, please let me know. Having everything is much better.

Full Rooms are whole rooms lifted out of the game, with everything the game puts in them. They place, but a lot of them don't work properly yet.

## <img src="docs/icons/studio.svg" width="24" align="absmiddle"> Object Studio

Object Studio is its own little 3D space where you can drag in any objects you like and line them up precisely with magnets, exact rotation and scale. Then you save the result as one object of your own and place it like anything else.

<img src="docs/readme/studio.webp" alt="Object Studio: three stone blocks on the bench, one picked, with its place, turn and size on the right">

## <img src="docs/icons/doors.svg" width="24" align="absmiddle"> Doors

Doors have their bars and locks built in. You don't place those separately, and a door you place has none of them until you ask for them. Click the door and look in Properties:

- **Starts: Open or Barred.** Open is a plain door that opens when Link walks up to it. Barred drops the bars on both sides until one of your Logic rules takes them away, like when every enemy in the room is beaten.
- **Small key.** Tick it and the door gets chains that a Small Key opens. The key gets used up.
- **Boss lock.** Boss doors have this one, and it's ticked by default. It's the big chain lock that only the dungeon's Boss Key opens. Untick it if you just want a big door.

A door is either barred or locked with a key, not both, so picking one takes the other off. The game only counts Small Keys and Boss Keys inside its own dungeons, so key locks are for dungeon maps.

Rooms you place whole are different. They keep the doors, bars and locks the game gave them.

If you want bars somewhere that isn't a door, Seal Bars (they go when their enemies are beaten) and Switch Gates (they open from a switch) are their own objects.

## <img src="docs/icons/boxes.svg" width="24" align="absmiddle"> Boxes

Boxes are invisible in the game. You stretch one to the size you need, and each kind does one job. They're in Objects, under Boxes.

- **Trigger Box.** Sets off one of your Logic rules when Link walks in.
- **Hit Box.** Sets off a rule when something hits inside it.
- **Load Zone.** Sends Link to another map when he walks in. You pick where he arrives.
- **Light Zone.** Everything inside takes on one look: a dungeon, a cave, a house, a time of day or the weather.
- **Invisible Wall and Horse Wall.** One stops Link. The other stops Epona and lets Link through.
- **Teleport Spot.** Where Link lands, and which way he faces, when a rule teleports him.
- **Walk Map Box.** Lets enemies walk on the floors you've built inside it. Very experimental, like the walk maps themselves.
- **Song Spot.** Sets off a rule when Link plays its song inside it.
- **Safe Box and Kill Box.** These are for building outside the map. There's a bit on them further down.

## <img src="docs/icons/dialogue.svg" width="24" align="absmiddle"> Dialogue

The Dialogue menu has every line of speech in the game, and it's where your own characters get their words.

**The game's own people.** Find lists everyone in the game who talks. Search by name or by any words they say, and filter by Child or Adult. Click someone and you get everything they say as a simple list. Click a line, type over it in the game's own speech box, colour a word or two if you like, and hit Keep. Put Back gives you the game's words again, and Your changes lists every line you've touched. If you search for some words, Replace swaps them in every line that has them, all at once.

<img src="docs/readme/dialogue.webp" alt="Dialogue: the list of people, Fado's lines, and one line open in the game's speech box">

There's a Lines and Chart switch at the top right. Chart shows the same talk as a flowchart: the boxes, the questions, the answers and the flags it checks along the way. It's the easiest way to see how a conversation really branches.

<img src="docs/readme/dialogue-chart.webp" alt="Dialogue's Chart view: a talk as boxes and arrows, branching on a flag">

**Your own people.** Place someone from the People tab in Objects and they show up under Your people. Open them and you build their talk as a flowchart: speech boxes, questions with 2 to 4 answers, branches that depend on a flag (one of the game's or one you name yourself), giving Link an item, an animation on each box, and different talks for later in the story.

## <img src="docs/icons/logic.svg" width="24" align="absmiddle"> Logic

The Logic system lets you set up rules: when something happens, what follows and when. A switch is pressed, so a gate opens. You can have it spawning chests or enemies, opening doors, teleporting Link, playing SFX and chaining camera sequences (like the ones that show you a gate unlocking or a chest spawning somewhere), and I keep adding more.

Each rule reads as a short card you can open and change, so there's no noodle spaghetti to untangle.

A rule stays where you put it and keeps its name, whatever you change elsewhere. One step can have extra causes of its own ("the gate opens, also when the eye switch is hit"), you can pick several objects in one go, and clicking any object's name shows everything it sets off and everything that is done to it.

<img src="docs/readme/logic.webp" alt="Logic: the list of rules on the left, and one rule open as a card. When a Stalfos is defeated a chest appears at once and a gate closes two seconds later">

A rule can be set off by a switch being pressed or hit, a torch being lit, enemies being defeated, a chest being opened, something being broken, Link walking into a Trigger Box or coming near something, Link entering the map, Link having talked to someone, or a flag being set. You can stack a few of them and choose whether the rule needs all of them or any one.

What follows can be chests and enemies appearing or disappearing, gates, doors and Seal Bars opening or closing, platforms starting and stopping, torches lighting, ladders dropping and Link being teleported. Each step sits on a small timeline, so you can make one wait before it happens, and you can choose whether the result stays for good or resets.

There are enemy ones too. A rule can go off when an enemy is hit, stunned, low on health or notices Link, and a step can hurt an enemy, heal it, make it unable to see Link or send it after him.

## <img src="docs/icons/ground.svg" width="24" align="absmiddle"> Ground

The Ground tool is what you'll use to raise and lower the map's terrain. Not the objects, or any ground surface that is an object. Only the terrain, and some interior maps don't actually have any. It's a simple enough tool: you can raise, lower, flatten and smooth, and choose how harshly it does it. Each drag is one undo step, and Put back gives you the game's own ground again. Note, though, that the more of the ground you change, the longer your build takes. That's how it is for now, and I'm trying to speed it up.

<img src="docs/readme/ground.webp" alt="The Ground tool: Raise, Lower, Flatten and Smooth, with the brush's size, height and hardness">

At first, you couldn't leave the default boundaries of a map, because invisible voxels are layered over its surfaces and anything outside them would kill Link. That now rebuilds automatically, so you can expand outside those boundaries and raise or lower the ground as you see fit. In theory, that means larger custom maps, but I haven't fully tested that yet.

## Building outside or under the map

The game decides where Link is allowed to stand. Step outside that, and he falls out and gets put back on safe ground, even if you've built a perfectly good floor there. So if you build off the edge of a map, high up in the air or underneath it, he'll drop out the moment he gets there.

The fix is a Safe Box. You'll find it in Objects, under Boxes.

1. Place a Safe Box where you've built.
2. Stretch it so it covers the whole space, from under your lowest floor to above your highest.
3. That's it. Anywhere inside the box, Link is safe. You can't see the box in the game.

If a box is too big, the editor tells you when you hit Play. Use a few smaller ones side by side instead.

There's a Kill Box too, which does the opposite. Link falls out when he touches it, like a pit.

## <img src="docs/icons/play.svg" width="24" align="absmiddle"> Play

Play builds your mod and starts the game with it. The cog on the left half of the Play button opens Play options:

- **Boot into.** A save of your choice, or the title screen.
- **Launch into map.** Starts you in the map you're editing. You pick the save, which entrance Link arrives at, and whether he's Child or Adult. Play sets that save to start there, and keeps a backup of it first.
- **Bake ground light.** Off by default, and marked Experimental. Switched on, it works out the light and shadows again where you changed the map. Left off, the ground keeps the game's own light.
- **Remake enemy walk map.** Also off by default and marked Experimental. Switched on, it lets enemies walk on what you built. It can take minutes on a big map.
- **Play Vanilla.** Starts the game without your mod.

Those two are very experimental and most likely won't work correctly yet, which is why they start switched off. If you try them and a map looks wrong or enemies act strangely, switch them off again. Export builds your mod the same way Play does, so whatever those two switches are set to goes into the zip you share as well. The Export window shows which were used.

The controller button next to Play is where you choose the game folder, or add another one if you have more than one recomp.

## <img src="docs/icons/models.svg" width="24" align="absmiddle"> Models

There's a built-in 3D model viewer for the game's characters. You can light them up with proper in-engine lighting, change the background colour (there's a green one if you want a green screen) and play their animations.

<img src="docs/readme/models.webp" alt="Models: Malon in the viewer, with her animations and the light on the right">

## <img src="docs/icons/save-manager.svg" width="24" align="absmiddle"> Save Manager

You can edit your saves from here: items, equipment, hearts, magic, rupees, flags, where Link starts and whatnot. It used to be live, but it currently isn't, so consider it a normal save editor for now. If the game is open, save here and then load the save again from the title screen to see your changes. It keeps a backup of the slot every time it saves, and you can restore one if something goes wrong.

## 🧪 Untested features

These were built from the game's own files, but I haven't tried them in the game yet. The editor doesn't label most of them, so this list is the place to check. They might work first time. They might not. If you try one, I'd love to know how it went.

The main ones right now:

- 🧪 Baking ground light and remaking the enemy walk map (both in Play options), and the Walk Map Box. Very experimental, and most likely won't work correctly yet
- 🧪 Song Spot: Link plays a song inside a box and it sets something off
- 🧪 Small Key locks and Boss locks on doors you place
- 🧪 Load Zones, Light Zones and Kill Boxes
- 🧪 Steps you add to the game's own conversations
- 🧪 Shop shelves with your own prices
- 🧪 Whole dungeon rooms. They place, but a lot of them don't work properly yet
- 🧪 Some bosses. Gohma, King Dodongo, Phantom Ganon, Morpha, Bongo Bongo, the Iron Knuckles and Twinrova's second phase haven't been seen fighting properly yet
- 🧪 Playing an exported mod on another PC or on an emulator

## <img src="docs/icons/brain.svg" width="24" align="absmiddle"> Brain

The Brain tab is hidden for now. It's too early to be worth using.

The idea is to show how each enemy thinks as a simple flowchart, as close to the vanilla AI as I can get it. Then you could make enemies harder, easier or just different, without scripting anything. It'll come back once Logic and expanding maps are finished.

## Licence

MIT. Use it, change it, share it. The full text is in [LICENSE](LICENSE).

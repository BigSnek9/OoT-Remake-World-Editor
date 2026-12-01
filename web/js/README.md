# `editor`: the viewer's public API

> **v1.0 (2026-11-14): read this first. Parts of the text below describe the screen before it.**
> The Maker is the only screen; the advanced editor went. What changed for anyone reading this file:
> - **The page** (`index.html`): `#top` (Level, Area, age, undo / redo, Teleport, Play), `#body` with `#railleft`,
>   `#dockleft` (the Toolbox), `#view`, `#dockright` (the piece panel), `#railright`, and `#statusbar`. Mount slots that
>   exist: `view:mode` (a prompt, top middle of the view), `view:maker` (the snap toggles, in the status bar),
>   `status:save` (the save chip). Gone: `left:add`, `ledger`, `inspector:maker`, `view:tools`, `topbar:actions`.
> - **Docked panels**: `makeWindow({panel: "left" | "right", key})` (`win.js`) puts a window in that side's dock: no
>   dragging, no size of its own, Esc never closes it, `away()` does nothing. With no dock on the page (the test page) it is
>   a floating window as before. `docks.js` sizes the docks (`--dock-left`, `--dock-right`) and makes the piece button.
> - **Gone**: `outliner.js`, `leftpanel.js`, `inspector.js`, `panels.js`, `maker/strip.js`, `edit/ledger.js`,
>   `edit/addtab.js`, `edit/maker.js` (the character maker's panel; the store still keeps characters), `maker.advanced`,
>   `maker.setActive`, `maker.setAdvanced`, the events `maker:mode` and `maker:advanced`. `maker.active` is always true.
> - **New**: `edit/check.js` (the level's checks: `editor.changes.checks.problems()`, POST /api/validate after each edit;
>   it was the ledger's), `edit/wireicons.js` (one table of icons and one-word effects for every place a wire shows),
>   `maker/status.js` (the status bar's line: what the mouse and keys do now), `docks.js`.
> - **Wires** are shown as diagrams (`edit/wirecard.js`): chips, an ALL / ANY joint, an icon and a word for the effect.
>   The sentences (`backend.sentence`, `slotSentence`) are kept as tooltips and accessible names only.
> - **Moving**: a press on a *selected* piece that moves 5 px picks it up and drags it (`edit/grab.js` `quick`); the arrow
>   keys nudge the selection one grid step (`edit/tools.js` `nudgeKey`).
> - **Styles**: `style.css` and `edit.css` were rewritten on one token set (`--z-*`). The `--m-*` and `--oe-*` tokens are gone.
> - **The test page** keeps its timers and frames running while it is in the background (`tests.html`).
> - **Hand-run tests**: `maker/tests/regress.test.js` (run by hand in the app page) still tests the Toolbox as a floating
>   window (moving it, sizing it from its edges); those parts no longer apply in the app, where it is docked.

Everything outside the viewer's modules (the editing tools in `web\js\edit\**`, the console) talks to the viewer through one object:

```js
import { editor } from "../editor.js";   // from web\js\edit\*.js; also window.editor
```

Do not import any other viewer module: their insides will change. If something is missing here, ask in `tasks\STATUS_B.md`.

Conventions: **hashes are strings** `"0x"` + 16 lowercase hex digits. Positions are metres, rotations **radians** (as in the
game files), scale is a factor. Nothing in this API records a change or touches the mod: that is `editor.changes` (the editing tools).

## Objects

An object is the layout record `/api/layout` returns (server `oot\level.py load_set`), addressed by hash:

```js
{ hash: "0x720a1f80a426464c", type: "Obj_Heart", label: "Obj_Heart", role: "Interactive",   // role: Interactive|Characters|Exits|Logic|Scenery
  file: "Dynamic",                  // "Static" | "Dynamic": which of the layout's two files it is in
  p: [x, y, z], r: [rx, ry, rz], s: [sx, sy, sz],   // r radians; s is [1,1,1] when the file has no Scale
  hasScale: false,                  // whether the file has a Scale field (absent stays absent)
  cond: null | { flag: "...", not: false },          // the Presence condition
  links: [{ to: "0x...", name: "..." }],
  raw: { ...the record as in the file (JSON) } }
```

The record also has `i` (its index in the file) for objects that came from the file; do not rely on it.

| Call | Returns / does |
|---|---|
| `editor.objects.get(hash)` | the object as currently shown (original + changes the editing tools have pushed with `scene.upsert`), or `null` |
| `editor.objects.original(hash)` | the object as in the game files, or `null` for an added object. Still answers for an object removed with `scene.remove` |
| `editor.objects.all()` | array of every shown object (do not mutate; it is replaced on every change) |

## State (read only)

`editor.state` has getters: `area`, `set` (the layout name), `kind` (`"Child"`, `"Adult"`, `"Shared"`, `"Set"`), `mod` (name or
null), `look` (`"tex"` = Edit, `"role"` = Roles, `"game"` = Game), `quality` (`"full"`/`"fast"`), `hour` (0–23.75), `weather`,
`mode`, `viewAs` (`"Child"`/`"Adult"`: how a Shared or Set layout is being looked at; a lens), `locked` (array of hashes
locked in the outliner: tools must not move them), `selection` (array of hashes, a copy), `overrides` (flag → bool; the
lens, never the mod), `loading` (shapes still loading).

| Call | Does |
|---|---|
| `editor.setMod(name)` | the mod being edited (the editing tools call it when a mod is opened or created); emits `mod:changed` |
| `editor.setMode(mode)` | `"view"` (default) or any other name (e.g. `"place"`, `"path"`). While not `"view"`, a click in the view does **not** select: the tool owns the click. Emits `mode:changed` |
| `editor.load(area, set)` | open a layout (promise). Cancels the previous load; frees its GPU memory |
| `editor.reload()` | the current layout again from the server |
| `editor.frame(hashOrObject)` | put it in front of the camera |
| `editor.view(text)` / `editor.camText()` | the camera readout text (`"<area> <set> x .. y .. z .. yaw .. pitch .. hour .."`) and jumping to one; `#view=<text>` links do the same |

## Selection

| Call | Does |
|---|---|
| `editor.select(hashes)` | array of hashes, one hash, or `[]`/`null` for none. Unknown hashes are dropped. The first is the primary (inspector, links, `F`) |
| `editor.selection()` | array of selected hashes, primary first |

Selection survives redraws and `scene.upsert`; a hash removed with `scene.remove` leaves the selection.

## Scene

| Call | Does |
|---|---|
| `editor.scene.three` | `{scene, camera, renderer, canvas}` (three.js objects; add your gizmo to `scene`, remove it when done) |
| `editor.scene.preview(hash, {p, r, s})` | moves/rotates/scales the object **on screen only** (any of p, r, s; merged with earlier previews). `preview(hash, null)` puts it back. Cheap enough to call on every mouse move |
| `editor.scene.upsert(obj \| [obj])` | after a change is recorded: shows the object(s) as given (adds a new hash, replaces an existing one) and clears their preview. Required: `hash`, `type`, `p`. Defaults: `r [0,0,0]`, `s [1,1,1]`, `hasScale` from `raw.Scale`, `role` from another object of the type (else the server's role for the type, guessed from its prefix until that answers: never `"Logic"`), `label` = type, `file "Dynamic"`, `cond null`, `links []`, `raw {}`. Redraw happens once at the next frame. A type the open area does not have is drawn at once as a dashed ≈ box of the kit piece's size (else 1 m) that can be clicked, then as its real shape when `/api/typeinfo` and `/api/models` answer (`needTypes`, below). Anything added (a hash not in the area's files) is always drawn as itself and can be clicked: a locked layer and the Scenery outline/hidden switch apply only to the area's own objects |
| `editor.scene.remove(hash \| [hash])` | after a delete is recorded: no longer shown or listed (`objects.original` still answers) |
| `editor.scene.groundAt(clientX, clientY, ignore = [])` | `{point: [x,y,z], normal: [x,y,z], hash}` where the mouse ray first hits the terrain (`hash: null`) or a real shape (`hash` of that object; locked scenery counts, boxes and pins do not), or `null`. `ignore`: hashes to see through (what you are dragging) |
| `editor.scene.heightAt(x, z, y?)` | the height map's ground height under (x, z) in metres, or `null` (none there, or the ground is hidden). Terrain scenes can lie above each other (the Deku Tree's floors are five scenes the layout places): with `y`, the highest ground at or below y + 0.5; without, the lowest. Use this rather than reading `S.terrainTiles` (an actor's scene adds its `y` to its heights) |
| `editor.scene.ensureModels(types)` | fetches shapes for types not in the layout (added objects; uses `/api/models?types=` on the server), resolves to the types it added |
| `editor.scene.boundsOf(type)` | the type's size in its own space, `[[lo], [hi]]` in metres (actor database, else the decoded shapes' box, else a stand-in), or `null` when nothing has asked for it. For magnets and the drag ghost |
| `editor.scene.isProvisional(type)` | `true` while `boundsOf` is a stand-in (the kit `size` with the pivot at the base, else 1 m): the real size is on its way |
| `editor.scene.needTypes(types)` | asks for the size, role and shapes of types the open area does not have; resolves when they are in (`upsert` calls it itself). A solid clone's name, `<base>_MkS`, is drawn as its base type |
| `editor.scene.matrixOf(obj)` | the `THREE.Matrix4` the viewer draws an object with: `compose(p, quaternion from Euler(r[0], r[1], r[2], "ZYX"), s)`. Gizmos must use the same order or objects jump on release |

When a layout opens, `layout:loaded` fires with the objects as in the files: the editing tools then re-apply its changes for that
layout with `scene.upsert` / `scene.remove`.

## UI

| Call | Does |
|---|---|
| `editor.ui.mount(slot, element)` | puts your element in a slot and shows the slot; returns a function that takes it out again |
| `editor.ui.toast(text, level, {retry, ms, actions})` | a message at the top middle of the view (UI_DESIGN.md B5), a dot for the kind. `level`: `"info"`, `"warn"`, `"error"` (errors stay until dismissed); `retry`: a function, adds a Retry button; `actions`: `[{label, fn, keep}]`, two at most (Show me, Undo). Returns a close function |

Slots (in the B2 shell):

| Slot | Where | For |
|---|---|---|
| `left:add` | left panel, the Add tab | the catalogue (C5) |
| `ledger` | the 32 px strip along the bottom, left of the status text (`#ledgerempty` hides while it holds something) | changes, problems, build (C4) |
| `inspector:maker` | over the inspector column (the column hides while the slot holds something) | the character maker (C6) |
| `view:tools` | over the view, top left, under the lens row (`--lens-bottom`) | Select/Move/Rotate/Scale tools (C3) |
| `view:mode` | **the prompt bar**: over the view, bottom middle (UI_DESIGN.md B1). While it holds something the selected-piece chip (`#mkstrip`) hides | every "do this now" (place, grab, pick, draw a path): give your element the class `z-prompt` (gold outline), its sentence `z-say`, its buttons `z-btn` |
| `topbar:actions` | top bar, right, before Build & play | save state |

## Server

`editor.api.get(path, {signal})` and `editor.api.post(path, body, {signal})` return parsed JSON (`null` for 204). POSTs carry
`X-Editor-Token` from `GET /api/session` (fetched once; none if the server has no such route yet). Failures throw an
`Error` with `status`, `code` (the server's `error`, or `"http"`) and `message`; network failures are retried twice first.

The viewer's own routes (`oot\routes_b.py`, mounted by `server.py` like every `oot\routes_*.py`):

| Route | Gives |
|---|---|
| `POST /api/matmodes {types}` | `{type: [alpha rule per material index]}`: `"cut"` (the game's alpha test is on, or translucent), `"keep"` (alpha test off: drawn solid), `""` (not known: the texture decides). `/api/models` shape records carry the material index `m`. The viewer asks after an area's shapes arrive and redraws |
| `POST /api/typeinfo {types}` | `{type: {bounds: [lo, hi] \| null, role, model: bool, base}}` for types placed in an area that has none of them; `<base>_MkS` answers for its base. Types the game does not know are left out |
| `POST /api/coverage {types}` | `{type: share}`: the smallest share, per axis, of the type's actor-database size that its decoded shapes span. Below 0.75 the palette tile, hover chip and inspector say "≈ partly drawn" (not for characters: their rest pose differs from the database box) |

`editor.scene.groundAt` marches the terrain's heightmap (about 1–2 ms a call) instead of raycasting its triangles (70–117 ms
a call in Kokiri Forest and Hyrule Field); objects are still raycast. Calling it on every pointer move is fine.

**Display** (the look pill's screen button, `web\js\perf.js`): the view's resolution, per browser: **Auto** (default: a pixel
budget of 2560 × 1440, so a 4K view renders at about 1440p and smaller views at the screen's own scale, up to 2x), 50%,
75%, 100% (one pixel per CSS pixel), Sharp (the screen's own scale, up to 2x); and an optional frame readout (fps, frame
ms, worst frame, the draw call's CPU ms, draw calls, triangles, buffer size), shown at the view's bottom right.

## Events

`editor.on(name, fn)` returns a function that unsubscribes. Handlers that throw are logged, never break the viewer.

| Event | Payload | When |
|---|---|---|
| `layout:loaded` | `{area, set, kind}` | a layout's objects are in (shapes and lighting still arriving) |
| `selection:changed` | `{hashes, from}` | `from`: `"view"` (click), `"list"` (outliner/inspector), `"api"`, `"load"` |
| `object:changed` | `{hash, removed?}` | one per object after `scene.upsert` / `scene.remove` |
| `objects:changed` | `{hashes, removed?}` | once per `upsert` / `remove` call |
| `mode:changed` | `{mode, was}` | `setMode` |
| `mod:changed` | `{mod, was}` | `setMod` |
| `look:changed` | `{look}` | Edit / Roles / Game |
| `quality:changed` | `{quality}` | Full / Fast |
| `lens:changed` | `{overrides}` | flag overrides changed (never part of the mod) |
| `env:changed` | `{hour, weather}` | time or weather changed |
| `hover:changed` | `{hash}` | the object under the mouse (or null) |
| `models:loaded`, `bake:loaded`, `env:loaded` | `{...}` | parts of an area arrived (`bake:loaded` has `gpuBytes`) |
| `load:error` | `{what, error}` | a part of the area failed to download after retries |
| `changes:attached` | `{present}` | `editor.changes` was set or cleared |
| `build:requested` | `{mod}` | the top bar's Build & play was pressed (with no mod open, B shows a toast instead) |
| `maker:mode`, `maker:advanced`, `maker:kit`, `maker:settings`, `maker:held`, `maker:placer`, `maker:placed` | see `editor.maker` | Maker mode |

## `editor.maker` (Maker mode; the viewer, placing by the editing tools)

Maker mode is the top bar's **Maker / Editor** switch (remembered per browser). In Maker mode the left panel, the
inspector and the character maker are hidden; the view gets a picture palette docked along the bottom (`#palette`)
and a slot `view:maker` (top left of the view, under the lens row) for the editing tools' Maker toolbar (grid, magnets).

| Call | Does |
|---|---|
| `editor.maker.active` | `true` in Maker mode. `editor.maker.setActive(on)` switches; emits `maker:mode {active}` |
| `editor.maker.editText(hash)` | Round 2: opens the sign text box for that object (a wooden board, one box per page, the server's `/api/sign` limits enforced while typing). Since UI_DESIGN.md B6 the box is a movable window (`editor.ui.window` id `"signtext"`), and the viewer adds a **Text** tab to Properties for signs (first lines, Edit text). Promise of `true`, or `false` when the object takes no text. For the editing tools' right-click menu "Edit text". It saves through **the editing tools' `editor.changes.signText(hash, text)`** (asked for in STATUS_B: one `{"op": "text", "set", "hash", "text"}` change, replacing an earlier one for the same sign; text = pages split by a blank line); until that exists the box checks but cannot keep the text |
| `editor.maker.signInfo(type)` | Promise of the server's `/api/sign?type=` answer (`{sign, limits: {lines, pages, perLine, chars}, proven, ...}`) or `null` when the type takes no text. Cached per type |
| `editor.maker.advanced` | Round 2: `false` (the default, per browser) = Maker only: Maker mode is always on, `setActive(false)` is ignored, `#app` has the class `basic` and the Maker / Editor switch, the editor's panels and the `view:tools` slot are hidden. `editor.maker.setAdvanced(on)` (the top bar's Settings ▸ "Show advanced editor") switches; emits `maker:advanced {advanced}`. Nothing is removed: on, everything is back as before |
| `editor.maker.kit` | the kit or `null` until loaded: `{version, categories, pieces, sample, byId}`. `sample: true` = the server's `/api/kit` was missing and a built-in sample is shown |
| `editor.maker.loadKit()` | promise of the kit (`GET /api/kit` once); emits `maker:kit {kit}` |
| `editor.maker.piece(id)` | a kit piece by id, or `null` |
| `editor.maker.skinOption(piece)` | MAKER.md 25: the piece's skin, the first of the kit's `options` (`[{key, label, explain, default, values: [{value, label, explain, type?}]}]`) whose values name a game actor (`type`), or `null` (field names: the viewer's reading of MAKER 25; the server's kit may rename them) |
| `editor.maker.skinOf(piece)` | `{option, value}`: the skin chosen last on this browser, else the option's default; `null` without a skin |
| `editor.maker.typeOf(piece)` | the game actor the piece is drawn and placed as: its chosen skin's `type`, else `piece.type` |
| `editor.maker.setSkin(id, value)` | **the editing tools' card:** a skin was chosen (on a placed piece or before placing). The bar's tile and picture follow it, and so does the next one placed. Per browser; emits `maker:skin {id, value}`; false for an unknown piece or value |
| (the held piece) | with a skin chosen, the piece the placer gets (`pick`, `drag`, `drop`) is the skin's: `type` = that skin's game actor, `pieceType` = the kit's own, `chosen` = `{[option key]: value}`, same `id`. Store `chosen` with the placed object for the card |
| `editor.maker.magnetsOf(piece)` | the piece's magnets `[{p, n, kind}]` in its local space (metres, Y up): its own, else `base` (0,0,0 for pivot bottom), `top`, and four `face` magnets from `size` `[x, height, z]` |
| `editor.maker.settings` | frozen `{magnets, gridSnap, gridVisible, gridStep, vStep, gridFade, turn}` (defaults true, true, true, 0.5 m, 0.25 m, 12 m, 90°). Per browser, never in the mod |
| `editor.maker.set(partial)` | changes settings (checked: gridStep one of 0.25 / 0.5 / 1 / 2 / 4, gridFade 4–40, turn 15 / 30 / 45 / 90); saved per browser; emits `maker:settings {settings}` |
| `editor.maker.held` | the piece being placed from the palette (dragged, or picked for click-to-place), or `null` |
| `editor.maker.attach(placer)` | the editing tools register their placing; returns a detach function. Emits `maker:placer {attached}` |
| `editor.maker.done()` | **placer calls it** when a click-to-place ends (placed without Shift, or Esc): the palette un-highlights the tile |
| `editor.maker.placed(piece, hash)` | **placer calls it** after each placed piece (`hash` as `editor.changes.add` returned it); emits `maker:placed` |
| `editor.maker.cancel()` | ends the current hold (calls `placer.cancel`) |
| `editor.maker.thumb(type)` | promise of a picture URL for a type, or `null` (model not decoded) |

Every piece the placer gets is the kit's piece, frozen, with `magnets` filled in and `dynamic` (`{}` when none), `grid`
and `turn` defaulted: `{id, type, name, category, dynamic, size, pivot, magnets, grid, turn, solid, proven, note}`.

**The placer** (`attach({pick, drag, drop, cancel})`, all optional):

- `pick(piece)`: a tile was **clicked**. Click-to-place: show the ghost under the cursor, place on a click in the view
  (Shift keeps placing), `Esc` cancels. Call `editor.maker.done()` when it ends. The palette does nothing else.
- `drag(piece, ev)`: a tile is being **dragged**, on every pointer move. `ev = {x, y, inView, alt, shift}` (client
  pixels; `inView` = over the 3D view; `alt` = place freely). Show the ghost when `inView`, hide it otherwise.
- `drop(piece, ev)`: released over the view (`ev` as above). Place it. The palette then calls `done()` itself.
- `cancel(piece)`: released outside the view, `Esc` during a drag, or Maker mode switched off. Remove the ghost.

Place with `editor.changes.add({type: piece.type, p, r: [0, yaw, 0], dynamic: piece.dynamic})` (`r` in radians;
a `null` in `dynamic` removes that key from the copied template, on the server). While no placer is attached, the viewer places by
itself so Maker mode stays usable: a drop (or the click after a pick) adds the piece at `groundAt`, rounded to the
grid when `gridSnap` is on; no magnets, no ghost.

The **Play** button (Maker mode, top bar) and **Build & play** on an untitled document (`web\js\play.js`) send the
document in memory, saved or not: `POST /api/play {doc: editor.changes.doc()}` (the server's play-test slot,
`mods\EditorPlaytest`). Nothing is saved and no mod is made. Refusals and other mods that ship the same files
(`conflicts`) are shown in plain words. Build & play on a saved mod is the editing tools' build card (`build:requested`), as before.
What a blocked Play says is `playsay.js` (`blockedSay(problem, {ch, editor, more})`; a design decision, 2026-11-13, after the old
messages and their bare Undo made no sense to a player): never "list of changes", "this change" or "waits
for" (the server's lines with those words are said again, `reword`); a piece set up two ways (the server's `trigger-clash` with
both sides in `clash`, or an older "already waits" refusal) names the piece and both settings ("The Stalfos has two
'appears when' settings: Link comes near, and the Skulltula is defeated.") with a **Keep …** button for each side and
**Show me** on that piece; any other problem's bare Undo is a named action (`undoLabel`: "Remove the wire to the
Stalfos", "Remove the Keese you added", "Put the Pot back").

**The mod menu** (top bar, `topbar.js`) shows **Untitled** until the document is saved, and a dot while there are unsaved
changes (`editor.changes.dirty`, followed on `changes:updated` / `changes:saved` / `mod:opened`). It holds Save (Ctrl+S),
Save as… (Ctrl+Shift+S), the per-browser **Autosave** switch (off by default, `editor.changes.autosave`), and Open: the
saved mods, plus Close for an open one. Opening and closing go through `editor.changes.openMod` / `closeMod`, which ask
about unsaved changes. No mod is created by itself.

**Maker's selected-piece strip** (`maker\strip.js`, `#mkstrip`): while one object is selected in Maker mode, along the
bottom of the view: its plain name (the kit's, else the game's), **Gives / Drops** with the inspector's item picker
(`itemPicker`, exported from `inspector.js`), Turn (by `maker.settings.turn`), Duplicate (one width over along its own X
on the grid step; a clean copy without `GetEventName`), Delete, and Open in Editor. When the object has a
`GetEventName` it says "Opening it also runs an event" with the event's name.

## Camera (Maker only; the viewer, Round 2: first-person fly camera, design decisions)

In Maker only (`#app.basic`) the camera is plain first person:

- Hold the left button in the view and move the mouse to look (the camera turns in place). A left click without a drag
  (under 4 px) still selects / picks up / places. A left press only looks when the editing tools' `pointerdown` did not call
  `preventDefault()` (a piece grabbed), no piece is held (`editor.maker.held`) and the mode is "view". While a press may
  look, its `pointermove`s stop at the window (capture), so no select-box opens behind it.
- W / S fly where the camera looks, in full 3D (look down and press W: straight to that spot); A / D sideways on the
  level; Space / C straight up and down; Shift x3. The speed is metres per second (Speed slider, 1 to 30, default 6, per
  browser `maker.speed`), whatever the frame rate or distance. Q / E stay the editing tools'.
- **Recenter** (toolbar button, key **H**): back to the start view.
- The wheel steps 2 m forward / back along the view, unless a piece is held or an earlier wheel handler called
  `preventDefault()` (the editing tools' raise / lower).
- No orbit, no panning; the right button is the editing tools' menu.
- FOV (40 to 100, default 70, per browser `maker.fov`) and Speed are sliders in the toolbar's Camera drop-down
  (`maker/camtools.js`; `camera.paintCam()` paints them); the advanced editor keeps 60 degrees and its own fly camera.
- The start view: 3 m behind the area's first arrival point (`StartPos`, not an in-air, underwater or minigame one), at
  eye height (1.6 m), level horizon, facing the way Link does. An area opens there.

| Call | Does |
|---|---|
| `editor.camera.look(dx, dy)` | turn by screen pixels (as a drag would) |
| `editor.camera.step(n)` | n wheel steps (2 m each) along the view; n > 0 forward |
| `editor.camera.recenter()` | back to the start view (the button, key H) |
| `editor.camera.setFov(deg)` / `editor.camera.fov` | the field of view in Maker |
| `editor.camera.setSpeed(mps)` / `editor.camera.speed` | the fly speed in Maker (1 to 30 m/s) |
| `editor.camera.stop()` | drop wheel steps still easing |

## Highlight, the grabbed piece's shadow, the selected-piece chip

| Call | Does |
|---|---|
| `editor.scene.highlight(hash, color, {width})` | an outline around the piece's real silhouette, `width` CSS px (0.5 to 12, default 2), seen through everything; `color` a CSS colour (`"#ffd400"`), a number or `[r, g, b]`; `null` turns it off. It follows a previewed (dragged) piece. Drawn after the frame (`highlight.js`): the highlighted instances into a mask, then one pass over just their screen rectangle; nothing runs while nothing is highlighted. The editing tools' outline.js uses it (hover 1.5 px pale, grab 4 px yellow). |

- **Shadow** (`shadow.js`): the piece highlighted 3 px or wider (the editing tools' grabbed one) gets a soft round shadow on the
  ground straight below it (`scene.groundBelow`: the terrain or a game shape, not the piece), lighter and wider the
  higher it is, and a dashed yellow line down to it once it is more than 0.25 m up. The piece is not lifted: it shows
  exactly where it goes (the editing tools' rule).
- **The chip** (`maker/strip.js`): one selected piece shows a small chip at the bottom of the view with its name, "Right-click for
  actions", and "Opening it also runs an event" when it does. Its old buttons live in the editing tools' right-click menu
  (Edit text, Contents, Rotate, Turn, Duplicate, Delete) plus two added here with `editor.changes.addMenuItem`:
  `gives` ("Gives / Drops: <item>", the inspector's item picker, for a drop the editing tools' Contents does not cover) and
  `open-in-editor` (only while the advanced editor is shown).
- **Camera actions**: the editing tools' `look {dx, dy}` and `step {n}` actions drive the Maker camera (`camera.bindActions`).

## The Toolbox, the design system, the View button (MAKER.md 32; the editing tools since the merge)

- **The Toolbox** (`maker/toolbox.js`, MAKER 32): one window holds every piece; it replaced the piece bar's two columns
  on the left and the All pieces drawer (hotbar.js and drawer.js are gone). Its name is one constant, `TOOLBOX_NAME`.
  `editor.ui.window` id `"toolbox"`, class `tbx`; `editor.maker.toolbox` is its handle.
  - Opens with **Tab** or the top bar's `#toolboxbtn`; open or closed is remembered (open the first time). It stays open
    while placing; a drag out of it steps it aside (`away`) and it comes back at the drop.
  - Moved by its title, sized from any edge or corner (win.js `resize`), both remembered; never under about 4 tiles by
    3 rows (`minSize()`); the grid reflows to its width (CSS `auto-fill`), whole tiles only, no sideways scrolling.
  - Icon tabs with counts: All, Favourites, Recent (the last 12 used), then `makerSections(kit)`. Keys 1–9 pick a tab
    while it is open (`tabKey(n)`).
  - The search matches `tagsOf(piece)`: name, hint, internal name, category, section, the type's words, option labels,
    needs, how it moves, "holds items", and the kit's `tags` when the kit has them. Typing while the window has focus and
    the mouse is over it goes to the search. Esc clears the search first (win.js `escape` hook), then closes it.
  - Filters (the funnel): Proven / Experimental (`proven`), Needs (`needs`, or "nothing"), Moves (`movesOf`: the kit's
    `moves` or `flies`, else worked out), Link's age (the kit's `ages`; without it every piece passes), Has options,
    Can hold items (`offers.contents`). Several in one group = any; groups = all. The ones on are chips under the search.
  - Sort: A–Z, Category, Most used (`maker.uses`), Recently used (`maker.recent`), Size; "Favourites first".
  - View: big tiles, small tiles, a list (picture, name, one-line hint, flask). Choices: per browser `maker.toolbox`.
  - Favourites: the star on a hovered tile, F over it, or right-click; per browser `maker.favs` (`/api/prefs` when
    the browser keeps nothing: the server has no such route yet, so they last until the page closes).
  - Main pieces first (`isMain`: the kit's `tier: "core"` or kept), then the folding **Experimental** section.
  - The context chip: with one piece selected, "Show things that can open this gate" (pieces that can set it off, from
    the trigger backend's combos) or "Show what this switch can set off"; a click shows just those, a click clears it.
  - Tiles are made once per kit and reused (made again on a skin change and when the coverage answer arrives). A tile
    is index.js's `tile(p)`: click then click in the world, or drag; right-click: Favourite, Keep with the main pieces.
  - Keep placing (item 14): after a placement the piece stays picked, and each click places another (one undo step
    each; snap/index.js `placing.keep` in the Maker, Shift in the advanced editor). The first needs a double-click;
    after it a double-click still places one (its second click, within 450 ms and 6 px, places nothing). The bar says
    "Placing Keese: click to place another; Esc or right-click to stop". Esc, a right click (input.js `menu`, priority 60, no
    menu opens) or the picked tile again stops; another tile switches; a drag still places once.
  - Data without a page: `maker/pieces.js` (sections, kept, recent, favourites, `query(kit, {tab, q, filters, sort,
    favFirst, only})`). Tests: web/js/edit/tests/regress_toolbox.test.js (tests.html?only=regress).
- **Design system** (`--m-*` in style.css `:root`): spacing `--m-1`..`--m-6` (4 / 6 / 8 / 12 / 16 / 24), `--m-r` (16,
  every floating surface) and `--m-r-in` (10, what sits inside one, and tooltips / toasts), `--m-surface`, `--m-line`,
  `--m-shadow`, `--m-blur`, `--m-fill` / `--m-hover`, `--m-accent` / `--m-accent-bg`, type `--m-fs-s` / `--m-fs` /
  `--m-fs-l`, `--m-fast` with `--m-ease`. A new floating control: use these, and it matches.
- **Graphics** (`gfx.js`, MAKER.md 15): `gfx` {view, shadows, timeRun}, `setView('far'|'normal'|'near')`,
  `setShadows(on)`, `setTimeRun(on)`, `gfxTick(dt)` (main.js). View distance sets `camera.far` and the fog's
  `far`; every fog is a `THREE.Fog` whose `near` is the haze per metre and `far` the view distance (core.js chunk:
  `max(1 - exp(-near d), smoothstep(0.66 far, far, d))`). Sharpness `fast`: a ~900p pixel budget. Events `gfx:changed`,
  `time:tick`.
- **View / Graphics panel** (`maker/camtools.js`): Time, Picture, Live world in the toolbar's drop-down
  (`paintView(box)`). The editor's look bar (`#lookpill`, lens.js) is the same: square View and Layers buttons; it is
  hidden in Maker. `toolbar.pinOnClick(group, button)`: a click keeps a hover drop-down open until a click outside or
  Esc. A click on a choice or switch inside a drop-down applies it and pins it open too (a design decision, 2026-11-13: menus that
  hold settings never close on a pick); it closes on a click outside, Esc (wherever the focus is) or its button again.
  The same for the ui.js menus that hold settings (the Toolbox's Sort, the advanced editor's resolution): `keepOpen`.
  `perf.setReadout(on)` / `perf.perfReadout()`.
- **Top bar** (`topbar.js`): square, icon-led controls on one surface; the layout's age is a small dot (`#scope`)
  whose words are its tooltip. No sounds anywhere (fx.js is visual only).
- **Menus** (`ui.js`): Escape closes an open menu and calls `preventDefault()`, so other Escape handlers can skip it.

## Windows and the design system (`win.js`, `style.css`; the viewer, UI_DESIGN.md B1, MAKER.md 27)

```js
const w = editor.ui.window({
  id: "props", title: "Properties", sub: "Keese · Enemy",   // sub: optional second line
  width: 620, height: 700,          // px at 1500 px wide and over; under 1500 px wide, x 540/620 (so 620 → 540)
  place: (rect, area) => [x, y],    // its own place until the user moves it (area: {left, top, right, bottom}, under the top bar)
  dock: ["right", "left"],          // or false: the dock button cycles right, left, floating
  modal: false,                     // true: centred, dims the rest, not movable, over everything (dialogs)
  onClose() {}, cls: "my-extra-class",
});
w.el, w.body, w.foot, w.actions     // actions: a slot in the title bar, left of dock and ✕; foot hides while empty
w.open(); w.close(); w.toggle(); w.isOpen
w.setTitle(title, sub); w.setPicture(urlOrNode)   // the picture shows left of the title (40 px)
w.away(on)                          // step aside while the view needs a click: invisible, nothing in it can be pressed
w.front(); w.reset(); w.dispose()   // reset: back to its own place, undocked
editor.ui.windows                   // {get(id), top(), closeTop(), resetAll(), list()}
```

- **Move:** drag the title bar (not its buttons). At least 120 px stay on screen; it is pulled back in when the
  browser window shrinks. Place and dock are remembered per browser (`localStorage "mapeditor.maker.win.<id>"`); a
  double-click on the title puts that one back; `windows.resetAll()` puts every one back (Settings' "Put windows
  back", B2). Docked: the full height under the top bar, 12 px from the side; dragging it undocks it.
- **Front:** a press anywhere in a window brings it to the front. Windows sit over the view's bars and under menus
  (`openMenu`, z 20) and tips; dialogs (`modal`) sit over everything but tips.
- **Esc** closes the top window that is not stepped aside: after an open menu (`.menu`, `.oe-pmenu`, `.oe-rotmenu`)
  and after a mode (`editor.state.mode` not `"view"`, or something in the prompt bar); a dialog closes even then. A
  text field with something in it keeps its Esc (to clear itself).
- **Keys in a window** stay there when they are typing (input, select, textarea) or arrows (a slider): the camera
  never sees them. Other keys go on as before.
- **The Controls window** ("?" in the toolbar, `openControls()` in maker/camtools.js) is the first user: the camera
  and piece bar keys, then the editing tools' `editor.changes.input.bindings()` as they are now.

**Components** (`style.css`, the `--z-*` tokens: type 12 / 13 / 15 / 17 / 20 px, spacing `--z-1` to `--z-6` = 4 / 8
/ 12 / 16 / 24 / 32, radius `--z-r` 16 / `--z-r-in` 10, targets `--z-hit` 40 / `--z-hit-l` 48 / `--z-tile` 88 /
`--z-item` 96; under 1500 px wide body 14, tiles 76, icon buttons 44, `--z-props-w` 540). Colours: `--z-accent`
(on, selected, focus), `--z-gold` (Done, sliders, what to pick), `--z-go` (Play only), `--z-warn` (the untested ring
only), `--z-danger` (Delete, Remove only), `--z-link` / `--z-guard` / `--z-near` (as in the view).

| Class | What |
|---|---|
| `z-btn` (+ `primary` gold, `go` green, `danger`, `quiet`, `sm` 30 px) | a 40 px button |
| `z-ibtn` (+ `on`) | a 48 px icon button; put a `<svg class="z-ic">` in it |
| `z-seg` > `button` (+ `on` or `aria-pressed`), `z-seg wide` | a segmented choice, 2 to 4 options |
| `z-choices` > `z-choice` (+ `on`) > `z-radio`, `b`, `small` | a big choice: a radio card with one line |
| `z-field` > `z-field-top` (`z-field-name`, `z-field-val`), `input.z-slider` (style `--p: 40%` = the filled share), `z-field-sub` / `z-field-say` | a slider field with "Game default: …" |
| `z-input` | a 40 px text or search field |
| `z-tile` (88), `z-item` (96), in `z-items`; `on` = gold frame | piece and item tiles |
| `z-whens` > `z-when` (+ `set`) | a When tile |
| `z-mark`, `z-marknote` | **the experimental flask** (MAKER 30 B2; it was the amber ring): a quiet 14 px flask. Its tip is always tips.js's `EXPERIMENTAL`, "Experimental: Built from the game's files, not yet seen working in the game.", with the mark's own `title` / `data-tip` on a second line when it says more than "not tried yet". `z-marknote` is the count in a head |
| `z-tabs` > `button` (+ `on` or `aria-selected`) | the Properties tabs, 44 px rows |
| `z-menu` > `z-menu-head`, `z-mi` (+ `main`, `del`; `z-val` on the right), `z-msep`, `z-mnote` | a menu with 40 px rows |
| `z-empty` > `svg.z-ic`, `b`, `span` | empty and error states |
| `z-kbd`, `z-label`, `z-grow`, `z-ic` | a key, a small-caps label, a spacer, a 20 px stroked icon |
| `z-prompt` > `z-say`, buttons | the prompt bar's look (in the `view:mode` slot) |

## Tooltips and the Maker toolbar (the viewer, MAKER.md section 10)

- **Tooltips** (`tips.js`): every button, tile, titled label / select / range and `[data-tip]` element gets a styled
  hover tip, no registration needed. Its words: `data-tip`, else `title` (moved to `data-tip` on first hover, so the
  browser's own tip never shows), else `aria-label`, else its own text up to 40 characters. `"Name: what it does"` shows
  the name bold over the rest. The hotkey: `data-key` (several: `"G / Shift+G"`), else a trailing `(G)` / `(Shift+G)` /
  `(Tab)` / `(F5)` in the words, else a hotbar slot's number. So: give a control a `title` like
  `"Grid snap: positions snap to the world grid (G)"`.
- **Maker toolbar** (`maker/toolbar.js`): whatever the editing tools mount into `view:maker` with `role="toolbar"` (or
  `.oe-makerbar`) is dressed as square icon buttons in the hotbar's style: Magnets, Grid (snap), Follow ground; Show
  grid, the grid-step `<select>` and the `.oe-fade` label move into the drop-down that opens while the Grid button is
  hovered (or focused). The editing tools' elements are moved, not replaced: their handlers and paint (`oe-on`, `aria-pressed`,
  values) keep working. Buttons are matched by `data-tool` (`magnets`, `gridSnap`, `follow`, `showGrid`) when present,
  else by their text; hotkeys come from the editing tools' `KEYS` (edit/input.js). A new toggle: add it to `TOOLS` there (name,
  icon, action), or it stays in the bar as the editing tools made it.
- **Camera, Recenter, ?** (`maker/camtools.js`): the viewer's own bar `#camtools`, beside the editing tools' in `#mktools` (both 44 px
  buttons, 6 px gaps, 8 px apart). Camera opens a drop-down like Grid's with the FOV and Speed sliders; Recenter (H);
  "?" shows the controls as a two-column list on hover, a click keeps it open, and it shows by itself for 6 s the first
  time Maker opens in a browser (`maker.helpSeen`). `hoverGroup(group, button)` (toolbar.js) opens any `.tgroup`'s
  `.tsub` on hover. The old help sentence (`#hints`) is hidden in Maker only.
- Menus (`.menu`, `.oe-pmenu`, `.oe-rotmenu`), toasts, dialogs, the sign box, the drawer and tips fade / pop in over
  110 to 160 ms, opacity and transform only; `prefers-reduced-motion` turns it off.

## Enemy guides (`guides.js`, the viewer; MAKER.md section 24)

A placed object may carry a **`settings`** block (the editing tools' enemy card writes it with the object, through `scene.upsert`,
so undo and redo carry it). The view draws from it; every field is optional:

```js
settings: { behaviour: "guard" | "patrol",
            range: 6,                         // guard: metres; a ring on the ground round the enemy (orange)
            path: [[x, y, z], ...],           // patrol: world points, 2 or more; a band through them (blue), a dot at each
            closed: true,                     // the path loops back to its first point (else back and forth)
            size: 1.5 }                       // the model drawn at this times its scale `s` (0.1 to 10; 1 = the game's)
```

- The ring follows the terrain under it and moves with the enemy while it is dragged; both are brighter on the selected
  enemy. They are overlays (not in the game look's shadows or post). A guard draws no path and a patrol no ring.
- **Size** multiplies the drawn scale in `actorMatrix` (so `editor.scene.matrixOf`, picking and outlines agree). If
  the build writes Size as the placement's Scale instead, put it in `s` and leave `settings.size` out (not both).
- The field names are the viewer's proposal (nothing defined them yet): the server's `/api/pieceinfo` settings or the editing
  tools' card may rename them; change the viewer to match and the view follows.
- **The editing tools' store comes first:** while `editor.changes` exists, the guides read `changes.tuneOf(hash)` (`behaviour`,
  `range`, `appears`, `near`) over the object's own `settings`, and every `Enemy_*` is watched. Size still comes from
  `settings.size` only (the store's size is the editing tools' to apply; using it here too would scale twice). Patrol paths are
  the editing tools' (`railOf`, drawn by its rails.js); `settings.path` still draws here.
- **"Link comes near"** (`appears: "near"`, or a `near` value with no `appears`): a dashed blue band on the ground
  (`--z-near`, 0x6fa8ff) round the enemy, `near` metres out each way. It is a **square**, not a ring, because the build's
  trigger is a square: the server makes an Area box 2 x `near` wide centred on the enemy (STATUS_A), so the picture shows
  where Link really sets it off. It moves with the enemy and is brighter when the enemy is selected.
- The guides keep their own colours in the game look (no fog: the game look's fog colour is in HDR units and turned
  them white).

## The experimental count (`maker/experimental.js`, the viewer; MAKER.md 30 B3)

- **What:** "⚗ N experimental" left of Play (`#top .xcount`), shown in Maker mode while the level holds anything not yet
  seen working in the game. Its hover lists a piece a line with what is experimental about it ("Deku Baba: the piece,
  Behaviour: Guard, …"); a click opens the same list as a menu, and a row of the open area selects that piece.
- **What counts:** in the open area, each piece the level adds or changes (its settings, a trigger), with the items from
  the editing tools' `editor.changes.properties.untestedOf([hash])` (without Properties: the kit's `proven`). In other areas, the
  pieces the level adds there whose kit piece is not proven; their options are only known once that area is open.
- **`experimental()`** (export) → `[{hash | null, set, name, items: [what]}]`; B4's "Did it work?" toasts read it.
- **tips.js:** `data-tiplist="1"` makes each line after the first its own row in the tip.

## "Did it work?" after Play (`maker/feedback.js`, the viewer; MAKER.md 30 B4)

- **When:** play.js emits `play:started {launched}` after a successful Play. feedback.js keeps `experimental()` as it was
  then (one entry per kit piece and option), and asks `GET /api/session` every 4 s for `gameRunning`: running and then
  not running is "the game closed". Then ONE card (MAKER 34 item 1), "Did these work in the game?", a row per piece
  with its experimental settings, Yes / No each, and Skip all. It goes once every row is answered or on Skip all; a
  newer play's card replaces it, so there is never more than one; nothing blocks. It gives up after 1 hour if the game
  never starts.
- **The answer:** the server's `POST /api/feedback?name=<project>` (oot/feedback.py, kept in
  `projects/<name>/feedback.json`) `{piece: kit id (else the type), option: its experimental settings joined or null,
  worked: "yes" | "no", note: ""}`. Answers wait in `localStorage "mapeditor.maker.feedback.pending"`, sent at start
  and after each answer, while the route is not there (`no-route`, 405, a non-JSON 404) or the level has no name yet
  (the route needs one: it goes with the level's name once it is saved). Anything else the server refuses (a level that is
  gone, a bad body) is dropped. (After the merge: checked against the route's shape with a stubbed fetch; the
  toasts on a real game close are still not seen.)
- **`editor.maker.feedback`:** `{pending(), flush(), ask([{piece, name, option}]), watching()}`.
- **shell.js `toast()`** takes `opts.onClose` (once, however it goes) and `opts.cls`. One message at a time (MAKER 34
  item 1): a new one closes the one up (its onClose runs); the "Did it work?" card (`data-stay`) is never closed by it.

## Share… and Open a shared level… (`share.js`, the viewer, finished by the editing tools; MAKER.md 30 B5, the server's A4)

- **Where:** the level menu (Level ▾ in the top bar), between saving and Open.
- **Share…** shares the SAVED level (the server's `GET /api/share?name=<project>` → the .zmaker zip): an untitled level
  first asks for a name (the editing tools' Save dialog, `editor.changes.save()`), unsaved changes are saved first; cancelled or
  failed: "Not shared". The bytes are saved as `<name>.zmaker` through the browser's download (`api.getBin`). A level
  with no changes says "place a piece first".
- **Open a shared level…** picks a `.zmaker` file (12 MB at most), sends `POST /api/share/open {data: base64}` → `{name,
  rev, modId, counts, pictures, problems}` (a NEW project, never over one), says how many things to check when
  `problems` has some, and opens `name` with the menu's own open (the editing tools ask about unsaved changes first). A file the
  server refuses shows its words ("that is not a shared level"). `openSharedFile(file, openMod)` is the same without the
  picker (tests).
- **An older server** (404 `no-route`) says "isn't ready yet" in a toast and changes nothing.

## The viewer's browser regression tests (MAKER.md 31)

Run before each commit to the viewer, in the app page (Maker on, an area with ground), from the console:
`(await import("./js/maker/tests/regress.test.js")).run()` and `(await import("./js/maker/tests/hold.test.js")).run()`
(each → `{pass, fail, results}`). They work in a hidden pane too, and remove every piece they place.
- `regress.test.js`, past reported bugs:
  - a drag from the Toolbox (big tiles, and the list) lands within 3 m of the ground under the drop point, and two drops 100 px
    apart land about as far apart as the ground under them (never flung);
  - a window dragged to a corner, a window remembered from a bigger screen, and every open window keep their title bar
    on screen when the browser shrinks (innerWidth / innerHeight faked, then a `resize`);
  - a picked piece stays picked: three in a row (a double-click, two clicks), three undos take back all three, a
    double-click then places one, a right click stops with no menu, and the picked tile clicked again stops (MAKER 32
    item 14).
  - the Graphics drop-down stays open through three choices, and a click outside, Esc and its button each close it; the
    Toolbox's Sort menu stays open while sorts are picked.
- `hold.test.js`: drags and camera looks always end; the Toolbox always comes back after a drag.

## The editing tools' browser regression tests (MAKER.md 31)

`web/js/edit/tests/regress.test.js`, in tests.html (`tests.html?only=regress`, fake viewer and real kit), run with
every commit to the editing tools. Past reported bugs, replayed with the inputs a person uses:
- **a drag never flings a piece:** 100 px of mouse moves a held piece 5 m at most with the camera about 6 m away, and
  from above it stays under the mouse (within 0.5 m of the ground under the cursor); along the floor (camera level
  with it) it is held back; an arrow met edge-on and a path point dragged 100 px too;
- **undo undoes the last action, and only that one:** 11 different actions (place, drag, turn, a setting, a wire, Draw
  path, Add point, …), then undo after undo: each brings back the document exactly as it was before that action;
- **Esc keeps the path's points:** Esc in path mode steps out and writes nothing; Esc during a point drag puts only
  that point back; Esc again steps out; the path is exactly as it was.

## Wires in 3D (`wires.js`, the viewer; MAKER.md 30 B1)

- **What:** every "When … then …" link is a wire: a dashed line from each piece in `on` to the target, a numbered badge
  at both ends (the same number), one colour per wire. Read from `editor.changes.triggerOf(hash)` over the area's
  pieces (the When tiles' own data); made again on `changes:updated`, `object:changed`, `objects:changed`,
  `layout:loaded`. Drawn on a 2D layer over the view (`.wirelayer`, z 2), so it reads over any scene and changes nothing
  in the 3D look. The dashes run toward the target.
- **When:** while either end is selected or hovered; Graphics > Show > **Wires** shows every one (per browser,
  `localStorage "mapeditor.maker.wires.all"`).
- **`editor.maker.wires`:** `{list() → [{n, target, on, when, then, color}], all, setAll(on), refresh(), at(x, y),
  selected}`. For the editing tools: a link made through `editor.changes.trigger` shows by itself; call `refresh()` only after a change
  that sends no `changes:updated`. `at(clientX, clientY)` → `{target, from}` for the badge (13 px) or line (7 px) drawn
  there last frame, else null; `selected` (`{target, from}`) is drawn whatever is selected, thicker, with a glow.
- **A wire you can read and take away (`edit/wirecard.js`; a design decision, 2026-11-13: a wire could not be taken away or
  read).** Pointing at a wire shows its sentence as a tip (`.oe-wiresay`): "When the Skulltula is defeated, the
  Stalfos appears." (`backend.sentence(target)`). A click on it (5 px at most; before camera.js's mouse-up selects the
  piece under a badge) selects the wire and opens `.oe-wirecard` at the click: the sentence, **Change…** (the target's
  Properties on its When tab, `triggerCard.open`) and **Remove** (this one wire, `backend.unwire(target, from)`, one
  undo step, "Unwired: … [Undo]"). Delete / Backspace (the input layer's `delete`, priority 70) removes a selected
  wire; Esc, a click elsewhere or a piece selected closes the card. Properties' General tab (`properties.addGeneral`)
  lists the wires both ways: **Sets off** ("The Stalfos appears") on the piece that sets it off, **Reacts to** ("When
  the Skulltula is defeated") on the one that reacts, each with Change… and ×. `editor.changes.wireCard` =
  `{select({target, from}, at?), remove(w), change(w), close(), selected, card, tip}`.
- **A second When asks at the piece (`edit/clash.js`; a design decision, 2026-11-13, after Play refused a Stalfos wired to a
  Skulltula that also appeared when Link came near).** A wire dropped on a piece that already reacts to something (a
  wire, or an enemy's own "When Link comes near"), or "When Link comes near" picked on a wired enemy, writes nothing
  yet: `.oe-clash` opens at the piece, "The Stalfos already appears when Link comes near." with **Both: needs both**,
  **Either one** (the trigger's Needs; with comes near, `store.trigger(…, {keepNeeds: true})` keeps Needs on one
  wire), **Replace with the Skulltula** and Cancel (Esc, a click elsewhere), each one undo step. What the build can't
  make is greyed, with why on the button and the card: one kind of thing per piece, a kind that takes one piece, comes
  near with a wire unless `/api/triggers` says `near.joinsOtherWhens` (`backend.nearJoins()`), a Needs it doesn't
  offer. `clashOf(editor, changes, backend, to, {from, check} | {near})`, `askClash(…, {at, done})`; the drag tip says
  "… already appears when …: drop to choose"; `backend.sentence` says comes near too ("When Link comes near or the
  Skulltula is defeated, …") and the Appears tab adds "And when …: either one is enough".

## Item icons and the chest badge (`contents.js`, the viewer; MAKER.md section 26)

- **The icons:** `GET /api/icon?name=<stem>&size=64` serves the game's own icon `UI/Tex/Icon/<stem>.bntx.zs` as a small
  PNG (16 to 512 px square), cropped to what is drawn so a small tile shows the item and not the game's empty frame
  (`&trim=0` keeps the frame). `GET /api/icons` → `{names: [...]}`, the 129 stems ("Item_Hammer", "Obj_Rupee_Green",
  "Item_Bottle_Fairy", "Armor_Child_Mask_Keaton"...). Unknown stem: 404 `{"error": "no-icon"}`. oot/routes_b.py.
- **For the server (the item table) and the editing tools (the picker):** an item's `icon` is best served as that URL,
  `"/api/icon?name=Item_Hammer&size=64"`: the editing tools' itemgrid.js puts `icon` straight into an `<img src>`. A bare stem
  ("Item_Hammer") also works in the view, but not in the editing tools' grid as it is.
- **The chest badge:** each chest (`Obj_TBox_*`) in the view has a small round badge over it with the icon of what it
  holds (`Drop__DropActor` in its Dynamic block). Changing the contents changes the badge; undo and redo carry it.
  - Which icon: the item table's `icon` (GET /api/items, keyed by `value` or `id`). Until the table has one, only an
    item whose value is itself an icon's stem has one (Obj_Rupee_Green, Item_Hammer, Item_Dungeon_BossKey: the same
    name, not a guess). Anything else, e.g. TBox_Rupee_Red, gets no badge until the table names its icon.
  - The badges are overlays (not in the game look's shadows or post), keep a steady size on screen, fade out from 30 m
    to 50 m away, and the selected chest's always shows. A chest in a room that is not shown has none.
  - For tests: `badgeOf(hash)` → the sprite or null; `iconUrl(value, size?)` → the URL or null.

## The living view (`living.js`, the viewer; MAKER.md section 8)

- Characters (`Npc_`, `Enemy_`, `Animal_`, `EnvironmentalAnimal_`) play their idle clip on a loop when the server has
  it: the server's `GET /api/anim?type=` (`{idle, clips}`) and `GET /api/anim?type=&clip=` (format in tasks\STATUS_B.md,
  "The living view: the data shapes"), skinned with the viewer's `POST /api/skin`. Without the route nothing changes: one
  request finds out, characters stand in their rest pose.
- GPU skinning on scene.js's instanced meshes: per mesh a float texture of skin matrices (one row per instance) and its
  own view of each material (`Object.create` of the shared one), shadows included. One vertex attribute `aBone`
  (bone x 256 + weight, 4 influences).
- The **Living** switch (Settings ▸ Moving characters, per browser, on by default) emits `living:changed {on}`; off redraws
  without skinning. `import { living } from "./living.js"`: `living.on`, `living.set(on)`, `living.state()`.

## `editor.changes` (the editing tools)

The editing tools assign `editor.changes = {...}` (tasks\README.md 2.3). The inspector checks for it each time it draws; while it
is absent (or `null`) every field is read only. The editing tools' dialogs (`web\js\edit\dom.js` `dialog({title, body, buttons,
sticky, onClose})`: Delete, Make a piece, the save conflicts, an emergency copy, a mod whose game files changed) are
the viewer's modal window since MAKER 27 C7: centred, the rest dimmed, the title in its head, the buttons (`z-btn`,
primary / danger) in its foot; Esc and ✕ close one, a `sticky` one only a button answers. The viewer listens for `changes:updated` on `editor.changes` if it has an `on`;
otherwise the editing tools should call `editor.select(editor.selection())` after a change to refresh the inspector.

`web\js\main.js` imports `web\js\edit\index.js` at start (when present) and calls its `install(editor)` before the first
layout loads. What the inspector (B4) calls on `editor.changes`: `of(hash)` for the amber "Changed" lines and `revert(id)`;
`move(hash, {p | r | s})` from the Place fields (degrees on screen, radians sent); `set(hash, key, value)` for Dynamic keys
and `set(hash, key, value, {in: ""})` for top-level record fields; `readOnly` (fields render read only when true).

**Sign text (the editing tools).** `editor.changes.signText(hash, text)` records the server's document change
`{"op": "text", "set", "hash", "text"}` for that sign (pages split by a blank line; `\r\n` becomes `\n`, trailing blank
lines go). One change per sign, one undo step: a later text replaces it; the same text again or empty text is no change
(empty removes a text this mod gave it). Returns `true` when the document changed; throws for a deleted sign or a text
that is not a string; does nothing while `readOnly`. An added sign takes text by its `"@<id>"` hash. Which types are
signs and the game's limits are checked by the server (`GET /api/sign`, validate, build); the editor does not.
`editor.changes.textOf(hash)` gives the text this mod gives the sign, or `null`. It shows in `of(hash)` as
`{op: "text", key: "text", now: text}` and in the ledger as "Sign text: “first line”".

**Merged pieces (the editing tools; kit `parts`, STATUS_A MAKER 11; untested in the game).** A kit piece with `parts` (pillars,
the Kakariko lamp post) is one piece to the player: placing it places the anchor (the piece's `type`) and every part at
once, each at the anchor's place + its `p` turned by the anchor's rotation and the anchor's turn + its `yaw` (radians),
in one undo step; the ghost shows every part while placing. Each part is its own `add` (parts with `solid: true` send
`"solid": true`), and all of them carry `"editor": {"group": "@<the anchor's change id>"}` (the anchor too; build ignores
it; the server's validate accepts it). The parts are the anchor's companions: `editor.changes.companionsOf(anchor)` lists
them, `ownerOf(part)` gives the anchor; in Maker mode picking or grabbing a part picks or grabs the piece; moving,
turning, tilting, resizing (offsets and sizes follow), duplicating (a new group), deleting and the ledger's revert carry
them all. The ledger shows one row, "Added Lamp Post (2 parts)". In Maker mode an add's ledger row uses the kit piece's name
(a plain chest reads "Added Small Chest", not the game's "Key Chest"). **Placing (MAKER 16): a double-click places**
(Shift+double-click keeps placing; the placer takes `pick` first, priority 50); a single click or a left drag still
turns the camera (the viewer's look stops outside "view" mode, so the placer fires the `look` action itself); Esc stops.
In Maker mode the strip is short ("Double-click to place · drag: look · Q / E: turn"; the rest in its tooltip) and the
mode slot sits just under the Maker toolbar (`--oe-mktools-bottom`), so the toolbar never hides it. **For the viewer:** `editor.changes.add({type, p, r, ...})`
adds the parts too when exactly one kit piece has that type; some anchor types are shared (a plain Column and the Tall
Pillar built on it), so name the piece: `editor.changes.add(spec, {piece: "mg_forest_pillar"})` (a copy of a placed
piece: pass `from`, as today). `editor.changes.partSpecs(piece, p, r)` gives the parts' adds without adding them (for a
thumbnail or a ghost).

**Make a piece, My pieces, Break apart (the editing tools, `web\js\edit\makepiece.js`; MAKER 17).** In Maker mode, right-click
the ground → **Make a piece: drag a box…**: a left drag on the ground draws a yellow box (from 1 m below the lower end
to 8 m above the higher; the wheel makes it taller or lower; the pill gives its size and how many objects are inside;
Esc stops; meanwhile the mode is "capture", so the viewer neither looks nor selects). In a dungeon, right-click in a room
(the ground menu, or a piece with a room index) → **Make a piece from this room (N)…**: the box round every piece with
that `DefaultDungeonRoomIndex`, 3 m wider and 2 m below / 6 m above (the floor and walls have no index: the nearest
indexed piece within 25 m names the room). Both open one dialog: the name (40 letters), the box in the game's
coordinates (From / To, typed numbers work too), the count; **Make** sends the server's `POST /api/capture {area, set, min,
max, name}` (refusals shown in the dialog), the toast gives the count and the server's `linksNote` (switches inside won't be
linked), and the kit reloads (`placeKit.reloadKit()`, the viewer's `loadKit(true)`), so the piece is in "My pieces".
**A captured piece places as a merged piece**, exactly: the server's `anchor` keeps its own `rotate`, `scale`, `file` and
`solid` (`editor.changes.anchorOf(piece, r)`), each part its world offset `p`, full `rotate`, `scale` and `file`, all
turned by the turn it is given (Q / E, magnets); the ghost shows its first 120 parts (the server's order) and its
box. A captured piece is found by id only: its anchor's type stays the plain piece's (`kitPieceOf(type)`, type
names and `add({type})` skip `mine` pieces). Turning a group about the vertical turns a tilted part exactly.
**Break apart** (right-click on the piece or any part; "Break apart (8 pieces)"): every piece on its own, one undo step
(`editor.changes.breakApart(hash)` → the scene hashes, `groupOf(hash)` → the anchor or null; the store's
`ungroup("@id")` drops `editor.group`).

**Locked doors and the Small Key (the editing tools, `web\js\edit\locks.js`; MAKER 18).** Right-click a door (a kit piece with
`offers.lock`, or a game door `Obj_*_Door_X_NN`) → **Lock it** / **Unlock**, one undo step each; a gold padlock icon
floats on each locked door (the middle of its box, 1.4 m up; group "tool lock icons"). Until the server's kit gives the
door `offers.lock`, "Lock it" is greyed "coming soon" (build.py refuses ops it does not know); "Unlock" always works.
**For the server**, either form: `offers.lock: {proven?}` → the change `{"op": "lock", "set", "hash", "key": "small"}` (one
per door; deleting the door drops it; the ledger reads "Locked: opens with a small key"; `editor.changes.lock(piece,
on)`, `isLocked(piece)`, `lockedDoors()`), or `offers.lock: {key, on, off?, proven?}` → that Dynamic option on the door.
**Small Key** is the first tile of the Contents / Drops tab after Nothing ("opens a locked door"): the kit's `offers.contents.smallKey`
(a value, or `{value, proven}`), else an `/api/items` entry with `levelKey: true`, else the fallback
`Obj_MiniGame_SmallKey` (the shop key: counts apart from any dungeon; untested). Items whose value has `SmallKey` are
left out of the list below it, so the dungeon's own key (it counts toward a real dungeon) is not offered.
An offer with `available: false` (the server's door lock today) keeps "Lock it" greyed. With the kit's `keys` block, the Small
Key is `keys.item` and a chest gets `keys.chest`'s fields, an enemy `keys.enemy`'s (one undo step).
**A locked door's When (MAKER 21, MAKER 27 C4).** When the server's `GET /api/triggers` has a combo with
`then: "door_unlock"` (optional `targets: [door types]`), a door is that combo's Then ("The door unlocks."): its menu
says **Lock it…** and opens Properties on the door's **Lock** tab (Locked / Unlocked, Unlock; then the When tiles: pick
what opens it, the tiles are that combo's `when`s; `chest` = a chest is opened). The door counts as locked once a When
is picked; it is kept as the server's trigger change `{"op": "trigger", "when": {kind, on}, "then": {"kind": "door_unlock",
"target": door}}`, with the padlock icon; the menu then reads "Unlock" (removes the trigger, one undo step). Until then,
a door with an available `offers.lock` keeps the lock change above (the Lock tab's Lock it / Unlock).
A captured piece's parts keep their links to each other (`editor.changes.addParts(specs, group, o, seed)`: a part's
`links: [{to: game hash, name}]` points at the new part; linking parts are added after their targets).

**Water (the editing tools, `web\js\edit\water.js`; MAKER 19).** The kit's piece `water` (`Obj_WaterPlane_A_01`, its `water`
block: `unit`, `default.depth`, `limits`) places with its surface `default.depth` above the ground hit. Select one
water piece (any `Obj_WaterPlane(_Field|Dynamic)?_A_01` or kit piece with `water`): blue handles on its 4 edges and 4
corners stretch it (the opposite edge stays; steps of the piece's grid, Shift 0.1 m; the kit's limits); the middle
diamond raises or lowers the surface (0.1 m steps; Depth within the limits). The Properties window's **Water** tab
(MAKER 27 C6) shows the size and has a **Depth** slider (the kit's limits, 0.1 m steps, one undo step); right-click
the ground → **Water here**. An edge dragged within 0.75 m of another water piece's edge (turned the same
way or a quarter turn) snaps onto it and takes its surface height when within 0.5 m; a Water piece placed against
another joins by the face magnets at its height (no depth added). Nothing stands on water (`standable` is false).
Written as a move: `move(hash, {p, s})` with `s = [width / unit, 1, length / unit]`, y = the surface, one undo
step ("Water size" / "Water depth"). Depth = surface − the ground under the middle (the viewer's ground there, else the
height map). `editor.changes.water` → `{isWater, rectOf(a), setRect(hash, {width?, length?, depth?}), handles}`.

**Every area editable (the editing tools; MAKER 20).** The document has always kept each change's `set`: switching areas (the
viewer's area menu, then `layout:loaded`) keeps every area's changes, and Build / Play / Problems send the whole document
(the server writes every changed area). Undo and redo stay one list across areas; an undo or redo that changes only another
area says so ("Undone in Hyrule Field. Open it in the area menu to see."). **The game's own pieces** move, turn and
delete like placed ones. Scenery keeps the viewer's role lock so the ground stays the ground under the mouse: in Maker,
right-click on it → the ground menu starts with "<its name> ▸" (move, turn, delete), which picks it and makes it
editable for this area (`tools.unlockPiece(hash)`). **The server's reasons up front** (`web\js\edit\pieceinfo.js`,
`editor.changes.pieceInfo`): `GET /api/pieceinfo?set=` is read when an area loads; a game piece's menu starts with one
plain line (a refusal's `why`, else the move or delete `note`); Delete is greyed "can't be removed" with `why` as its
tip, and Delete (key or menu) leaves such pieces and says why. `pieceInfo.of(a)`, `refused(a, "move" | "delete")`,
`note(a)`, `load(set)`.

**Safer dragging (the editing tools, `web\js\edit
each.js`; MAKER 17).** Placing, the ground drag, the grab's free drag, path
points, paste and the add tabs take the ground through `reachOf(editor).ground(x, y, ignore)`: the viewer's `groundAt`
when it is within 30 m of the camera; further out, or a ray that misses, the point 30 m along the pointer ray brought
down (or up) onto the terrain there, else to the last ground height seen; a point under the height map is lifted onto
it (Follow ground on or off). The free drag's level plane (`onPlane`) is limited the same way. The height map is read
from `S.terrainTiles` as terrain.js `heightAt` does (**for the viewer:** an `editor.scene.heightAt(x, z)` would be used
first). The wheel still raises or lowers a piece on purpose. A camera not set up yet (a view of 0 x 0: a hidden
pane) gives no ray, so the viewer's own hit is used as it is.

**The editing tools' marks in the lit view (`web\js\edit\glow.js`).** The lit view (Lighting on, Full quality) renders with the
game's light in physical units and a tiny exposure (about 0.00005), so unlit marks came out black. Every unlit
material under a scene child named "tool …" gets one shared gain, 1 / (exposure × white balance) while that view is
on, else 1 (read from `state.js`, never written), and no fog. The arrows and rings (grab, the advanced tools, a path
point) go through `brightGizmo(gizmo)`: named "tool arrows …" for the gain, red / green / light blue axes, yellow
while hovered or dragged (three's own). **The viewer:** its own unlit overlays (the selection box, glyphs) are black
there too; drawing overlays after `post.render` would fix both at once.

**Several pieces at once (the editing tools, `web\js\edit\several.js`; MAKER 16).** **Ctrl+click** (Cmd+click) adds a piece to
the selection or takes it out (in Maker mode a part counts as its piece; locked scenery never); each piece of a
selection of two or more has a pale yellow outline (`outline.js` kind "sel"). A plain click on a piece of a
multi-selection waits a double-click's time (360 ms) before it selects just that piece, so **a double-click there
grabs them all** (`grab.js`): they move, turn (about the one grabbed) and size together, outlined, "2 pieces: Move …",
one undo step per drag (all together); Esc puts all back since the last drag. Duplicate and Delete already took the whole selection. **Ctrl+C / Ctrl+V** (by the
letter typed, as undo): copy the selection (as `copySpec` adds: edits kept, no event), paste as one group under the
mouse (the ground there; on the grid when Grid snap is on; the group's middle across and its lowest point), else
beside the copies; the pasted ones are selected; one undo step. With text picked on the page, or nothing to copy or
paste, the browser keeps its own. `editor.changes.several: {toggle(hash), copy(), paste({x, y}?), pieceAt, clip}`.

**Quick rotate (the editing tools, `web\js\edit\rotate.js`).** The right-click menu's Rotate ▸ (below) opens a small panel:
Rotate around X / Y (vertical) / Z by −90°, −45°, +45°, +90°, 180° or a typed
angle (Custom…, negative turns the other way), and Reset rotation. Each piece turns about its own middle (its kit box's
centre, else the type's size), the axes are the world's, all pieces in one undo step, and a piece's companions go with it.
The game's locked scenery is left out; nothing turns while `readOnly`. Rotations are written in radians (Euler, applied
Z·Y·X as the viewer draws them). For the viewer's selected-piece strip:

| Call | What it does |
|---|---|
| `editor.changes.rotate(axis, degrees, hashes?)` | turns the pieces (default: the selection) by `degrees` about the world axis `"x"`, `"y"` or `"z"`; returns the hashes turned |
| `editor.changes.resetRotation(hashes?)` | back to no rotation, about the same middle |
| `editor.changes.openRotateMenu({x, y}, hashes?, opts?)` | opens the rotate panel at that screen point (client px) for those pieces (default: the selection); one at a time; Esc or a click outside closes it; `opts.back` (a function) adds ‹ and ← back to where it came from |

A tilt (X or Z) has not been tried in game yet.

**The Properties window (the editing tools, `web\js\edit\props.js`; MAKER 27 step C2, UI_DESIGN.md 2.4 and 3.1).** One big window
on the viewer's `editor.ui.window` (id `props`, 620 x 700, docks right or left, remembers its place). **P** (input.js action
`properties`) opens or closes it; the quick menu's Properties… and the selection chip's button open it. It **follows the
selection**: click another piece and it shows that one; nothing selected: "Click a piece to see it here." Head: picture,
name, kind · hint, "○ N untested" (opens Details). Tabs on the left, only those this piece has; it opens on the tab used
last for that kind of piece (this browser, `mapeditor.maker.props.tabs`). Several pieces selected: General only. Foot:
Reset all (each tab's `reset`, one undo step), "Changes are kept as you make them.", Done.
- **General**: name and hint; **Facing** (a dial, Turn left (Q) / Turn right (E) by the Maker turn step; "More turning":
  Tilt forward / back, Lean left / right (45°), a degrees field, Reset turning; tilting is marked untested); **Where it
  is** ("On the ground" / "N m up", from a ray down past the piece itself; **Move it** = a grab, **Bring here**);
  "Opening it plays a scene." when it has an event; the piece's rows (added items, the sign's Edit text);
  **Duplicate** (Ctrl+D), **Delete** (Del; greyed with the server's reason).
- **Contents** (a chest, a pot, a crate) / **Drops** (an enemy), MAKER 27 C5: "Now: <item>" with its picture and
  **Empty it**; Search; group chips (All and the server's groups); the grid of big pictures (the viewer's `z-items`): **Nothing**
  and the **Small Key** first, then the groups; the note of the item under the mouse at the foot. A pick is one undo
  step and the window stays (the chest's badge, the viewer's contents.js, follows); Nothing writes `Drop__DropActor: ""`
  (and `Drop__DropTable: "None"` where the piece has a table), untested for a chest. A game piece the kit does not
  cover that holds an item (`Drop__DropActor`: a game chest gives it, the rest drop it) gets the same tab, with the
  server's table borrowed from the kit's own chest, enemy or pot (`editor.changes.contentsOffer(a)` → the offer | null).
- **Details**: game name, position, facing, area; "Not tried in the game yet" with each thing and its why (the kit piece,
  the marked rows, each tab's `untested`); Notes (the server's pieceinfo line, else the kit's note); Open in Editor.
- Running something from it that needs the view (Move it, a path, a When tile) steps the window aside (`away`) until
  that mode ends; Esc in the mode ends it and the window comes back.

**Pages (MAKER 35 item 4, props.js `pagesOf`).** Fewer pages, every control kept: sections share a page. **Basics** holds
General, Options, When Link comes back, Colour, and Details folded under "More". On an enemy, **Fights** holds Behaviour, Path, Stats and Size. Every
other section keeps a page of its own (Appears, Drops, Contents, Lock, a platform's Path, Water, Text). An enemy's pages
are Basics, Appears, Fights, Drops. A tab button carries `data-tab` (the page) and `data-parts` (its sections, in order).
Each section is drawn in a `div.oe-props-part[data-part]`. `open(hash, {tab})` takes a page or a section: a section on a
shared page shows that page scrolled to it, and Details opens More. The tab remembered per kind of piece is a page (an
older section id maps to its page).

**When Link comes back** (enemycard.js `renderRemember`, server commit 93cf70c). This is built from the kit piece's `remember`:
`{available, default, values: [{value "back" | "done", label, explain, available, why}], gameActor}`. It shows two
choices. "Comes back" carries the untested mark. "Stays gone" is greyed with the server's `why` until saving between visits
is proven. The choice is stored on the piece's tune change beside its values, as `{"op": "tune", ..., "values": {...},
"remember": "back"}`, through `changes.remember(piece, "back" | "done" | null)` and `rememberOf(piece)`. Each change is
one undo step, and a tune never drops it.
- An enemy you add comes back anyway: Comes back is picked and nothing is written.
- A game enemy not set keeps the game's own rule: neither choice is picked, and a line says so. Comes back on it swaps
  in the game's own come-back version (`gameActor`). Reset takes the choice off.

| Call | What it does |
|---|---|
| `editor.changes.properties.open(hash?, {tab}?)` | shows the window (that piece selected first), on that tab |
| `.close()` / `.toggle()` / `.isOpen` / `.piece` / `.rerender()` / `.window` | the window; `piece`: the one hash shown, or null |
| `.addSection({id, label, order, when(a), render(host, a, ctx), untested?(a) → [{what, why}], changed?(a), reset?(a)})` → `off` | a tab (General is order 0, Details 1000); `ctx` = `{rerender(), toast, readOnly, hashes, rows, untested, several}` |

**The quick menu (the editing tools, `web\js\edit\piecemenu.js`; MAKER.md 7 and 27, UI_DESIGN.md 2.3).** A right click (press
and release without moving) in the view, Maker or Editor mode:
- **on a piece** (the piece drawn under the pointer, picked from the view itself; the viewer's hover only for a glyph or a
  piece with no shape yet; not the game's locked scenery): selects it (or keeps the selection it is in) and opens its
  menu. The **head**: picture, name, kind ("Enemy", "Prop"…), and "○ N untested" (the kit piece and every row not
  tried in the game; a press shows Properties). Then at most six rows, none opening another menu: **Properties…**
  (blue), the piece's **own row** (one: **Edit text** for a sign (the kit's `offers.text`, else the server's `/api/sign`
  via `editor.maker.signInfo`; calls `editor.maker.editText(hash)`); **Contents: …** / **Drops: …** (the kit's
  `offers.contents` with `Drop__DropActor`, or a game piece holding an item: Properties on its Contents / Drops tab;
  a pick sets `Drop__DropActor` and clears `Drop__DropTable`, one undo step); else the first added item marked `quick: true`: Lock it / Unlock, Draw path /
  Edit path, Break apart), **Turn 90°** (E: the Maker turn step to the right; the menu stays; Q / E also turn the
  selection, one undo step a press), **Duplicate** (Ctrl+D), **Bring here**, **Delete** (Del, red; greyed with the
  reason). Several selected: "N pieces", then Properties…, Turn, Duplicate, Bring here, Delete. Read only: greyed.
- **Properties…** closes the menu and opens the **Properties window** (below) on the piece; so does the head's
  "N untested" (on its Details tab). Every added item shows there as a row (Moves / Speed /
  Pause as segments, Depth, Snap, Make a piece from this room…), the quick ones first.
- **on empty ground** (or locked scenery), Maker only: **Place here**, the 8 pieces placed most recently in this browser
  (`maker:placed`; else the hotbar's), each placed at the point clicked, with magnets and the grid; **Edit <name>** for
  the game's piece under the mouse; the added ground items (Water here, Make a piece).

Every row is a button, so focus drives it: ↑ ↓ (wrapping), Home / End, Enter, ← or Backspace back from an inner view,
Esc closes; a gamepad binds to the same moves later. Untested is one 9 px amber ring (`.oe-pm-ring`), never a word. For
the viewer:

| Call | What it does |
|---|---|
| `editor.changes.openPieceMenu({x, y}, hashes?)` | the piece menu at that screen point (client px), for those pieces (default: the selection) |
| `editor.changes.openGroundMenu({x, y})` | the recent pieces, placed at that point of the view |
| `editor.changes.addMenuItem({id, label, when?, run, choices?, tag?, quick?, section?})` → `off` | adds an item: a row in the Properties window (General, or the tab named by `section`; the viewer's `open-in-editor` goes to Details), and with `quick: true` it may also be the quick menu's own row (the first that applies; a sign's text or a chest's contents come first). In the window `choices` is a row of segments and a row runs without closing the window. `label`: text, or `(objects) => text`; `when(objects)` → shown or not (default: always); `run(hashes)` after the menu closes; `choices(objects)` → `[{label, on, run}]` makes it a sub-list (a back button, the choices, ✓ on the one that is `on`; a choice closes the menu and runs); `tag`: a small mark ("untested"); `label` is asked only when `when` says yes, and an item whose `when` or `label` throws is left out (the rest of the menu stays); `disabled(objects)` → a short reason, or false: shown greyed with the reason under it. `tag: "untested"` is drawn as the amber ring and counted in the head |

## The action layer (the editing tools, `web\js\edit\input.js`; MAKER.md section 7, "Controller-ready")

Every Maker input is a named action. A **binding** turns a device into actions: the keyboard and the mouse today, a
gamepad later as one more binding with no other change. The code that does the work listens to actions, never to keys.
`editor.changes.input` is the layer (one per editor):

| Call | Does |
|---|---|
| `input.on(action, fn(detail) → true when taken, {priority})` → `off` | handlers are asked by priority (higher first), then in the order added; the first to return `true` takes the action and the rest are not asked |
| `input.fire(action, detail?)` → `true` when taken | what a binding (or a gamepad, or a test) calls |
| `input.hold(action, down)` / `input.held(action)` | the holds: `precise` (Shift), `free` (Alt) |
| `input.bindings()` | `[{action, label, keys, mouse}]` for a help panel |

`detail` always carries `{precise, free}` (the holds now) plus the binding's own fields (`source`: "keys", "wheel",
"mouse"; `x, y` client px; `n`; `dx, dy`). When a binding's action is taken it stops the browser event
(`preventDefault`, `stopImmediatePropagation`); when nobody takes it the event goes on as before, so the viewer's own
handlers (WASD, the wheel's step) still get it. Keys are ignored while typing in a field.

| Action | Keyboard / mouse today | Who takes it |
|---|---|---|
| `pick` `{x, y}` | a deliberate double click in the view (the second press within 350 ms and 4 px of the first, neither click dragged: a look never grabs; never with Ctrl), Enter | placing: place there; path mode: Enter is Done, a double-click selects a point; else grab the piece there (a multi-selection: all of it); on the grabbed piece, empty view or with no point: let go (below) |
| `cancel` | Esc | grabbed or placing: put the piece back; a drag or select box: cancel it |
| `menu` | right click in the view (no drag), Menu key, Shift+F10 | the right-click menu (keys: the selection's, in the middle of the view) |
| `turnLeft` / `turnRight` | Q / E; repeats while held | grabbed: by the Rotate step (Shift: 5°); placing or dragging: by the piece's turn step |
| `cycleMode` | R | grabbed: the arrows Move → Rotate → Scale |
| `spinLeft` / `spinRight` | wheel up / down over the view (Ctrl+wheel: fine, 5°) | grabbed, placing or dragging: turn about the upright by the Rotate step (the piece's turn step while placing); a selected piece under the mouse: the selection turns (rotate.js, each about its own middle); a path handle or Make a piece's box: up / taller. Each burst of notches (each within 600 ms of the last) is one undo step, written as it goes (`wheelburst.js`, `editor.changes.lastStep()` / `joinStep(first)`) |
| `raise` / `lower` | Shift+wheel up / down over the view (Ctrl+Shift+wheel: a quarter step; Chrome's sideways Shift+wheel counts), PageUp / PageDown | grabbed or placing: up / down by the vertical step (keys with Shift: a quarter); a selected piece under the mouse: the selection. The wheel's: one undo step per burst; Page Up / Down while grabbed: written when let go |
| `precise` / `free` | hold Shift / Alt | read from `detail` by the others |
| `duplicate` / `delete` | Ctrl+D / Delete | the selection; path mode: Delete removes the selected point (never the piece) |
| `addPoint` | N | path mode: Add point (after the selected point, a step further along; MAKER 28) |
| `copy` / `paste` | Ctrl+C / Ctrl+V (by the letter typed) | several.js: the selection, pasted under the mouse |
| `undo` / `redo` | Ctrl+Z / Ctrl+Y, Ctrl+Shift+Z (by the letter typed) | the change store |
| `gridSnap` / `gridShow` | G / Shift+G | the Maker grid |
| `magnets` / `followGround` | M / T | the Maker toolbar's Magnets and Follow ground toggles |
| `look` `{dx, dy}` / `step` `{n}` | the viewer's own mouse look and wheel today | default: `editor.camera.look` / `step` (for a gamepad's stick) |
| `paletteNext` / `palettePrev` / `palettePlace` / `play` | (named for the viewer to take: the hotbar, Play) | the viewer |

A key combo not bound with Shift or Alt falls back to the key alone, so Shift+Q turns precisely. For the viewer: to make the
camera and the hotbar controller-ready, take `look`, `step`, `palette*` and `play` with `input.on`; a gamepad's left
stick will need a `editor.camera.move(x, z, dt)` (walk) beside `look`.

**Grabbing and moving (the editing tools, `web\js\edit\grab.js`, installed by the view tools; MAKER.md section 7, the design
rules of 2026-11-12; it replaces the Forge-style holding of eaa1dbc).**
- Only a deliberate **double click** on a piece (`pick`) grabs it (MAKER.md 9: moving the camera, by look, W A S D or
  the wheel, never moves, grabs or nudges a piece); a single click only selects. **Outlines** (`web\js\edit\outline.js`):
  a piece that can be grabbed has a thin pale outline while the mouse is over it (the viewer's `hover:changed`); the
  grabbed one a thick bright yellow one (1.5 px and 4 px, kept in screen pixels each frame) and **the arrows**, with a
  pill naming the mode and the keys. The viewer's `editor.scene.highlight(hash, color, {width})`, when it exists, is used
  instead (color null: off).
- **Press and drag the piece: it follows the mouse exactly.** **Follow ground** (on by default; its toggle is on the
  Maker toolbar beside Magnets and Grid snap, per browser in `oot-editor:followGround`; `editor.changes.snap.followGround
  {on, set(v)}`): the piece sits on the ground under it: the terrain and the game's own objects (a bridge, a floor),
  never a placed piece, so a boulder dragged over another boulder stays on the ground. Off: it keeps its height.
  Either way **Shift+wheel** (or Page Up / Down) raises / lowers it by `editor.maker.settings.vStep` (on the ground: that
  much above it); the plain **wheel spins** it about the upright (the Rotate step; Ctrl: 5°, never a flip). Each wheel
  burst is one undo step, written as it goes. The wheel over a **selected** piece (not held) does the same to the
  selection; elsewhere it is the camera's.
  Magnets and Grid snap (both **off by default**: switched off once per browser, then remembered by the viewer's toggles)
  act only when on.
- **The prompt bar while held** (MAKER 27 C6): the piece's name, **Move / Turn / Size** (R cycles them; a press picks
  one), **Snap: Small / Medium / Big / Off** (the mode's step), "Wheel: spin · Shift+wheel: up / down", **Done**
  (Enter), **Put back** (Esc). No menu needed (the menu's Snap ▸ is gone).
- **The arrows**: **R** cycles Move → Turn → Size (shown in those words). Dragging an arrow moves by the mode's **snap
  step**, Medium by default; the prompt bar's **Snap** picks **Small / Medium / Big / Off** (Move 0.1 / 0.25 / 1 m; Turn 15 / 45 / 90°; Size 0.05 / 0.1 / 0.25), remembered per browser
  (`oot-editor:grabSteps`; an old value no longer offered falls back to Medium). A press
  in the middle of the piece (28 px around the arrows' centre) or on it away from a drawn arrow drags freely; a press on
  an arrow drags by it. **Q / E** turn by the Rotate step.
- **Each drag is one undo step** when the mouse is let go (the piece itself or an arrow; the piece stays held).
  **Enter**, a double click on it or on empty view, or a click that selects something else **lets go**, writing what
  Q / E or Page Up / Down did since (one more step), exactly the value shown. **Esc** puts back what moved since the last
  drag (no undo step). **Undo while holding** (any Undo: keys, the editing tools' or the viewer's button, the history list) does the
  same as Esc when something moved since the last drag; else it is the ordinary undo (the finished drag first). It
  never reaches past the piece in hand (`editor.changes.holdUndo(fn)`; `undoLast()` is the store's own step, for a
  rollback inside one gesture). Locked scenery and a read-only mod are not grabbed.
- **A drag never jumps** (`reach.js`, a reported bug of 2026-11-12): one mouse move carries a dragged piece at most
  max(1.5 m, 0.35 x its distance from the camera), one drag at most max(6 m, 2.5 x that distance at the start), from
  where it started (`reachOf(editor).limit(prev, next, start)`; Maker's free drag and arrows, the Editor's arrows and
  ground drag). A free drag whose level plane is edge-on (the ray within 7° of it: the camera about level with the
  piece) goes sideways on the upright plane facing the camera (`dragOnPlane(x, y, h, prev)`).
- **Ground snap only near the drag** (a second reported bug: a dragged piece went under the map far away): Follow ground
  (Maker) and the Editor's ground drag take the ground under the mouse only within max(4 m, 0.25 x the distance from
  the camera) of where the drag's own plane meets the mouse, never a sky or far fallback (`reachOf(editor).nearGround(x,
  y, ignore, at)`); else the piece stays on its plane. No drag goes below the area's floor: its own lowest piece as the
  game has it, less 5 m (`areaFloor()`), nor under the terrain.
- **Bring here** (`bring.js`), on the piece menu (after Duplicate; dropped after Turn when the menu is full) and on a
  ledger line of a moved or added piece of the area shown: the piece (or the selected group, kept as it is) on the
  ground in front of the camera, one undo step (`bringHere(editor, changes, hashes)`, `spotAhead(editor)`): the ground
  under the lower middle of the view when that is 2 to 20 m away, else 6 m ahead on the terrain, never under the area.
- **Where an enemy can go** (`needs.js`, MAKER 23): a kit piece's `needs` ("wall", "ceiling", "water", "sand"; a
  string, a list, or `{kind}` objects; other needs are not about the spot and are left alone) decides where it goes
  while placing and in Maker's drag. Wall: on the face under the mouse when it is within 30° of upright, its front
  (+Z) out of the wall. Ceiling: its top against the underside under the mouse, or the first thing straight above the
  ground there (30 m at most). Water: on a water surface nearer than the ground under the mouse (our Water piece, or
  the game's own water planes: a mesh whose material carries `userData.water`). Sand: ground whose type or textures
  say Sand / Desert, or the terrain of a desert area. Elsewhere it does not go: the ghost or the held piece stays at
  the last spot it could take, a line says why with the fix (`WHY`: "Needs a wall: drop it on a wall."), and a place
  there is refused with the same words. `editor.changes.needs.spot(piece, {x, y, g, ignore, yaw})` → null (no needs)
  or `{ok, p, r, need, on}` / `{ok: false, why, need}`.
- **The range ring** (`nearring.js`, MAKER 35 item 2): this shows on ONE selected enemy set to appear when Link comes near
  (tune `near`, nearring.js `KEY`, drawn as the server's `appears.circle`, oot/spawn.py). A flat ring lies on the ground at
  that distance (an SVG overlay through the projected points, at the enemy's feet). A round handle sits on the ring, on
  the camera's right, with the number beside it ("20 m"). A drag is live and lets go as one undo step ("How close Link
  gets 30 m"). It moves in the circle's steps within its min and max (else appears.near's, else 2 to 100 m in half
  metres), and the handle's tooltip is the circle's `explain`. Esc puts it back. It hides
  while placing, grabbing, drawing a path or dragging a wire. `editor.changes.nearRing` = {handle, label, svg, shown,
  radius, raised, dragging, start, move, drop, cancel, place}. guides.js still draws the build's square zone on every such enemy.
  A raised enemy (MAKER 36 item 4, server commit 3c64497): more than `appears.circle.floor.raisedOver` (0.5 m) over the floor
  under it (a ray straight down past the enemy, as the Properties window's "m up"; else the height map). Its ring and
  handle lie on that floor, with a dashed line up to the enemy. The floor goes to the server with the distance as tune `floor`
  (`changes.nearFloorPatch(x)`, written by the ring, the enemy card and the clash card; null for an enemy on the floor).
  guides.js lays the zone on that stored floor. Moving such an enemy (the facade's `move`) rewrites its floor in the same
  undo step, so "Within 15 m" set first and the enemy raised to the ceiling after still puts the zone on the floor.
- **Entry** (`enemycard.js` `entryRow`, on Appears; the server's `appears.animation` {way, available, why, choices,
  default}, oot/spawn.py): "Its own entry animation" / "Just appears", kept as tune `appear` ("plain"; the default
  is no change), one undo step. It counts for an enemy that appears later, by a wire or by Link coming near. It is
  greyed with why when the enemy is there from the start or has no animation of its own. While near is broken and the
  enemy waits for Link, it says "Doesn't work in the game yet".
- **Doesn't work in the game yet** (`enemycard.js` `BROKEN`, `NOT_YET`; MAKER 34 / 35): When Link comes near, Speed and
  Size did nothing in test plays. Each is shown greyed with "Doesn't work in the game yet: being fixed" in place of
  the flask, whatever the server says (the server's own why on hover), and is never counted as experimental. An enemy already set
  keeps its setting, shown with that line under it and a Reset. Take a key out of `BROKEN` once it works.
- **A piece's settings as Properties tabs** (`enemycard.js`, MAKER 24, 25 and 27 C3): the server gives the piece
  `settings` or `options` (the kit piece's own, overridden by `/api/pieceinfo`'s entry for the piece or its `types`
  entry for the actor type; the shape is in the file's head). **Every enemy (`Enemy_…`) looks the same** (a design decision,
  2026-11-12): the same tabs, rows and order, **Appears, Behaviour, Stats, Drops** (piecemenu.js, order 40), **Size**,
  whatever the server says. The server (0387268) serves every enemy the same settings list, each entry with `available` and,
  when false, a plain `why`: each control tests `available` (`ok(x)`), never mere presence, and a greyed one shows
  the server's `why` (Drops reads `settings.drops` too). A row it can't do yet is greyed with its plain reason (`CANT`: "This enemy can't walk a path
  yet.", "Health can't be changed for this enemy yet.", the same shape as a slider), never hidden; Drops without an
  item table says "This enemy can't drop an item yet." Only **Options** differs per enemy (last, only where it has
  some). Any other piece gets only the tabs it has (the old Settings card and its menu item are gone). **Options**
  (each option's segments and one line explaining the current choice; a value that `requires` another option's value
  sets both in one step and says so once, a toast with Undo; a `blocked` one is greyed with why), **Behaviour** (two big choices: Guard + "How far it notices you", or Patrol +
  Draw path / Edit path: rails.js path mode on the enemy, the window steps aside; then rails.js's Moves, Speed, Pause,
  Remove path rows (`section: "behaviour"` for a patrolling enemy); back to Guard drops the path in the same step),
  **Appears** (Always; When something happens: the When tiles inline, the server's Then `enemy_appear`, greyed with why
  until the server offers it; **When Link comes near** when the server's `settings.appears` has `near: SLIDER` or `choices`
  with "near": "How close Link gets", kept as tune `near: <metres>` (written even at its default: its presence is the
  choice); one wait per enemy, so each choice clears the others in one undo step), **Stats** (Health, Speed, Damage sliders: the value,
  "Game default: …", Reset; Reset all stats), **Size** (the server's `stats.size` slider, its own tab). A setting whose `proven` is not "game" has the amber ring (its tab too)
  and is listed on Details with why; the foot's Reset all resets every tab. `editor.changes.enemyCard.open(hash,
  tab?)` opens the window on the piece's first settings tab (Appears on an enemy). Each change is one undo step, written as the server's `{"op": "tune", "set", "hash",
  "values": {behaviour?, range?, hp?, size?, speed?, damage?, options?: {id: value}}}` (`editor.changes.tune(piece,
  {key: value | null})`, `tuneOf(piece)`; a key left out is the game's default). The viewer's guard ring and size read
  `tuneOf`; `changes.patrols(a)` says whether a piece walks a path (rails.js shows it while selected).
- **The item picker** (`itemgrid.js`, MAKER 26 and 27 C5): the Properties window's Contents / Drops tab is a grid of
  tiles in groups (Rupees & hearts, Ammo, Equipment, Items, Upgrades, Bottles, Masks & trade, Quest, Dungeon), Nothing
  and the Small Key first, with a search over names, actor names and notes and a chip per group. It reads the server's table on the kit offer (`offers.contents.values`: `{id, name, group,
  icon, note, proven, type, fields?}`, and `offers.contents.groups` for the order; `type` goes in `Drop__DropActor`,
  the `small_key` row's `fields` are written as they are); without it, `/api/items` (a list, or `{items, groups}`),
  grouped by name. A tile shows the item's picture from the viewer's `GET /api/icon?name=<stem>&size=64` (the table's
  `icon` stem, else the item's own value when `GET /api/icons` lists it; an address in `icon` is used as it is), else
  its first letter; a ✓ on the current one; the amber ring when `proven` is not "game"; an "i" when it has a `note`,
  which shows at the foot while the tile is under the mouse or focused. A pick is one change and one undo step.
  `tile(h, item, {look: "big"})` is the tab's tile (the viewer's `z-item`), `look: "pic"` the picture alone.
- `editor.changes.grab`: `{grab(hash), release(commit = true), cycle(), setStep(mode, v), grabbed, mode, steps, value,
  gizmo}`; `editor.changes.tools.grabbed` is the grabbed hash.
- The advanced Editor mode keeps its own selection gizmo and drags as before.

**The Maker toolbar's toggles (the editing tools' elements in snap/index.js, dressed by the viewer's `maker/toolbar.js`; MAKER.md
10).** Each button has `data-tool` (`magnets`, `gridSnap`, `follow`, `showGrid`), `data-key` and a title "Name: what it
does (key)"; `aria-pressed` and `oe-on` show its state. `editor.changes.snap.toggles` lists them:
`[{tool, name, action, key, what, on, toggle() → on}]` (the action is the input layer's: M, G, T, Shift+G; a key toasts,
a button click does not).

**"When … then …": the When tiles (the editing tools, `web\js\edit\triggers.js` and `chestlinks.js`; MAKER.md 15 C, MAKER 27 C4;
untested in the game beyond the proven presets).** No separate card or menu item: the tiles sit inline in the
Properties window, on a chest's **Appears** tab (Always / When something happens), a gate's **Opens**, a moving
platform's **Starts** (those two only when a combo is buildable for it), an enemy's **Appears** (enemycard.js) and a
door's **Lock** (locks.js); the tab has the amber ring until it waits for proven pieces. `triggerCard.open(piece)`
opens the window on that tab.
- **When…**: one big tile per kind that can be built for this piece today, **Switch pressed**, **Torch lit**,
  **Enemies defeated**, **Chest opened**, **Link comes near** (the server's `near`: Link walks into a Trigger Zone, kit
  piece `trigger_area`, type `Area`; "Pick a Trigger Zone!") (only `buildable` combos show; nothing greyed).
  A tile shows what it waits for ("Floor Switch ✓", the same name counted: "Red Tektite ×2 ✓", more than three kinds:
  "5 enemies ✓") or "Pick one" / "Pick some". A tile with only unproven pieces, or a kind with nothing proven (a new
  logic provider), has a small "untested" mark. The ledger says "Appears when Red Tektite ×2 are defeated".
- **Then…**: one plain line, "The chest appears." / "drops in." / "appears by magic." (the switch's preset decides),
  "The gate opens for good.", "The platform starts moving."; "Not tried in the game yet. It might not work." under it
  when the pieces are unproven.
- **Remove** (when set: a chest or an enemy goes back to Always). Esc closes the window (when not picking).

A tile starts **link mode** (`chestlinks.js`): the window steps aside; every piece that fits pulses (gold frame, soft fill,
beacon), the rest dims; the **pick bar** is the viewer's prompt bar (`view:mode`, bottom middle; MAKER 16, 27 C6): what to pick ("Pick a switch!", "Pick a torch!", "Pick the enemies!"), how many are picked
("2 picked", a kind that takes several), **Done** (several) and **Cancel**. When nothing
fits it says the next step: "Place a switch first!" with a button, **Place a Floor Switch** (the kit piece that fits
best: proven in the game first, then the main pieces; `pick(..., {place: {label, run}})`): it starts placing that piece,
and once it is down links it and brings the window back ("Floor Switch ✓"). When the ones here are all taken by another
chest or gate of the area: "All switches here are used!" (a button only if another kind would do). Pointing at a lit piece brightens it (26 px counts); pointing at another shows a tiny tooltip
saying why in plain words (MAKER 16): another kind → `That's a torch: use "Torch lit"`; a kind that cannot do it
yet → "Torches can't open a gate yet: <the server's `reason`>"; a piece not in the combo's `pieces` → the server's own words
when the combo has `refused: {type: why}`, else what would work ("Only a Floor Switch or a Crystal Switch can make a
chest appear for now"); a paired combo → "This gate needs a Floor Switch"; taken → "Already used by another chest
here"; a platform → "A platform can't set off a trigger yet". **A click (no drag) on a lit piece picks it**: one undo step, link mode ends and the window comes back showing it
(no Yes / No box: the tab shows the result and undo takes it back). A kind that takes several (`several`): each click
picks or unpicks (cyan), the bar counts "2 picked", **Done** or Enter keeps them. Esc or ✕ cancels and the window comes
back. The click never selects; a double-click grabs nothing. While picking (link mode only), a cyan line joins the piece
to each piece picked so far; outside link mode the links are the viewer's dashed wires only (a second, solid line from a
selected piece read as a stray wire: seen in testing, 2026-11-13). One preset per switch kind and area (the module keeps one saved flag): a piece already
used by another chest (gate) of this area is not lit ("Already used").

**The backend (what the card is built against; switch on more by data only):**
- **What can be built** is the server's `GET /api/triggers`: `{when: [{kind, label}], then: [{kind, label}], combos: [{when,
  then, buildable, via: "preset" | "logic" | …, pieces: [types that fit; empty = any of the kind], byHow: {drop | magic:
  [types]}, proven: {type: "game" | "no"}, several, gates: {switch type: gate type}, platforms: {switch type: platform type}, note, reason}]}`. The
  card offers exactly the `buildable` combos for the piece's `then` (a chest: `chest_appear`; a gate type named in any
  `gates`, or in a `gate_open` combo's `targets: [types]` (a general module for any gate or door): `gate_open`; a rail mover or platform: `platform_start`); a combo with `gates` or `platforms` only for the
  pieces it names, and only their paired switch lights ("Needs a …" on the others). A `platform_start` combo whose
  `note` says "one-way" reads "The platform moves once and stays there." (the server's Jabu-Jabu lift). So when a logic provider makes `enemies → chest_appear` buildable
  (with `several: true`), the Enemies tile appears with Done-style picking and nothing else changes here; the same for
  `platform_start` (the Starts tab shows once one combo is buildable). Until the server answers (or without
  the route) the card uses `DEFAULT_TRIGGERS`, today's answer.
- **Kinds** (which pieces count as which `when`): `enemies` = `Enemy_*`, `torch` = `*CandleStick*`, `chest` = chests,
  `near` = `Area` (a Trigger Zone), `switch` = other `*Switch*` types; within a combo, `pieces` and `gates` narrow it. `via: "preset"` adds the one-per-kind-and-area rule.
- **The document** is the server's trigger change, `{"op": "trigger", "set", "when": {"kind", "on": [piece, ...]},
  "then": {"kind", "target", "how"?}}`, one per target piece, through
  `editor.changes.trigger(piece, {when, on: [hashes], then, how?} | null)` (one undo step; `null` or an empty `on`
  removes it; the same again is no change; an old `condition` change for that piece is replaced) and
  `editor.changes.triggerOf(piece)` → `{when, on, then, how}` | null (an old `condition` change reads as the trigger it
  stands for, with `legacy: true`). `how` is left out (the switch's preset decides). Deleting the target, or its only
  piece, drops it (a revert of the delete brings it back); deleting one of several pieces only takes that one out of
  `on` (the revert puts it back). The ledger says "Appears when Floor Switch is pressed", "Opens when Eye Switch is
  pressed", "Appears when 3 enemies are defeated". The server validates and builds it (`needs-logic` where nothing builds it).
- **Needs and Resets (MAKER 30 C2; the editing tools' contract for the server's A2).** On a target waiting for 2 or more pieces the
  tiles get two two-button choices: **Needs: All of them / Any one** and, except on a chest (once it appears it stays),
  **When they turn off: Stays solved / Resets if turned off**, each with one line saying what it means; hidden with one
  piece. Kept as `when.needs: "any"` (the default "all" left out; with one piece not kept) and, since the Proving Ground
  (MAKER 40), as the server's **`then.stays: "solved" | "resets"`**, the key the build reads (it ignored the `then.latch`
  written before; one met is read as "resets"), kept with any number of pieces; `editor.changes.trigger(piece, {when, on,
  then, how?, needs?, latch?})`, `triggerOf` → `{..., needs, latch}` (latch null: the sources' default). On a slot in
  Properties' General tab, where a source can let go (a plate, the timed torch, a Trigger Box that sets off every time),
  a **Stays solved / Resets if turned off** choice: `changes.slotLatch(piece, then, "solved" | "resets" | null)`, one
  undo step (picking the default writes nothing); `backend.latchOf(piece, slot)` → `{now, dflt, set, offered}`, the
  default being the build's (resets when any source resets). What the build offers comes from the combo in `GET /api/triggers`: **`needs: ["all", "any"]`**,
  **`latch: ["stays", "resets"]`** (left out: only All, only Stays), optional `words: {all, any, stays, resets}` and
  `rulesProven: {needs, latch}` ("game" when seen). A choice the build can't do yet is shown greyed with "The build
  can't do this yet."; an unproven one has the amber ring and is listed on Details. One undo step each; picking pieces
  again keeps them. The ledger adds "any one of …" and "(resets if turned off)".
- **Wiring polish (MAKER 36, a walk-through of a trigger ambush; triggers.js `wire`, `likelySlot`, `wireSay`).**
  A drop onto a two-slot target asks only where the slot isn't clear: a Trigger Box into a fire wall is Turn on;
  beaten enemies, a switch, a torch or a chest is the slot that clears the way (Turn off, Open, Unlock). The toast offers
  the other slot ("Turn on instead": the step undone and made again, refused if something else was done since). A slot
  that refuses the wire (the server: "This gate needs a Floor Switch") makes the drop ask, that slot greyed with the why.
  With the wire, in the same undo step: a fire wall that starts On is set to start Off (its `starts` option; the server
  ignores "turns on" otherwise), an Off slot fed by beaten enemies gets Stays done, and a second enemy joining a slot
  only beaten enemies feed sets ALL ("beat them all": the server's On-slot default is ANY; not when ANY or ALL was picked
  already, the slot card flips it back). Toasts say what this wire made,
  with numbered names for two or more placed of a kind ("Lizalfos 2"); a slot reads "ALL of Lizalfos 1 and Lizalfos 2
  are defeated". A slot whose sources reset (a floor plate: kit `staysDefault` "resets") says "It closes again when the
  Floor Switch is let go", with "Keep it open" (Stays done) in the toast, the Opens tab and the slot row. On slots of
  the server's `camera.thens`: "Show it with the camera" (then.camera, `changes.slotCamera`), marked untested.
- **Dropping a wire where pieces crowd (the milestone build, 2026-11-13).** The piece really under the mouse wins when
  it takes the wire; else, of those that take it within 26 px, the nearest to the camera (a chest in front of a gate,
  not a Phantom Ganon 100 m off behind the walls that lines up). A box the camera is inside (a big Trigger Box round
  where Link arrives) is skipped by `snap/boxes.js rayBoxes`, so clicks and drops reach the pieces in it.
- **The trigger checks at Play (MAKER 36; triggers.js `wireCheck`, `edit/playcheck.js`).**
  One piece into both slots of one target is refused in words ("Already turns this piece on"; a drop shows "Already
  wired"). Before /api/play, play.js runs `playCheck`: a slot that can never happen (ALL of its pieces needed and one
  deleted, or an enemy that never appears: its own Appear can't happen, two enemies each appearing when the other is
  beaten) refuses Play with the sentence, Show me and, for a deleted piece, "Take that wire off"; nothing is sent. An
  empty chest of ours (Contents: Nothing) or a sign of ours with no words is a "Note:" on the in-the-game toast (Show
  me, Write it). Only the area open now; the server's own checks still run after.
- **A chest that stays open (MAKER 36, `edit/chestmemory.js`; the server's oot/chestmem.py, POST /api/memory).** A chest
  you added gets a "When Link comes back" tab: Stays opened (marked not seen in the game) / Refills, written as
  `"remember": "done"` on its add (`changes.addStays`, one undo step). The tab asks /api/memory with this chest wanting to
  stay opened and says what the area has: a spare chest memory, or "No spare chest memory in this area: this chest
  refills when you come back" (Stays opened greyed), with the server's limits in words. Answers are kept per document and
  chest (`changes.chestMemory.clear()`). A chest from the game: one line, the game remembers it. Slots that stay show
  `saved.ceiling` in words ("Saved outcomes: up to 1,000 in one level; installing the mod makes room for them").
  Server commit b0242f9: the hash an editor add carries is a placeholder, so the chest gets a free spare (`keepHash: true`
  pins one on purpose; the editor never sets it). When the level's other chests took every spare: "The area's spare
  chest memories all went to your other chests: this one refills when you come back." (`spare` is a list of hashes.)
- **A wall a trigger lights.** A fire wall with both a Turn on and a Turn off wire is not marked (since 2026-11-25:
  experiments/logic_ingame.py saw one lit by a Trigger Box and put out by another; commit 153af17's wall that stayed lit
  was waiting on enemies a trigger made later, which have their own "appears later" mark). The old `litStuck` mark and
  `[data-k=slot-lit]` are gone (a design decision: no needless limits). A wall set to Starts: Off that nothing turns on (left behind when its Trigger Box is deleted) is a Play note with
  "Start it lit". Opening a level from the Level menu goes to the area it changes when the area open has none of it
  (topbar.js; the start-up reopen stays put).
- **Edit-time trigger checks (edit/spotnotes.js).** Notes in
  Properties' General tab. A placed Trigger Box already goes with its bottom on the floor; raised off it more than 0.5 m
  it says "floats … m above the floor" with "Put it on the floor" (`[data-k=box-raised]`, `[data-act=box-floor]`); with
  no floor under its middle within 3 m, "over a drop" (`[data-k=box-pit]`). An enemy you add in a dungeon where the
  build turns its room check off (the server's `place_in_rooms` rule copied: a spot the game's pieces don't surround, the
  five nearest in different rooms, or a Dodongo) says so plainly, marked not tried (`[data-k=outside-rooms]`). The
  other three checks were already there: one piece into both slots of one target is refused (triggers.js wireCheck);
  an empty chest or a sign with no words gets a note (piece menu, sign editor, and at Play); a Needs ALL on a deleted
  piece or an enemy that never appears is refused at Play (playcheck.js). An enemy's "When Link comes back: Stays gone"
  is listed as not tried (enemycard.js `untestedIn`) until it is seen working in the game.
- **Gate pairs and two setups on one piece (server commit 3349c1e).** A switch → gate combo with `gatePairs` builds every
  switch with either gate (`gates` is only the game's ready-made presets, so `pairsOf` gives no pairing then); each
  pair's `proven` (or a proven preset pair) decides the not-seen mark (`pairProven`). The build ERROR
  `piece-in-two-groups` (a piece two of the level's setups use) shows on the slot fed by that piece, or of that piece:
  "Can't build: …" with the server's fix (`[data-k=slot-groups]`, When tiles `[data-k=two-groups]`, triggers.js `twoGroups`).
- **An enemy started from another room (server commit b0242f9, build info `wire-other-room`).** /api/validate's line on an
  enemy (by its hash) shows on its wire: the slot row (`[data-k=slot-room]`) and the Appears tiles
  (`[data-k=other-room]`), the server's words with a not-seen mark, the rooms and the fix in the title. A warning, never a
  block (the game wires across rooms itself). The ledger repaints Properties when these lines change; a Trigger Box
  source raises it since server commit 728215d, its room a guess from the five game pieces nearest it, so then it says "This
  enemy may be in a different room from the Trigger Box that starts it …" (triggers.js `otherRoomSay`).
- **Drag a wire (MAKER 30 C1, `edit/wirehandle.js`; the contract with the viewer's wires.js).** On ONE selected piece that
  can set something off (a switch, torch, enemy, chest or Trigger Zone that some buildable combo takes:
  `backend.canWire(a)`), a round wire handle (`button.oe-wirehandle`) sits 30 px above the point where the viewer's wire
  ends (the piece + 0.8 m). Dragging it draws a line in the viewer's wire look (`svg.oe-wiredrag`: a dark band under 10/7
  dashes; the target's wire colour from `editor.maker.wires.list()` once it has one) with a tip (`.oe-wiretip`): over a
  piece that takes it, the line snaps to it and says what happens ("Chest ✓ The chest appears.", "Instead of …" when
  it replaces what the target waited for); over another, why in plain words (`backend.wireCheck(from, to)` →
  `{ok, when, on, then, replaces, say} | {ok: false, why, already?}`). Letting go on a piece that takes it writes the
  same trigger change the tab does (`backend.wire` → `set` → `editor.changes.trigger`), one undo step, with a toast
  "Wired: <the sentence>" and Undo; a kind that takes several adds the piece, otherwise it replaces. Only a drag of more
  than 12 px is a wire (one was made by accident in testing); Esc, a drop on nothing or a refused piece changes nothing; a
  plain click (or a nudge) on the handle says what it is for. The trigger stays selected, so the viewer's wire
  shows at once (`changes:updated`). **The viewer** draws only saved wires; **the editing tools** draw only the handle and the line
  being dragged. `editor.changes.wireHandle` = `{handle, check(x), start(x, y), move(x, y), drop(x, y), cancel(),
  place(), from, over, dragging, dispose}`.
- **In code:** `editor.changes.triggerCard`: `{open(piece) → false when it has no tab, close(), renderWhens(host, piece,
  ctx) (the tiles, for another tab), untestedOf(a), tabOf(a), pending (pieces set to "When something happens" with
  nothing picked yet), card (the tiles' block when shown), piece, picking, backend}`; `backend`: `{ready, data,
  use(d), thenOf(a), options(a), comboFor(a, when), fits(piece, when, x) → true | "why" | null, get(piece),
  set(piece, when, on), howOf(piece), unproven(piece)}`. `editor.changes.chestLinks` (link mode and lines): `{pick(piece,
  {kind, many, can(x) → true | "why", links, prompt, empty, done(links), cancel()}), stop(), finish(), choose(x),
  get(piece) → {on, links}, linksOf(fn), linking, compatible, picked, hot, why(x), lines, fx}`.
- The old `condition(piece, [switch], {key, style})` / `conditionOf(piece)` stay (old documents, the server's tests); the
  editor writes `trigger` now. `outline.js` `makeBar(mat, px)` takes px as a number or a function (read each frame).

**Rooms join opening to opening (the editing tools, `snap\magnets.js`; MAKER.md 11).** A Rooms piece's doorways are `socket`
magnets (from the server's kit: `{p on the floor line, n outward, kind: "socket", special: true, width, height?, approx?}`). Two rooms join
doorway to doorway: the points together, the normals opposite (the dragged room turns about the vertical to face), so
they meet flush; a doorway of another width (more than 0.5 m apart) costs a little. Two rooms join only that way, never
face to face (as a door goes only into a doorway). The magnets use a piece's `snapBox` when the kit gives one (a room:
its floor at y 0, not the slab under it); the drawn box keeps `bounds`. The join's `kind` is `"opening"`.

The viewer: a snap flash is its own (`fx.js`).
Each new magnet join calls `editor.maker.snapped(p, "magnet")` when it exists (p: the join point, world metres), so
the viewer can emit `maker:snap {p, kind}` from it (the editing tools cannot emit: they import only `editor.js`).

**Moving platforms on a path (the editing tools, `web\js\edit\rails.js`; MAKER.md 12; both movers proven on a rail in the
game, carrying Link untested).** The server's `rail`
change puts a platform on the game's own rail; today only the game's two movers that run by themselves (kit
`rails.movers`: `pz_firetemple_movefloor_a_01`, `pz_shadowtemple_movefloor_a_03`); more pieces need only data (the kit's
list, or a kit piece with `mover: "rail"`). The quick menu's own row is **Draw path** (**Edit path** once it has
one; tagged "untested" unless the kit's `rails.proven` says "game" for its type; menu items may give `tag(objects)`).
The Properties window's **Path** tab (MAKER 27 C6; a patrolling enemy's Behaviour tab) **lists the points** ("Start: the
piece itself", then "6 m on, 1.5 m up" each; a click edits the path with that point selected), has Draw path / Edit
path and, with a path, three choices ▸ **Moves: Back and forth / Loop** (`closed`; "once along" is not a game mode),
**Speed: Slow / Normal / Fast** (`speed`), **Pause: None / Short / Long** at each point (1 s, 3 s: `wait` 0 / 60 / 180
frames; the ledger says "short pause" / "long pause"), plus **Remove path**, the only way to delete a path (one undo
step). **Path mode (MAKER 28, "a path tool a human can use"):** **Draw path** makes ONE point right on top of the piece
(over its middle, 0.5 m above its box; one undo step "Draw path"), already selected with its move arrows; Edit path
selects the last point. **Every point is a 3D marker**: an orb at its real size (0.22 m, never under 6 px on screen;
lit, hidden behind things, with a faint copy seen through them), a line dropped to the ground and a shadow there (the
ground: the viewer's `scene.groundBelow` when offered, else the height map, else the piece's own height). The start is the
piece (green; move the piece to move the whole path); the selected point is yellow and **always has the arrows** (x, y,
z: height too, in the Move snap step). A click on a marker selects it; dragging a marker moves it by the drag rules
(reach.js: never a jump; Follow ground on: the ground near the drag, off: at its height; the camera does not look); the
wheel or Page Up / Down raises or lowers the selected one 0.5 m (Shift 0.1 m). **Clicks never add points:** **Add
point** (the prompt bar, or **N**) adds one after the selected point, a step further along (half-way to the next; at the
end 2 m on the way the path goes, level), and selects it; **Remove point** (or **Delete**) removes the selected one (2
points at least: the button is off and says where the path is deleted). **The prompt bar** (the viewer's `view:mode`):
"Path for Moving Platform · 3 points", **Add point**, **Remove point**, **Loop / Back and forth**, **Done**. **Done and
Enter** finish and keep it; **Esc** steps out and keeps it (a marker or arrow drag in progress goes back first). Neither
deletes anything. **Every change is written at once, one undo step each** ("Add path point", "Move path point" for a
drag, "Remove path point", "Path: Loop"; a burst of the wheel is one); Undo works while drawing (undoing Draw path ends
it). Pointing at a marker shows a tiny tooltip ("Click: select · Drag: move"; the start's: "The start is the piece
itself"). While a piece with a path is selected its path shows (a cyan line and the markers) and a see-through ghost of
its box slides along it at its speed, pausing as set. **Kept in the mod as** `{"op": "rail", "set",
"hash", "points": [[x, y, z], ...], "closed"?, "wait"?, "speed"?}` (defaults left out) through
`editor.changes.rail(piece, {points, closed?, wait?, speed?} | null)` (one undo step; the same path again is no change)
and `editor.changes.railOf(piece)` → `{points, closed, wait, speed}` | null; deleting the platform drops it (a revert
brings it back); the ledger says "Moves along a path (loop, fast, short stops)". `editor.changes.rails`:
`{start(piece, i?), finish(), cancel(), editing, points, closed, held (the selected point), hot, addPoint(p?),
removePoint(i?), movePoint(i, p), setLoop(on), grabPoint(i), dropPoint(), handleAt(x, y), pointsList(piece, ctx,
{head}), isMover(a), canPath(a), railOf, setRail(piece, spec), along({pts, closed, speed, wait}, t) → [x, y, z], ghost,
markers, prompt, group, kit, howMoves(piece), speedOf(piece), lengthWords(piece), blocked(piece), walls, flow}`.
switch start or Lens of Truth yet (the server refuses them).
**Path extras (MAKER 30 C3).** Small arrows run along a shown path at its speed (a loop round; otherwise start to end):
a platform's Speed (kit `rails.speeds`, m/s); an enemy's walk is the server's `settings.stats.speed.base` (m/s) when it
gives one, else 2 m/s, times its Speed setting (the server's "x"; 1 while Speed is unavailable). The prompt bar and the
Properties list say "14 m · about 4 s" (the path's length, one way or round a loop, and the time at that speed). A
segment through a wall is drawn red, with "⚠ Blocked by a wall, it may get stuck" in both: a drawn solid piece on the
way (a ray against the meshes that name their objects, `userData.ids`; not the piece itself, a zone, an enemy or an
item; a walker's 0.6 m above its floor), or the height map (a walker: a cliff, over 0.8 m up in half a metre; a flyer or
a platform: ground above the line; skipped where an end lies under the height map, another layer). Checked when the
path changes, not during a drag. **How it moves** (`howMoves`): "rail" (a platform), "fly" (the kit's `flies: true`,
else Keese, Guay, Peahat, Bubble, Biri, Bari, Poe, Shabom, Anubis) or "walk": a walker's points drop to the floor when
moved or added (the viewer's `groundBelow` when offered, the height map, a solid piece below), it has no up/down arrow and
the wheel does not lift its points; Draw path puts its first point on the floor a step to the side. A flyer and a
platform keep the up/down arrow and the wheel.

**Holds that always end, snaps that never loop (the editing tools, `web\js\edit\holdexit.js`; a reported bug of 2026-11-12).**
Every hold (a free drag, a ground drag, an arrow drag, a path handle) ends on its own release and on every other way out:
the window losing focus, the page hidden, a cancelled pointer or lost capture, a mouse move with no button down (released
outside the window), a right press during it, Esc, an area switch, or an error in a step (logged, the hold ends cleanly).
`onHoldExit(isHolding, end(why), {target?, doc?})` → off does this for any hold. No per-frame step re-enters itself:
`once(fn, name)` wraps the magnet search, placing's follow, the free drag and the ground drag (a call from inside a
running one returns the running call's result; `reentries {count, last}` says how often). A magnet join calls
`editor.maker.snapped` once when it is made, not again while it holds, nor for the same join coming straight back
(within 250 ms; `snap.joinStats {told, held}`); a magnet turns the piece from how it was held, never from its own last turn.
One gesture at a time: no grab in link or path mode, starting one mode or placing ends the other, no second hold while
one is on. `input.js`: two mouse picks at the same spot within `PICK_MS` (400) are one (a double-click fires one action;
Enter is never held back), and a held key repeats no faster than `REPEAT_MS` (turns 220 ms, undo / redo 300 ms, raise /
lower 60 ms; a fresh press always fires). The editing tools' modes never touch the viewer's hotbar or drawer.

**Words (MAKER.md 13).** The editing tools' menus, prompts and boxes: "Appears", "When something happens", "When Link comes
near", "How close Link gets", "Opens", "Starts", "When…", "Then…", "Switch pressed", "Torch lit", "Enemies defeated",
"Link comes near", "Pick a switch!", "Pick a Trigger Zone!", "Remove", "Done", "Draw path", "Add point",
"Remove point", "Put back"; tooltips "Already used", "Not this one", "Not a switch", "Enemies: coming soon"; the grab hint "Crate: Move (R: Turn) · Drag to move · Enter: done · Esc: put back"; snap steps Small / Medium / Big / Off. No metres or internal names outside the
advanced editor.

## three.js

Vendored under `web\vendor\three\` (r160: `build\three.module.js`, `examples\jsm\controls\TransformControls.js`,
`examples\jsm\utils\BufferGeometryUtils.js`, LICENSE). The import map in `index.html` maps `"three"` and `"three/addons/"`
there, so the page loads nothing from the network. Ask in `tasks\STATUS_B.md` if another addon is needed.

## Keys and input (B6)

Fly keys (WASD, Q/E or C/Space down/up, Shift fast) work only while the right mouse button is held over the view, and
while it is held no other viewer key fires; so plain Q/W/E/R are free for the editing tools. Without the right button the
viewer uses: `F` frame the selection, `Esc` clear the selection (only in mode `"view"`), `Tab` hide/show the side panels,
`/` focus the search, `1 2 3` Edit / Roles / Game, `[ ]` step rooms, `F5` Build & play (emits `build:requested`). None
fires with Ctrl, Alt or Meta held, on key repeat, or while focus is in a text field, select, textarea or contenteditable
(checkboxes, radios, buttons and sliders do not count as typing).

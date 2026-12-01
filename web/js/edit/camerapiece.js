// THE CAMERA PIECE (a design decision, 2026-11-15; Focus cutscenes were seen to put the camera inside the object, looking at it wrongly): a Camera object,
// drawn as a clear cone in the editor, placed by hand; the camera goes there and looks the way it points. With Focus Cutscene on, the Camera object is put
// next to the object it films, ready to be positioned.
//
// A Camera piece is an added DestinationAnchor whose add says what it films: `camera: {for: <the thing>, slot: "on" | "off" | "open"}` (changes.js CAMERA_TYPE,
// _cameraPiece). The build stands the Focus cutscene's camera on it and points it the way the piece is turned (oot/multi.py camera_piece, camera_shot: the game's own
// Dodongo's Cavern event that moves the camera to one named anchor and looks at another). The 3D view draws it as a see-through cone (scene.js cameraGeo), its tip
// where the camera is, opening the way it looks.
//
//   forward(r)                       -> [x, y, z]: where a piece turned by r looks (its own +z: Euler "ZYX", as scene.js actorMatrix; oot/multi.py camera_forward)
//   placeFor(target, size, view)     -> {p, r}: a new Camera piece for `target` ({p, r}), out in front of it and facing its middle (multi.camera_spot's rule)
//   focusChanges(spec, patch, now)   -> [{slot, on}]: the Focus cutscene options a tune patch turns on or off (oot/options.py O(..., focus=))
export const FOV = 50;   // (degrees: the TargetFovy of the game's camera event, DodongoCavern_FocusOnGimmick's EventMoveToTargetPosCamera; the cone's opening)

export function forward(r) {
  const [a, b, c] = [...(r || []), 0, 0, 0].slice(0, 3).map(Number);
  return [Math.cos(a) * Math.sin(b) * Math.cos(c) + Math.sin(a) * Math.sin(c),
    Math.cos(a) * Math.sin(b) * Math.sin(c) - Math.sin(a) * Math.cos(c),
    Math.cos(a) * Math.cos(b)];
}

const r4 = (x) => Math.round(x * 1e4) / 1e4;

// WHERE A NEW CAMERA PIECE GOES (the build's own rule for a moment with none: oot/multi.py camera_spot): out from the thing by 1.5 x its larger side (3 m at least,
// 12 at most), 1 m above its middle. A flat thing (a gate, a wall, a door) is seen from its face, on the side the view is; anything else from the view's side.
// Turned to look at the thing's middle (y round, x tipped down). target {p, r}; size [w, h, d] (m); mid: its middle's height above p (default h / 2);
// view: [x, y, z], where the editor's view stands (or null)
export function placeFor(target, size, view = null, mid = null) {
  const p = target.p.map(Number), [w, h, d] = (size || [2, 2, 2]).map(Number);
  const yaw = Number((target.r || [0, 0, 0])[1]) || 0, fx = Math.sin(yaw), fz = Math.cos(yaw);
  let dx = fx, dz = fz;
  if (view) { dx = view[0] - p[0]; dz = view[2] - p[2]; }
  const far = Math.hypot(dx, dz);
  let ux, uz;
  if (d < 0.5 * w || far < 0.5) { const side = dx * fx + dz * fz >= 0 ? 1 : -1; ux = side * fx; uz = side * fz; }
  else { ux = dx / far; uz = dz / far; }
  const out = Math.min(12, Math.max(3, 1.5 * Math.max(w, h))), my = p[1] + (mid === null ? h * 0.5 : mid);
  const at = [p[0] + ux * out, my + 1, p[2] + uz * out].map((x) => Math.round(x * 1000) / 1000);
  const v = [p[0] - at[0], my - at[1], p[2] - at[2]];
  return { p: at, r: [r4(Math.atan2(-v[1], Math.hypot(v[0], v[2]))), r4(Math.atan2(v[0], v[2])), 0] };
}

// the Focus cutscene options a tune patch changes ({options: {id: value | null}}), as [{slot, on}]: `spec` the piece's options (enemycard.js specOf), `now` its
// answers before the patch (null: the option's default)
export function focusChanges(spec, patch, now = {}) {
  const out = [], opts = (patch && patch.options) || null;
  if (!opts || !spec || !Array.isArray(spec.options)) return out;
  for (const o of spec.options) {
    if (!o || !o.focus || !(o.id in opts)) continue;
    const was = (now && now[o.id] !== undefined ? now[o.id] : o.default) === o.focus.on;
    const will = (opts[o.id] === null || opts[o.id] === undefined ? o.default : opts[o.id]) === o.focus.on;
    if (was !== will) out.push({ slot: o.focus.slot, on: will });
  }
  return out;
}

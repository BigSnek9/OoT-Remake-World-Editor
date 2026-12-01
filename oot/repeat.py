"""The step a fence repeats by (a design decision, 2026-11-16: iron fences only lined up with even bars when
overlapped by hand, so the step is worked out for them).

The game's own rows of a fence are placed by hand: the Lost Woods' iron fence (Land_Graveyard_Gate_A_06) stands 3.76 to 3.99 m from its neighbour, so its
placements give no exact step. Its MODEL does: the bars are evenly spaced (every 0.41 m, the first 0.44 m from the origin, the last 2.50 m), so a copy put
`last - first + pitch` along the fence's length (2.47 m) carries the bars on at the same spacing across the join, as if it were one long fence (the stone base
then overlaps the next one's). `of(game, cat, type)` reads that from the model's top band, where only the bars are (a bar's spike, a post's cap): the
vertices there in columns along the long side, the columns that hold at least half as many as the fullest one (not a rail's end), at least MIN_BARS of
them, evenly spaced (each gap within EVEN of the mean), running along most of the length (COVER), and a step no longer than the model (a copy never
leaves a gap: the Kokiri wooden fence's posts would need one, so it has no step). Only for a type the game names a fence or a gate (ROW). A kit piece with it has "repeat": {"axis": "x" | "z", "step", "pitch", "first", "last"}; the editor's
Duplicate (Ctrl+D) puts the copy one step along that side (web/js/edit/tools.js). Not seen in the game."""
from . import bfres

TOP = 0.8       # (the top fifth of the model: the bar tips, above the rails)
BIN = 0.02      # (m: a column's width)
JOIN = 0.08     # (m: columns closer than this are one bar)
MIN_BARS = 4
EVEN = 0.2      # (each gap within 20% of the mean gap)
COVER = 0.55    # (the bars run along most of the length: not a gate frame with a few bars in one side, 34%)
ROW = ("Fence", "Gate")      # (the game's own names for a piece that stands in a row: a fluted pillar top or a brick beam also has even columns)


def of(game, cat, typ):
    """{"axis", "step", "pitch", "first", "last"} (metres, in the piece's own space) for a fence whose bars repeat evenly, else None"""
    rel = cat.model.get(typ)
    if not rel or not any(w in typ for w in ROW): return None
    try: pts = [p for s in bfres.read(game.read(rel)[0]) for p in s["positions"]]
    except Exception: return None
    if not pts: return None
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    ax = 0 if hi[0] - lo[0] >= hi[2] - lo[2] else 2      # (along the long side)
    top = lo[1] + (hi[1] - lo[1]) * TOP
    bins = {}
    for p in pts:
        if p[1] > top:
            k = round(p[ax] / BIN)
            bins[k] = bins.get(k, 0) + 1
    cols = []      # [[centre, count]]
    for k in sorted(bins):
        x = k * BIN
        if cols and x - cols[-1][2] <= JOIN:
            c = cols[-1]
            c[0] += x * bins[k]; c[1] += bins[k]; c[2] = x
        else: cols.append([x * bins[k], bins[k], x])
    cols = [(c[0] / c[1], c[1]) for c in cols]
    if not cols: return None
    full = max(n for _, n in cols)
    bars = [x for x, n in cols if n >= full / 2]
    if len(bars) < MIN_BARS: return None
    gaps = [b - a for a, b in zip(bars, bars[1:])]
    pitch = (bars[-1] - bars[0]) / (len(bars) - 1)
    if pitch <= 0 or any(abs(g - pitch) > EVEN * pitch for g in gaps): return None
    step, length = bars[-1] - bars[0] + pitch, hi[ax] - lo[ax]
    if step < COVER * length or step > length: return None
    return {"axis": "xz"[ax // 2], "step": round(bars[-1] - bars[0] + pitch, 3), "pitch": round(pitch, 3), "first": round(bars[0], 3), "last": round(bars[-1], 3)}

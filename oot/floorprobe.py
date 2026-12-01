"""The REAL floor of a dungeon room, read from the room's own model (MAKER 40; files only): a vertical probe against the flat, up-facing triangles of the `Land_<Dungeon>_Room_*` models the layout places.
The game's collision is baked (Havok) and unread; the visible room shell is the same geometry the viewer draws, and every walkable floor of these rooms is a flat up-facing face, so a point's FLOOR LEVELS are the heights
of the flat faces under it. (Used because a floor guessed from props (candle sticks, pots) was wrong by up to 3.5 m in the Forest Temple's main room: Trigger Boxes placed there never fired.)

    fp = FloorProbe(game, "ForestTemple", "ForestTemple", ("Land_ForestTemple_Room_A_02", "Land_ForestTemple_Room_A_01"), model_folder="Land_ForestTemple_Room_A")
    fp.levels(x, z)          -> [y, ...] flat floor heights under (x, z), highest first
    fp.flat(x, z, r, y)      -> True when every sample of the disc of radius r round (x, z) has a flat face at y (+-0.06)
"""
import numpy as np

from . import bfres
from .build import Layout


class FloorProbe:
    def __init__(self, game, area, set_name, actors, model_folder, y_range=(90.0, 112.0)):
        lay = Layout(game, area, set_name)
        tris = []
        for w, a in lay.actors():
            n = str(a["Gyaml"])
            if n not in actors: continue
            raw, _ = game.read(f"Model/{model_folder}.{n}.bfres.zs")
            t = np.array(a["Translate"], float)
            for s in bfres.read(raw):
                P = np.array(s["positions"], float) + t
                T = P[np.array(s["indices"], int).reshape(-1, 3)]
                nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
                ln = np.linalg.norm(nrm, axis=1)
                ln[ln == 0] = 1.0
                m = (nrm[:, 1] / ln > 0.98) & (T[:, :, 1].min(axis=1) > y_range[0]) & (T[:, :, 1].max(axis=1) < y_range[1])
                tris.append(T[m])
        self.tris = np.concatenate(tris) if tris else np.zeros((0, 3, 3))
        T = self.tris
        self.A = T[:, 0][:, [0, 2]]
        self.v0 = T[:, 2][:, [0, 2]] - self.A
        self.v1 = T[:, 1][:, [0, 2]] - self.A
        self.d00, self.d01, self.d11 = (self.v0 * self.v0).sum(1), (self.v0 * self.v1).sum(1), (self.v1 * self.v1).sum(1)
        self.den = self.d00 * self.d11 - self.d01 * self.d01
        self.ok = np.abs(self.den) > 1e-9
        self.y = T[:, :, 1].mean(axis=1) if len(T) else np.zeros(0)

    def levels(self, x, z):
        v2 = np.array([x, z]) - self.A
        d20, d21 = (v2 * self.v0).sum(1), (v2 * self.v1).sum(1)
        den = np.where(self.ok, self.den, 1.0)
        u = np.where(self.ok, (self.d11 * d20 - self.d01 * d21) / den, -1.0)
        v = np.where(self.ok, (self.d00 * d21 - self.d01 * d20) / den, -1.0)
        inside = self.ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        return sorted({round(float(h), 2) for h in self.y[inside]}, reverse=True)

    def has(self, x, z, y, tol=0.06):
        """a flat face at y under (x, z); a point exactly on a seam between two faces is tried again 3 cm either way"""
        for dx, dz in ((0, 0), (0.03, 0), (-0.03, 0), (0, 0.03), (0, -0.03)):
            if any(abs(h - y) <= tol for h in self.levels(x + dx, z + dz)): return True
        return False

    def flat(self, x, z, r, y, step=0.5, tol=0.06):
        n = int(r / step)
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                if (i * step) ** 2 + (j * step) ** 2 <= r * r + 1e-9 and not self.has(x + i * step, z + j * step, y, tol): return False
        return True

    def box_flat(self, x0, x1, z0, z1, y, step=0.5, tol=0.06):
        """every sample of the rectangle has a flat face at y; returns the samples that do not"""
        bad = []
        xs = np.arange(x0, x1 + 1e-9, step)
        zs = np.arange(z0, z1 + 1e-9, step)
        for x in xs:
            for z in zs:
                if not self.has(float(x), float(z), y, tol): bad.append((round(float(x), 1), round(float(z), 1)))
        return bad

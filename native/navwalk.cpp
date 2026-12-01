// The floor cut of the enemies' walk map (oot/navbake.py walkable() loads it as oot/navwalk.dll; native/build_navwalk.sh builds it).
//
// nw_walk: each floor triangle (a convex polygon to begin with) has its own list of the built pieces' triangles that may be over it
// (cut_at / cut_by) and of the earlier floor triangles that may lie on it (on_at / on_by), both worked out in numpy (oot/navbake.py
// Blockers, _Grid). It goes down the first list and then the second, each triangle cutting away the part of the polygons under it where
// its height over them (at the middle of the shared part) is in that list's range; what is left is fanned into triangles.
// The same rules and the same arithmetic as oot/navbake.py's Python _cut_away, _halve, _height_at and _signed_area_xz (kept as the
// reference this is checked against: tests/test_navmesh.py), so the two give the same triangles to the bit, in the same order.
// Build with -ffp-contract=off (no fused multiply-adds: the sums come out as Python's do). Plain C ABI, float64, threads over the floor
// triangles.
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <thread>
#include <vector>

namespace {
struct P3 { double x, y, z; };
using Poly = std::vector<P3>;

double area_xz(const P3* p, size_t n) {      // (_signed_area_xz: a sum from 0, one corner after another, then / 2)
    double s = 0.0;
    for (size_t k = 0; k < n; ++k) {
        const P3& a = p[k];
        const P3& b = p[k + 1 < n ? k + 1 : 0];
        s += a.x * b.z - b.x * a.z;
    }
    return s / 2;
}
double area_xz(const Poly& p) { return area_xz(p.data(), p.size()); }

struct Params { double cover, headroom, min_area; };

// _halve: the polygon split by the line a -> c seen from above; a part with fewer than 3 corners or no more than min_area is empty
void halve(const Poly& p, const P3& a, const P3& c, double min_area, Poly& L, Poly& R, bool& l_ok, bool& r_ok, std::vector<double>& s) {
    double ax = a.x, az = a.z, dx = c.x - ax, dz = c.z - az;
    size_t n = p.size();
    s.resize(n);
    for (size_t k = 0; k < n; ++k) s[k] = dx * (p[k].z - az) - dz * (p[k].x - ax);
    L.clear(); R.clear();
    for (size_t k = 0; k < n; ++k) {
        size_t k1 = k + 1 < n ? k + 1 : 0;
        const P3& q = p[k];
        double sq = s[k], sr = s[k1];
        if (sq >= -1e-9) L.push_back(q);
        if (sq <= 1e-9) R.push_back(q);
        if ((sq > 1e-9 && sr < -1e-9) || (sq < -1e-9 && sr > 1e-9)) {
            const P3& r = p[k1];
            double f = sq / (sq - sr);
            P3 x{q.x + (r.x - q.x) * f, q.y + (r.y - q.y) * f, q.z + (r.z - q.z) * f};
            L.push_back(x);
            R.push_back(x);
        }
    }
    l_ok = L.size() >= 3 && std::fabs(area_xz(L)) > min_area;
    r_ok = R.size() >= 3 && std::fabs(area_xz(R)) > min_area;
}

// _height_at: the height of triangle abc over (x, z), false when (x, z) is not under it
bool height_at(const P3& a, const P3& b, const P3& c, double x, double z, double& y) {
    double d = (b.z - c.z) * (a.x - c.x) + (c.x - b.x) * (a.z - c.z);
    if (std::fabs(d) < 1e-12) return false;
    double u = ((b.z - c.z) * (x - c.x) + (c.x - b.x) * (z - c.z)) / d;
    double v = ((c.z - a.z) * (x - c.x) + (a.x - c.x) * (z - c.z)) / d;
    double w = 1 - u - v;
    if (std::min(std::min(u, v), w) < -1e-6) return false;
    y = u * a.y + v * b.y + w * c.y;
    return true;
}

struct Scratch { Poly rest, L, R; std::vector<double> s; std::vector<Poly> pieces, out; };

// _cut_away: the polygons with the part under (or on) triangle t taken out where its height over them is in range (same: -cover..cover,
// else cover..headroom, both as Python's comparisons)
void cut_away(std::vector<Poly>& polys, const double* t, bool same, const Params& P, Scratch& S) {
    P3 b[3] = {{t[0], t[1], t[2]}, {t[3], t[4], t[5]}, {t[6], t[7], t[8]}};
    P3 bb[3] = {b[0], b[1], b[2]};
    double a = area_xz(b, 3);
    if (!(a >= 0)) std::swap(bb[1], bb[2]);
    double e[3];
    for (int j = 0; j < 3; ++j) { const P3& p = b[j]; const P3& q = b[j ? j - 1 : 2]; e[j] = std::hypot(p.x - q.x, p.z - q.z); }
    double a2 = std::fabs(2 * a), emin = std::min({e[0], e[1], e[2]}), emax = std::max({e[0], e[1], e[2]});
    double g = (a2 > 0 && emin > 0) ? 1e-9 * emax * (e[0] + e[1] + e[2]) / (emin * a2) + 1e-7 : INFINITY;
    double x0 = std::min({b[0].x, b[1].x, b[2].x}) - g, x1 = std::max({b[0].x, b[1].x, b[2].x}) + g;
    double z0 = std::min({b[0].z, b[1].z, b[2].z}) - g, z1 = std::max({b[0].z, b[1].z, b[2].z}) + g;
    S.out.clear();
    for (Poly& p : polys) {
        double px0 = INFINITY, px1 = -INFINITY, pz0 = INFINITY, pz1 = -INFINITY;
        for (const P3& v : p) { px0 = std::min(px0, v.x); px1 = std::max(px1, v.x); pz0 = std::min(pz0, v.z); pz1 = std::max(pz1, v.z); }
        if (px1 < x0 || px0 > x1 || pz1 < z0 || pz0 > z1) { S.out.push_back(std::move(p)); continue; }
        S.rest = p;
        S.pieces.clear();
        bool has_rest = true;
        for (int j = 0; j < 3; ++j) {
            bool l_ok, r_ok;
            halve(S.rest, bb[j], bb[(j + 1) % 3], P.min_area, S.L, S.R, l_ok, r_ok, S.s);
            if (r_ok) S.pieces.push_back(S.R);
            if (!l_ok) { has_rest = false; break; }
            std::swap(S.rest, S.L);
        }
        if (!has_rest || std::fabs(area_xz(S.rest)) <= P.min_area) { S.out.push_back(std::move(p)); continue; }
        double mx = 0.0, my = 0.0, mz = 0.0;
        for (const P3& v : S.rest) mx += v.x;
        for (const P3& v : S.rest) my += v.y;
        for (const P3& v : S.rest) mz += v.z;
        double k = (double)S.rest.size();
        mx /= k; my /= k; mz /= k;
        double y;
        bool cut = false;
        if (height_at(b[0], b[1], b[2], mx, mz, y)) {
            double dy = y - my;
            cut = same ? (-P.cover <= dy && dy <= P.cover) : (P.cover < dy && dy < P.headroom);
        }
        if (cut) { for (Poly& q : S.pieces) if (std::fabs(area_xz(q)) > P.min_area) S.out.push_back(std::move(q)); }
        else S.out.push_back(std::move(p));
    }
    std::swap(polys, S.out);
}

struct Result { std::vector<double> tris; };

void walk_one(int64_t i, const double* cand, const double* blk, const int64_t* cut_at, const int64_t* cut_by, const int64_t* on_at,
              const int64_t* on_by, const Params& P, Scratch& S, std::vector<double>& out) {
    const double* t = cand + 9 * i;
    std::vector<Poly> polys(1, Poly{{t[0], t[1], t[2]}, {t[3], t[4], t[5]}, {t[6], t[7], t[8]}});
    for (int64_t j = cut_at[i]; j < cut_at[i + 1] && !polys.empty(); ++j) cut_away(polys, blk + 9 * cut_by[j], false, P, S);
    for (int64_t j = on_at[i]; j < on_at[i + 1] && !polys.empty(); ++j) cut_away(polys, cand + 9 * on_by[j], true, P, S);
    for (const Poly& p : polys)
        for (size_t j = 1; j + 1 < p.size(); ++j) {
            P3 tri[3] = {p[0], p[j], p[j + 1]};
            if (std::fabs(area_xz(tri, 3)) > P.min_area)
                for (const P3& v : tri) { out.push_back(v.x); out.push_back(v.y); out.push_back(v.z); }
        }
}
}  // namespace

extern "C" {
// -> a handle: nw_count, nw_fetch, nw_free. cand (nc, 3, 3), blk (nb, 3, 3); cut_at, on_at (nc + 1) runs into cut_by (into blk) and
// on_by (into cand). threads 0: every core.
__declspec(dllexport) void* nw_walk(const double* cand, int64_t nc, const double* blk, const int64_t* cut_at, const int64_t* cut_by,
                                    const int64_t* on_at, const int64_t* on_by, double cover, double headroom, double min_area, int threads) {
    Params P{cover, headroom, min_area};
    const int64_t BLOCK = 64;
    int64_t nblocks = (nc + BLOCK - 1) / BLOCK;
    std::vector<std::vector<double>> parts(nblocks);
    std::atomic<int64_t> next{0};
    auto work = [&]() {
        Scratch S;
        for (int64_t blk_i; (blk_i = next.fetch_add(1)) < nblocks;) {
            std::vector<double>& out = parts[blk_i];
            for (int64_t i = blk_i * BLOCK, e = std::min(nc, (blk_i + 1) * BLOCK); i < e; ++i)
                walk_one(i, cand, blk, cut_at, cut_by, on_at, on_by, P, S, out);
        }
    };
    int n = threads > 0 ? threads : (int)std::max(1u, std::thread::hardware_concurrency());
    n = (int)std::min<int64_t>(n, std::max<int64_t>(nblocks, 1));
    std::vector<std::thread> pool;
    for (int k = 1; k < n; ++k) pool.emplace_back(work);
    work();
    for (std::thread& th : pool) th.join();
    Result* r = new Result;
    size_t total = 0;
    for (auto& p : parts) total += p.size();
    r->tris.reserve(total);
    for (auto& p : parts) r->tris.insert(r->tris.end(), p.begin(), p.end());
    return r;
}

__declspec(dllexport) int64_t nw_count(void* h) { return (int64_t)(((Result*)h)->tris.size() / 9); }

__declspec(dllexport) void nw_fetch(void* h, double* out) {
    const std::vector<double>& t = ((Result*)h)->tris;
    if (!t.empty()) std::memcpy(out, t.data(), t.size() * sizeof(double));
}

__declspec(dllexport) void nw_free(void* h) { delete (Result*)h; }
}

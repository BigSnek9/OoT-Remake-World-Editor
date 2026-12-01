// The walk map's clusters, as the game's own generator makes them (hkaiSimpleClusterGenerator::generateClusters 0x1f4ac20, called from
// hkaiHierarchyUtils::clusterNavMesh 0x1f458e0; tasks/walkmap/clusters.md has every rule and its address). oot/navgen.py clusters() loads it
// from oot/navgen.dll (native/build_navgen.sh): the regions, each face's graph distances (a Dijkstra of at most 128 faces), the seeds (the
// program's own random generator, seed 0x19D), the k-means rounds. What comes after (lone faces, single-face clusters joining a neighbour,
// the links) is in oot/navgen.py. All in float32 as the program's is (built without fused multiply-adds).
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <utility>
#include <vector>

namespace {
typedef float f32;
struct V3 { f32 x, y, z; };
inline V3 sub(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline f32 len3(V3 v) { f32 s = v.x * v.x + v.y * v.y; s = s + v.z * v.z; return std::sqrt(s); }
const f32 BIG = 1e6f;

struct Mesh {
    int64_t nf; const int64_t *fs, *fn, *ea, *eb, *eopp, *eface, *eflag; const f32* V;
    std::vector<V3> pos, nrm;
    V3 v(int64_t i) const { return {V[3 * i], V[3 * i + 1], V[3 * i + 2]}; }
    bool trav(int64_t f, int64_t e) const {
        if (eopp[e] == -1) return false;
        if ((eflag[e] & 0x20) || (eflag[eopp[e]] & 0x20)) return false;
        if (eface[e] == f) return false;
        return true;
    }
    // (0x1f4e53c..0x1f4e798: the cost round the shared edge; user edges: none in a generated map)
    f32 cost(int64_t cur, int64_t nb, int64_t e) const {
        V3 c1 = pos[nb], c0 = pos[cur], A = v(ea[e]), B = v(eb[e]);
        V3 d = sub(c1, c0), n = nrm[cur];
        V3 P{d.z * n.y - d.y * n.z, d.x * n.z - d.z * n.x, d.y * n.x - d.x * n.y};
        f32 dt = (c0.x * P.x + c0.y * P.y) + c0.z * P.z;
        auto side = [&](V3 X) { return (P.x * X.x + P.y * X.y) + (P.z * X.z - dt); };
        f32 sA = side(A), sB = side(B);
        if (sA > 0 || sB < 0) { V3 p = sA > 0 ? A : B; return len3(sub(c0, p)) + len3(sub(p, c1)); }
        return len3(d);
    }
};

// a row of the distance table: (face, distance) sorted by face (0x1f44480, insert 0x1f44640)
struct Row {
    std::vector<std::pair<int64_t, f32>> a;
    f32 get(int64_t f) const {
        auto it = std::lower_bound(a.begin(), a.end(), f, [](const std::pair<int64_t, f32>& x, int64_t k) { return x.first < k; });
        return (it != a.end() && it->first == f) ? it->second : BIG;
    }
    void set(int64_t f, f32 g) {
        auto it = std::lower_bound(a.begin(), a.end(), f, [](const std::pair<int64_t, f32>& x, int64_t k) { return x.first < k; });
        if (it != a.end() && it->first == f) it->second = g; else a.insert(it, {f, g});
    }
};

struct HE { int64_t key; f32 g; };

// (nearestNeighbors 0x1f4d000)
void dijkstra(const Mesh& M, int64_t start, Row& T, int cap) {
    std::vector<std::pair<int64_t, int>> state;      // (face, state bits) of the faces seen: few, a linear search
    auto st_find = [&](int64_t f) -> int { for (size_t i = 0; i < state.size(); i++) if (state[i].first == f) return (int)i; return -1; };
    state.push_back({start, 5});
    int count = 1;
    std::vector<HE> heap{{start, 0.0f}};
    auto up = [&](size_t i, int64_t key, f32 g) {
        while (i > 0) {
            size_t p = (i - 1) >> 1;
            if (heap[p].g <= g) break;
            heap[i] = heap[p];
            i = p;
        }
        heap[i] = {key, g};
    };
    for (;;) {
        if (count >= cap) break;
        int64_t cur = heap[0].key;
        HE last = heap.back(); heap.pop_back();
        if (!heap.empty()) {
            heap[0] = last;
            size_t n = heap.size(), i = 0, c = 1;
            if (2 < n && heap[1].g > heap[2].g) c = 2;
            while (c < n) {
                if (heap[c].g >= heap[i].g) break;
                std::swap(heap[i], heap[c]);
                i = c;
                size_t l = 2 * c + 1, r = 2 * c + 2;
                c = (r < n && heap[l].g > heap[r].g) ? l + 1 : l;
            }
        }
        f32 g0 = T.get(cur);
        bool stop = false;
        for (int64_t e = M.fs[cur]; e < M.fs[cur] + M.fn[cur]; e++) {
            if (count >= cap) { stop = true; break; }
            if (M.eopp[e] == -1) continue;
            int64_t nb = M.eface[e];
            int si = st_find(nb);
            if (si < 0) { state.push_back({nb, 0}); si = (int)state.size() - 1; count++; }
            if (!M.trav(cur, e)) continue;
            f32 g = g0 + M.cost(cur, nb, e);
            int st = state[si].second;
            if ((st & 3) && !(g < T.get(nb))) continue;
            T.set(nb, g);
            state[si].second = (st & ~3) | 1;
            if (st & 1) {
                size_t j = 0;
                while (j < heap.size() && heap[j].key != nb) j++;
                up(j, nb, g);
            } else {
                if ((int)heap.size() >= cap) { stop = true; break; }
                heap.push_back({0, 0});
                up(heap.size() - 1, nb, g);
            }
        }
        int ci = st_find(cur);
        state[ci].second = (state[ci].second & ~3) | 2;
        if (stop || heap.empty() || (int)heap.size() >= cap) break;
    }
}

inline uint32_t bswap(uint32_t x) { return (x >> 24) | ((x >> 8) & 0xFF00) | ((x << 8) & 0xFF0000) | (x << 24); }
struct Rng {
    uint32_t cur;
    uint32_t next() { cur = cur * 1664525u + 1013904223u; return cur; }
    uint32_t range(uint32_t lo, uint32_t hi) {      // (0x16cf480)
        uint32_t span = hi - lo;
        for (;;) {
            uint32_t r = bswap(next());
            uint32_t q = (r / span) * span;
            if (q > (uint32_t)(0u - span)) continue;
            return r - q + lo;
        }
    }
};

struct Result { std::vector<int64_t> f2n, reps; };
}  // namespace

extern "C" {
// the clusters of a map: faces (fs, fn), edges (a, b, opposite edge, opposite face, flags), points float32 (nv, 3); per, seed, cap as the
// program's (20, 0x19D, 128). Fetch with ng_cl_fetch (f2n (nf,), reps), free with ng_cl_free
__declspec(dllexport) void* ng_clusters(int64_t nf, const int64_t* fs, const int64_t* fn, const int64_t* ea, const int64_t* eb, const int64_t* eopp,
                                        const int64_t* eface, const int64_t* eflag, const f32* V, int64_t per, uint32_t seed, int cap) {
    Mesh M{nf, fs, fn, ea, eb, eopp, eface, eflag, V, {}, {}};
    M.pos.resize(nf); M.nrm.resize(nf);
    for (int64_t f = 0; f < nf; f++) {
        // (0x1e43ce0) the vertex mean, float32, times float32(1 / n)
        V3 acc{0, 0, 0};
        for (int64_t i = 0; i < fn[f]; i++) { V3 p = M.v(ea[fs[f] + i]); acc = {acc.x + p.x, acc.y + p.y, acc.z + p.z}; }
        f32 inv = 1.0f / (f32)fn[f];
        M.pos[f] = {acc.x * inv, acc.y * inv, acc.z * inv};
        // (0x1e43920) the fan cross sum, normalised
        V3 v0 = M.v(ea[fs[f]]), s{0, 0, 0};
        for (int64_t i = 0; i < fn[f]; i++) {
            V3 a = sub(M.v(ea[fs[f] + i]), v0), b = sub(M.v(eb[fs[f] + i]), v0);
            V3 c{a.y * b.z - b.y * a.z, a.z * b.x - b.z * a.x, a.x * b.y - b.x * a.y};
            s = {s.x + c.x, s.y + c.y, s.z + c.z};
        }
        f32 l2 = s.x * s.x + s.y * s.y; l2 = l2 + s.z * s.z;
        if (l2 <= 0) M.nrm[f] = {0, 0, 0};
        else { f32 iv = 1.0f / std::sqrt(l2); M.nrm[f] = {s.x * iv, s.y * iv, s.z * iv}; }
    }
    // regions (0x1f4c520): union-find, the smaller root stays root; ordered by smallest face, faces ascending
    std::vector<int64_t> par(nf, -1);
    auto find = [&](int64_t x) { while (par[x] >= 0) x = par[x]; return x; };
    for (int64_t f = 0; f < nf; f++)
        for (int64_t e = fs[f]; e < fs[f] + fn[f]; e++) {
            if (eflag[e] & 0x40) continue;
            if (!M.trav(f, e)) continue;
            int64_t a = find(f), b = find(eface[e]);
            if (a != b) { int64_t lo = std::min(a, b), hi = std::max(a, b); par[lo] += par[hi]; par[hi] = lo; }
        }
    std::vector<int64_t> rid(nf, -1), root_of(nf, -1);
    std::vector<std::vector<int64_t>> regs;
    for (int64_t f = 0; f < nf; f++) {
        int64_t r = find(f);
        if (root_of[r] < 0) { root_of[r] = (int64_t)regs.size(); regs.emplace_back(); }
        regs[root_of[r]].push_back(f);
    }
    auto* R = new Result;
    R->f2n.assign(nf, -1);
    Rng rng{seed};
    std::vector<Row> table(nf);
    for (auto& F : regs) {
        int64_t n = (int64_t)F.size();
        for (int64_t f : F) { table[f].a.clear(); table[f].set(f, 0.0f); }
        for (int64_t f : F) dijkstra(M, f, table[f], cap);
        int64_t k = (n - 1) / per + 1;
        std::vector<int64_t> a(F);
        for (int64_t i = 0; i + 1 < n; i++) { int64_t j = rng.range((uint32_t)i, (uint32_t)n); std::swap(a[i], a[j]); }
        std::vector<int64_t> seeds(a.begin(), a.begin() + k), assign(n);
        for (int it = 0;;) {
            std::vector<std::pair<int64_t, int64_t>> ss;
            for (int64_t i = 0; i < k; i++) ss.push_back({seeds[i], i});
            std::sort(ss.begin(), ss.end());
            for (int64_t x = 0; x < n; x++) {
                int64_t f = F[x];
                auto it2 = std::lower_bound(ss.begin(), ss.end(), std::make_pair(f, (int64_t)-1));
                if (it2 != ss.end() && it2->first == f) { assign[x] = it2->second; continue; }      // (a seed: its own, first in index order)
                f32 best = BIG; int64_t c = -1;
                const auto& L = table[f].a;
                size_t i = 0, j = 0;
                while (i < L.size() && j < ss.size()) {
                    if (L[i].first == ss[j].first) { if (L[i].second < best) { best = L[i].second; c = ss[j].second; } i++; j++; }
                    else if (L[i].first < ss[j].first) i++;
                    else j++;
                }
                if (c == -1)
                    for (int64_t ci = 0; ci < k; ci++) {
                        f32 d = len3(sub(M.pos[seeds[ci]], M.pos[f]));
                        table[seeds[ci]].set(f, d);
                        if (d < best) { best = d; c = ci; }
                    }
                assign[x] = c;
            }
            // updateRep (0x1f4f780)
            std::vector<V3> sums(k, V3{0, 0, 0});
            std::vector<int64_t> cnt(k, 0);
            for (int64_t x = 0; x < n; x++) { V3 p = M.pos[F[x]]; V3& s = sums[assign[x]]; s = {s.x + p.x, s.y + p.y, s.z + p.z}; cnt[assign[x]]++; }
            std::vector<V3> mean(k);
            for (int64_t c = 0; c < k; c++) {
                if (cnt[c]) { f32 iv = 1.0f / (f32)cnt[c]; mean[c] = {sums[c].x * iv, sums[c].y * iv, sums[c].z * iv}; }
                else mean[c] = sums[c];
            }
            std::vector<f32> bestd(k, 3.40282e38f);
            std::vector<int64_t> old(seeds);
            for (int64_t x = 0; x < n; x++) {
                int64_t c = assign[x];
                if (c == -1) continue;
                f32 d = len3(sub(mean[c], M.pos[F[x]]));
                if (d < bestd[c]) { bestd[c] = d; seeds[c] = F[x]; }
            }
            if (seeds == old) break;
            it++;
            if (it >= 10) break;
        }
        int64_t off = (int64_t)R->reps.size();
        for (int64_t x = 0; x < n; x++) R->f2n[F[x]] = assign[x] + off;
        for (int64_t s : seeds) R->reps.push_back(s);
        for (int64_t f : F) { table[f].a.clear(); table[f].a.shrink_to_fit(); }
    }
    return R;
}

__declspec(dllexport) int64_t ng_cl_count(void* h) { return (int64_t)((Result*)h)->reps.size(); }
__declspec(dllexport) void ng_cl_fetch(void* h, int64_t* f2n, int64_t* reps) {
    Result* R = (Result*)h;
    std::memcpy(f2n, R->f2n.data(), R->f2n.size() * sizeof(int64_t));
    std::memcpy(reps, R->reps.data(), R->reps.size() * sizeof(int64_t));
}
__declspec(dllexport) void ng_cl_free(void* h) { delete (Result*)h; }
}

// The walk map generator's cutting (oot/navgen.py loads it as oot/navgen.dll; native/build_navgen.sh builds it).
//
// ng_subtract: each convex piece has its own list of cutters (its unit's run of cutter rows, those whose box meets the piece's) (convex regions, each up to MM half-planes a x + b z <= c); a piece goes
// down its list one cutter after another: a cutter whose box misses the piece's is skipped; one that leaves the piece all outside one of
// its half-planes misses it; one the piece lies all inside takes it (or, with an inside label, gives it that label and the piece is
// done); otherwise the piece is split: the part outside each half-plane in turn (inside the ones before) goes on down the list from the
// next cutter, and the part inside is dropped (or labelled and done). The same rules and the same arithmetic as oot/navgen.py's numpy
// _rounds, _classify, _subtract and _clip (tolerances EPS on the line's own scale, pieces under TINY quanta squared dropped), so the two
// give the same pieces; only the order they come out in differs (here: piece by piece, in input order).
// Plain C ABI, float64 corners in quanta, threads over the pieces; no allocation in the inner loop beyond each piece's own parts.
#include <algorithm>
#include <array>
#include <atomic>
#include <climits>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <thread>
#include <vector>

namespace {
struct Pt { double x, z; };

struct Poly {
    std::vector<Pt> p;
    std::vector<int64_t> e;
    int64_t pos = 0;
    double box[4];
    uint8_t label = 0;
    void make_box() {
        box[0] = box[2] = INFINITY; box[1] = box[3] = -INFINITY;
        for (const Pt& q : p) {
            box[0] = std::min(box[0], q.x); box[1] = std::max(box[1], q.x);
            box[2] = std::min(box[2], q.z); box[3] = std::max(box[3], q.z);
        }
    }
};

double area(const std::vector<Pt>& p) {
    double s = 0;
    size_t n = p.size();
    for (size_t i = 0; i < n; i++) {
        const Pt& a = p[i]; const Pt& b = p[i + 1 < n ? i + 1 : 0];
        s += a.x * b.z - b.x * a.z;
    }
    return 0.5 * s;
}

// the polygon cut to a x + b z <= c (line id lid); sides: as navgen.py _clip
void clip(const std::vector<Pt>& P, const std::vector<int64_t>& E, double a, double b, double c, int64_t lid,
          std::vector<Pt>& out, std::vector<int64_t>& eo, std::vector<double>& v) {
    size_t n = P.size();
    out.clear(); eo.clear();
    v.resize(n);
    for (size_t i = 0; i < n; i++) v[i] = a * P[i].x + b * P[i].z - c;
    for (size_t i = 0; i < n; i++) {
        size_t j = i + 1 < n ? i + 1 : 0;
        double vi = v[i], vj = v[j];
        if (vi <= 0.0) {
            out.push_back(P[i]);
            eo.push_back((vj <= 0.0 || vi < 0.0) ? E[i] : lid);
        }
        if ((vi < 0.0 && vj > 0.0) || (vi > 0.0 && vj < 0.0)) {
            double t = vi / (vi - vj);
            out.push_back({P[i].x + (P[j].x - P[i].x) * t, P[i].z + (P[j].z - P[i].z) * t});
            eo.push_back(vi < 0.0 ? lid : E[i]);
        }
    }
}

struct Job {
    const double* P; const int64_t* C; const int64_t* E; int64_t k; const uint8_t* labels;
    const int64_t* unit; const int64_t* starts; const int64_t* counts;
    int inside; double eps, tiny; int64_t kmax;
};

// cutters given as half-planes (stage 1): row r has Mc[r] half-planes Hs[r] (a, b, c: a x + b z <= c inside), line ids Hid[r], box[r]
struct Explicit {
    const double* Hs; const int64_t* Hid; const int64_t* Mc; const double* bx; int64_t mm;
    void box(int64_t r, double* b) const { for (int i = 0; i < 4; i++) b[i] = bx[r * 4 + i]; }
    int64_t count(int64_t r) const { return Mc[r]; }
    void planes(int64_t r, double (*H)[3], int64_t* id) const {
        for (int64_t j = 0; j < Mc[r]; j++) {
            for (int i = 0; i < 3; i++) H[j][i] = Hs[(r * mm + j) * 3 + i];
            id[j] = Hid[r * mm + j];
        }
    }
};

// erosion's cuts given as what they are (oot/navgen.py erosion_cuts), not as half-planes (HOW IT STAYS FAST: Dodongo's Cavern has 22 M
// cuts; written out as half-planes they took 7.5 GB). Row r of a piece's run is order[r] in the cuts: a segment cut (< ns) seg = (source,
// piece, lo, hi), the slice lo <= v.p <= hi, n.s <= n.p <= far of its border side; a corner cut cor = (corner, piece, W0, W1), the
// 12-gon round the corner, within the wedge W0..W1 unless both are 0. The half-planes are the whole numbers navgen.py _erosion_planes
// makes, the boxes navgen.py _erosion_boxes's; line ids base + 14 cut + j
struct Erosion {
    const int64_t* order; const int64_t* seg; const int64_t* cor; int64_t ns;
    const int64_t* v; const int64_t* nrm; const int64_t* nB; const int64_t* far; const int64_t* lo0; const int64_t* A0; const int64_t* dd;
    const int64_t* cc; const int64_t* cpt; int64_t base;
    int64_t ga[12], gb[12], gx[12], gz[12], gxlo, gxhi, gzlo, gzhi;
    void setup(const int64_t* G) {
        gxlo = gzlo = INT64_MAX; gxhi = gzhi = INT64_MIN;
        for (int i = 0; i < 12; i++) {
            int j = (i + 1) % 12;
            gx[i] = G[i * 2]; gz[i] = G[i * 2 + 1];
            ga[i] = G[j * 2 + 1] - G[i * 2 + 1]; gb[i] = G[i * 2] - G[j * 2];
            gxlo = std::min(gxlo, gx[i]); gxhi = std::max(gxhi, gx[i]); gzlo = std::min(gzlo, gz[i]); gzhi = std::max(gzhi, gz[i]);
        }
    }
    void box(int64_t r, double* b) const {
        const int64_t o = order[r];
        if (o < ns) {
            const int64_t* q = seg + o * 4;
            const int64_t k = q[0];
            const double dv = (double)(v[k * 2] * dd[k * 2] + v[k * 2 + 1] * dd[k * 2 + 1]);
            const double u0 = (double)(q[2] - lo0[k]) / dv, u1 = (double)(q[3] - lo0[k]) / dv;
            const double sx = (double)A0[k * 2], sz = (double)A0[k * 2 + 1], dx = (double)dd[k * 2], dz = (double)dd[k * 2 + 1];
            const double cx = (double)cc[k * 2], cz = (double)cc[k * 2 + 1];
            const double x0 = sx + u0 * dx, z0 = sz + u0 * dz, x1 = sx + u1 * dx, z1 = sz + u1 * dz;
            const double x2 = x1 + cx, z2 = z1 + cz, x3 = x0 + cx, z3 = z0 + cz;
            b[0] = std::min(std::min(x0, x1), std::min(x2, x3)); b[1] = std::max(std::max(x0, x1), std::max(x2, x3));
            b[2] = std::min(std::min(z0, z1), std::min(z2, z3)); b[3] = std::max(std::max(z0, z1), std::max(z2, z3));
        } else {
            const int64_t* q = cor + (o - ns) * 6;
            const int64_t px = cpt[q[0] * 2], pz = cpt[q[0] * 2 + 1];
            b[0] = (double)(px + gxlo); b[1] = (double)(px + gxhi); b[2] = (double)(pz + gzlo); b[3] = (double)(pz + gzhi);
        }
    }
    int64_t count(int64_t r) const {
        const int64_t o = order[r];
        if (o < ns) return 4;
        const int64_t* q = cor + (o - ns) * 6;
        return (q[2] == 0 && q[3] == 0 && q[4] == 0 && q[5] == 0) ? 12 : 14;
    }
    void planes(int64_t r, double (*H)[3], int64_t* id) const {
        const int64_t o = order[r];
        const int64_t b0 = base + 14 * o;
        if (o < ns) {
            const int64_t* q = seg + o * 4;
            const int64_t k = q[0], vx = v[k * 2], vz = v[k * 2 + 1], nx = nrm[k * 2], nz = nrm[k * 2 + 1];
            const int64_t rows[4][3] = {{-vx, -vz, -q[2]}, {vx, vz, q[3]}, {-nx, -nz, -nB[k]}, {nx, nz, far[k]}};
            for (int j = 0; j < 4; j++) { for (int i = 0; i < 3; i++) H[j][i] = (double)rows[j][i]; id[j] = b0 + j; }
        } else {
            const int64_t* q = cor + (o - ns) * 6;
            const int64_t px = cpt[q[0] * 2], pz = cpt[q[0] * 2 + 1];
            for (int j = 0; j < 12; j++) {
                H[j][0] = (double)ga[j]; H[j][1] = (double)gb[j]; H[j][2] = (double)(ga[j] * (px + gx[j]) + gb[j] * (pz + gz[j]));
                id[j] = b0 + j;
            }
            if (!(q[2] == 0 && q[3] == 0 && q[4] == 0 && q[5] == 0)) {
                const int64_t w0x = q[2], w0z = q[3], w1x = q[4], w1z = q[5];
                H[12][0] = (double)w0z; H[12][1] = (double)(-w0x); H[12][2] = (double)(w0z * px - w0x * pz); id[12] = b0 + 12;
                H[13][0] = (double)(-w1z); H[13][1] = (double)w1x; H[13][2] = (double)(-(w1z * px - w1x * pz)); id[13] = b0 + 13;
            }
        }
    }
};

struct Done { std::vector<Pt> p; std::vector<int64_t> e; uint8_t label; };

struct Result {
    std::vector<std::vector<Done>> per;      // per input piece
    std::atomic<int> err{0};
};

template <class Cut>
void run_piece(const Job& J, const Cut& X, int64_t i, std::vector<Done>& out, std::atomic<int>& err) {
    std::vector<Poly> stack;
    Poly first;
    int64_t c = J.C[i];
    for (int64_t s = 0; s < c; s++) {
        first.p.push_back({J.P[(i * J.k + s) * 2], J.P[(i * J.k + s) * 2 + 1]});
        first.e.push_back(J.E[i * J.k + s]);
    }
    first.label = J.labels[i];
    first.make_box();
    double root[4] = {first.box[0], first.box[1], first.box[2], first.box[3]};
    if (J.inside >= 0 && first.label == J.inside) { out.push_back({first.p, first.e, first.label}); return; }
    stack.push_back(std::move(first));
    std::vector<Pt> cur, nxt, o1; std::vector<int64_t> ce, ne, e1; std::vector<double> v;
    double H[16][3]; int64_t hid[16]; double bx[4];
    const int64_t cnt = J.counts[J.unit[i]], f0 = J.starts[J.unit[i]];
    while (!stack.empty()) {
        Poly f = std::move(stack.back()); stack.pop_back();
        bool gone = false;
        while (f.pos < cnt) {
            int64_t r = f0 + f.pos;
            X.box(r, bx);
            // (the piece's own list: its unit's cutters whose box meets the first piece's (navgen.py _lists), then the part's own box)
            if (!(root[0] < bx[1] && root[1] > bx[0] && root[2] < bx[3] && root[3] > bx[2]) ||
                !(f.box[0] < bx[1] && f.box[1] > bx[0] && f.box[2] < bx[3] && f.box[3] > bx[2])) { f.pos++; continue; }
            int64_t M = X.count(r);
            if (M == 0) { f.pos++; continue; }
            X.planes(r, H, hid);
            // classify (navgen.py _classify)
            bool miss = false, swallow = true;
            for (int64_t j = 0; j < M; j++) {
                double a = H[j][0], b = H[j][1], cc = H[j][2];
                double tol = J.eps * std::hypot(a, b);
                bool out_all = true, in_all = true;
                for (const Pt& q : f.p) {
                    double vv = a * q.x + b * q.z - cc;
                    if (!(vv >= -tol)) out_all = false;
                    if (!(vv <= tol)) in_all = false;
                }
                if (out_all) { miss = true; break; }
                if (!in_all) swallow = false;
            }
            if (miss) { f.pos++; continue; }
            if (swallow) {
                if (J.inside >= 0) out.push_back({f.p, f.e, (uint8_t)J.inside});
                gone = true;
                break;
            }
            // split (navgen.py _subtract)
            cur = f.p; ce = f.e;
            for (int64_t j = 0; j < M; j++) {
                if (cur.size() <= 2) break;
                double a = H[j][0], b = H[j][1], cc = H[j][2];
                int64_t lid = hid[j];
                clip(cur, ce, -a, -b, -cc, lid, o1, e1, v);
                if ((int64_t)o1.size() > J.kmax) { err = 1; return; }
                if (o1.size() > 2 && area(o1) > J.tiny) {
                    Poly g; g.p = o1; g.e = e1; g.pos = f.pos + 1; g.label = f.label; g.make_box();
                    stack.push_back(std::move(g));
                }
                clip(cur, ce, a, b, cc, lid, nxt, ne, v);
                if ((int64_t)nxt.size() > J.kmax) { err = 1; return; }
                std::swap(cur, nxt); std::swap(ce, ne);
            }
            if (J.inside >= 0 && cur.size() > 2 && area(cur) > J.tiny) out.push_back({cur, ce, (uint8_t)J.inside});
            gone = true;
            break;
        }
        if (!gone) out.push_back({std::move(f.p), std::move(f.e), f.label});
    }
}
template <class Cut>
Result* run_all(const Job& J, const Cut& X, int64_t n, int threads) {
    Result* R = new Result();
    R->per.resize(n);
    std::atomic<int64_t> next{0};
    int nt = threads > 0 ? threads : (int)std::max(1u, std::thread::hardware_concurrency());
    auto work = [&]() {
        for (;;) {
            int64_t s = next.fetch_add(256);
            if (s >= n || R->err) break;
            int64_t e = std::min(n, s + 256);
            for (int64_t i = s; i < e; i++) run_piece(J, X, i, R->per[i], R->err);
        }
    };
    std::vector<std::thread> pool;
    for (int t = 1; t < nt; t++) pool.emplace_back(work);
    work();
    for (auto& t : pool) t.join();
    return R;
}
}  // namespace

extern "C" {

__declspec(dllexport) void* ng_subtract(const double* P, const int64_t* C, const int64_t* E, int64_t n, int64_t k, const uint8_t* labels,
                                        const int64_t* unit, const int64_t* starts, const int64_t* counts,
                                        const double* Hs, const int64_t* Hid, const int64_t* Mc, const double* box, int64_t mm,
                                        int inside, double eps, double tiny, int64_t kmax, int threads) {
    Job J{P, C, E, k, labels, unit, starts, counts, inside, eps, tiny, kmax};
    Explicit X{Hs, Hid, Mc, box, mm};
    return run_all(J, X, n, threads);
}

// erosion's cut: the same rules, the cutters given as erosion's cuts (struct Erosion above); G the 12-gon (12, 2); nothing labelled
__declspec(dllexport) void* ng_subtract_erosion(const double* P, const int64_t* C, const int64_t* E, int64_t n, int64_t k, const uint8_t* labels,
                                                const int64_t* unit, const int64_t* starts, const int64_t* counts, const int64_t* order,
                                                const int64_t* seg, int64_t ns, const int64_t* cor,
                                                const int64_t* v, const int64_t* nrm, const int64_t* nB, const int64_t* far,
                                                const int64_t* lo0, const int64_t* A0, const int64_t* dd, const int64_t* cc,
                                                const int64_t* cpt, const int64_t* G, int64_t base, double eps, double tiny, int64_t kmax,
                                                int threads) {
    Job J{P, C, E, k, labels, unit, starts, counts, -1, eps, tiny, kmax};
    Erosion X{order, seg, cor, ns, v, nrm, nB, far, lo0, A0, dd, cc, cpt, base};
    X.setup(G);
    return run_all(J, X, n, threads);
}

// sizes of the result: pieces, corners in all; returns the error flag (1: a piece over kmax corners)
__declspec(dllexport) int ng_sizes(void* h, int64_t* pieces, int64_t* corners) {
    Result* R = (Result*)h;
    int64_t np = 0, nc = 0;
    for (auto& v : R->per) { np += (int64_t)v.size(); for (auto& d : v) nc += (int64_t)d.p.size(); }
    *pieces = np; *corners = nc;
    return R->err;
}

// the pieces: corners (corners, 2), their sides' lines (corners,), corners per piece, the input piece each came from, its label
__declspec(dllexport) void ng_fetch(void* h, double* xz, int64_t* e, int64_t* cnt, int64_t* src, uint8_t* lab) {
    Result* R = (Result*)h;
    int64_t a = 0, b = 0;
    for (int64_t i = 0; i < (int64_t)R->per.size(); i++) {
        for (auto& d : R->per[i]) {
            for (size_t s = 0; s < d.p.size(); s++) { xz[a * 2] = d.p[s].x; xz[a * 2 + 1] = d.p[s].z; e[a] = d.e[s]; a++; }
            cnt[b] = (int64_t)d.p.size(); src[b] = i; lab[b] = d.label; b++;
        }
    }
}

__declspec(dllexport) void ng_free(void* h) { delete (Result*)h; }
}

// ---------------------------------------------------------------------------------------------------------------- erosion's floods
// ng_floods: the floods of oot/navgen.py erosion_cuts, from every source at once (THE RULES there; erosion.md section 1 "The flood").
// A node is (source, piece, ...): a segment node holds the slice's interval [lo, hi] along v, a corner node the wedge W0..W1 round the
// corner. A node goes on across each joined side of its piece that the rules let it cross, to the piece on the other side. The program
// keeps no visited set; reaching a node twice adds nothing to the union of cuts, so each source keeps one here (that is all it changes:
// the distinct nodes reached are the same, and the caller sorts and unions them as before).
namespace {
struct Side { int64_t ax, az, bx, bz, other; };

// a set of nodes of up to 6 numbers, cleared per source by a stamp (no clearing pass)
struct NodeSet {
    std::vector<std::array<int64_t, 6>> key; std::vector<uint32_t> stamp; uint32_t now = 1; size_t mask = 0, used = 0;
    void reset() { if (++now == 0) { std::fill(stamp.begin(), stamp.end(), 0u); now = 1; } used = 0; if (key.empty()) grow(1024); }
    void grow(size_t n) {
        std::vector<std::array<int64_t, 6>> ok; ok.reserve(used);
        for (size_t i = 0; i < key.size(); i++) if (stamp[i] == now) ok.push_back(key[i]);
        key.assign(n, {}); stamp.assign(n, 0u); mask = n - 1; used = 0;
        for (auto& k : ok) insert(k);
    }
    static uint64_t hash(const std::array<int64_t, 6>& k) {
        uint64_t h = 0x9e3779b97f4a7c15ull;
        for (int64_t v : k) { h ^= (uint64_t)v + 0x9e3779b97f4a7c15ull + (h << 6) + (h >> 2); h *= 0xff51afd7ed558ccdull; }
        return h ^ (h >> 29);
    }
    bool insert(const std::array<int64_t, 6>& k) {      // true if new
        if ((used + 1) * 2 > key.size()) grow(key.size() * 2);
        size_t i = hash(k) & mask;
        while (stamp[i] == now) { if (key[i] == k) return false; i = (i + 1) & mask; }
        stamp[i] = now; key[i] = k; used++;
        return true;
    }
};

inline int64_t cross2(int64_t ax, int64_t az, int64_t bx, int64_t bz) { return ax * bz - az * bx; }

struct Floods { std::vector<std::vector<std::array<int64_t, 6>>> seg, cor; };
}  // namespace

extern "C" {
// pieces: first/count into rows (each piece's joined sides), sides (rows used: A, B, the piece across); segment sources (ms): the
// piece, v, n, far, lo, hi; corner sources: initial nodes (mc, 6: corner, piece, W0, W1), the corners' points, maxsq
__declspec(dllexport) void* ng_floods(const int64_t* first, const int64_t* count, const int64_t* rows,
                                      const int64_t* A, const int64_t* B, const int64_t* other,
                                      int64_t ms, const int64_t* spiece, const int64_t* v, const int64_t* nrm, const int64_t* far,
                                      const int64_t* lo0, const int64_t* hi0,
                                      int64_t mc, const int64_t* cnodes, const int64_t* cpt, int64_t maxsq, int threads) {
    Floods* F = new Floods();
    int nt = threads > 0 ? threads : (int)std::max(1u, std::thread::hardware_concurrency());
    // corner sources: the initial nodes grouped by corner (they come sorted by fan walk, not by corner: group them)
    std::vector<int64_t> corder(mc);
    for (int64_t i = 0; i < mc; i++) corder[i] = i;
    std::stable_sort(corder.begin(), corder.end(), [&](int64_t a, int64_t b) { return cnodes[a * 6] < cnodes[b * 6]; });
    std::vector<int64_t> cstart;
    for (int64_t i = 0; i < mc; i++) if (i == 0 || cnodes[corder[i] * 6] != cnodes[corder[i - 1] * 6]) cstart.push_back(i);
    cstart.push_back(mc);
    const int64_t ncs = (int64_t)cstart.size() - 1;
    F->seg.resize(ms); F->cor.resize(ncs);      // (each source its own nodes, sorted: handed back in source order, sorted and unique)
    std::atomic<int64_t> next{0};
    auto work = [&](int t) {
        NodeSet seen;
        std::vector<std::array<int64_t, 6>> stack;
        for (;;) {
            int64_t s0 = next.fetch_add(64);
            if (s0 >= ms + ncs) break;
            int64_t s1 = std::min(ms + ncs, s0 + 64);
            for (int64_t s = s0; s < s1; s++) {
                seen.reset(); stack.clear();
                if (s < ms) {      // a segment source: node (k, piece, lo, hi)
                    const int64_t k = s, vx = v[k * 2], vz = v[k * 2 + 1], nx = nrm[k * 2], nz = nrm[k * 2 + 1], fr = far[k];
                    auto& oseg = F->seg[s];
                    std::array<int64_t, 6> n0{k, spiece[k], lo0[k], hi0[k], 0, 0};
                    seen.insert(n0); stack.push_back(n0);
                    while (!stack.empty()) {
                        auto nd = stack.back(); stack.pop_back();
                        oseg.push_back(nd);
                        const int64_t p = nd[1];
                        for (int64_t j = first[p], je = first[p] + count[p]; j < je; j++) {
                            const int64_t r = rows[j];
                            const int64_t Ax = A[r * 2], Az = A[r * 2 + 1], Bx = B[r * 2], Bz = B[r * 2 + 1];
                            const int64_t a_ = vx * Ax + vz * Az, b_ = vx * Bx + vz * Bz;
                            if (!(a_ > b_)) continue;
                            if (!(nx * Ax + nz * Az <= fr || nx * Bx + nz * Bz <= fr)) continue;
                            const int64_t l2 = std::max(b_, nd[2]), h2 = std::min(a_, nd[3]);
                            if (!(l2 < h2)) continue;
                            std::array<int64_t, 6> c{k, other[r], l2, h2, 0, 0};
                            if (seen.insert(c)) stack.push_back(c);
                        }
                    }
                    std::sort(oseg.begin(), oseg.end());
                } else {           // a corner source: nodes (corner, piece, W0, W1)
                    const int64_t g = s - ms;
                    const int64_t cid = cnodes[corder[cstart[g]] * 6];
                    auto& ocor = F->cor[g];
                    const int64_t Px = cpt[cid * 2], Pz = cpt[cid * 2 + 1];
                    for (int64_t i = cstart[g]; i < cstart[g + 1]; i++) {
                        const int64_t* q = cnodes + corder[i] * 6;
                        std::array<int64_t, 6> n0{q[0], q[1], q[2], q[3], q[4], q[5]};
                        if (seen.insert(n0)) stack.push_back(n0);
                    }
                    while (!stack.empty()) {
                        auto nd = stack.back(); stack.pop_back();
                        ocor.push_back(nd);
                        const int64_t p = nd[1], W0x = nd[2], W0z = nd[3], W1x = nd[4], W1z = nd[5];
                        for (int64_t j = first[p], je = first[p] + count[p]; j < je; j++) {
                            const int64_t r = rows[j];
                            const int64_t ox = A[r * 2] - Px, oz = A[r * 2 + 1] - Pz, nwx = B[r * 2] - Px, nwz = B[r * 2 + 1] - Pz;
                            if (!(cross2(ox, oz, nwx, nwz) > 0)) continue;
                            if (!(cross2(W0x, W0z, nwx, nwz) >= 0 && cross2(ox, oz, W1x, W1z) >= 0)) continue;
                            const int64_t Dx = ox - nwx, Dz = oz - nwz;
                            const int64_t nn = nwx * Dx + nwz * Dz;
                            bool within;
                            if (nn >= 0) within = nwx * nwx + nwz * nwz <= maxsq;
                            else {
                                const double cr = (double)cross2(nwx, nwz, ox, oz);
                                within = cr * cr <= (double)maxsq * (double)(Dx * Dx + Dz * Dz);
                            }
                            if (!within) continue;
                            int64_t X0x = W0x, X0z = W0z, X1x = W1x, X1z = W1z;
                            if (cross2(W0x, W0z, ox, oz) > 0) { X0x = ox; X0z = oz; }
                            if (cross2(nwx, nwz, W1x, W1z) > 0) { X1x = nwx; X1z = nwz; }
                            if (cross2(X0x, X0z, X1x, X1z) == 0 && X0x * X1x + X0z * X1z > 0) continue;
                            std::array<int64_t, 6> c{nd[0], other[r], X0x, X0z, X1x, X1z};
                            if (seen.insert(c)) stack.push_back(c);
                        }
                    }
                    std::sort(ocor.begin(), ocor.end());
                }
            }
        }
    };
    std::vector<std::thread> pool;
    for (int t = 1; t < nt; t++) pool.emplace_back(work, t);
    work(0);
    for (auto& t : pool) t.join();
    return F;
}

__declspec(dllexport) void ng_flood_sizes(void* h, int64_t* nseg, int64_t* ncor) {
    Floods* F = (Floods*)h;
    int64_t a = 0, b = 0;
    for (auto& v : F->seg) a += (int64_t)v.size();
    for (auto& v : F->cor) b += (int64_t)v.size();
    *nseg = a; *ncor = b;
}

// seg (nseg, 4): source, piece, lo, hi; cor (ncor, 6): corner, piece, W0, W1
__declspec(dllexport) void ng_flood_fetch(void* h, int64_t* seg, int64_t* cor) {
    Floods* F = (Floods*)h;
    int64_t a = 0, b = 0;
    for (auto& v : F->seg) for (auto& n : v) { for (int i = 0; i < 4; i++) seg[a * 4 + i] = n[i]; a++; }
    for (auto& v : F->cor) for (auto& n : v) { for (int i = 0; i < 6; i++) cor[b * 6 + i] = n[i]; b++; }
}

__declspec(dllexport) void ng_flood_free(void* h) { delete (Floods*)h; }
}

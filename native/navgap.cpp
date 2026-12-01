// The walk map generator's gap pass, finding the new faces (oot/navgen.py gap_pass loads it from oot/navgen.dll; native/build_navgen.sh
// builds it). THE GAP PASS rules are at gap_pass's section in oot/navgen.py (connect.md, read in the program); this is the same walk, edge by
// edge, with the same arithmetic and the same orders as oot/navgen.py's _gap_find_py (the reference it is checked against,
// tests/test_navgen.py): the candidates of each open edge, its walls, the gap line, the sweep and the top. What it gives back is each new
// face's stretch along its edge and its top; oot/navgen.py makes the faces' lines and corners from those, as before.
// Plain C ABI, float64 in quanta, threads over the edges.
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <thread>
#include <vector>

namespace {
struct V2 { double x, z; };
inline V2 operator+(V2 a, V2 b) { return {a.x + b.x, a.z + b.z}; }
inline V2 operator-(V2 a, V2 b) { return {a.x - b.x, a.z - b.z}; }
inline V2 operator*(V2 a, double s) { return {a.x * s, a.z * s}; }
inline double dot(V2 a, V2 b) { return a.x * b.x + a.z * b.z; }

struct In {
    // the open parts (the edges e): side, t from, t to
    const int64_t* os; const double* oa; const double* ob; int64_t nk;
    // the sides: p, q (n, 2), t0, t1, dir (n, 2), h0, h1, line, piece
    const double* p; const double* q; const double* t0; const double* t1; const double* dir; const double* h0; const double* h1;
    const int64_t* line; const int64_t* piece;
    // each piece corner's side (np * K, -1: none) and each side's border parts [bfirst, blast) of (ba, bb)
    const int64_t* side_at; const int64_t* bfirst; const int64_t* blast; const double* ba; const double* bb;
    // the pieces: poly (np, K, 2), cnt, face, label; K
    const double* poly; const int64_t* cnt; const int64_t* face; const uint8_t* label; int64_t np, K;
    // the input planes N (t, 3), D (t,); the input triangles T (t, 3, 3); the lines (l, 3)
    const double* N; const double* D; const double* T; int64_t nt; const double* lines;
    double gap_q, s, clr0, clr1, tol_t, g_tol;
};

struct Seg { V2 a, b; int ty; int64_t lid; int64_t f; int kk; double gx, gz, c; };      // (lid -1: an "L" line, f kk gx gz c)
struct SW { double s0, w0, s1, w1; int ty; int64_t lid; int64_t f; int kk; double gx, gz, c; };
struct Face { double x0, x1, wt0, wt1; int ty; int64_t lid; int64_t f; int kk; double gx, gz, c; };

struct Grid {
    double size; std::vector<int64_t> key, id;
    void build(const std::vector<std::array<double, 4>>& box, double sz) {
        size = sz;
        std::vector<std::pair<int64_t, int64_t>> kv;
        for (int64_t i = 0; i < (int64_t)box.size(); i++) {
            int64_t c0 = (int64_t)std::floor(box[i][0] / sz), c1 = (int64_t)std::floor(box[i][1] / sz);
            int64_t c2 = (int64_t)std::floor(box[i][2] / sz), c3 = (int64_t)std::floor(box[i][3] / sz);
            for (int64_t cx = c0; cx <= c1; cx++)
                for (int64_t cz = c2; cz <= c3; cz++) kv.push_back({(cx << 32) + cz, i});
        }
        std::stable_sort(kv.begin(), kv.end(), [](auto& a, auto& b) { return a.first < b.first; });
        key.resize(kv.size()); id.resize(kv.size());
        for (size_t j = 0; j < kv.size(); j++) { key[j] = kv[j].first; id[j] = kv[j].second; }
    }
    void query(const double* b, std::vector<int64_t>& out) const {
        out.clear();
        int64_t c0 = (int64_t)std::floor(b[0] / size), c1 = (int64_t)std::floor(b[1] / size);
        int64_t c2 = (int64_t)std::floor(b[2] / size), c3 = (int64_t)std::floor(b[3] / size);
        for (int64_t cx = c0; cx <= c1; cx++) {
            auto lo = std::lower_bound(key.begin(), key.end(), (cx << 32) + c2);
            auto hi = std::upper_bound(key.begin(), key.end(), (cx << 32) + c3);
            for (auto it = lo; it != hi; ++it) out.push_back(id[it - key.begin()]);
        }
        std::sort(out.begin(), out.end());
        out.erase(std::unique(out.begin(), out.end()), out.end());
    }
};
struct Ctx {
    const In& I;
    std::vector<std::array<double, 4>> pbox, tbox;
    Grid pg, tg;
    explicit Ctx(const In& in) : I(in) {}
    V2 pt(int64_t i, double t) const {
        V2 p{I.p[2 * i], I.p[2 * i + 1]}, q{I.q[2 * i], I.q[2 * i + 1]};
        return p + (q - p) * ((t - I.t0[i]) / (I.t1[i] - I.t0[i]));
    }
    double h_at(int64_t i, double t) const { return I.h0[i] + (I.h1[i] - I.h0[i]) * (t - I.t0[i]) / (I.t1[i] - I.t0[i]); }
};

inline double wv(const SW& S, double x) { return S.w0 + (S.w1 - S.w0) * (x - S.s0) / (S.s1 - S.s0); }

// the part of a 3D triangle whose height over the plane is over lo and at most hi, seen from above (_wall_parts)
void wall_parts(const double* T3, double hA, double slope, V2 Ae, V2 u, double lo, double hi, std::vector<V2>& P) {
    std::vector<double> hv; std::vector<V2> Q; std::vector<double> hq;
    P.clear();
    for (int j = 0; j < 3; j++) {
        double x = T3[3 * j], y = T3[3 * j + 1], z = T3[3 * j + 2];
        P.push_back({x, z});
        hv.push_back(y - (hA + slope * ((x - Ae.x) * u.x + (z - Ae.z) * u.z)));
    }
    for (int pass = 0; pass < 2; pass++) {
        double bound = pass == 0 ? lo : hi;
        bool keep_above = pass == 0;
        Q.clear(); hq.clear();
        size_t n = P.size();
        for (size_t j = 0; j < n; j++) {
            V2 a = P[j], b = P[(j + 1) % n];
            double ha = hv[j], hb = hv[(j + 1) % n];
            bool ina = keep_above ? ha > bound : ha <= bound;
            bool inb = keep_above ? hb > bound : hb <= bound;
            if (ina) { Q.push_back(a); hq.push_back(ha); }
            if (ina != inb) {
                double t = (bound - ha) / (hb - ha);
                Q.push_back(a + (b - a) * t); hq.push_back(bound);
            }
        }
        P.swap(Q); hv.swap(hq);
        if (P.size() < 2) { P.clear(); return; }
    }
}

struct Counts { int64_t edges = 0, with = 0, walls = 0; };

void one_edge(const Ctx& C, int64_t k, std::vector<Face>& faces, Counts& cnt, std::vector<int64_t>& ids, std::vector<Seg>& segs,
              std::vector<Seg>& kept, std::vector<SW>& sg, std::vector<V2>& part) {
    const In& I = C.I;
    const double TOL_T = I.tol_t, G = I.g_tol, s_ = I.s;
    int64_t i = I.os[k];
    double ta = I.oa[k], tb = I.ob[k];
    if (tb - ta <= TOL_T) return;
    bool fwd = I.t1[i] > I.t0[i];
    double st = fwd ? ta : tb, en = fwd ? tb : ta;
    V2 Ae = C.pt(i, st), Be = C.pt(i, en);
    double hA = C.h_at(i, st), hB = C.h_at(i, en);
    V2 d = Be - Ae;
    double L = std::hypot(d.x, d.z);
    if (L <= TOL_T) return;
    cnt.edges++;
    double sg_ = fwd ? 1.0 : -1.0;
    V2 u{I.dir[2 * i] * sg_, I.dir[2 * i + 1] * sg_};
    L = std::fabs(en - st);
    V2 out{u.z, -u.x};
    const double* ln = I.lines + 3 * I.line[i];
    double nab = std::hypot(ln[0], ln[1]);
    bool whole = std::floor(ln[0]) == ln[0] && std::floor(ln[1]) == ln[1];
    double reach = I.gap_q * ((whole && nab >= 1) ? std::trunc((double)(float)std::sqrt(ln[0] * ln[0] + ln[1] * ln[1])) / nab : 1.0);
    V2 Gp[4] = {Ae, Be, Ae + out * reach, Be + out * reach};
    double sbox[4] = {INFINITY, -INFINITY, INFINITY, -INFINITY};
    for (auto& g : Gp) { sbox[0] = std::min(sbox[0], g.x); sbox[1] = std::max(sbox[1], g.x); sbox[2] = std::min(sbox[2], g.z); sbox[3] = std::max(sbox[3], g.z); }
    double slope = (hB - hA) / L;
    auto zn = [&](double x, double z) { return hA + slope * ((x - Ae.x) * u.x + (z - Ae.z) * u.z); };
    segs.clear();
    int64_t own = I.piece[i];
    C.pg.query(sbox, ids);
    const double lev3[3] = {-s_, 0.0, s_};
    std::vector<double> dz; std::vector<V2> cross[3];
    for (int64_t f : ids) {
        const auto& b = C.pbox[f];
        if (b[0] > sbox[1] || b[1] < sbox[0] || b[2] > sbox[3] || b[3] < sbox[2]) continue;
        int64_t n = I.cnt[f];
        const double* P = I.poly + f * I.K * 2;
        int64_t fc = I.face[f];
        const double* Nf = I.N + 3 * fc;
        double gx = -Nf[0] / Nf[1] - slope * u.x;
        double gz = -Nf[2] / Nf[1] - slope * u.z;
        double g0 = I.D[fc] / Nf[1] - hA + slope * (Ae.x * u.x + Ae.z * u.z);
        dz.resize(n);
        for (int64_t j = 0; j < n; j++) dz[j] = g0 + gx * P[2 * j] + gz * P[2 * j + 1];
        bool par = std::fabs(gx) < 1e-9 && std::fabs(gz) < 1e-9;
        if (par && !(-s_ <= dz[0] && dz[0] <= s_)) continue;
        for (int64_t cn = 0; cn < n; cn++) {
            int64_t si = I.side_at[f * I.K + cn];
            if (si < 0) continue;
            bool fw = I.t1[si] > I.t0[si];
            for (int64_t r = I.bfirst[si]; r < I.blast[si]; r++) {
                double a_ = I.ba[r], b_ = I.bb[r];
                if (si == i && std::min(b_, tb) - std::max(a_, ta) > TOL_T) continue;      // (e itself)
                double sa = fw ? a_ : b_, sb = fw ? b_ : a_;
                V2 Q0 = C.pt(si, sa), Q1 = C.pt(si, sb);
                if (par) { segs.push_back({Q0, Q1, dz[0] >= 0 ? 2 : 4, I.line[si], 0, 0, 0, 0, 0}); continue; }
                double z0 = g0 + gx * Q0.x + gz * Q0.z, z1 = g0 + gx * Q1.x + gz * Q1.z;
                double ts[5]; int nts = 0;
                ts[nts++] = 0.0; ts[nts++] = 1.0;
                for (double lev : lev3) if ((z0 - lev) * (z1 - lev) < 0) ts[nts++] = (lev - z0) / (z1 - z0);
                std::sort(ts, ts + nts);
                for (int m = 0; m + 1 < nts; m++) {
                    double t_a = ts[m], t_b = ts[m + 1];
                    if (t_b - t_a <= 1e-12) continue;
                    double zm = z0 + (z1 - z0) * 0.5 * (t_a + t_b);
                    int zone = zm <= -s_ ? 0 : zm <= 0 ? 1 : zm <= s_ ? 2 : 3;
                    if (zone == 1 || zone == 2) segs.push_back({Q0 + (Q1 - Q0) * t_a, Q0 + (Q1 - Q0) * t_b, zone == 1 ? 4 : 2, I.line[si], 0, 0, 0, 0, 0});
                }
            }
        }
        if (!par) {
            double gn = std::hypot(gx, gz);
            V2 nrm{gx / gn, gz / gn};
            V2 dirv{-nrm.z, nrm.x};
            int zv[64];
            std::vector<int> zvv;
            int* zp = zv;
            if (n > 64) { zvv.resize(n); zp = zvv.data(); }
            for (int64_t j = 0; j < n; j++) {
                int z_ = 3;
                for (int kk = 0; kk < 3; kk++) if (dz[j] <= lev3[kk] + G) { z_ = kk; break; }
                zp[j] = z_;
            }
            for (auto& c : cross) c.clear();
            for (int64_t j = 0; j < n; j++) {
                int64_t j2 = (j + 1) % n;
                int za = zp[j], zb = zp[j2];
                if (za == zb) continue;
                V2 Pj{P[2 * j], P[2 * j + 1]}, Pj2{P[2 * j2], P[2 * j2 + 1]};
                for (int kk = std::min(za, zb); kk < std::max(za, zb); kk++) {
                    double da_ = dz[j] - lev3[kk], db_ = dz[j2] - lev3[kk];
                    double t_ = std::fabs(da_) <= G ? 0.0 : std::fabs(db_) <= G ? 1.0 : std::min(1.0, std::max(0.0, da_ / (da_ - db_)));
                    cross[kk].push_back(Pj + (Pj2 - Pj) * t_);
                }
            }
            for (int kk = 0; kk < 3; kk++) {
                auto& cp = cross[kk];
                std::stable_sort(cp.begin(), cp.end(), [&](const V2& a, const V2& b) { return dot(a, dirv) < dot(b, dirv); });
                for (size_t m = 0; m + 1 < cp.size(); m += 2) {
                    V2 Q0 = cp[m], Q1 = cp[m + 1];
                    if (std::hypot(Q1.x - Q0.x, Q1.z - Q0.z) <= TOL_T) continue;
                    segs.push_back({Q0, Q1, 2, -1, f, kk, gx, gz, lev3[kk] - g0});
                }
            }
        }
    }
    // the adder
    kept.clear();
    for (auto& sgm : segs) {
        V2 dv = sgm.b - sgm.a;
        double ln_ = std::hypot(dv.x, dv.z);
        if (ln_ <= TOL_T) continue;
        V2 nc{dv.z / ln_, -dv.x / ln_};
        if (!(dot(nc, out) < -1e-12)) continue;
        double w0 = dot(sgm.a - Ae, out), w1 = dot(sgm.b - Ae, out);
        if (!(w0 > G || w1 > G)) {
            if (!(std::fabs(w0) <= G && std::fabs(w1) <= G && sgm.ty != 4)) continue;
        }
        if (std::max(sgm.a.x, sgm.b.x) < sbox[0] || std::min(sgm.a.x, sgm.b.x) > sbox[1] || std::max(sgm.a.z, sgm.b.z) < sbox[2] ||
            std::min(sgm.a.z, sgm.b.z) > sbox[3]) continue;
        kept.push_back(sgm);
    }
    if (kept.empty()) return;
    cnt.with++;
    // walls
    double clr = I.label[own] ? I.clr1 : I.clr0;
    C.tg.query(sbox, ids);
    for (int64_t t : ids) {
        const auto& b = C.tbox[t];
        if (!(b[0] <= sbox[1] && b[1] >= sbox[0] && b[2] <= sbox[3] && b[3] >= sbox[2])) continue;
        const double* T3 = I.T + 9 * t;
        double hmax = -INFINITY, hmin = INFINITY;
        for (int j = 0; j < 3; j++) { double h = T3[3 * j + 1] - zn(T3[3 * j], T3[3 * j + 2]); hmax = std::max(hmax, h); hmin = std::min(hmin, h); }
        if (!(hmax > s_ && hmin <= clr)) continue;
        wall_parts(T3, hA, slope, Ae, u, s_, clr, part);
        if (part.size() < 2) continue;
        for (size_t j = 0; j < part.size(); j++) {
            V2 Q0 = part[j], Q1 = part[(j + 1) % part.size()];
            if (std::hypot(Q1.x - Q0.x, Q1.z - Q0.z) <= TOL_T) continue;
            double w0 = dot(Q0 - Ae, out), w1 = dot(Q1 - Ae, out);
            if ((w0 < -G || w1 < -G) && !(w0 > G || w1 > G)) continue;
            kept.push_back({Q0, Q1, 1, -2, 0, 0, 0, 0, 0});
            cnt.walls++;
        }
    }
    // the sweep
    sg.clear();
    for (auto& a : kept) {
        double s0 = dot(a.a - Ae, u), w0 = dot(a.a - Ae, out), s1 = dot(a.b - Ae, u), w1 = dot(a.b - Ae, out);
        if (std::fabs(s1 - s0) <= G) continue;
        if (s1 < s0) { std::swap(s0, s1); std::swap(w0, w1); }
        if (s1 <= 0 || s0 >= L) continue;
        if (s0 < 0) { w0 = w0 + (w1 - w0) * (0 - s0) / (s1 - s0); s0 = 0.0; }
        if (s1 > L) { w1 = w0 + (w1 - w0) * (L - s0) / (s1 - s0); s1 = L; }
        sg.push_back({s0, w0, s1, w1, a.ty, a.lid, a.f, a.kk, a.gx, a.gz, a.c});
    }
    sg.push_back({0.0, reach, L, reach, 1, -2, 0, 0, 0, 0, 0});
    sg.push_back({0.0, 0.0, L, 0.0, 3, -2, 0, 0, 0, 0, 0});
    std::vector<double> br{0.0, L};
    for (auto& a : sg) for (double x : {a.s0, a.s1}) if (0 < x && x < L) br.push_back(x);
    for (size_t p = 0; p < sg.size(); p++)
        for (size_t q = p + 1; q < sg.size(); q++) {
            const SW &a = sg[p], &b = sg[q];
            double lo = std::max(a.s0, b.s0), hi = std::min(a.s1, b.s1);
            if (hi - lo <= G) continue;
            double da = wv(a, lo) - wv(b, lo), db = wv(a, hi) - wv(b, hi);
            if (da * db < 0) br.push_back(lo + (hi - lo) * da / (da - db));
        }
    std::sort(br.begin(), br.end());
    br.erase(std::unique(br.begin(), br.end()), br.end());
    std::vector<double> bk{br[0]};
    for (size_t j = 1; j < br.size(); j++) if (br[j] - bk.back() > 1e-7) bk.push_back(br[j]);
    std::vector<const SW*> over, act, merged;
    for (size_t bi = 0; bi + 1 < bk.size(); bi++) {
        double x0 = bk[bi], x1 = bk[bi + 1], xm = 0.5 * (x0 + x1);
        over.clear();
        bool on_e = false;
        for (auto& a : sg)
            if (a.s0 <= x0 + 1e-7 && a.s1 >= x1 - 1e-7) {
                over.push_back(&a);
                if (a.ty < 3 && std::fabs(wv(a, x0)) <= G && std::fabs(wv(a, x1)) <= G) on_e = true;
            }
        if (on_e) continue;
        act.clear();
        for (auto* a : over) if (wv(*a, xm) > G) act.push_back(a);
        if (act.empty()) continue;
        std::stable_sort(act.begin(), act.end(), [&](const SW* a, const SW* b) { return wv(*a, xm) < wv(*b, xm); });
        merged.clear();
        for (auto* a : act) {
            if (!merged.empty() && std::fabs(wv(*merged.back(), x0) - wv(*a, x0)) <= 1e-7 && std::fabs(wv(*merged.back(), x1) - wv(*a, x1)) <= 1e-7) {
                if (a->ty < merged.back()->ty) merged.back() = a;
                continue;
            }
            merged.push_back(a);
        }
        size_t c = 0;
        if (merged[c]->ty == 1) continue;
        while (merged[c]->ty == 4 && c + 1 < merged.size() && merged[c + 1]->ty != 1) c++;
        const SW& top = *merged[c];
        if (top.ty != 2 && top.ty != 4) continue;
        double wt0 = wv(top, x0), wt1 = wv(top, x1);
        if (wt0 <= G && wt1 <= G) continue;
        faces.push_back({x0, x1, wt0, wt1, top.ty, top.lid, top.f, top.kk, top.gx, top.gz, top.c});
    }
}

struct Result { std::vector<std::vector<Face>> per; Counts n; };
}  // namespace

extern "C" {
// the new faces of the gap pass: per open edge, its faces in order (the sweep's stretches): fetch with ng_gap_fetch, free with ng_gap_free
__declspec(dllexport) void* ng_gap(const int64_t* os, const double* oa, const double* ob, int64_t nk,
                                   const double* p, const double* q, const double* t0, const double* t1, const double* dir, const double* h0,
                                   const double* h1, const int64_t* line, const int64_t* piece,
                                   const int64_t* side_at, const int64_t* bfirst, const int64_t* blast, const double* ba, const double* bb,
                                   const double* poly, const int64_t* cnt, const int64_t* face, const uint8_t* label, int64_t np, int64_t K,
                                   const double* N, const double* D, const double* T, int64_t nt, const double* lines,
                                   double gap_q, double s, double clr0, double clr1, double tol_t, double g_tol, int threads) {
    In I{os, oa, ob, nk, p, q, t0, t1, dir, h0, h1, line, piece, side_at, bfirst, blast, ba, bb, poly, cnt, face, label, np, K, N, D, T, nt,
         lines, gap_q, s, clr0, clr1, tol_t, g_tol};
    Ctx C(I);
    C.pbox.resize(np);
    for (int64_t f = 0; f < np; f++) {
        auto& b = C.pbox[f];
        b = {INFINITY, -INFINITY, INFINITY, -INFINITY};
        for (int64_t j = 0; j < cnt[f]; j++) {
            double x = poly[(f * K + j) * 2], z = poly[(f * K + j) * 2 + 1];
            b[0] = std::min(b[0], x); b[1] = std::max(b[1], x); b[2] = std::min(b[2], z); b[3] = std::max(b[3], z);
        }
    }
    C.tbox.resize(nt);
    for (int64_t t = 0; t < nt; t++) {
        const double* T3 = T + 9 * t;
        C.tbox[t] = {std::min({T3[0], T3[3], T3[6]}), std::max({T3[0], T3[3], T3[6]}), std::min({T3[2], T3[5], T3[8]}), std::max({T3[2], T3[5], T3[8]})};
    }
    C.pg.build(C.pbox, 256.0);
    C.tg.build(C.tbox, 256.0);
    auto* R = new Result;
    R->per.resize(nk);
    int nth = threads > 0 ? threads : std::max(1u, std::thread::hardware_concurrency());
    std::atomic<int64_t> next{0};
    std::vector<Counts> cs(nth);
    auto work = [&](int w) {
        std::vector<int64_t> ids; std::vector<Seg> segs, kept; std::vector<SW> sg; std::vector<V2> part;
        for (;;) {
            int64_t k = next.fetch_add(64);
            if (k >= nk) break;
            for (int64_t j = k; j < std::min(nk, k + 64); j++) one_edge(C, j, R->per[j], cs[w], ids, segs, kept, sg, part);
        }
    };
    std::vector<std::thread> th;
    for (int w = 1; w < nth; w++) th.emplace_back(work, w);
    work(0);
    for (auto& t : th) t.join();
    for (auto& c : cs) { R->n.edges += c.edges; R->n.with += c.with; R->n.walls += c.walls; }
    return R;
}

// how many faces; the counts (edges, with candidates, walls)
__declspec(dllexport) int64_t ng_gap_count(void* h, int64_t* counts) {
    Result* R = (Result*)h;
    counts[0] = R->n.edges; counts[1] = R->n.with; counts[2] = R->n.walls;
    int64_t n = 0;
    for (auto& v : R->per) n += (int64_t)v.size();
    return n;
}

// each face: its edge k, (x0, x1, wt0, wt1, gx, gz, c) doubles, (type, lid, f, kk) ints
__declspec(dllexport) void ng_gap_fetch(void* h, int64_t* k, double* dbl, int64_t* ints) {
    Result* R = (Result*)h;
    int64_t a = 0;
    for (int64_t j = 0; j < (int64_t)R->per.size(); j++)
        for (auto& F : R->per[j]) {
            k[a] = j;
            double* d = dbl + 7 * a; d[0] = F.x0; d[1] = F.x1; d[2] = F.wt0; d[3] = F.wt1; d[4] = F.gx; d[5] = F.gz; d[6] = F.c;
            int64_t* n = ints + 4 * a; n[0] = F.ty; n[1] = F.lid; n[2] = F.f; n[3] = F.kk;
            a++;
        }
}

__declspec(dllexport) void ng_gap_free(void* h) { delete (Result*)h; }
}

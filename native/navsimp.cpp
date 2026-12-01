// The walk map generator's SIMPLIFICATION (tasks/walkmap/simplify.md; Havok's step as linked into the game's program), in native code
// as the program's is. Built into oot/navgen.dll with native/navgen.cpp (native/build_navgen.sh); oot/navgen.py simplify() calls it.
//
// The program works on a half-edge mesh of integer corners in 1/128 m quanta: (x, y) seen from above and z the height (oot/navgen.py's
// Mesh keeps them as x, z, y: the same three numbers). Every rule here names its place in the program (simplify.md, "proven" there);
// the few that are ours or still guesses are marked so. Our input has no generation bounds: no edge has a bounds handle and the bound
// bitset is empty, so the bounds-only branches (BL, BR, fixed ends) never apply and are left out.
//
// Order (simplify.md Q1 "Tasks"): Init (records and chains, the surface locations, the ear clip, the height ranges, the stacked
// corners, the partitions), collapse round 1 (even partitions), between rounds, collapse round 2 (odd ones), the final pass, the
// Delaunay flips, the merge into convex faces. One thread runs the partitions of a round one after another: partitions that run at
// once never share an edge (simplify.md Q5 "Partitions"), so the result is the program's whatever its number of tasks (guess there).
#include "navsimp_surf.h"
#include <cstdio>
#include <cstdlib>
static const bool NSDBG = std::getenv("NS_DEBUG") != nullptr;

namespace ns {
namespace {

// ---------------------------------------------------------------------------------------------------------------- the ear clip
// spike(X, Y, W) = cross(Y - X, W - X) == 0 and ((X <lex Y) != (Y <lex W)), plan only (simplify.md Q5 "Ear clip")
inline bool spike(const V3& X, const V3& Y, const V3& W) { return cross(X, Y, W) == 0 && (plan_less(X, Y) != plan_less(Y, W)); }

struct Work : Mesh {
    std::vector<int64_t> zlo, zhi;                      // face height ranges (0x204cda0; ctx+0xb8)
    int64_t unclipped = 0;                              // faces the ear clip found no ear in (the program would not end: never in its runs)
    int32_t new_face(int32_t from) {
        first.push_back(-1);
        fd0.push_back(fd0[from]); fd1.push_back(fd1[from]); v1.push_back(v1[from]); v2.push_back(v2[from]);
        zlo.push_back(0); zhi.push_back(0);
        return (int32_t)first.size() - 1;
    }
};

// the ear clip of one face (0x201ac40): faces of n > 3 corners cut into n - 2 triangles
void earclip(Work& M, int32_t f) {
    int32_t e0 = M.first[f];
    int n = 0;
    int32_t cur = e0;
    {   // the edge whose start is least in (x, y, z); a tie goes to the least end, then to the earlier edge
        int32_t e = e0;
        do {
            n++;
            if (e != cur) {
                const V3 &a = M.S(e), &b = M.S(cur);
                if (lex_less(a, b) || (same3(a, b) && (lex_less(M.T(e), M.T(cur)) || (same3(M.T(e), M.T(cur)) && e < cur)))) cur = e;
            }
            e = M.E[e].next;
        } while (e != e0);
    }
    if (n <= 3) return;
    int misses = 0;
    for (;;) {
        const int32_t pc = M.E[cur].prev, nc = M.E[cur].next, ppc = M.E[pc].prev;
        const V3 &A = M.S(pc), &B = M.S(cur), &C = M.T(cur), &Z = M.S(ppc), &D = M.T(nc);
        bool ok = cross(A, B, C) > 0 && !spike(Z, A, C) && !spike(A, C, D);
        if (ok) {      // no corner from D round to Z (every corner but A, B, C) inside or on the ear
            for (int32_t g = M.E[nc].next; ; g = M.E[g].next) {
                const V3& Vg = M.S(g);
                if (cross(B, C, Vg) >= 0 && cross(C, A, Vg) >= 0 && cross(A, B, Vg) >= 0) { ok = false; break; }
                if (g == ppc) break;
            }
        }
        if (!ok) {
            misses++;
            cur = nc;
            if (misses >= 2 * n) { M.unclipped++; return; }     // ours: the program reports "cannot find an ear" and goes round for ever
            continue;
        }
        const int32_t E1 = (int32_t)M.E.size(), E2 = E1 + 1;   // E1 = C -> A (in the ear), E2 = A -> C (left in the face), twins
        const int32_t g = M.new_face(f);
        M.E.push_back({M.E[nc].v, g, cur, pc, E2});
        M.E.push_back({M.E[pc].v, f, ppc, nc, E1});
        M.E[pc].prev = E1; M.E[cur].next = E1; M.E[pc].face = g; M.E[cur].face = g;
        M.first[g] = pc;
        M.E[ppc].next = E2; M.E[nc].prev = E2;
        M.first[f] = nc;
        n -= 1;
        if (n == 3) return;
        cur = nc;
        misses = 0;
    }
}

// ------------------------------------------------------------------------------------------------------ records and chains
struct Rec {                                            // 0x38 bytes in the program (simplify.md Q5 "Records and chains")
    int32_t prev = -1, next = -1;
    uint8_t border = 0, fold = 0;
    int64_t x = 0, y = 0;                               // p in plan
    int64_t elo = 0, ehi = 0;                           // the edge range (signed squared quanta)
    int64_t vlo = 0, vhi = 0;                           // the vertex range at p
};
struct Chain { int32_t first = -1, last = -1; };
const Chain NONE{-1, -1};
inline V3 pt(const Rec& r) { return {r.x, r.y, 0}; }

const int64_t Z24 = 0xffffff;
inline int64_t clamp24(i128 v) { return (v >= -(i128)(1 << 24) && v <= (i128)((1 << 24) - 1)) ? (int64_t)v : (v > 0 ? Z24 : -0x1000000); }

// --------------------------------------------------------------------------------------------------------- neighbourhood
struct Nb {                                             // 0x2064040 (simplify.md Q5 "Neighbourhood")
    int32_t N[14];
    std::vector<int32_t> inP, outP, inQ, outQ;
};

struct Simp {
    Work M;
    Orig O;
    int64_t L = 0, R = 0, C = 0;
    int64_t stack_merges = 0, stack_new = 0;

    // records and chains (the view's base arrays) and the overlays a test writes (0x204e500 / view+0x10; apply commits them)
    std::vector<Rec> rec;
    std::vector<Chain> chain;
    std::vector<std::pair<int32_t, Rec>> rovl;
    std::vector<std::pair<int32_t, Chain>> covl;
    const Rec& R_(int32_t i) const { for (auto& p : rovl) if (p.first == i) return p.second; return rec[i]; }
    Chain V_(int32_t g) const { for (auto& p : covl) if (p.first == g) return p.second; return chain[g]; }
    void setR(int32_t i, const Rec& r) { for (auto& p : rovl) if (p.first == i) { p.second = r; return; } rovl.push_back({i, r}); }
    void setV(int32_t g, Chain c) { for (auto& p : covl) if (p.first == g) { p.second = c; return; } covl.push_back({g, c}); }
    void commit_view() { for (auto& p : rovl) rec[p.first] = p.second; for (auto& p : covl) chain[p.first] = p.second; rovl.clear(); covl.clear(); }
    void drop_view() { rovl.clear(); covl.clear(); }

    // where each working edge starts on the original surface (ctx+0x218)
    std::vector<Loc> loc;

    // partitions and the queue
    int64_t S = 1000;
    int32_t numParts = 1;
    std::vector<int32_t> part;
    std::vector<std::vector<int32_t>> logs;
    int32_t k = -1;                                     // the partition being run (-1: the final pass)
    uint8_t pass1 = 1;
    std::vector<int32_t> deferred;
    std::vector<int32_t> link;
    int32_t head = -1, tail = -1;
    std::vector<int32_t> logk;                          // coll+0x90

    // ----------------------------------------------------------------------------------------------- Init
    void ranges() {                                     // each triangle's range [min z - s, max z + s] (0x204cda0; s = 0 in phive's run: guess)
        for (size_t f = 0; f < M.first.size(); f++) {
            int32_t e0 = M.first[f];
            if (e0 < 0) continue;
            int64_t lo = INT64_MAX, hi = INT64_MIN;
            int32_t e = e0;
            do { int64_t z = M.S(e).z; lo = std::min(lo, z); hi = std::max(hi, z); e = M.E[e].next; } while (e != e0);
            M.zlo[f] = lo; M.zhi[f] = hi;
        }
    }

    // stacked corners (0x204b980 / 0x204b990): corners at one plan point joined through opposite edges are merged from the top down
    // while within L + R of the top one; new z = floor((R (zmax - zmin) + (L + R) zmin) / (L + R))
    void stacked() {
        const int64_t LR = L + R;
        if (LR == 0) return;
        std::vector<uint8_t> seen(M.E.size(), 0);
        std::vector<int32_t> fan, left;
        for (int32_t e = 0; e < (int32_t)M.E.size(); e++) {
            if (seen[e] || M.E[e].face < 0) continue;
            fan.clear();
            int32_t g = e;
            bool border = false;
            do {
                fan.push_back(g);
                int32_t o = M.E[g].opp;
                if (o < 0) { border = true; break; }
                g = M.E[o].next;
            } while (g != e);
            if (border) {
                g = e;
                for (;;) {
                    int32_t o = M.E[M.E[g].prev].opp;
                    if (o < 0) break;
                    g = o;
                    if (g == e) break;
                    fan.push_back(g);
                }
            }
            for (int32_t h : fan) seen[h] = 1;
            left = fan;
            while (!left.empty()) {
                int64_t zmax = INT64_MIN;
                for (int32_t h : left) zmax = std::max(zmax, M.S(h).z);
                int64_t zmin = zmax;
                for (int32_t h : left) { int64_t z = M.S(h).z; if (z >= zmax - LR) zmin = std::min(zmin, z); }
                const int64_t nz = floordiv(R * (zmax - zmin) + LR * zmin, LR);
                const V3 at{M.S(left[0]).x, M.S(left[0]).y, nz};
                int32_t nv = -1;                        // a new vertex (ours: the corners already on one vertex at that height keep it)
                bool all_same = true;
                for (int32_t h : left) {
                    if (M.S(h).z < zmax - LR) continue;
                    if (nv < 0) nv = M.E[h].v; else if (M.E[h].v != nv) all_same = false;
                }
                if (!(all_same && M.V[nv].z == nz)) { M.V.push_back(at); nv = (int32_t)M.V.size() - 1; stack_new++; }
                size_t kk = 0;
                int cnt = 0;
                for (int32_t h : left) {
                    if (M.S(h).z >= zmax - LR) { M.E[h].v = nv; cnt++; }
                    else left[kk++] = h;
                }
                if (cnt > 1) stack_merges++;
                left.resize(kk);
            }
        }
    }

    // the records of the feature edges and their chains (0x2054500), the fold flags (0x20549c4)
    void records(int32_t ne0) {
        chain.assign(M.E.size(), NONE);
        rec.clear();
        const int64_t c2 = C * C;
        for (int32_t e = 0; e < ne0; e++) {
            if (M.E[e].face < 0 || !M.feature(e)) continue;
            Rec r;
            const V3& p = M.S(e);
            r.x = p.x; r.y = p.y;
            const int32_t f = M.E[e].face;
            const int64_t a = M.v1[f], b = M.v2[f];
            if (M.E[e].opp < 0) { r.border = 1; int64_t m = std::min(C, a); r.elo = -m * m; r.ehi = 0; (void)c2; }
            else { r.elo = -a * a; r.ehi = b * b; }     // every face has a limit pair in phive's run (navgen.py face_data)
            chain[e] = {(int32_t)rec.size(), -1};
            rec.push_back(r);
        }
        for (int32_t e = 0; e < ne0; e++) {
            const int32_t r = chain[e].first;
            if (r < 0) continue;
            int32_t g = M.E[e].prev;
            while (chain[g].first < 0) g = M.E[M.E[g].opp].prev;
            rec[r].prev = chain[g].first;
            rec[chain[g].first].next = r;
            chain[g].last = r;
        }
        for (int32_t e = 0; e < ne0; e++) {
            const int32_t r = chain[e].first;
            if (r < 0) continue;
            const Rec& P = rec[rec[r].prev];
            rec[r].vlo = std::max(rec[r].elo, P.elo);
            rec[r].vhi = std::min(rec[r].ehi, P.ehi);
        }
    }
    void folds() {                                      // 0x20549c4: the fold flag of each record
        for (int32_t e = 0; e < (int32_t)M.E.size(); e++) {
            const int32_t r = chain[e].first;
            if (r < 0) continue;
            const V3 &p = M.S(e), &q = M.T(e);
            int32_t g = M.E[e].prev;
            bool seen = false;
            uint8_t flag = 0;
            for (;;) {
                const int64_t kk = cross(p, q, M.S(g));
                if (kk > 0 && seen) { flag = 1; break; }
                if (kk <= 0) seen = true;
                if (M.E[g].opp < 0) break;
                g = M.E[M.E[g].opp].prev;
                if (g == M.E[e].prev) break;
            }
            rec[r].fold = flag;
        }
    }

    // the original surface and each edge's start on it (0x2051ee0, 0x2052540)
    void surface(int32_t nv, int32_t ne0) {
        O.V = M.V; O.V.resize(nv);
        O.E.assign(M.E.begin(), M.E.begin() + ne0);
        O.first = M.first;                                      // called before the ear clip: the original faces
        // each edge's chosen out-edge, one per topological fan (code 0x2051ee0): the fan is walked from its first edge in index order
        // (next(opp g), and back with opp(prev g) at a border); the out-edge with the least end in (x, y, z) wins, a tie going to the
        // least corner after the end (end(next g)), a full tie to the one met first
        O.canon.assign(ne0, -1);
        std::vector<int32_t> fan;
        for (int32_t e = 0; e < ne0; e++) {
            if (O.E[e].face < 0 || O.canon[e] >= 0) continue;
            fan.assign(1, e);
            int32_t g = e;
            bool border = false;
            for (;;) {
                const int32_t o = O.E[g].opp;
                if (o < 0) { border = true; break; }
                g = O.E[o].next;
                if (g == e) break;
                fan.push_back(g);
            }
            if (border) {
                g = e;
                for (;;) {
                    const int32_t o = O.E[O.E[g].prev].opp;
                    if (o < 0 || o == e) break;
                    g = o;
                    fan.push_back(g);
                }
            }
            int32_t best = fan[0];
            for (size_t i = 1; i < fan.size(); i++) {
                const int32_t h = fan[i];
                const V3 &a = O.T(h), &b = O.T(best);
                if (lex_less(a, b) || (same3(a, b) && lex_less(O.T(O.E[h].next), O.T(O.E[best].next)))) best = h;
            }
            for (int32_t h : fan) O.canon[h] = best;
        }
    }
    void locate_all() {                                         // before the ear clip (step 5): {0, the fan's chosen out-edge}
        loc.assign(M.E.size(), Loc());
        for (int32_t e = 0; e < (int32_t)O.E.size(); e++) if (M.E[e].face >= 0) loc[e].at = {0, O.canon[e]};
    }
    void locate_new(int32_t n0) {                               // 0x2052540 (step 9): the ear clip's new edges copy a fan neighbour's
        loc.resize(M.E.size());
        for (int32_t e = n0; e < (int32_t)M.E.size(); e++) {
            int32_t g = e;
            do g = M.E[M.E[g].opp].next; while (loc[g].at.kind == 3);
            loc[e].at = loc[g].at; loc[e].end = Where(); loc[e].list.clear();
        }
    }

    // ------------------------------------------------------------------------------------------- partitions (Q5 "Partitions")
    static bool key_less(const Work& M, int32_t a, int32_t b) {        // (start x, y, z, end x, y, z), strict
        const V3 &sa = M.S(a), &sb = M.S(b);
        if (!same3(sa, sb)) return lex_less(sa, sb);
        return lex_less(M.T(a), M.T(b));
    }
    void partitions(int64_t E0) {
        std::vector<int32_t> list;
        for (int32_t e = 0; e < (int32_t)M.E.size(); e++) {
            if (M.E[e].face < 0) continue;
            if (M.E[e].opp < 0 || lex_less(M.S(e), M.T(e))) list.push_back(e);
        }
        std::stable_sort(list.begin(), list.end(), [&](int32_t a, int32_t b) { return key_less(M, a, b); });   // 0x2057220 (ties: ours)
        S = std::max<int64_t>(E0 / 32, 1000);
        numParts = (int32_t)(list.size() / S) + 1;
        part.assign(M.E.size(), -1);
        for (size_t i = 0; i < list.size(); i++) {
            const int32_t e = list[i];
            part[e] = (int32_t)(i / S);
            if (M.E[e].opp >= 0) part[M.E[e].opp] = (int32_t)(i / S);
        }
        logs.assign(numParts, {});
        widen(3);
    }
    void widen(int n) {                                 // 0x2056d80
        const size_t ne = M.E.size(), nv = M.V.size();
        std::vector<int32_t> lo(ne), hi(ne), vlo(nv), vhi(nv);
        for (size_t e = 0; e < ne; e++) { lo[e] = hi[e] = part[e]; }
        for (int it = 0; it < n; it++) {
            std::fill(vlo.begin(), vlo.end(), INT32_MAX);
            std::fill(vhi.begin(), vhi.end(), INT32_MIN);
            for (size_t e = 0; e < ne; e++) {
                if (M.E[e].face < 0 || lo[e] < 0) continue;
                for (int32_t v : {M.E[e].v, M.end((int32_t)e)}) { vlo[v] = std::min(vlo[v], lo[e]); vhi[v] = std::max(vhi[v], hi[e]); }
            }
            for (size_t e = 0; e < ne; e++) {
                if (M.E[e].face < 0) continue;
                for (int32_t v : {M.E[e].v, M.end((int32_t)e)}) {
                    if (vlo[v] == INT32_MAX) continue;
                    if (lo[e] < 0) { lo[e] = vlo[v]; hi[e] = vhi[v]; }
                    else { lo[e] = std::min(lo[e], vlo[v]); hi[e] = std::max(hi[e], vhi[v]); }
                }
            }
        }
        for (size_t e = 0; e < ne; e++) if (part[e] >= 0 && (lo[e] < part[e] - 1 || hi[e] > part[e] + 1)) part[e] = -1;
    }

    // ------------------------------------------------------------------------------------------------- the queue (Q5 "Queue")
    int32_t canon(int32_t e) const { return (M.E[e].opp < 0 || lex_less(M.S(e), M.T(e))) ? e : M.E[e].opp; }
    void qsort_(std::vector<int32_t>& a, int64_t lo, int64_t hi) {     // 0x2063da0: Hoare, not stable, as it is
        for (;;) {
            int64_t i = lo, j = hi;
            const int32_t p = a[(lo + hi) >> 1];
            do {
                while (key_less(M, a[i], p)) i++;
                while (key_less(M, p, a[j])) j--;
                if (i <= j) { if (i < j) std::swap(a[i], a[j]); i++; j--; }
            } while (i <= j);
            if (lo < j) qsort_(a, lo, j);
            if (i >= hi) return;
            lo = i;
        }
    }
    void build(std::vector<int32_t>& list) {            // 0x2063740
        std::fill(link.begin(), link.end(), -2);
        head = tail = -1;
        if (list.size() >= 2) qsort_(list, 0, (int64_t)list.size() - 1);
        for (int32_t h : list) {
            if (link[h] != -2) continue;
            if (head < 0) head = h;
            if (tail >= 0) link[tail] = h;
            link[h] = -1; tail = h;
        }
    }
    void init_queue() {                                 // 0x20638e0
        std::vector<int32_t> list;
        for (int32_t i = 0; i < (int32_t)M.E.size(); i++)
            if (part[i] == k && M.E[i].face >= 0 && (M.E[i].opp < 0 || lex_less(M.S(i), M.T(i)))) list.push_back(i);
        build(list);
    }
    void deferred_queue() {                             // 0x2063a80
        std::vector<int32_t> list;
        for (int32_t e : deferred) if ((k < 0 || part[e] == k) && M.E[e].face >= 0) list.push_back(canon(e));
        build(list);
    }
    void requeue(int32_t g) {                           // 0x2063c30
        const int32_t h = canon(g);
        if (k >= 0 && part[h] != k) return;
        if (link[h] == -2) {
            if (head < 0) head = h;                     // ours: the program's tail is not reset by pop; an empty queue restarts at h
            else link[tail] = h;
            link[h] = -1; tail = h;
        }
    }
    int32_t pop() {                                     // 0x2063d40
        for (;;) {
            const int32_t e = head;
            if (e < 0) return -1;
            head = link[e]; link[e] = -2;
            if (M.E[e].face < 0) continue;
            return e;
        }
    }

    // ------------------------------------------------------------------------------------------- the neighbourhood (0x2064040)
    void neighbourhood(int32_t e, Nb& nb) const {
        int32_t* N = nb.N;
        for (int i = 0; i < 14; i++) N[i] = -1;
        nb.inP.clear(); nb.outP.clear(); nb.inQ.clear(); nb.outQ.clear();
        const int32_t eo = M.E[e].opp;
        N[0] = e; N[1] = M.E[e].prev; N[4] = M.E[e].next;
        if (eo >= 0) { N[7] = eo; N[8] = M.E[eo].prev; N[11] = M.E[eo].next; }
        if (M.E[e].prev != eo) {                        // round p
            int32_t w = M.E[e].prev;
            for (;;) {
                if (M.E[w].opp < 0) {
                    nb.inP.push_back(w); N[3] = w; if (N[2] < 0) N[2] = w;
                    if (eo >= 0) {
                        w = M.E[eo].next;
                        bool first = true;
                        const size_t kin = nb.inP.size(), kout = nb.outP.size();
                        for (;;) {
                            if (M.E[w].opp < 0) {
                                N[13] = w; if (first) N[12] = w;
                                nb.outP.insert(nb.outP.begin() + kout, w);      // code 0x2064910
                                break;
                            }
                            if (first && M.feature(w)) { N[12] = w; first = false; }
                            nb.inP.insert(nb.inP.begin() + kin, M.E[w].opp);
                            nb.outP.insert(nb.outP.begin() + kout, w);
                            w = M.E[M.E[w].opp].next;
                        }
                    }
                    break;
                }
                if (M.feature(w)) { if (N[2] < 0) N[2] = w; if (eo >= 0) N[12] = M.E[w].opp; }
                nb.inP.push_back(w); nb.outP.push_back(M.E[w].opp);
                w = M.E[M.E[w].opp].prev;
                if (w == eo) break;
            }
        }
        if (M.E[e].next != eo) {                        // round q: the mirror image
            int32_t w = M.E[e].next;
            for (;;) {
                if (M.E[w].opp < 0) {
                    nb.outQ.push_back(w); N[6] = w; if (N[5] < 0) N[5] = w;
                    if (eo >= 0) {
                        w = M.E[eo].prev;
                        bool first = true;
                        const size_t kin = nb.inQ.size(), kout = nb.outQ.size();
                        for (;;) {
                            if (M.E[w].opp < 0) {
                                N[10] = w; if (first) N[9] = w;
                                nb.inQ.insert(nb.inQ.begin() + kin, w);
                                break;
                            }
                            if (first && M.feature(w)) { N[9] = w; first = false; }
                            nb.inQ.insert(nb.inQ.begin() + kin, w);
                            nb.outQ.insert(nb.outQ.begin() + kout, M.E[w].opp);
                            w = M.E[M.E[w].opp].prev;
                        }
                    }
                    break;
                }
                if (M.feature(w)) { if (N[5] < 0) N[5] = w; if (eo >= 0) N[9] = M.E[w].opp; }
                nb.outQ.push_back(w); nb.inQ.push_back(M.E[w].opp);
                w = M.E[M.E[w].opp].next;
                if (w == eo) break;
            }
        }
    }

    // ------------------------------------------------------------------------------------------------------ cost (Q5 "Cost")
    struct Best { i128 n = 0; int64_t d = 1; };
    static bool test(Frac d, int64_t lo, int64_t hi, Best& best) {
        if (cmp_frac(d.n, d.d, lo, 1) < 0 || cmp_frac(d.n, d.d, hi, 1) > 0) return false;
        const i128 a = d.n < 0 ? -d.n : d.n;
        if (cmp_frac(a, d.d, best.n, best.d) > 0) { best.n = a; best.d = d.d; }
        return true;
    }
    // cost(a -> b, chain, best), 0x204de00; seg (0x205fea0) is the same with every record read from the base array
    bool cost_(const V3& a, const V3& b, Chain ch, Best& best, bool base) const {
        if (ch.first < 0) return true;
        auto RR = [&](int32_t i) -> const Rec& { return base ? rec[i] : R_(i); };
        const Rec& F = RR(ch.first);
        const Rec& P = RR(F.prev);
        if (!test(sd(a, pt(P), pt(F)), P.elo, P.ehi, best)) return false;
        if (ch.first != ch.last) {
            int32_t ri = ch.first;
            uint8_t s = F.border;
            for (;;) {
                const Rec& r = RR(ri);
                if (!test(sd(pt(r), b, a), r.vlo, r.vhi, best)) return false;
                if (r.border != s) {
                    if (r.border) { if (!test(sd(b, pt(r), pt(RR(r.next))), r.elo, r.ehi, best)) return false; }
                    else { const Rec& Q = RR(r.prev); if (!test(sd(b, pt(Q), pt(r)), Q.elo, Q.ehi, best)) return false; }
                }
                s = r.border;
                if (r.next == ch.last) break;
                ri = r.next;
            }
        }
        const Rec& Lr = RR(ch.last);
        return test(sd(b, pt(Lr), pt(RR(Lr.next))), Lr.elo, Lr.ehi, best);
    }
    bool cost(const V3& a, const V3& b, Chain ch, Best& best) const { return cost_(a, b, ch, best, false); }
    bool seg(const V3& a, const V3& b, Chain ch, Best& best) const { return cost_(a, b, ch, best, true); }

    // ------------------------------------------------------------------------------------- final-check helpers (Q5)
    bool has_chain(int32_t g) const { return V_(g).first >= 0; }
    int32_t walk_cw(int32_t w, int32_t stop) const {    // 0x205e2c0
        while (w != stop && M.E[w].opp >= 0 && !M.feature(w)) w = M.E[M.E[w].opp].next;
        return w;
    }
    int32_t walk_ccw(int32_t w, int32_t stop) const {   // 0x205e400
        while (w != stop && M.E[w].opp >= 0 && !M.feature(w)) w = M.E[M.E[w].opp].prev;
        return w;
    }
    void freeze(int32_t g) {                            // 0x205df40
        const Chain ch = V_(g);
        int32_t r = ch.first;
        while (r != ch.last) {
            Rec Rr = R_(r);
            Rr.border = 1; Rr.elo = Rr.ehi = 0; Rr.vlo = Rr.vhi = 0;
            const int32_t nx = Rr.next;
            setR(r, Rr);
            r = nx;
        }
        Rec Lr = R_(ch.last);
        Lr.vlo = Lr.vhi = 0;
        setR(ch.last, Lr);
    }
    void split(int32_t fp, int32_t E, int32_t fq, const V3& p, const V3& c, const V3& q) {   // 0x2055c80
        const Chain ch = V_(E);
        int32_t kk;
        if (same2(c, p)) kk = ch.first;
        else if (same2(c, q)) kk = ch.last;
        else if (ch.first == ch.last) kk = ch.first;
        else {
            const int64_t qx = q.x - p.x, qy = q.y - p.y;
            const int64_t D = (c.x - p.x) * qx + (c.y - p.y) * qy;
            int32_t r = ch.first;
            for (;;) {
                const Rec& Rr = R_(r);
                if ((Rr.x - p.x) * qx + (Rr.y - p.y) * qy >= D) { kk = r; break; }
                r = Rr.next;
                if (r == ch.last) { kk = ch.last; break; }
            }
        }
        const Chain vfp = V_(fp), vfq = V_(fq);
        setV(E, NONE);
        setV(fp, {vfp.first, kk});
        setV(fq, {kk, vfq.last});
    }
    static int64_t sat48(i128 v) {
        const i128 lim = (i128)1 << 47;
        if (v >= -lim && v < lim) return (int64_t)v;
        return v < 0 ? -(int64_t)lim : (int64_t)lim - 1;
    }
    static int64_t g_(int64_t X, int64_t Y) {           // 0x2055650
        const i128 P = (i128)X * Y;
        int k = 0;
        int64_t hi = (int64_t)(P >> 64);
        const int64_t lo = (int64_t)(uint64_t)P;
        if (!((hi == 0 && lo >= 0) || (hi == -1 && lo < 0))) {       // P does not fit int64
            if (hi == 0 || hi == -1) k = 1;
            else { const uint64_t h2 = (uint64_t)(hi ^ (hi >> 63)); k = 65 - __builtin_clzll(h2); }
        }
        const float F = (float)(int64_t)(P >> k) * std::ldexp(1.0f, k);
        const int64_t r = (int64_t)std::ceil(std::sqrt(F) * 1.00000012f);
        const int64_t t = (int64_t)((uint64_t)X + (uint64_t)Y - 2 * (uint64_t)r);
        return std::max<int64_t>(0, sat48(t));
    }
    static bool shrink(int64_t& lo, int64_t& hi, Frac d) {     // inline in 0x2054be0
        const i128 fl = floordiv128(d.n, d.d == 0 ? 1 : d.d);
        if (d.n > 0) { const int64_t v = sat48(fl + 1); if (hi < v) return false; hi = g_(hi, v); }
        else { const int64_t v = sat48(fl - 1); if (v < lo) return false; lo = -g_(-lo, -v); }
        return true;
    }
    bool join(int32_t x, int32_t y, const V3& c, const V3& Sp, const V3& Tp) {      // 0x2054be0
        const Chain Vx = V_(x), Vy = V_(y);
        const V3 pA = pt(rec[chain[x].last]), pB = pt(rec[chain[y].first]);
        int32_t r = Vx.first, R1;
        do { R1 = r; r = R_(r).next; } while (r != Vx.last);
        const Rec A = R_(R1);
        const int32_t F2 = Vy.first;
        const Rec F = R_(F2);
        const int32_t Gi = F.next;
        const Rec G = R_(Gi);
        if (same2(c, pt(A)) || same2(c, pt(G))) return false;
        const Frac d1 = sd(pA, c, Sp);
        if (cmp_frac(d1.n, d1.d, A.elo, 1) < 0 || cmp_frac(d1.n, d1.d, A.ehi, 1) > 0) return false;
        const Frac d2 = sd(pB, Tp, c);
        if (cmp_frac(d2.n, d2.d, F.ehi, 1) > 0 || cmp_frac(d2.n, d2.d, F.elo, 1) < 0) return false;
        if (same2(pt(A), pA) || same2(pB, pt(G))) return false;
        const Frac d3 = sd(c, pt(A), pA), d4 = sd(c, pB, pt(G));
        int64_t lo3 = A.elo, hi3 = A.ehi, lo4 = F.elo, hi4 = F.ehi;
        if (!shrink(lo3, hi3, d3)) return false;
        if (!shrink(lo4, hi4, d4)) return false;
        const int64_t lo = std::max(lo3, lo4), hi = std::min(hi3, hi4);
        Rec nf;
        nf.prev = R1; nf.next = Gi; nf.border = F.border & 1; nf.fold = 0; nf.x = c.x; nf.y = c.y;
        nf.elo = lo; nf.ehi = hi; nf.vlo = std::max(lo, A.elo); nf.vhi = std::min(hi, A.ehi);
        setR(F2, nf);
        Rec a2 = A; a2.next = F2; a2.vlo = std::max(A.vlo, lo); a2.vhi = std::min(A.vhi, hi);
        setR(R1, a2);
        Rec g2 = R_(Gi); g2.prev = F2;
        setR(Gi, g2);
        setV(x, {Vx.first, F2});
        setV(y, Vy);
        return true;
    }
    bool link_(int32_t u, int32_t w) {                  // 0x205577c
        const Chain Cu = V_(u), Cw = V_(w);
        const int32_t Mi = R_(Cu.last).prev;
        const Rec Mr = R_(Mi), Nr = R_(Cw.first);
        if (same2(pt(Mr), pt(Nr))) return false;
        Rec m2 = Mr; m2.next = Cw.first; setR(Mi, m2);
        Rec n2 = Nr; n2.prev = Mi; setR(Cw.first, n2);
        setV(u, {Cu.first, Cw.first});
        setV(w, Cw);
        return true;
    }
    void move(int32_t src, int32_t dst) { const Chain v = V_(src); setV(dst, v); setV(src, NONE); }   // 0x205d1b0

    // side(S, O, c, &flag), 0x205d32c; returns 1 pass, 0 fail (a deferral pushes S0 and fails)
    int side(const int32_t* Sd, const int32_t* Od, const V3& c, int& flag, Best& best) {
        const int32_t E = Sd[0], fp = Sd[2], fq = Sd[5];
        auto defer = [&]() { deferred.push_back(Sd[0]); return 0; };
        if (fp == M.E[E].prev && fq == M.E[E].next) {
            const V3& r = M.S(fp);
            if (same2(c, r)) return 0;
            const Chain ch = V_(E).first < 0 ? chain[fp] : Chain{chain[fp].first, chain[E].last};
            if (!seg(r, c, ch, best)) return 0;
            if (same2(c, M.T(fq)) || !seg(c, M.T(fq), chain[fq], best)) return 0;
            setV(E, NONE); setV(fp, NONE); setV(fq, NONE);
            const bool bp = M.E[fp].opp < 0, bq = M.E[fq].opp < 0, bE = M.E[E].opp < 0;
            if (bp != bq) { if (pass1) return defer(); freeze(bp ? M.E[fq].opp : M.E[fp].opp); }
            if (bp && bq && !bE) { if (Od[3] >= 0) freeze(Od[3]); if (Od[6] >= 0) freeze(Od[6]); }
            if (bp || bq) return 1;
            if (bE) { if (pass1) return defer(); }
            else { if (Sd[3] >= 0) freeze(Sd[3]); if (Sd[6] >= 0) freeze(Sd[6]); }
            if (!M.same_data(M.E[fp].opp, M.E[fq].opp)) return 1;
            flag = 1;
            const int32_t a = walk_cw(M.E[M.E[fp].opp].next, -1), b = walk_ccw(M.E[M.E[fq].opp].prev, -1);
            if (a == M.E[fq].opp) return 1;
            if (k >= 0 && (part[a] != k || part[b] != k)) { logk.push_back(std::max(E, M.E[E].opp)); return 0; }
            return link_(b, a) ? 1 : 0;
        }
        const V3& p = M.S(E);
        const V3& q = M.T(E);
        if (V_(E).first >= 0) {
            if (R_(V_(E).first).fold || R_(V_(fq).first).fold) return 0;
            split(fp, E, fq, p, c, q);
            return 1;
        }
        if (fp < 0 && fq < 0) return 1;
        if (fp < 0) return (!same2(c, M.T(fq)) && cost(c, M.T(fq), V_(fq), best)) ? 1 : 0;
        if (fq < 0) return (!same2(c, M.S(fp)) && cost(M.S(fp), c, V_(fp), best)) ? 1 : 0;
        if (pass1) return defer();
        if (R_(V_(fp).last).fold || R_(V_(fq).first).fold) return 0;
        return join(fp, fq, c, M.S(fp), M.T(fq)) ? 1 : 0;
    }

    // finalCheck(N, c), 0x205bf60
    bool final_check(const Nb& nb, const V3& c, Best& best) {
        const int32_t* N = nb.N;
        int flagA = 0, flagB = 0;
        if (!side(N, N + 7, c, flagA, best)) return false;
        if (N[7] >= 0 && !side(N + 7, N, c, flagB, best)) return false;
        auto opp = [&](int32_t g) { return g >= 0 ? M.E[g].opp : -1; };
        const int32_t oP1 = opp(N[1]), oN4 = opp(N[4]), oN8 = N[7] >= 0 ? opp(N[8]) : -1, oN11 = N[7] >= 0 ? opp(N[11]) : -1;
        if (flagA || flagB) {
            int u = 0;
            int32_t a = -1, b = -1;
            auto defer0 = [&]() { deferred.push_back(N[0]); return false; };
            if (flagA) {
                a = walk_ccw(M.E[oP1].prev, oN11);
                if (a == oN11) {
                    bool toF = false;
                    if (oN8 < 0) toF = true;
                    else if (flagB == 0) { if (has_chain(oN11) || has_chain(oN8)) toF = true; }
                    else if (!M.same_data(oN11, oN8)) toF = true;
                    if (!toF) {
                        a = walk_ccw(M.E[oN8].prev, oN4); u = 1;
                        if (a == oN11) goto F1;
                        if (a == oN4) goto BLOCK_B;
                        goto W2;
                    }
                    u = 0;
                F1:
                    a = has_chain(oN11) ? oN11 : N[8];
                    if (a == oN4) goto BLOCK_B;
                    goto W2;
                } else if (a == oN4) goto BLOCK_B;
            W2:
                b = walk_cw(M.E[oN4].next, oN8);
                if (b == oN8) {
                    bool toG = false;
                    if (oN11 < 0) toG = true;
                    else if (flagB == 0) { if (has_chain(oN8) || has_chain(oN11)) toG = true; }
                    else if (!M.same_data(oN11, oN8)) toG = true;
                    if (!toG) {
                        b = walk_cw(M.E[oN11].next, oP1); u = 1;
                        if (b != oN8) goto CALL_A;
                    }
                    b = has_chain(oN8) ? oN8 : N[11];
                }
            CALL_A:
                if (pass1) return defer0();
                if (!join(a, b, c, M.S(a), M.T(b))) return false;
            }
        BLOCK_B:
            if (flagB && u == 0) {
                a = walk_ccw(M.E[oN8].prev, oN4);
                if (a == oN4) {
                    if (oP1 >= 0 && !has_chain(oN4) && !has_chain(oP1)) {
                        a = walk_ccw(M.E[oP1].prev, oN11);
                        if (a != oN4) goto W5;
                    }
                    a = has_chain(oN4) ? oN4 : N[1];
                }
            W5:
                b = walk_cw(M.E[oN11].next, oP1);
                if (b == oP1) {
                    if (oN4 >= 0 && !has_chain(oP1) && !has_chain(oN4)) {
                        b = walk_cw(M.E[oN4].next, oN8);
                        if (b != oP1) goto CALL_B;
                    }
                    b = has_chain(oP1) ? oP1 : N[4];
                }
            CALL_B:
                if (a != oN11 && b != oN8) {
                    if (pass1) return defer0();
                    if (!join(a, b, c, M.S(a), M.T(b))) return false;
                }
            }
        }
        // TAIL
        if (flagA) { if (oP1 >= 0) setV(oP1, NONE); if (oN4 >= 0) setV(oN4, NONE); }
        else {
            if (N[2] != N[1] && N[5] == N[4]) move(N[4], oP1);
            if (N[2] == N[1] && N[5] != N[4]) move(N[1], oN4);
        }
        if (flagB) { if (oN8 >= 0) setV(oN8, NONE); if (oN11 >= 0) setV(oN11, NONE); }
        else if (N[7] >= 0) {
            if (N[9] != N[8] && N[12] == N[11]) move(N[11], oN8);
            if (N[9] == N[8] && N[12] != N[11]) move(N[8], oN11);
        }
        return true;
    }

    // ===================================================================================== the original-surface walk (0x2051360)
    void clear_loc(int32_t e) { loc[e].end = Where(); loc[e].list.clear(); }      // clear(L): +8 = 3, the list freed; +0 kept
    // store(e, o, sLoc, eLoc, list), 0x2051080
    void store(int32_t e, int32_t o, Where sl, Where el, const std::vector<Item>& list) {
        if (e >= 0) loc[e].at = sl;
        if (o >= 0) loc[o].at = el;
        if (e > o) { loc[e].end = el; loc[e].list = list; if (o >= 0) clear_loc(o); }
        else { loc[o].end = sl; loc[o].list = list; reverse_items(loc[o].list); if (e >= 0) clear_loc(e); }
    }
    // the walk over the original surface from a location along r -> c (0x2051360; the fast test's 0x2059c60 walk is the same with a
    // hint and no list): -> false on a start of type 3, a sector with no face, or an interior crossing of an original border
    bool surf_walk(Where at, const V3& r, const V3& c, const std::vector<Item>* hintL, std::vector<Item>* list, Where& out) const {
        const int64_t dx = c.x - r.x, dy = c.y - r.y;
        int32_t F;
        i128 sn; int64_t sdn;
        size_t hi_ = 0;
        bool hint = hintL && !hintL->empty();
        switch (at.kind) {
            case 2: F = at.idx; sn = -1; sdn = 1; break;
            case 1: F = O.E[at.idx].face; sn = -1; sdn = 1; break;
            case 0: {
                int32_t b; uint8_t byte;
                sector(O, at.idx, true, dx, dy, b, byte);
                if (b != at.idx && list) list->push_back({1, at.idx, b, byte});
                if (b < 0) return false;
                F = O.E[b].face; sn = 0; sdn = 1;
                hint = false;
                break;
            }
            default: return false;
        }
        for (;;) {
            const int32_t g0 = hint ? (*hintL)[hi_].a : O.first[F];
            int32_t g = g0, took = -1;
            Hit H{};
            do {
                V3 A = O.S(g), B = O.T(g);
                if ((B.y - A.y) * dx >= dy * (B.x - A.x)) {
                    if ((B.x - A.x) * dx + (B.y - A.y) * dy < 0) std::swap(A, B);
                    Hit h;
                    if (hit(A, B, r, c, h) && cmp_frac(h.sn, h.sd, sn, sdn) > 0) { took = g; H = h; break; }
                }
                g = O.E[g].next;
            } while (g != g0);
            if (took < 0) { out = {2, F}; return true; }
            if (took != g0) hint = false;
            g = took;
            const bool atA = hit_at(H, O.S(g)), atB = !atA && hit_at(H, O.T(g));
            if (hit_one(H)) {
                if (atA || atB) {
                    const int32_t E0 = atA ? g : O.E[g].next;
                    int32_t b; uint8_t byte;
                    end_vertex_walk(O, E0, b, byte);
                    if (E0 != b && list) list->push_back({1, E0, b, byte});
                    out = {0, b};
                } else if (O.E[g].opp < 0) out = {1, g};
                else {
                    const int32_t h = plan_less(O.S(g), O.T(g)) ? g : O.E[g].opp;
                    out = {1, h};
                    if (h != g && list) list->push_back({0, g, O.E[g].opp, 0});
                }
                return true;
            }
            if (atA || atB) {
                const int32_t E0 = atA ? g : O.E[g].next;
                int32_t b; uint8_t byte;
                sector(O, E0, false, dx, dy, b, byte);
                if (E0 != b && list) list->push_back({1, E0, b, byte});
                if (b < 0) return false;
                F = O.E[b].face;
                hint = false;
            } else {
                if (O.E[g].opp < 0) return false;
                F = O.E[O.E[g].opp].face;
                if (list) list->push_back({0, g, O.E[g].opp, 0});
                if (hint && (*hintL)[hi_].kind == 0 && hi_ + 1 < hintL->size()) hi_++;
                else hint = false;
            }
            sn = H.sn; sdn = H.sd;
        }
    }
    bool walk(int32_t e) {                              // 0x2051360
        const int32_t m = std::max(e, M.E[e].opp);
        if (loc[m].end.kind != 3) return true;
        std::vector<Item> list;
        Where out;
        if (!surf_walk(loc[m].at, M.S(m), M.T(m), nullptr, &list, out)) return false;
        if (out != loc[M.E[m].next].at) return false;
        store(m, M.E[m].opp, loc[m].at, out, list);
        return true;
    }
    // the list of a working edge oriented from its start (0x2064fac): rec[g] forward if opp(g) < g, else rec[opp g] reversed
    void edge_list(int32_t g, std::vector<Item>& W) const {
        const int32_t o = M.E[g].opp;
        if (o < g) append(W, loc[g].list, false); else append(W, loc[o].list, true);
    }

    // ===================================================================================== the exact height test (0x205b0e0)
    struct Trace { int32_t key; Where st, en; std::vector<Item> list; };
    std::vector<Trace> traces;                          // the trace store (keyed by working edge)
    Trace* trace_find(int32_t g) { for (auto& t : traces) if (t.key == g) return &t; return nullptr; }
    struct FR { int32_t face; int64_t lo, hi; };
    std::vector<FR> fovl;                               // the face-range overlay
    FR& F_(int32_t f) {
        for (auto& x : fovl) if (x.face == f) return x;
        fovl.push_back({f, M.zlo[f], M.zhi[f]});
        return fovl.back();
    }
    int64_t lo = 0, hi = 0;                             // the bounds on z(c)
    struct TC { int64_t L, R; int32_t Fa, Fb; bool step; int64_t zr, zr2; V3 r, c; int64_t dx, dy; };

    void bound(const TC& t, int64_t zr, i128 z0, i128 zn, int64_t zd, i128 tn, int64_t td) {    // 0x205ed58
        if (tn == 0) {
            if ((i128)zr * zd > zn + (i128)t.R * zd || (i128)zr * zd < zn - (i128)t.L * zd) { lo = Z24; hi = -Z24; }
            return;
        }
        const i128 A = z0 + 1 - zr - t.L, B = z0 + t.R - zr;
        const i128 atn = tn < 0 ? -tn : tn, sg = tn < 0 ? -1 : 1;
        if ((i128)(lo - zr) * atn < A * td * sg) lo = clamp24(floordiv128(A * td, tn) + zr + 1);
        if ((i128)(hi - zr) * atn > B * td * sg) hi = clamp24(floordiv128(B * td, tn) + zr);
    }
    void sample(const TC& t, i128 zn, int64_t zd, i128 tn, int64_t td) {     // 0x2062198
        const i128 z0 = floordiv128(zn, zd);
        bound(t, t.zr, z0, zn, zd, tn, td);
        if (t.step) bound(t, t.zr2, z0, zn, zd, tn, td);
        FR& a = F_(t.Fa); a.lo = std::min<int64_t>(a.lo, (int64_t)z0); a.hi = std::max<int64_t>(a.hi, (int64_t)z0 + 1);
        if (t.Fb >= 0) { FR& b = F_(t.Fb); b.lo = std::min<int64_t>(b.lo, (int64_t)z0); b.hi = std::max<int64_t>(b.hi, (int64_t)z0 + 1); }
    }
    void edge_cross(const TC& t, int32_t e, const Hit& H, i128 tn, int64_t td) {     // 0x2061c70 (face overlay 8 absent: s = 0)
        const int32_t o = O.E[e].opp;
        if (o < 0 || (same3(O.S(o), O.T(e)) && same3(O.T(o), O.S(e)))) { sample(t, H.pz, H.pd, tn, td); return; }
        Hit H2;
        if (!hit(O.S(o), O.T(o), t.r, t.c, H2)) H2 = H;           // (the program does not check this result)
        // low first, high second; ties: low = H2, high = H
        if (cmp_frac(H.pz, H.pd, H2.pz, H2.pd) < 0) { sample(t, H.pz, H.pd, tn, td); sample(t, H2.pz, H2.pd, tn, td); }
        else { sample(t, H2.pz, H2.pd, tn, td); sample(t, H.pz, H.pd, tn, td); }
    }
    // vertexPass(E, d, t, mode, first), 0x2061460
    void vertex_pass(const TC& t, int32_t E, i128 tn, int64_t td, int mode, bool first, int32_t& out, uint8_t& fl, int32_t& face) {
        const int32_t vi = O.E[E].v;
        const V3& V = O.V[vi];
        sample(t, O.zmin[vi], 1, tn, td);
        if (O.zmax[vi] != O.zmin[vi]) sample(t, O.zmax[vi], 1, tn, td);
        auto Sx = [&](int32_t X) { return kd(t.dx, t.dy, V, O.T(X)) <= 0 && kd(t.dx, t.dy, V, O.S(O.E[X].prev)) >= 0; };
        auto fwd = [&](int32_t X) { return O.E[X].opp < 0 ? -1 : O.E[O.E[X].opp].next; };     // (-1 at a border: never met)
        auto rev = [&](int32_t X) { return O.E[O.E[X].prev].opp; };
        int32_t a = Sx(E) ? E : -1, b = a;
        uint8_t f10 = 1, f12 = 1;
        if (mode == 0 || (mode == 2 && a < 0) || first) {
            if (rev(E) == E) goto FIN;
            int32_t X = E;
            for (;;) {
                if (O.E[X].opp < 0) { if (!first) b = a; goto B; }
                X = fwd(X);
                if (Sx(X)) { b = X; if (first) { if (a < 0) a = X; } else goto FIN; }
                if (X == rev(E)) { if (!first) b = a; goto FIN; }
            }
        } else goto B;
    B:
        if (mode != 1 && !(b < 0 && mode == 2) && !first) goto FIN;
        if (O.E[E].prev == O.E[E].opp) goto FIN;
        {
            int32_t X = E;
            for (;;) {
                if (rev(X) < 0) goto FIN;
                X = rev(X);
                if (Sx(X)) { a = X; f10 = 0; if (first) { if (b < 0) { b = X; f12 = 0; } } else goto FIN; }
                if (X == fwd(E)) goto FIN;
            }
        }
    FIN:
        if (mode == 0) { out = b; fl = f12; }
        else if (mode == 1) { out = a; fl = f10; }
        else if (mode == 2) { if (b >= 0) { out = b; fl = f12; } else { out = a; fl = f10; } }
        else { out = -1; fl = 0; }
        face = out >= 0 ? O.E[out].face : -1;
    }
    // endVertex(E, mode), 0x20619e0
    void end_vertex(const TC& t, int32_t E, int mode, int32_t& best, uint8_t& flag) {
        const int32_t vi = O.E[E].v;
        sample(t, O.zmin[vi], 1, 1, 1);
        if (O.zmax[vi] != O.zmin[vi]) sample(t, O.zmax[vi], 1, 1, 1);
        best = E; flag = 1;
        V3 key = O.T(E);
        auto fwd = [&](int32_t X) { return O.E[X].opp < 0 ? -1 : O.E[O.E[X].opp].next; };     // (-1 at a border: never met)
        auto rev = [&](int32_t X) { return O.E[O.E[X].prev].opp; };
        if (mode >= 3) return;
        bool to_rev = mode == 1;
        if (mode == 0 || mode == 2) {
            if (rev(E) != E) {
                int32_t X = E;
                for (;;) {
                    if (O.E[X].opp < 0) { if (mode == 2) to_rev = true; break; }
                    X = fwd(X);
                    if (!plan_less(key, O.T(X))) { key = O.T(X); best = X; }
                    if (X == rev(E)) break;
                }
            }
        }
        if (!to_rev) return;
        if (O.E[E].prev == O.E[E].opp) return;
        int32_t X = E;
        for (;;) {
            if (rev(X) < 0) break;
            X = rev(X);
            if (plan_less(O.T(X), key)) { key = O.T(X); best = X; flag = 0; }
            if (X == fwd(E)) break;
        }
    }
    // trace(start, r -> c, mode), 0x205f2a0 -> false: the end is {3}
    void trace(const TC& t, Where start, int mode, const std::vector<Item>* hintL, std::vector<Item>& list, Where& end) {
        list.clear();
        int32_t face = -1;
        i128 tn; int64_t td;
        size_t hi_ = 0;
        bool hint = false;
        switch (start.kind) {
            case 0: {
                const int32_t E = start.idx;
                int32_t out; uint8_t fl;
                vertex_pass(t, E, 0, 1, mode, true, out, fl, face);
                if (out != E) list.push_back({1, E, out, fl});
                if (face < 0) { end = {3, -1}; return; }
                tn = 0; td = 1;
                break;
            }
            case 1: face = O.E[start.idx].face; tn = -1; td = 1; hint = hintL && !hintL->empty(); break;
            case 2: face = start.idx; tn = -1; td = 1; hint = hintL && !hintL->empty(); break;
            default: end = {3, -1}; return;
        }
        for (;;) {
            const int32_t e0 = hint ? (*hintL)[hi_].a : O.first[face];
            int32_t e = e0, took = -1;
            Hit H{};
            do {
                if (cross2(t.dx, t.dy, O.T(e).x - O.S(e).x, O.T(e).y - O.S(e).y) >= 0) {
                    V3 a = O.S(e), b = O.T(e);
                    if ((b.x - a.x) * t.dx + (b.y - a.y) * t.dy < 0) std::swap(a, b);
                    Hit h;
                    if (hit(a, b, t.r, t.c, h) && cmp_frac(h.sn, h.sd, tn, td) > 0) {
                        if (e != e0) hint = false;
                        took = e; H = h; break;
                    }
                }
                e = O.E[e].next;
            } while (e != e0);
            if (took < 0) { end = {2, face}; return; }
            e = took;
            tn = H.sn; td = H.sd;
            const bool atA = hit_at(H, O.S(e)), atB = !atA && hit_at(H, O.T(e));
            if (hit_one(H)) {
                if (atA || atB) {
                    const int32_t E = atA ? e : O.E[e].next;
                    int32_t best; uint8_t fl;
                    end_vertex(t, E, mode, best, fl);
                    if (best != E) list.push_back({1, E, best, fl});
                    end = {0, best};
                    return;
                }
                edge_cross(t, e, H, 1, 1);
                const int32_t o = O.E[e].opp;
                const int32_t kk = o < 0 ? e : (plan_less(O.S(e), O.T(e)) ? e : o);
                end = {1, kk};
                if (kk != e) list.push_back({0, e, o, 0});
                return;
            }
            if (atA || atB) {
                const int32_t E = atA ? e : O.E[e].next;
                int32_t out; uint8_t fl;
                vertex_pass(t, E, tn, td, mode, false, out, fl, face);
                if (out != E) list.push_back({1, E, out, fl});
                hint = false;
                if (face < 0) { end = {3, -1}; return; }
                continue;
            }
            edge_cross(t, e, H, tn, td);
            if (hint && (*hintL)[hi_].kind == 0 && hi_ + 1 < hintL->size()) hi_++;
            else hint = false;
            if (O.E[e].opp < 0) { end = {3, -1}; return; }
            list.push_back({0, e, O.E[e].opp, 0});
            face = O.E[O.E[e].opp].face;
        }
    }
    // srange(pt, face), 0x2053980: the original surface's z at a plan point of an original face
    bool srange(const V3& p, int32_t face, int64_t& zl, int64_t& zh) const {
        const int32_t f0 = O.first[face];
        const V3& A = O.S(f0);
        for (int32_t e = O.E[f0].next; e != O.E[f0].prev; e = O.E[e].next) {
            const V3 &B = O.S(e), &Cc = O.T(e);
            if (cross(A, B, p) >= 0 && cross(B, Cc, p) >= 0 && cross(Cc, A, p) >= 0) {
                const int64_t ux = B.x - A.x, uy = B.y - A.y, uz = B.z - A.z, wx = Cc.x - A.x, wy = Cc.y - A.y, wz = Cc.z - A.z;
                const i128 nx = (i128)uy * wz - (i128)uz * wy, ny = (i128)uz * wx - (i128)ux * wz, nz = (i128)ux * wy - (i128)uy * wx;
                if (nz == 0) continue;
                // z = A.z - (nx (p.x - A.x) + ny (p.y - A.y)) / nz
                const i128 num = (i128)A.z * nz - nx * (p.x - A.x) - ny * (p.y - A.y);
                const i128 z = floordiv128(num, nz);
                zl = zh = (int64_t)z;
                return true;
            }
        }
        zl = zh = 0;
        return false;                                   // the program asserts (garbage)
    }
    void init_range(int32_t f) {                        // 0x2060dbc
        int64_t l = 0x7fffff, h = -0x7fffff;
        for (int32_t ed : {f, M.E[f].prev}) {
            const Where w = loc[ed].at;
            const int32_t fx = O.face_of(w);
            int64_t a = 0, b = 0;
            if (fx >= 0) srange(M.S(ed), fx, a, b);
            l = std::min(l, a); h = std::max(h, b);
        }
        FR& x = F_(M.E[f].face); x.lo = l; x.hi = h;
    }
    std::vector<Item> hint_of(int32_t f) const {        // rec[max(f, opp f)]'s list, reversed when opp(f) >= f
        const int32_t o = M.E[f].opp, m = std::max(f, o);
        std::vector<Item> L2 = loc[m].list;
        if (o >= f) reverse_items(L2);
        return L2;
    }
    bool trace_in(const Nb& nb, int32_t f, const V3& c, Where& locC) {     // 0x2062484
        const int32_t* N = nb.N;
        TC t;
        t.L = L; t.R = R; t.r = M.S(f); t.c = c; t.dx = c.x - t.r.x; t.dy = c.y - t.r.y;
        t.Fa = M.E[f].face; t.zr = t.r.z;
        int32_t tt = M.E[f].opp;
        if (tt >= 0 && tt == N[4]) tt = M.E[N[1]].opp; else if (tt >= 0 && tt == N[11]) tt = M.E[N[8]].opp;     // (a border f keeps -1)
        int mode;
        if (tt >= 0) { t.zr2 = M.T(tt).z; t.step = t.zr2 != t.zr; t.Fb = M.E[tt].face; mode = 2; }
        else { t.step = false; t.zr2 = 0; t.Fb = -1; mode = 0; }
        const std::vector<Item> hint = hint_of(f);
        Trace tr; tr.key = f; tr.st = loc[f].at;
        trace(t, loc[f].at, mode, &hint, tr.list, tr.en);
        if (locC.kind != -1) { if (tr.en != locC) return false; } else locC = tr.en;
        Trace* x = trace_find(f);
        if (x) *x = tr; else traces.push_back(tr);
        return hi >= lo;
    }
    bool trace_out(int32_t g, const V3& c, Where& locC) {
        TC t;
        t.L = L; t.R = R; t.r = M.T(g); t.c = c; t.dx = c.x - t.r.x; t.dy = c.y - t.r.y;
        t.Fa = M.E[g].face; t.Fb = -1; t.step = false; t.zr = t.r.z; t.zr2 = 0;
        Trace tr; tr.key = g;
        Where en;
        trace(t, loc[M.E[g].next].at, 1, nullptr, tr.list, en);
        reverse_items(tr.list);
        tr.st = en; tr.en = loc[M.E[g].next].at;
        if (locC.kind != -1) { if (en != locC) return false; } else locC = en;
        Trace* x = trace_find(g);
        if (x) *x = tr; else traces.push_back(tr);
        return hi >= lo;
    }

    // newTri's lists and flood
    int merge_items(Item& X, const Item& Y) const {     // 0x20649ac: 0 both vanish, 1 Y absorbed into X, 2 keep both
        if (X.kind == 0 && Y.kind == 0) return X.b == Y.a ? 0 : 2;
        if (!(X.kind == 1 && Y.kind == 1 && X.b == Y.a)) return 2;
        if (X.byte == Y.byte) { X.b = Y.b; return X.a != X.b ? 1 : 0; }
        auto step = [&](int32_t o) { return X.byte ? O.E[O.E[o].prev].opp : O.E[O.E[o].opp].next; };
        int32_t o = step(X.b);
        for (int guard = 0; guard < 1 << 20; guard++) {
            if (o == X.a && o == Y.b) return 0;
            if (o == X.a) { X = {1, X.a, Y.b, Y.byte}; return 1; }
            if (o == Y.b) { X.b = Y.b; return 1; }
            o = step(o);
        }
        return 2;
    }
    void append(std::vector<Item>& W, const std::vector<Item>& items, bool reversed) const {
        std::vector<Item> it2 = items;
        if (reversed) reverse_items(it2);
        size_t s = 0;
        if (!W.empty() && !it2.empty()) {
            const int r = merge_items(W.back(), it2[0]);
            if (r == 0) { W.pop_back(); s = 1; }
            else if (r == 1) s = 1;
        }
        for (size_t i = s; i < it2.size(); i++) W.push_back(it2[i]);
    }
    void close_loop(std::vector<Item>& W) const {       // 0x2064ff4
        const size_t n = W.size();
        if (n < 2) return;
        const int r = merge_items(W[n - 1], W[0]);
        if (r == 2) return;
        if (r == 1) { if (n - 1) W[0] = W[n - 1]; W.resize(n - 1); }
        else { if (n - 2) W[0] = W[n - 2]; W.resize(n - 2); }
    }
    std::vector<int32_t> mark;                          // ctx+0xe8, over the original edges
    struct TI { int32_t k; uint8_t fl; bool live; };
    std::vector<TI> tset;
    size_t thead = 0;
    void toggle(int32_t a, int32_t b) {                 // 0x2063030
        const int32_t kk = std::max(a, b);
        if (mark[kk] >= 0) { tset[mark[kk]].live = false; mark[kk] = -1; return; }
        mark[kk] = (int32_t)tset.size();
        tset.push_back({kk, (uint8_t)(b <= a), true});
    }
    void clear_set() { for (auto& x : tset) if (x.live) mark[x.k] = -1; tset.clear(); thead = 0; }
    bool rot_next(int32_t x) {                          // 0x2065100
        int32_t y = O.E[x].next;
        while (y != O.E[x].opp) {
            toggle(y, O.E[y].opp);
            if (O.E[y].opp < 0) return false;
            y = O.E[O.E[y].opp].next;
        }
        return true;
    }
    bool rot_prev(int32_t x) {                          // 0x20651a0
        int32_t y = O.E[x].prev;
        while (y != O.E[x].opp) {
            toggle(O.E[y].opp, y);
            if (O.E[y].opp < 0) return false;
            y = O.E[O.E[y].opp].prev;
        }
        return true;
    }
    struct Tri { V3 c, A, B; FR acc; };
    void plane_bound(const Tri& T, int32_t vi, int64_t zv) {    // 0x205e974
        const V3 &A = T.A, &B = T.B, &c = T.c, &V = O.V[vi];
        const int64_t D = cross2(B.x - A.x, B.y - A.y, c.x - A.x, c.y - A.y);
        const int64_t wc = cross2(B.x - A.x, B.y - A.y, V.x - A.x, V.y - A.y);
        if (!(D >= 1 && wc >= 1 && (uint64_t)wc <= (uint64_t)D)) return;
        int64_t den = cross2(c.x - V.x, c.y - V.y, B.x - A.x, B.y - A.y);
        int64_t sn = cross2(A.x - V.x, A.y - V.y, c.x - V.x, c.y - V.y);
        if (den == 0) return;
        if (den < 0) { den = -den; sn = -sn; }
        if (sn < 0 || sn > den) return;
        const i128 zPn = (i128)A.z * den + (i128)sn * (B.z - A.z);
        const i128 zP0 = floordiv128(zPn, den);
        const i128 nl = (i128)D * (zv - L - zP0 - 1) + (i128)wc * zP0;     // FL = nl / wc
        const i128 nh = (i128)D * (zv + R - zP0) + (i128)wc * (zP0 + 1);  // FH = nh / wc
        if ((i128)lo * wc < nl) lo = clamp24(floordiv128(nl, wc) + 1);
        if ((i128)hi * wc > nh) hi = clamp24(floordiv128(nh, wc));
    }
    void eval_v(Tri& T, int32_t vi) {                   // 0x2063210
        T.acc.lo = std::min(T.acc.lo, O.zmin[vi]); T.acc.hi = std::max(T.acc.hi, O.zmax[vi]);
        plane_bound(T, vi, O.zmin[vi]);
        if (O.zmax[vi] != O.zmin[vi]) plane_bound(T, vi, O.zmax[vi]);
    }
    bool new_tri(const Nb& nb, int32_t g, const V3& c) {      // 0x20627e0
        const int32_t* N = nb.N;
        const int32_t o = M.E[g].opp;
        int32_t key = o;
        bool rev = true;
        if (o < 0) { key = g; rev = false; }
        else if (o == N[1]) { key = M.E[N[4]].opp; if (key < 0) { key = g; rev = false; } }
        else if (o == N[8]) { key = M.E[N[11]].opp; if (key < 0) { key = g; rev = false; } }
        std::vector<Item> W;
        Trace* t1 = trace_find(key);
        if (t1) append(W, t1->list, rev);
        const int32_t ng = M.E[g].next;
        if (!walk(ng)) return false;
        edge_list(ng, W);
        Trace* t3 = trace_find(M.E[g].prev);
        if (t3) append(W, t3->list, false);
        close_loop(W);
        Tri T;
        T.c = c; T.A = M.T(g); T.B = M.T(ng);
        T.acc = F_(M.E[g].face);
        if (mark.size() < O.E.size()) mark.resize(O.E.size(), -1);
        for (const Item& it : W) {
            if (it.kind == 0) { toggle(it.a, it.b); continue; }
            const int32_t vi = O.E[it.a].v;
            eval_v(T, vi);
            if (it.a == it.b) continue;
            const V3& V = O.V[vi];
            const int64_t wx = O.S(O.E[it.a].prev).x - V.x, wy = O.S(O.E[it.a].prev).y - V.y;
            bool seen = false;
            int32_t x = it.a;
            for (;;) {
                if (O.E[x].opp < 0) { clear_set(); return false; }
                toggle(x, O.E[x].opp);
                x = O.E[O.E[x].opp].next;
                const int64_t ux = O.T(x).x - V.x, uy = O.T(x).y - V.y;
                const int64_t cr = cross2(wx, wy, ux, uy), dot = wx * ux + wy * uy;
                if (cr > 0 || (cr == 0 && dot < 0)) seen = true;
                else if (seen) { clear_set(); return false; }
                if (x == it.b) break;
            }
        }
        while (thead < tset.size()) {
            if (NSDBG && tset.size() > 4 * O.E.size() + 100) {
                FILE* fo = std::fopen("ns_dump.txt", "w");
                std::fprintf(fo, "c %lld %lld %lld\nA %lld %lld %lld\nB %lld %lld %lld\n", (long long)c.x, (long long)c.y, (long long)c.z,
                             (long long)T.A.x, (long long)T.A.y, (long long)T.A.z, (long long)T.B.x, (long long)T.B.y, (long long)T.B.z);
                for (const Item& it : W) {
                    const V3 &s1 = O.S(it.a), &t1 = O.T(it.a);
                    std::fprintf(fo, "item %d %d %d %d  a: %lld %lld -> %lld %lld", it.kind, it.a, it.b, it.byte, (long long)s1.x, (long long)s1.y, (long long)t1.x, (long long)t1.y);
                    if (it.b >= 0) { const V3 &s2 = O.S(it.b), &t2 = O.T(it.b); std::fprintf(fo, "  b: %lld %lld -> %lld %lld", (long long)s2.x, (long long)s2.y, (long long)t2.x, (long long)t2.y); }
                    std::fprintf(fo, "\n");
                }
                std::fclose(fo);
                std::fprintf(stderr, "flood runaway at g %d, dumped\n", g); std::fflush(stderr); std::abort();
            }
            const TI x = tset[thead++];
            if (!x.live) continue;
            mark[x.k] = -1;
            if (x.fl == 0) {
                eval_v(T, O.E[x.k].v);
                if (!rot_prev(x.k) && O.E[x.k].opp >= 0) rot_next(O.E[x.k].opp);
            } else {
                eval_v(T, O.end(x.k));
                if (!rot_next(x.k) && O.E[x.k].opp >= 0) rot_prev(O.E[x.k].opp);
            }
        }
        tset.clear(); thead = 0;
        FR& fa = F_(M.E[g].face);
        fa.lo = T.acc.lo; fa.hi = T.acc.hi;
        return hi >= lo;
    }
    bool exact(const Nb& nb, const V3& c, int64_t& zc, Where& locC) {
        const int32_t* N = nb.N;
        fovl.clear();
        traces.clear();
        for (int32_t f : nb.inP) if (f != N[1]) init_range(f);
        for (int32_t f : nb.inQ) if (f != N[8]) init_range(f);
        lo = -Z24; hi = Z24;
        locC = {-1, -1};
        for (int32_t f : nb.inP) if (f != N[1] && !trace_in(nb, f, c, locC)) return false;
        for (int32_t f : nb.inQ) if (f != N[8] && !trace_in(nb, f, c, locC)) return false;
        int32_t g = N[6];
        if (g >= 0 && g == N[4]) g = M.E[N[1]].opp;
        if (g >= 0 && !trace_out(g, c, locC)) return false;
        g = N[13];
        if (g >= 0 && g == N[11]) g = M.E[N[8]].opp;
        if (g >= 0 && !trace_out(g, c, locC)) return false;
        if (locC.kind == 3 || locC.kind == -1) return false;
        const int32_t Fc = O.face_of(locC);
        int64_t sl, sh;
        srange(c, Fc, sl, sh);
        lo = std::max(lo, sh - L); hi = std::min(hi, sl + R);
        if (hi < lo) return false;
        for (int32_t f : nb.inP) if (f != N[1]) { FR& x = F_(M.E[f].face); x.lo = std::min(x.lo, sl); x.hi = std::max(x.hi, sh); }
        for (int32_t f : nb.inQ) if (f != N[8]) { FR& x = F_(M.E[f].face); x.lo = std::min(x.lo, sl); x.hi = std::max(x.hi, sh); }
        for (int32_t gg : nb.outP) if (gg != N[11] && !new_tri(nb, gg, c)) return false;
        for (int32_t gg : nb.outQ) if (gg != N[4] && !new_tri(nb, gg, c)) return false;
        if (hi < lo) return false;
        zc = floordiv(lo + hi, 2);
        return true;
    }

    // ===================================================================================== Init extras
    void reflex_clip() {                                // 0x201b1c0: the input's faces with a strictly reflex corner cut in place
        for (int32_t i = 0; i < (int32_t)M.E.size(); i++) {
            if (M.E[i].face < 0) continue;
            const V3 &A = M.S(M.E[i].prev), &B = M.S(i), &Cc = M.T(i);
            if ((B.y - A.y) * (Cc.x - B.x) > (Cc.y - B.y) * (B.x - A.x)) { earclip(M, M.E[i].face); reflex++; }
        }
    }
    int64_t reflex = 0;
    void zranges() {                                    // 0x204c500: per original vertex the [min, max] z of its topological fan
        const int32_t nv = (int32_t)O.V.size(), ne = (int32_t)O.E.size();
        O.zmin.assign(nv, 0x7fffff); O.zmax.assign(nv, -0x7fffff);
        std::vector<uint8_t> visited(ne, 0);
        std::vector<int32_t> list;
        for (int32_t e = 0; e < ne; e++) {
            if (visited[e]) continue;
            visited[e] = 1;
            list.assign(1, O.E[e].v);
            int64_t lo = O.S(e).z, hi = lo;
            auto add = [&](int32_t g) {
                visited[g] = 1;
                const int32_t v = O.E[g].v;
                if (std::find(list.begin(), list.end(), v) != list.end()) return;
                list.push_back(v);
                lo = std::min(lo, O.V[v].z); hi = std::max(hi, O.V[v].z);
            };
            int32_t g = e;
            bool ccw = false;
            for (;;) {
                if (O.E[g].opp < 0) { ccw = true; break; }
                g = O.E[O.E[g].opp].next;
                if (g == e) break;
                add(g);
            }
            if (ccw) {
                int32_t x = O.E[e].prev;
                for (;;) { const int32_t o = O.E[x].opp; if (o < 0) break; add(o); x = O.E[o].prev; }
            }
            for (int32_t v : list) { O.zmin[v] = std::min(O.zmin[v], lo); O.zmax[v] = std::max(O.zmax[v], hi); }
        }
    }

    // ===================================================================================== mitre (0x20584e0)
    bool mitre(const int32_t* Ns, const V3& p, const V3& q, V3& out) const {
        const int32_t a = Ns[2], b = Ns[5];
        if (a < 0 || b < 0) return false;
        const V3 &Sa = M.S(a), &Ea = M.T(a), &Sb = M.S(b), &Eb = M.T(b);
        const int64_t dAx = Ea.x - Sa.x, dAy = Ea.y - Sa.y, dBx = Eb.x - Sb.x, dBy = Eb.y - Sb.y, wx = Sa.x - Sb.x, wy = Sa.y - Sb.y;
        const int64_t den0 = dAy * dBx - dAx * dBy;
        if (den0 == 0) return false;
        int64_t tn = dBy * wx - dBx * wy;
        if (den0 < 0) tn = -tn;
        const int64_t d = den0 < 0 ? -den0 : den0;
        const i128 Xn = (i128)tn * dAx + (i128)d * Sa.x, Yn = (i128)tn * dAy + (i128)d * Sa.y;
        const i128 X = floordiv128(2 * Xn + d, 2 * (i128)d), Y = floordiv128(2 * Yn + d, 2 * (i128)d);
        const i128 LIM = (i128)1 << 23;
        if (X < -LIM || X >= LIM || Y < -LIM || Y >= LIM) return false;
        const int64_t lim = 1 << 23;
        auto ok = [&](int64_t x, int64_t y) {
            return dAy * (x - Sa.x) <= dAx * (y - Sa.y) && dBy * (x - Sb.x) <= dBx * (y - Sb.y) && x >= -lim && x < lim && y >= -lim && y < lim;
        };
        int64_t px = (int64_t)X, py = (int64_t)Y;
        if (!ok(px, py)) {
            bool found = false;
            for (int r = 1; r <= 7 && !found; r++)
                for (int ddx = -r; ddx <= r && !found; ddx++)
                    for (int ddy = -r; ddy <= r; ddy++)
                        if (ok(px + ddx, py + ddy)) { px += ddx; py += ddy; found = true; break; }
            if (!found) return false;
        }
        out = {px, py, floordiv(p.z + q.z, 2)};
        return true;
    }

    // ===================================================================================== the candidate test (0x2058e20)
    int64_t why[12] = {0};
    bool evaluate(const Nb& nb, const V3& c, bool skipP, bool skipQ, Best& best) {
        const int32_t* N = nb.N;
        if (N[3] >= 1 && N[3] == N[6]) return false;
        auto turn = [&](int32_t g) { const V3 &W = M.S(M.E[g].prev), &U = M.T(g); return cross2(c.x - W.x, c.y - W.y, U.x - W.x, U.y - W.y) > 0; };
        if (!skipP) {
            for (int32_t g : nb.outP) if (g != N[11]) {
                if (!turn(g)) { why[6]++; return false; }
                if (g != N[12] && !cost(c, M.T(g), V_(g), best)) { why[7]++; return false; }
            }
            for (int32_t g : nb.inP) if (g != N[1] && g != N[2] && !cost(M.S(g), c, V_(g), best)) { why[8]++; return false; }
        }
        if (!skipQ) {
            for (int32_t g : nb.outQ) if (g != N[4]) {
                if (!turn(g)) { why[6]++; return false; }
                if (g != N[5] && !cost(c, M.T(g), V_(g), best)) return false;
            }
            for (int32_t g : nb.inQ) if (g != N[8] && g != N[9] && !cost(M.S(g), c, V_(g), best)) return false;
        }
        if (!final_check(nb, c, best)) { why[5]++; return false; }
        auto changed = [&](int32_t g) { for (auto& pr : covl) if (pr.first == g) return true; return false; };
        for (int32_t g : nb.inP) if (g != N[1] && changed(g) && !cost(M.S(g), c, V_(g), best)) return false;
        for (int32_t g : nb.inQ) if (g != N[8] && changed(g) && !cost(M.S(g), c, V_(g), best)) return false;
        for (int32_t g : nb.outP) if (g != N[11] && changed(g) && !cost(c, M.T(g), V_(g), best)) return false;
        for (int32_t g : nb.outQ) if (g != N[4] && changed(g) && !cost(c, M.T(g), V_(g), best)) return false;
        return true;
    }

    // ===================================================================================== the fast height test (0x2059c60)
    bool fast(const Nb& nb, const V3& c, Where& out) {
        const int32_t* N = nb.N;
        int64_t zmin = 0x7fffff, zmax = -0x7fffff;
        for (const auto* lst : {&nb.outP, &nb.outQ})
            for (int32_t g : *lst) { zmin = std::min(zmin, M.zlo[M.E[g].face]); zmax = std::max(zmax, M.zhi[M.E[g].face]); }
        const int64_t l = zmax - L, h = zmin + R;
        if (!(l <= c.z && c.z <= h)) return false;
        for (const auto* lst : {&nb.inP, &nb.inQ})
            for (int32_t f : *lst) {
                const int64_t z1 = M.S(f).z, z2 = M.S(M.E[f].prev).z;
                if (!(l <= z1 && z1 <= h && l <= z2 && z2 <= h)) return false;
            }
        for (const auto* lst : {&nb.outP, &nb.outQ})
            for (int32_t g : *lst) { FR& x = F_(M.E[g].face); x.lo = zmin; x.hi = zmax; }
        const int32_t n1 = N[1], o1 = M.E[n1].opp;
        std::vector<Item> hint;
        Where hend;
        if (std::max(n1, o1) == n1) { hint = loc[n1].list; hend = loc[n1].end; }
        else { hint = loc[o1].list; reverse_items(hint); hend = loc[o1].at; }
        if (hend.kind == 3) hint.clear();
        return surf_walk(loc[n1].at, M.S(n1), c, &hint, nullptr, out);
    }

    // ===================================================================================== apply (0x205aae0), glue, reset
    int64_t V0 = 0, slot = 0;
    int64_t collapses = 0, three = 0, refused_height = 0;
    void glue(const int32_t* n) {                       // 0x205cfd0
        const int32_t x = n[0], nx = M.E[x].next, pv = M.E[x].prev, Fx = M.E[x].face;
        const int32_t a = M.E[nx].opp, b = M.E[pv].opp;
        if (a >= 0 && b >= 0) {
            M.E[a].opp = b; M.E[b].opp = a;
            if (k >= 0) { if (part[a] != k) part[b] = part[a]; else if (part[b] != k) part[a] = part[b]; }
        } else if (a >= 0) M.E[a].opp = -1;
        else if (b >= 0) M.E[b].opp = -1;
        M.E[x].face = M.E[nx].face = M.E[pv].face = -1;
        M.first[Fx] = -1;
    }
    void reset(const int32_t* N) {                      // 0x205bd28
        for (int i : {0, 1, 4}) if (N[i] >= 0) clear_loc(N[i]);
        if (N[7] >= 0) for (int i : {7, 8, 11}) if (N[i] >= 0) clear_loc(N[i]);
    }
    void apply(const Nb& nb, const V3& c, Where cl, bool isfast) {
        const int32_t* N = nb.N;
        int32_t ref;
        if (k >= 0) {
            const int64_t at = V0 + S * k + slot;
            if ((int64_t)M.V.size() <= at) M.V.resize(at + 1, V3{0, 0, 0});     // (the program grows the pool to V0 + E at Init)
            M.V[at] = c; ref = (int32_t)at; slot++;
        } else { ref = (int32_t)M.V.size(); M.V.push_back(c); }
        for (int32_t g : nb.outP) if (g != N[11]) M.E[g].v = ref;
        for (int32_t g : nb.outQ) if (g != N[4]) M.E[g].v = ref;
        glue(N);
        if (N[7] >= 0) glue(N + 7);
        if (isfast) {
            for (int32_t g : nb.outP) if (g != N[11]) { loc[g].at = cl; clear_loc(g); }
            for (int32_t g : nb.outQ) if (g != N[4]) { loc[g].at = cl; clear_loc(g); }
            for (int32_t f : nb.inP) if (f != N[1]) clear_loc(f);
            for (int32_t f : nb.inQ) if (f != N[8]) clear_loc(f);
        } else {
            for (int64_t i = (int64_t)traces.size() - 1; i >= 0; i--) {
                const Trace& t = traces[i];
                store(t.key, M.E[t.key].opp, t.st, t.en, t.list);
            }
        }
        reset(N);
        for (const FR& x : fovl) { M.zlo[x.face] = x.lo; M.zhi[x.face] = x.hi; }
        commit_view();
        for (int32_t f : nb.inP) if (f != N[1]) requeue(f);
        for (int32_t f : nb.inQ) if (f != N[8]) requeue(f);
        for (int32_t g : nb.outP) if (g != N[11]) requeue(g);
        for (int32_t g : nb.outQ) if (g != N[4]) requeue(g);
        collapses++;
    }
    void three_borders(const Nb& nb) {                  // 0x20596c0
        const int32_t* N = nb.N;
        drop_view();
        for (int i : {0, 1, 4}) setV(N[i], NONE);
        if (N[7] >= 0) for (int i : {7, 8, 11}) setV(N[i], NONE);
        glue(N);
        if (N[7] >= 0) glue(N + 7);
        reset(N);
        commit_view();
        three++;
    }

    // ===================================================================================== the collapse loop (0x20576c0)
    Nb nb;
    int64_t ncalls = 0;
    void collapse(int32_t e) {
        if (NSDBG && (++ncalls % 2000) == 0) { std::fprintf(stderr, "k %d calls %lld collapses %lld\n", k, (long long)ncalls, (long long)collapses); std::fflush(stderr); }
        if (k >= 0 && part[e] != k) return;
        neighbourhood(e, nb);
        const int32_t* N = nb.N;
        if (N[7] >= 0) {                                // allowCorridorCollapse = false (0x2057dd8)
            if (N[3] != -1 && N[5] != -1) { why[0]++; return; }
            if (N[2] != -1 && N[6] != -1) { why[1]++; return; }
            if (N[2] != -1 && N[5] != -1 && !M.feature(e)) { why[2]++; return; }
        }
        const V3 p = M.S(e), q = M.T(e);
        V3 cands[5];
        int nc = 0;
        cands[nc++] = p; cands[nc++] = q;
        cands[nc++] = {floordiv(p.x + q.x, 2), floordiv(p.y + q.y, 2), floordiv(p.z + q.z, 2)};
        V3 m;
        if (mitre(N, p, q, m)) cands[nc++] = m;
        if (N[7] >= 0 && mitre(N + 7, p, q, m)) cands[nc++] = m;
        bool have = false;
        Best best;
        V3 bc{};
        std::vector<std::pair<int32_t, Rec>> brov;
        std::vector<std::pair<int32_t, Chain>> bcov;
        for (int i = 0; i < nc; i++) {
            const V3& c = cands[i];
            drop_view();
            Best cst;
            if (evaluate(nb, c, same2(c, p), same2(c, q), cst)) {
                if (!have || cmp_frac(cst.n, cst.d, best.n, best.d) < 0) { best = cst; bc = c; brov = rovl; bcov = covl; }
                have = true;
            }
        }
        drop_view();
        if (!have) { why[3]++; return; }
        auto op = [&](int32_t g) { return M.E[g].opp; };
        if (op(N[1]) < 0 && op(N[4]) < 0 && (N[7] < 0 || (op(N[8]) < 0 && op(N[11]) < 0))) { three_borders(nb); return; }
        rovl = brov; covl = bcov;
        traces.clear(); fovl.clear();
        Where cl;
        if (fast(nb, bc, cl)) { apply(nb, bc, cl, true); return; }
        int64_t z;
        if (exact(nb, bc, z, cl)) { bc.z = z; apply(nb, bc, cl, false); return; }
        drop_view();
        refused_height++;
    }
    void run(int32_t kk) {                              // 0x20575e0
        k = kk; slot = 0;
        deferred.clear(); logk.clear();
        pass1 = 1; init_queue();
        for (int32_t e; (e = pop()) >= 0;) collapse(e);
        pass1 = 0;
        deferred_queue();
        for (int32_t e; (e = pop()) >= 0;) collapse(e);
        if (kk >= 0) logs[kk] = logk;
    }
    void take_logs() {                                  // between rounds and at the start of Final
        for (int32_t kk = 0; kk < numParts; kk++) {
            for (int32_t e : logs[kk]) {
                if (M.E[e].face >= 0) part[e] = -1;
                if (M.E[e].opp >= 0) part[M.E[e].opp] = -1;
            }
            logs[kk].clear();
        }
    }
    void rounds() {
        link.assign(M.E.size(), -2);
        for (int32_t kk = 0; kk < numParts; kk += 2) run(kk);
        if (!O.first.empty()) { take_logs(); widen(3); }
        for (int32_t kk = 1; kk < numParts; kk += 2) run(kk);
        if (!O.first.empty()) take_logs();
        run(-1);
    }

    // ===================================================================================== the flood shared by newTri, flips and merges
    // flood(list, test) (simplify.md Q5 "Flip and merge"): the toggle set seeded from the loop's items, then FIFO over the inside;
    // test(V) is called for every vertex item (before its a == b check) and every vertex reached. -> false: a sweep failed
    template <class Test> bool flood(const std::vector<Item>& W, Test test) {
        if (mark.size() < O.E.size()) mark.resize(O.E.size(), -1);
        for (const Item& it : W) {
            if (it.kind == 0) { toggle(it.a, it.b); continue; }
            if (it.kind != 1) continue;
            const int32_t vi = O.E[it.a].v;
            test(vi);
            if (it.a == it.b) continue;
            const V3& V = O.V[vi];
            const int64_t wx = O.S(O.E[it.a].prev).x - V.x, wy = O.S(O.E[it.a].prev).y - V.y;
            bool seen = false;
            int32_t x = it.a;
            for (;;) {
                if (O.E[x].opp < 0) { clear_set(); return false; }
                toggle(x, O.E[x].opp);
                x = O.E[O.E[x].opp].next;
                const int64_t ux = O.T(x).x - V.x, uy = O.T(x).y - V.y;
                const int64_t cr = cross2(wx, wy, ux, uy), dot = wx * ux + wy * uy;
                if (cr > 0 || (cr == 0 && dot < 0)) seen = true;
                else if (seen) { clear_set(); return false; }
                if (x == it.b) break;
            }
        }
        while (thead < tset.size()) {
            const TI x = tset[thead++];
            if (!x.live) continue;
            mark[x.k] = -1;
            if (x.fl == 0) {
                test(O.E[x.k].v);
                if (!rot_prev(x.k) && O.E[x.k].opp >= 0) rot_next(O.E[x.k].opp);
            } else {
                test(O.end(x.k));
                if (!rot_next(x.k) && O.E[x.k].opp >= 0) rot_prev(O.E[x.k].opp);
            }
        }
        tset.clear(); thead = 0;
        return true;
    }

    // ===================================================================================== Delaunay flips (0x2066ee0 -> 0x2065240)
    int64_t flips = 0, merges = 0;
    struct CD { V3 c, d; bool ok; };
    // zTest(Pt = z / w, s), 0x2067c28: pass iff Pt - L <= z_line(s) <= Pt + R
    void ztest(CD& t, i128 pz, int64_t pw, i128 sn, int64_t sd) const {
        const i128 zl = (i128)t.c.z * sd + (i128)(t.d.z - t.c.z) * sn;
        if ((pz + (i128)R * pw) * sd < zl * pw) t.ok = false;
        if (zl * pw < (pz - (i128)L * pw) * sd) t.ok = false;
    }
    void vtest_cd(CD& t, int32_t vi, i128 sn, int64_t sd) const {
        ztest(t, O.zmin[vi], 1, sn, sd);
        if (O.zmax[vi] != O.zmin[vi]) ztest(t, O.zmax[vi], 1, sn, sd);
    }
    void edge_test(CD& t, int32_t g, const Hit& P, i128 sn, int64_t sd) const {      // 0x2067700, overlay 8 absent
        const int32_t o = O.E[g].opp;
        if (o < 0 || (same3(O.S(o), O.T(g)) && same3(O.T(o), O.S(g)))) { ztest(t, P.pz, P.pd, sn, sd); return; }
        Hit P2;
        if (!hit(O.S(o), O.T(o), t.c, t.d, P2)) P2 = P;           // (its result is not checked)
        const bool plow = P.pz * P2.pd < P2.pz * P.pd;
        const Hit &lo_ = plow ? P : P2, &hi_ = plow ? P2 : P;
        ztest(t, lo_.pz, lo_.pd, sn, sd);
        ztest(t, hi_.pz, hi_.pd, sn, sd);
    }
    // walkCD: walk() along c -> d with height tests; -> false on a hard failure; t.ok cleared by a failed test
    bool walk_cd(CD& t, Where at, std::vector<Item>& list, Where& out) const {
        const int64_t dx = t.d.x - t.c.x, dy = t.d.y - t.c.y;
        int32_t F;
        i128 sn; int64_t sdn;
        switch (at.kind) {
            case 2: F = at.idx; sn = -1; sdn = 1; break;
            case 1: F = O.E[at.idx].face; sn = -1; sdn = 1; break;
            case 0: {
                int32_t b; uint8_t byte;
                vtest_cd(t, O.E[at.idx].v, 0, 1);
                sector(O, at.idx, true, dx, dy, b, byte);
                if (b != at.idx) list.push_back({1, at.idx, b, byte});
                if (b < 0) return false;
                F = O.E[b].face; sn = 0; sdn = 1;
                break;
            }
            default: return false;
        }
        for (;;) {
            const int32_t g0 = O.first[F];
            int32_t g = g0, took = -1;
            Hit H{};
            do {
                V3 A = O.S(g), B = O.T(g);
                if ((B.y - A.y) * dx >= dy * (B.x - A.x)) {
                    if ((B.x - A.x) * dx + (B.y - A.y) * dy < 0) std::swap(A, B);
                    Hit h;
                    if (hit(A, B, t.c, t.d, h) && cmp_frac(h.sn, h.sd, sn, sdn) > 0) { took = g; H = h; break; }
                }
                g = O.E[g].next;
            } while (g != g0);
            if (took < 0) { out = {2, F}; return true; }
            g = took;
            sn = H.sn; sdn = H.sd;
            const bool atA = hit_at(H, O.S(g)), atB = !atA && hit_at(H, O.T(g));
            if (hit_one(H)) {
                if (atA || atB) {
                    const int32_t E0 = atA ? g : O.E[g].next;
                    vtest_cd(t, O.E[E0].v, 1, 1);
                    int32_t b; uint8_t byte;
                    end_vertex_walk(O, E0, b, byte);
                    if (E0 != b) list.push_back({1, E0, b, byte});
                    out = {0, b};
                } else {
                    edge_test(t, g, H, sn, sdn);
                    if (O.E[g].opp < 0) out = {1, g};
                    else {
                        const int32_t h = plan_less(O.S(g), O.T(g)) ? g : O.E[g].opp;
                        out = {1, h};
                        if (h != g) list.push_back({0, g, O.E[g].opp, 0});
                    }
                }
                return true;
            }
            if (atA || atB) {
                const int32_t E0 = atA ? g : O.E[g].next;
                vtest_cd(t, O.E[E0].v, sn, sdn);
                int32_t b; uint8_t byte;
                sector(O, E0, false, dx, dy, b, byte);
                if (E0 != b) list.push_back({1, E0, b, byte});
                if (b < 0) return false;
                F = O.E[b].face;
            } else {
                edge_test(t, g, H, sn, sdn);
                if (O.E[g].opp < 0) return false;
                F = O.E[O.E[g].opp].face;
                if (F < 0) return false;
                list.push_back({0, g, O.E[g].opp, 0});
            }
        }
    }
    // the plane test of the flip floods (0x20537b0): z = floor(N / D) of the plane (A, B, C) at V; D == 0: no test
    void flip_test(CD& t, int32_t vi, const V3& A, const V3& B, const V3& C) const {
        const V3& V = O.V[vi];
        const int64_t D = cross(A, B, C);
        if (D == 0) return;
        const i128 N = (i128)A.z * D + (i128)(B.z - A.z) * cross(A, V, C) + (i128)(C.z - A.z) * cross(A, B, V);
        const i128 z = floordiv128(N, D);
        if (!(O.zmax[vi] - L <= z && z <= O.zmin[vi] + R)) t.ok = false;
    }
    void flip(int32_t e) {                              // 0x2065240
        const int32_t o = M.E[e].opp;
        const int32_t ne = M.E[e].next, pe = M.E[e].prev, no = M.E[o].next, po = M.E[o].prev;
        if (!M.same_data(e, o)) return;
        if (M.S(e).z != M.S(no).z || M.S(ne).z != M.S(o).z) return;
        const V3 &p = M.S(e), &q = M.T(e), &c = M.S(pe), &d = M.S(po);
        {   // incircle (0x2053370): rows (c - d), (p - d), (q - d); flip only when d is strictly inside circle(c, p, q)
            const int64_t ax = c.x - d.x, ay = c.y - d.y, bx = p.x - d.x, by = p.y - d.y, cx = q.x - d.x, cy = q.y - d.y;
            const i128 wa = (i128)ax * ax + (i128)ay * ay, wb = (i128)bx * bx + (i128)by * by, wc = (i128)cx * cx + (i128)cy * cy;
            const i128 det = (i128)ax * ((i128)by * wc - (i128)cy * wb) - (i128)bx * ((i128)ay * wc - (i128)cy * wa)
                           + (i128)cx * ((i128)ay * wb - (i128)by * wa);
            if (!(det > 0)) return;
        }
        CD t{c, d, true};
        std::vector<Item> cdl;
        Where out;
        if (!walk_cd(t, loc[pe].at, cdl, out)) return;
        if (!t.ok || out != loc[po].at) return;
        if (!walk(ne) || !walk(pe) || !walk(no) || !walk(po)) return;
        {
            std::vector<Item> W;
            append(W, cdl, false); edge_list(po, W); edge_list(ne, W); close_loop(W);
            if (!flood(W, [&](int32_t vi) { flip_test(t, vi, c, d, q); })) return;
        }
        {
            std::vector<Item> W;
            append(W, cdl, true); edge_list(pe, W); edge_list(no, W); close_loop(W);
            if (!flood(W, [&](int32_t vi) { flip_test(t, vi, c, p, d); })) return;
        }
        if (!t.ok) return;
        store(e, o, loc[pe].at, out, cdl);
        const int32_t fe = M.E[e].face, fo = M.E[o].face;
        M.E[e].v = M.E[pe].v; M.E[e].next = po; M.E[e].prev = ne;
        M.E[ne].prev = po; M.E[ne].next = e;
        M.E[po].prev = e; M.E[po].next = ne;
        M.E[ne].face = M.E[po].face = fe; M.first[fe] = e;
        M.E[o].v = M.E[po].v;
        M.E[o].next = pe; M.E[o].prev = no;
        M.E[pe].prev = o; M.E[pe].next = no;
        M.E[no].prev = pe; M.E[no].next = o;
        M.E[pe].face = M.E[no].face = fo; M.first[fo] = o;
        flips++;
        for (int32_t g : {ne, pe, no, po}) if (M.E[g].opp >= 0) requeue(g);
    }

    // ===================================================================================== merging into convex faces (0x2068620)
    struct Plane { int64_t nx, ny, nz; i128 d; V3 a; };       // n . (x - a) + d = 0 (ours: kept relative to a corner, the same plane)
    Plane plane_of(const std::vector<V3>& cs, bool high) const {      // 0x2067fc0
        int64_t best = high ? -0x7fffff : 0x7fffff;
        int ai = -1;
        for (int i = 0; i < (int)cs.size(); i++) if (high ? cs[i].z > best : cs[i].z < best) { best = cs[i].z; ai = i; }
        const V3 A = ai < 0 ? V3{0, 0, 0} : cs[ai];
        auto pick = [&](const int64_t* d1) {
            i128 bn = ((i128)1 << 49) - 1, bd = 1;
            int idx = -1;
            for (int i = 0; i < (int)cs.size(); i++) {
                const int64_t dx = cs[i].x - A.x, dy = cs[i].y - A.y;
                if ((uint32_t)(dx | dy) == 0) continue;
                if (d1 && dx * d1[1] == dy * d1[0]) continue;
                const i128 dz = cs[i].z - A.z, dz2 = dz * dz, dxy2 = (i128)dx * dx + (i128)dy * dy;
                if (dz2 * bd - bn * dxy2 < 0) { bn = dz2; bd = dxy2; idx = i; }
            }
            return idx;
        };
        Plane P{};
        const int i1 = ai < 0 ? -1 : pick(nullptr);
        if (i1 < 0) return P;                           // ours: no corner off the apex (simplify.md: unreachable, a guess); nz = 0 refuses
        const int64_t d1[3] = {cs[i1].x - A.x, cs[i1].y - A.y, cs[i1].z - A.z};
        const int i2 = pick(d1);
        if (i2 < 0) return P;
        const int64_t d2[3] = {cs[i2].x - A.x, cs[i2].y - A.y, cs[i2].z - A.z};
        P.nx = d1[1] * d2[2] - d1[2] * d2[1]; P.ny = d1[2] * d2[0] - d1[0] * d2[2]; P.nz = d1[0] * d2[1] - d1[1] * d2[0];
        if (P.nz < 0) { P.nx = -P.nx; P.ny = -P.ny; P.nz = -P.nz; }
        P.a = A;
        i128 m = 0;
        bool first = true;
        for (const V3& c : cs) {
            const i128 v = (i128)P.nx * (c.x - A.x) + (i128)P.ny * (c.y - A.y) + (i128)P.nz * (c.z - A.z);
            if (first || (high ? v > m : v < m)) { m = v; first = false; }
        }
        P.d = -m;
        return P;
    }
    // z_plane(P.xy) - P.z as num / den (0x20541c0 / 0x2054310), P = (X, Y, Z) / D
    static void zdiff(const Plane& P, i128 X, i128 Y, i128 Z, int64_t D, i128& num, i128& den) {
        const i128 S = (i128)P.nx * (X - (i128)P.a.x * D) + (i128)P.ny * (Y - (i128)P.a.y * D) + (i128)P.nz * (Z - (i128)P.a.z * D) + (i128)D * P.d;
        num = -S; den = (i128)D * P.nz;                 // D > 0, nz > 0
    }
    bool ctest(const Plane& hi_, const Plane& lo_, const Hit& P) const {      // 0x2069dac: P.z - zlo <= L and zhi - P.z <= R
        i128 n1, d1, n2, d2;
        zdiff(lo_, P.px, P.py, P.pz, P.pd, n1, d1);
        zdiff(hi_, P.px, P.py, P.pz, P.pd, n2, d2);
        return -n1 <= (i128)L * d1 && n2 <= (i128)R * d2;
    }
    bool vtest(const Plane& hi_, const Plane& lo_, int32_t vi) const {      // 0x2069efc
        const V3& V = O.V[vi];
        i128 rn, rd;
        zdiff(lo_, V.x, V.y, O.zmax[vi], 1, rn, rd);
        if (-rn >= 0 && -rn > (i128)L * rd) return false;
        zdiff(hi_, V.x, V.y, O.zmin[vi], 1, rn, rd);
        if (rn < 0) return true;
        return rn <= (i128)R * rd;
    }
    void merge(int32_t e) {                             // 0x2068620
        const int32_t o = M.E[e].opp;
        if (o < 0) return;
        if (!M.same_data(e, o)) return;
        auto convex = [&](int32_t a, int32_t b, int32_t c2) {
            const V3 &A = M.S(a), &B = M.S(b), &Cc = M.S(c2);
            const int64_t l = (B.x - A.x) * (Cc.y - A.y), r = (B.y - A.y) * (Cc.x - A.x);
            if (l > r) return true;
            if (l < r) return false;
            return (B.x - A.x) * (Cc.x - B.x) + (B.y - A.y) * (Cc.y - B.y) >= 1;
        };
        if (!convex(M.E[e].prev, M.E[o].next, M.E[M.E[o].next].next)) return;
        if (!convex(M.E[o].prev, M.E[e].next, M.E[M.E[e].next].next)) return;
        std::vector<V3> cs;
        { int32_t g = e; do { cs.push_back(M.S(g)); g = M.E[g].next; } while (g != e); }
        { int32_t g = o; do { cs.push_back(M.S(g)); g = M.E[g].next; } while (g != o); }
        const Plane hi_ = plane_of(cs, true), lo_ = plane_of(cs, false);
        if (hi_.nz == 0 || lo_.nz == 0) return;
        bool bad = false;
        std::vector<Item> tmp;
        for (int32_t side : {e, o}) {
            for (int32_t g = M.E[side].next; g != side; g = M.E[g].next) {
                if (!walk(g)) return;
                const int32_t m = std::max(g, M.E[g].opp);
                for (const Item& it : loc[m].list) {
                    if (it.kind != 0) continue;
                    const int32_t h = it.a;
                    Hit P;
                    if (cross_hit(O.S(h), O.T(h), M.S(g), M.T(g), P) && !ctest(hi_, lo_, P)) bad = true;
                    const int32_t oh = O.E[h].opp;
                    if (oh >= 0 && !(same3(O.S(oh), O.T(h)) && same3(O.T(oh), O.S(h))))
                        if (cross_hit(O.S(oh), O.T(oh), M.S(g), M.T(g), P) && !ctest(hi_, lo_, P)) bad = true;
                }
                edge_list(g, tmp);
            }
        }
        close_loop(tmp);
        if (bad) return;
        if (!flood(tmp, [&](int32_t vi) { if (!vtest(hi_, lo_, vi)) bad = true; })) return;
        if (bad) return;
        const int32_t ne = M.E[e].next, pe = M.E[e].prev, no = M.E[o].next, po = M.E[o].prev;
        const int32_t fe = M.E[e].face, fo = M.E[o].face;
        M.E[pe].next = no; M.E[no].prev = pe;
        M.E[po].next = ne; M.E[ne].prev = po;
        for (int32_t g = no; M.E[g].face == fo; g = M.E[g].next) M.E[g].face = fe;
        M.first[fe] = ne; M.first[fo] = -1;
        M.E[e].face = M.E[o].face = -1;
        merges++;
        int32_t g = ne;
        do { requeue(g); g = M.E[g].next; } while (g != ne);
    }
    // 0x2053cd0: 0x2053eb0's den != 0 branch only (parallel edges never hit), closed on both
    static bool cross_hit(const V3& A, const V3& B, const V3& C, const V3& D, Hit& h) {
        const int64_t ux = B.x - A.x, uy = B.y - A.y, wx = D.x - C.x, wy = D.y - C.y;
        const int64_t den = wx * uy - wy * ux;
        if (den == 0) return false;
        return hit(A, B, C, D, h);
    }
    void interior_queue() {                             // 0x20635a0(queue, 1)
        std::vector<int32_t> list;
        for (int32_t i = 0; i < (int32_t)M.E.size(); i++)
            if (M.E[i].face >= 0 && M.E[i].opp >= 0 && lex_less(M.S(i), M.T(i))) list.push_back(i);
        link.assign(M.E.size(), -2);
        build(list);
    }
    void finish() {
        k = -1;
        interior_queue();
        for (int32_t e; (e = pop()) >= 0;) flip(e);
        interior_queue();
        for (int32_t e; (e = pop()) >= 0;) merge(e);
    }
    // the output numbering (Q5 "Output", 0x204c120 / 0x204c3a0): live edges in ascending index; vertices numbered the first time
    // they start an edge in that order. Faces keep ascending order (ns_fetch skips dead ones).
    std::vector<int32_t> enum_, vnum;
    int64_t nlive = 0, nvert = 0;
    void number() {
        enum_.assign(M.E.size(), -1); vnum.assign(M.V.size(), -1);
        for (size_t e = 0; e < M.E.size(); e++) {
            if (M.E[e].face < 0) continue;
            enum_[e] = (int32_t)nlive++;
            if (vnum[M.E[e].v] < 0) vnum[M.E[e].v] = (int32_t)nvert++;
        }
    }
};
}  // namespace
}  // namespace ns

using namespace ns;

extern "C" {
// a simplification run: the canonical mesh (V (nv, 3): x, y seen from above, z up; faces fs/fn into ev, opp; per face its data ints
// and limit pair) and the settings L, R, C (quanta) -> a handle
__declspec(dllexport) void* ns_begin(int64_t nv, const int64_t* V, int64_t nf, const int64_t* fs, const int64_t* fn, const int64_t* ev,
                                     const int64_t* opp, const int32_t* fd0, const int32_t* fd1, const int32_t* v1, const int32_t* v2,
                                     int64_t L, int64_t R, int64_t C) {
    Simp* S = new Simp();
    S->L = L; S->R = R; S->C = C;
    Work& M = S->M;
    M.V.resize(nv);
    for (int64_t i = 0; i < nv; i++) M.V[i] = {V[i * 3], V[i * 3 + 1], V[i * 3 + 2]};
    int64_t ne = nf ? fs[nf - 1] + fn[nf - 1] : 0;
    M.E.resize(ne);
    M.first.resize(nf); M.fd0.assign(fd0, fd0 + nf); M.fd1.assign(fd1, fd1 + nf); M.v1.assign(v1, v1 + nf); M.v2.assign(v2, v2 + nf);
    M.zlo.resize(nf); M.zhi.resize(nf);
    for (int64_t f = 0; f < nf; f++) {
        M.first[f] = (int32_t)fs[f];
        for (int64_t i = 0; i < fn[f]; i++) {
            int64_t e = fs[f] + i;
            M.E[e] = {(int32_t)ev[e], (int32_t)f, (int32_t)(fs[f] + (i + fn[f] - 1) % fn[f]), (int32_t)(fs[f] + (i + 1) % fn[f]), (int32_t)opp[e]};
        }
    }
    // Init (simplify.md Q5 "Init"), in the program's order
    S->reflex_clip();                                   // 2: the input's reflex faces cut in place
    const int32_t ne0 = (int32_t)M.E.size(), nf0 = (int32_t)M.first.size();
    S->surface((int32_t)nv, ne0);                       // 3: the working mesh is a copy of the input (orig keeps it)
    S->records(ne0);                                    // 4: records from orig
    S->folds();
    S->locate_all();                                    // 5: every edge {0, canonical out-edge of its start}
    S->zranges();                                       // 6
    for (int32_t f = 0; f < nf0; f++) earclip(M, f);    // 8
    S->locate_new(ne0);                                 // 9: the new edges copy a fan neighbour's record
    S->chain.resize(M.E.size(), NONE);                  // 10
    S->ranges();                                        // 11
    S->stacked();                                       // 13
    S->partitions(ne0);                                 // 14
    S->V0 = (int64_t)M.V.size();                        // 15
    M.V.resize(S->V0 + M.E.size(), V3{0, 0, 0});
    // the collapse rounds and the final pass
    S->rounds();
    S->finish();                                        // flips, then merges (Q5 "Output": 0x2066ee0, 0x2069320)
    S->number();
    return S;
}

// counts: faces, edges, vertices, unclipped faces, stack merges, new stack vertices, collapses, three-border deletions, collapses
// refused by the height test, reflex input faces
__declspec(dllexport) void ns_counts(void* h, int64_t* out) {
    Simp* S = (Simp*)h;
    int64_t nf = 0;
    for (int32_t f : S->M.first) nf += f >= 0;
    out[0] = nf; out[1] = S->nlive; out[2] = S->nvert; out[3] = S->M.unclipped;
    out[4] = S->stack_merges; out[5] = S->stack_new; out[6] = S->collapses; out[7] = S->three; out[8] = S->refused_height; out[9] = S->reflex; out[10] = S->flips; out[11] = S->merges;
    if (NSDBG) { std::fprintf(stderr, "why"); for (int i = 0; i < 12; i++) std::fprintf(stderr, " %lld", (long long)S->why[i]); std::fprintf(stderr, "\n"); }
}

__declspec(dllexport) int64_t ns_corners(void* h) {
    Simp* S = (Simp*)h;
    int64_t n = 0;
    for (int32_t f0 : S->M.first) if (f0 >= 0) { int32_t e = f0; do { n++; e = S->M.E[e].next; } while (e != f0); }
    return n;
}

__declspec(dllexport) void ns_fetch(void* h, int64_t* cnt, int64_t* xyz, int32_t* fd, int64_t* eid, int64_t* opp, int64_t* vid) {
    Simp* S = (Simp*)h;
    const Work& M = S->M;
    int64_t a = 0, b = 0;
    for (size_t f = 0; f < M.first.size(); f++) {
        int32_t f0 = M.first[f];
        if (f0 < 0) continue;
        int64_t c = 0;
        int32_t e = f0;
        do {
            const V3& p = M.V[M.E[e].v];
            xyz[a * 3] = p.x; xyz[a * 3 + 1] = p.y; xyz[a * 3 + 2] = p.z; eid[a] = S->enum_[e]; vid[a] = S->vnum[M.E[e].v];
            opp[a] = M.E[e].opp >= 0 ? S->enum_[M.E[e].opp] : -1;
            a++; c++; e = M.E[e].next;
        } while (e != f0);
        cnt[b] = c; fd[b * 2] = M.fd0[f]; fd[b * 2 + 1] = M.fd1[f]; b++;
    }
}

__declspec(dllexport) void ns_free(void* h) { delete (Simp*)h; }
}

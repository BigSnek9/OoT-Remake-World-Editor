// The walk map generator's SIMPLIFICATION, shared parts (tasks/walkmap/simplify.md, Havok's step as linked into the game's program).
// Included by native/navsimp.cpp only. Every rule names its place in the program (simplify.md Q5, "proven" unless marked); the few that
// are ours or still guesses are marked so.
//
// Coordinates: (x, y) seen from above and z the height, integers in 1/128 m quanta (oot/navgen.py's Mesh keeps them as x, z, y).
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace ns {
typedef __int128 i128;
typedef unsigned __int128 u128;

struct V3 { int64_t x, y, z; };
struct Edge { int32_t v, face, prev, next, opp; };      // v: start corner; opp -1 at a border

inline int64_t cross2(int64_t ax, int64_t ay, int64_t bx, int64_t by) { return ax * by - ay * bx; }
inline int64_t cross(const V3& o, const V3& a, const V3& b) { return (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x); }
inline bool plan_less(const V3& a, const V3& b) { return a.x != b.x ? a.x < b.x : a.y < b.y; }
inline bool lex_less(const V3& a, const V3& b) {         // (x, y, z), strict
    if (a.x != b.x) return a.x < b.x;
    if (a.y != b.y) return a.y < b.y;
    return a.z < b.z;
}
inline bool same3(const V3& a, const V3& b) { return a.x == b.x && a.y == b.y && a.z == b.z; }
inline bool same2(const V3& a, const V3& b) { return a.x == b.x && a.y == b.y; }

inline int64_t floordiv(int64_t a, int64_t b) { int64_t q = a / b; return (a % b != 0 && ((a < 0) != (b < 0))) ? q - 1 : q; }
inline i128 floordiv128(i128 a, i128 b) { i128 q = a / b; return (a % b != 0 && ((a < 0) != (b < 0))) ? q - 1 : q; }

// a/b against c/d exactly (b, d >= 0; products up to 192 bits): -1, 0, 1
inline int cmp_frac(i128 a, int64_t b, i128 c, int64_t d) {
    // a·d against c·b
    int sa = (a > 0) - (a < 0), sc = (c > 0) - (c < 0);
    int sad = (b == 0 && d == 0) ? 0 : 1;
    if (!sad) return 0;
    int s1 = d == 0 ? 0 : sa, s2 = b == 0 ? 0 : sc;
    if (s1 != s2) return s1 < s2 ? -1 : 1;
    if (s1 == 0) return 0;
    u128 ua = sa < 0 ? (u128)0 - (u128)a : (u128)a, uc = sc < 0 ? (u128)0 - (u128)c : (u128)c;
    auto mul = [](u128 x, uint64_t y, uint64_t o[3]) {
        u128 lo = (u128)(uint64_t)x * y;
        u128 hi = (u128)(uint64_t)(x >> 64) * y + (lo >> 64);
        o[0] = (uint64_t)lo; o[1] = (uint64_t)hi; o[2] = (uint64_t)(hi >> 64);
    };
    uint64_t p[3], q[3];
    mul(ua, (uint64_t)d, p); mul(uc, (uint64_t)b, q);
    int r = 0;
    for (int i = 2; i >= 0 && r == 0; i--) if (p[i] != q[i]) r = p[i] < q[i] ? -1 : 1;
    return s1 > 0 ? r : -r;
}

struct Frac { i128 n; int64_t d; };                     // n / d, d >= 0

// sd(P, A -> B), 0x2053670: the signed squared distance to a segment; > 0: P right of A -> B; cross == 0 gives +D
inline Frac sd(const V3& P, const V3& A, const V3& B) {
    int64_t dx = B.x - A.x, dy = B.y - A.y, px = P.x - A.x, py = P.y - A.y;
    int64_t cr = px * dy - py * dx, dot = px * dx + py * dy, dd = dx * dx + dy * dy;
    i128 D; int64_t den;
    if (dot < 0) { D = (i128)(px * px + py * py); den = 1; }
    else if ((uint64_t)dd >= (uint64_t)dot) { D = (i128)cr * cr; den = dd; }
    else { int64_t qx = P.x - B.x, qy = P.y - B.y; D = (i128)(qx * qx + qy * qy); den = 1; }
    return {cr < 0 ? -D : D, den};
}

// ----------------------------------------------------------------------------------------------------------- the meshes
struct Mesh {
    std::vector<V3> V;
    std::vector<Edge> E;
    std::vector<int32_t> first;                         // a face's first edge (-1: gone)
    std::vector<int32_t> fd0, fd1;                      // face data ints 0 and 1 (simplify.md "Features")
    std::vector<int32_t> v1, v2;                        // face overlay 7, the limit pair (quanta)
    int32_t end(int32_t e) const { return E[E[e].next].v; }
    const V3& S(int32_t e) const { return V[E[e].v]; }  // start point
    const V3& T(int32_t e) const { return V[E[E[e].next].v]; }   // end point
    // feature(w): a border, or a face-data change (0x2054500, 0x2064040; face data = 2 ints, so len(A) >= 1 always)
    bool feature(int32_t w) const {
        int32_t o = E[w].opp;
        if (o < 0) return true;
        int32_t a = E[w].face, b = E[o].face;
        return fd0[a] != fd0[b] || fd1[a] != fd1[b];
    }
    bool same_data(int32_t a, int32_t b) const {        // 0x205e540 on edges a, b
        int32_t fa = E[a].face, fb = E[b].face;
        return fd0[fa] == fd0[fb] && fd1[fa] == fd1[fb];
    }
};
}  // namespace ns

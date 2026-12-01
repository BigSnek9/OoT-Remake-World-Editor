// The original surface (simplify.md Q5 "Original surface"): the faces before the ear clip, and where on them each working edge starts,
// with the walks over them. Included by native/navsimp.cpp only. All rules are the program's (proven) unless marked.
#pragma once
#include "navsimp_core.h"

namespace ns {
// a point where a ray meets an original edge, 0x2053eb0: P = (px, py, pz) / pd, s = sn / sd along the ray
struct Hit { i128 px, py, pz; int64_t pd; i128 sn; int64_t sd; };
inline bool hit_at(const Hit& h, const V3& P) {           // P == the point, in x, y and z
    return h.px == (i128)P.x * h.pd && h.py == (i128)P.y * h.pd && h.pz == (i128)P.z * h.pd;
}
inline bool hit_one(const Hit& h) { return h.sn == (i128)h.sd; }

// hit(A, B, C, D), 0x2053eb0: A -> B an original edge (3D), C -> D the ray (plan); all bounds inclusive
inline bool hit(const V3& A, const V3& B, const V3& C, const V3& D, Hit& h) {
    const int64_t ux = B.x - A.x, uy = B.y - A.y, wx = D.x - C.x, wy = D.y - C.y;
    const int64_t den = wx * uy - wy * ux;
    if (den != 0) {
        const int64_t sg = den < 0 ? -1 : 1, ad = den < 0 ? -den : den;
        const int64_t acx = A.x - C.x, acy = A.y - C.y;
        const int64_t tn = sg * (acx * wy - acy * wx);
        const int64_t sn = sg * (acx * uy - acy * ux);
        if (tn < 0 || tn > ad || sn < 0 || sn > ad) return false;
        h.pd = ad;
        h.px = (i128)A.x * ad + (i128)tn * ux;
        h.py = (i128)A.y * ad + (i128)tn * uy;
        h.pz = (i128)A.z * ad + (i128)tn * (B.z - A.z);
        h.sn = sn; h.sd = ad;
        return true;
    }
    // parallel: no hit unless collinear
    if ((C.x - A.x) * uy != ux * (C.y - A.y)) return false;
    {   // D on A -> B: P = D in plan, its z along A -> B (code 0x2053f50); s = 1
        const bool ya = A.x == B.x;
        const int64_t ua = ya ? uy : ux, da = ya ? (D.y - A.y) : (D.x - A.x);
        const int64_t m = ua < 0 ? -ua : ua, k = ua < 0 ? -da : da;
        if (k >= 0 && k <= m) {
            h.pd = m;
            h.px = (i128)A.x * m + (i128)k * ux;
            h.py = (i128)A.y * m + (i128)k * uy;
            h.pz = (i128)A.z * m + (i128)k * (B.z - A.z);
            h.sn = 1; h.sd = 1;
            return true;
        }
    }
    {   // else B on C -> D: P = B, s = u / |(D - C)[axis']|
        const bool ya = C.x == D.x;
        const int64_t wa = ya ? wy : wx, ba = ya ? (B.y - C.y) : (B.x - C.x);
        const int64_t m = wa < 0 ? -wa : wa, u = wa < 0 ? -ba : ba;
        if (u >= 0 && u <= m) {
            h.pd = 1; h.px = B.x; h.py = B.y; h.pz = B.z;
            h.sn = u; h.sd = m;
            return true;
        }
    }
    return false;
}

struct Item { int32_t kind, a, b; uint8_t byte; };         // {0, e, opp e} crosses original edge e; {1, a, b, byte} passes start(a)
inline void reverse_items(std::vector<Item>& L) {
    std::reverse(L.begin(), L.end());
    for (Item& it : L) { std::swap(it.a, it.b); if (it.kind == 1) it.byte ^= 1; }
}
struct Where { int32_t kind = 3, idx = -1; };                // 0 an original vertex (its chosen out-edge), 1 an edge, 2 a face, 3 none
inline bool operator==(const Where& a, const Where& b) { return a.kind == b.kind && a.idx == b.idx; }
inline bool operator!=(const Where& a, const Where& b) { return !(a == b); }
struct Loc { Where at; Where end; std::vector<Item> list; };  // per working edge (ctx+0x218); end.kind 3: not cached

struct Orig {                                               // the original mesh (ctx+0x18)
    std::vector<V3> V;
    std::vector<Edge> E;
    std::vector<int32_t> first;
    std::vector<int64_t> zmin, zmax;                        // each original vertex's z range (ctx+0x1e0)
    std::vector<int32_t> canon;                             // each vertex's chosen out-edge (0x2051ee0)
    int32_t end(int32_t e) const { return E[E[e].next].v; }
    const V3& S(int32_t e) const { return V[E[e].v]; }
    const V3& T(int32_t e) const { return V[E[E[e].next].v]; }
    int32_t cw(int32_t o) const { return E[E[o].opp].next; }       // next(opp o): the next out-edge clockwise
    int32_t face_of(const Where& w) const { return w.kind == 2 ? w.idx : (w.kind == 0 || w.kind == 1) ? E[w.idx].face : -1; }
};

// cross(d, P - v) as the program writes it: (P.y - v.y) d.x - d.y (P.x - v.x)
inline int64_t kd(int64_t dx, int64_t dy, const V3& v, const V3& P) { return (P.y - v.y) * dx - dy * (P.x - v.x); }

// sector(g, start), 0x2052920: which face round start(g) the direction d leaves into -> (b, byte), b = -1 none
inline void sector(const Orig& O, int32_t g, bool start, int64_t dx, int64_t dy, int32_t& b, uint8_t& byte) {
    const V3& v = O.S(g);
    auto has = [&](int32_t o) { return kd(dx, dy, v, O.T(o)) <= 0 && kd(dx, dy, v, O.S(O.E[o].prev)) >= 0; };
    const int32_t stop = O.E[O.E[g].prev].opp;
    b = -1; byte = 1;
    if (!start) {
        if (has(g)) { b = g; byte = 1; return; }
        if (stop == g) return;
        int32_t o = g;
        for (;;) {
            if (O.E[o].opp < 0) goto CCW;
            o = O.cw(o);
            if (has(o)) { b = o; byte = 1; return; }
            if (o == stop) return;
        }
    CCW:
        if (O.E[g].prev == O.E[g].opp) return;
        {
            int32_t i = O.E[g].prev;
            for (;;) {
                if (O.E[i].opp < 0) return;
                int32_t o2 = O.E[i].opp;
                if (has(o2)) { b = o2; byte = 0; return; }
                i = O.E[o2].prev;
                if (i == O.E[g].opp) return;
            }
        }
    }
    int32_t firstH = has(g) ? g : -1, last = firstH;
    if (stop == g) { b = firstH; byte = 1; return; }
    {
        int32_t o = g;
        bool border = false;
        for (;;) {
            if (O.E[o].opp < 0) { border = true; break; }
            o = O.cw(o);
            if (has(o)) { last = o; if (firstH < 0) firstH = o; }
            if (o == stop) break;
        }
        if (!border || last >= 0) { b = last; byte = 1; return; }
    }
    // at a border with no holding face clockwise: the first counter-clockwise from g
    if (O.E[g].prev == O.E[g].opp) return;
    int32_t i = O.E[g].prev;
    for (;;) {
        if (O.E[i].opp < 0) return;
        int32_t o2 = O.E[i].opp;
        if (has(o2)) { b = o2; byte = 0; return; }
        i = O.E[o2].prev;
        if (i == O.E[g].opp) return;
    }
}

// endVertex(g), 0x2052d60: at the vertex start(g), the out-edge with the least end in plan -> (b, byte)
inline void end_vertex_walk(const Orig& O, int32_t g, int32_t& b, uint8_t& byte) {
    b = g; byte = 1;
    if (O.E[O.E[g].prev].opp == g) return;
    V3 best = O.T(g);
    const int32_t stop = O.E[O.E[g].prev].opp;
    int32_t o = g;
    bool border = false;
    for (;;) {
        if (O.E[o].opp < 0) { border = true; break; }
        o = O.cw(o);
        const V3& t = O.T(o);
        if (!plan_less(best, t)) { best = t; b = o; byte = 1; }      // <=lex: ties go to the later edge
        if (o == stop) break;
    }
    if (!border) return;
    int32_t i = O.E[g].prev;
    for (;;) {
        if (O.E[i].opp < 0) return;
        int32_t o2 = O.E[i].opp;
        const V3& t = O.T(o2);
        if (plan_less(t, best)) { best = t; b = o2; byte = 0; }
        i = O.E[o2].prev;
        if (i == O.E[g].opp) return;
    }
}
}  // namespace ns

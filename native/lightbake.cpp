// The light baker's ray tracer (oot/lightbake.py loads it as oot/lightbake.dll; native/build_lightbake.sh builds it).
// A bounding volume hierarchy over triangles (binned surface-area splits, leaves of up to 4), and three queries, each over many points
// on every core:
//   lb_occluded  any hit along each ray (shadow and sky rays),
//   lb_closest   the nearest hit: distance, triangle, barycentric u v,
//   lb_sky       for each point, the sky over a set of directions in one go: visible directions as order-1 spherical harmonics
//                (L0 = sum Y00 dw, L1 = sum 0.4886 w dw in the order y, z, x), the occlusion within a radius, and the share of a set of
//                sun directions that are open (the sun as a disc: oot/lightbake.py sun_directions).
// Cut-outs (lb_cutouts): a triangle may carry a mask (its material's picture, alpha at or over the material's cut value: solid) and its three
// UVs; a hit where the mask is clear is no hit, the ray goes on, as the game's alpha-tested materials draw (bfres.material_modes "cut").
// Faces (lb_faces): a triangle may count only from its front (1) or its back (2), as a material's display face draws it; 0 both.
// Plain C ABI, float32 world coordinates, no allocation per ray.
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <thread>
#include <vector>

namespace {
struct V3 { float x, y, z; };
inline V3 operator-(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 operator+(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V3 operator*(V3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
inline float dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline float comp(V3 v, int k) { return k == 0 ? v.x : k == 1 ? v.y : v.z; }

struct Box {
    V3 lo{1e30f, 1e30f, 1e30f}, hi{-1e30f, -1e30f, -1e30f};
    void add(V3 p) { lo = {std::min(lo.x, p.x), std::min(lo.y, p.y), std::min(lo.z, p.z)}; hi = {std::max(hi.x, p.x), std::max(hi.y, p.y), std::max(hi.z, p.z)}; }
    void add(const Box& b) { add(b.lo); add(b.hi); }
    float area() const { V3 d = hi - lo; return d.x < 0 ? 0 : 2 * (d.x * d.y + d.y * d.z + d.z * d.x); }
};

struct Node { Box b; int32_t left_or_first; int32_t count; };      // (count 0: an inner node, children left and left + 1)

struct Tri { V3 v0, e1, e2; };

struct Mask { int32_t w, h; int64_t at; };

struct BVH {
    std::vector<Node> nodes;
    std::vector<Tri> tris;          // (in leaf order)
    std::vector<int64_t> ids;       // (each leaf slot's index in the triangles as given)
    std::vector<int32_t> mask;      // (each leaf slot's mask, -1 solid; empty: no cut-outs at all)
    std::vector<float> uv;          // (each leaf slot's three UVs)
    std::vector<Mask> masks;
    std::vector<uint8_t> bits;      // (the masks' texels, 1 solid, row after row)
    std::vector<uint8_t> face;      // (each leaf slot's face rule: 0 both, 1 front only, 2 back only; empty: both for all)
};

// does a ray along d count a hit on leaf slot k by its face rule? (front: the ray meets the side its corners wind anticlockwise on)
inline bool faces_ok(const BVH& h, int64_t k, V3 d) {
    if (h.face.empty() || !h.face[k]) return true;
    const Tri& t = h.tris[k];
    float s = dot(d, cross(t.e1, t.e2));
    return h.face[k] == 1 ? s < 0 : s > 0;
}

// is the hit at (u, v) on leaf slot k solid? (a mask's texel nearest the UV, the UV wrapped as a repeating sampler wraps it)
inline bool solid(const BVH& h, int64_t k, float u, float v) {
    if (h.mask.empty()) return true;
    int32_t m = h.mask[k];
    if (m < 0) return true;
    const float* t = &h.uv[6 * k];
    float w0 = 1 - u - v;
    float s = w0 * t[0] + u * t[2] + v * t[4], r = w0 * t[1] + u * t[3] + v * t[5];
    const Mask& M = h.masks[m];
    s -= std::floor(s); r -= std::floor(r);
    int32_t x = std::min(M.w - 1, (int32_t)(s * M.w)), y = std::min(M.h - 1, (int32_t)(r * M.h));
    return h.bits[M.at + (int64_t)y * M.w + x] != 0;
}

const int LEAF = 4, BINS = 16;

void build(BVH& h, const float* T, int64_t n) {
    std::vector<Box> tb(n); std::vector<V3> cen(n); std::vector<int64_t> idx(n);
    for (int64_t i = 0; i < n; i++) {
        const float* t = T + 9 * i;
        V3 a{t[0], t[1], t[2]}, b{t[3], t[4], t[5]}, c{t[6], t[7], t[8]};
        tb[i].add(a); tb[i].add(b); tb[i].add(c);
        cen[i] = (a + b + c) * (1.0f / 3);
        idx[i] = i;
    }
    h.nodes.reserve(2 * n / LEAF + 2);
    h.nodes.push_back({});
    struct Job { int32_t node; int64_t first, count; };
    std::vector<Job> stack{{0, 0, n}};
    while (!stack.empty()) {
        Job j = stack.back(); stack.pop_back();
        Box b, cb;
        for (int64_t i = j.first; i < j.first + j.count; i++) { b.add(tb[idx[i]]); cb.add(cen[idx[i]]); }
        h.nodes[j.node].b = b;
        int best_axis = -1; int best_split = 0; float best_cost = 1e30f;
        if (j.count > LEAF) {
            for (int k = 0; k < 3; k++) {
                float lo = comp(cb.lo, k), hi = comp(cb.hi, k);
                if (hi - lo < 1e-6f) continue;
                Box bins[BINS]; int64_t cnt[BINS] = {0};
                float scale = BINS / (hi - lo);
                for (int64_t i = j.first; i < j.first + j.count; i++) {
                    int s = std::min(BINS - 1, int((comp(cen[idx[i]], k) - lo) * scale));
                    bins[s].add(tb[idx[i]]); cnt[s]++;
                }
                Box lb[BINS]; int64_t lc[BINS]; Box acc; int64_t c = 0;
                for (int s = 0; s < BINS; s++) { acc.add(bins[s]); c += cnt[s]; lb[s] = acc; lc[s] = c; }
                acc = Box(); c = 0;
                for (int s = BINS - 1; s > 0; s--) {
                    acc.add(bins[s]); c += cnt[s];
                    float cost = lb[s - 1].area() * lc[s - 1] + acc.area() * c;
                    if (lc[s - 1] && c && cost < best_cost) { best_cost = cost; best_axis = k; best_split = s; }
                }
            }
        }
        if (best_axis < 0 || best_cost >= b.area() * j.count) {      // (a leaf; or, when no split helps but it is big, a median split)
            if (j.count <= LEAF || best_axis < 0) {
                if (j.count > LEAF) {      // (all centroids at one spot: split in halves)
                    int64_t half = j.count / 2;
                    int32_t l = (int32_t)h.nodes.size(); h.nodes.push_back({}); h.nodes.push_back({});
                    h.nodes[j.node].left_or_first = l; h.nodes[j.node].count = 0;
                    stack.push_back({l, j.first, half}); stack.push_back({l + 1, j.first + half, j.count - half});
                    continue;
                }
                h.nodes[j.node].left_or_first = (int32_t)h.tris.size(); h.nodes[j.node].count = (int32_t)j.count;
                for (int64_t i = j.first; i < j.first + j.count; i++) {
                    const float* t = T + 9 * idx[i];
                    V3 a{t[0], t[1], t[2]}, bb{t[3], t[4], t[5]}, c{t[6], t[7], t[8]};
                    h.tris.push_back({a, bb - a, c - a}); h.ids.push_back(idx[i]);
                }
                continue;
            }
        }
        float lo = comp(cb.lo, best_axis), scale = BINS / (comp(cb.hi, best_axis) - lo);
        int64_t* mid = std::partition(idx.data() + j.first, idx.data() + j.first + j.count,
                                      [&](int64_t i) { return std::min(BINS - 1, int((comp(cen[i], best_axis) - lo) * scale)) < best_split; });
        int64_t nl = mid - (idx.data() + j.first);
        int32_t l = (int32_t)h.nodes.size(); h.nodes.push_back({}); h.nodes.push_back({});
        h.nodes[j.node].left_or_first = l; h.nodes[j.node].count = 0;
        stack.push_back({l, j.first, nl}); stack.push_back({l + 1, j.first + nl, j.count - nl});
    }
}

inline bool slab(const Box& b, V3 o, V3 inv, float tmin, float tmax, float& tn) {
    float tx1 = (b.lo.x - o.x) * inv.x, tx2 = (b.hi.x - o.x) * inv.x;
    float ty1 = (b.lo.y - o.y) * inv.y, ty2 = (b.hi.y - o.y) * inv.y;
    float tz1 = (b.lo.z - o.z) * inv.z, tz2 = (b.hi.z - o.z) * inv.z;
    float a = std::max(std::max(std::min(tx1, tx2), std::min(ty1, ty2)), std::max(std::min(tz1, tz2), tmin));
    float f = std::min(std::min(std::max(tx1, tx2), std::max(ty1, ty2)), std::min(std::max(tz1, tz2), tmax));
    tn = a;
    return f >= a;
}

inline bool tri_hit(const Tri& t, V3 o, V3 d, float tmin, float tmax, float& th, float& u, float& v) {
    V3 p = cross(d, t.e2); float det = dot(t.e1, p);
    if (std::fabs(det) < 1e-12f) return false;
    float id = 1.0f / det; V3 tv = o - t.v0;
    u = dot(tv, p) * id; if (u < 0 || u > 1) return false;
    V3 q = cross(tv, t.e1);
    v = dot(d, q) * id; if (v < 0 || u + v > 1) return false;
    th = dot(t.e2, q) * id;
    return th > tmin && th < tmax;
}

inline V3 invdir(V3 d) {
    auto f = [](float x) { return 1.0f / (std::fabs(x) < 1e-12f ? (x < 0 ? -1e-12f : 1e-12f) : x); };
    return {f(d.x), f(d.y), f(d.z)};
}

bool any_hit(const BVH& h, V3 o, V3 d, float tmin, float tmax) {
    if (h.tris.empty()) return false;      // (an empty scene: lb_build's one empty leaf holds no triangle to look at)
    V3 inv = invdir(d);
    int32_t st[96]; int sp = 0; st[sp++] = 0;
    float tn, th, u, v;
    while (sp) {
        const Node& n = h.nodes[st[--sp]];
        if (!slab(n.b, o, inv, tmin, tmax, tn)) continue;
        if (n.count) {
            for (int32_t i = 0; i < n.count; i++)
                if (tri_hit(h.tris[n.left_or_first + i], o, d, tmin, tmax, th, u, v) && faces_ok(h, n.left_or_first + i, d) && solid(h, n.left_or_first + i, u, v)) return true;
        } else if (sp < 94) { st[sp++] = n.left_or_first; st[sp++] = n.left_or_first + 1; }
    }
    return false;
}

bool nearest(const BVH& h, V3 o, V3 d, float tmin, float tmax, float& best, int64_t& bid, float& bu, float& bv) {
    best = tmax; bid = -1;
    if (h.tris.empty()) return false;
    V3 inv = invdir(d);
    int32_t st[96]; int sp = 0; st[sp++] = 0;
    best = tmax; bid = -1;
    float tn, th, u, v;
    while (sp) {
        const Node& n = h.nodes[st[--sp]];
        if (!slab(n.b, o, inv, tmin, best, tn)) continue;
        if (n.count) {
            for (int32_t i = 0; i < n.count; i++)
                if (tri_hit(h.tris[n.left_or_first + i], o, d, tmin, best, th, u, v) && faces_ok(h, n.left_or_first + i, d) && solid(h, n.left_or_first + i, u, v)) {
                    best = th; bid = n.left_or_first + i; bu = u; bv = v;
                }
        } else if (sp < 94) {
            float ta, tb;
            const Node& a = h.nodes[n.left_or_first]; const Node& b = h.nodes[n.left_or_first + 1];
            bool ha = slab(a.b, o, inv, tmin, best, ta), hb = slab(b.b, o, inv, tmin, best, tb);
            if (ha && hb) {      // (the nearer child is looked at first)
                if (ta < tb) { st[sp++] = n.left_or_first + 1; st[sp++] = n.left_or_first; }
                else { st[sp++] = n.left_or_first; st[sp++] = n.left_or_first + 1; }
            } else if (ha) st[sp++] = n.left_or_first;
            else if (hb) st[sp++] = n.left_or_first + 1;
        }
    }
    if (bid >= 0) { bid = h.ids[bid]; return true; }
    return false;
}

// f(i) for i in 0..n on every core, handed out CH at a time (many cheap items a fetch; 1 where items differ much in cost: lb_gl)
template <class F> void par(int64_t n, int threads, F f, int64_t CH = 256) {
    if (threads <= 0) threads = (int)std::max(1u, std::thread::hardware_concurrency());
    std::atomic<int64_t> next{0};
    auto work = [&]() { for (;;) { int64_t s = next.fetch_add(CH); if (s >= n) break; int64_t e = std::min(n, s + CH); for (int64_t i = s; i < e; i++) f(i); } };
    std::vector<std::thread> ts;
    for (int k = 1; k < threads; k++) ts.emplace_back(work);
    work();
    for (auto& t : ts) t.join();
}
}  // namespace

extern "C" {
__declspec(dllexport) void* lb_build(const float* tris, int64_t n) {
    BVH* h = new BVH();
    if (n > 0) build(*h, tris, n);
    else { h->nodes.push_back({}); h->nodes[0].count = 0; h->nodes[0].left_or_first = 0; h->nodes[0].b = Box(); h->nodes[0].count = 1; }
    return h;
}
__declspec(dllexport) void lb_free(void* h) { delete (BVH*)h; }

// Cut-outs for the triangles as given to lb_build: tri_mask[i] (-1 solid, else a mask), tri_uv[6 i] its UVs at its three corners; masks k:
// wh[2 k] x wh[2 k + 1] bytes from at[k] in bits (non-zero: solid).
__declspec(dllexport) void lb_cutouts(void* hp, const int32_t* tri_mask, const float* tri_uv, int64_t n_tris,
                                      const uint8_t* bits, int64_t n_bits, const int64_t* at, const int32_t* wh, int64_t n_masks) {
    BVH& h = *(BVH*)hp;
    h.masks.resize(n_masks);
    for (int64_t k = 0; k < n_masks; k++) h.masks[k] = {wh[2 * k], wh[2 * k + 1], at[k]};
    h.bits.assign(bits, bits + n_bits);
    h.mask.assign(h.ids.size(), -1); h.uv.assign(6 * h.ids.size(), 0.0f);
    for (size_t k = 0; k < h.ids.size(); k++) {
        int64_t i = h.ids[k];
        if (i < 0 || i >= n_tris) continue;
        h.mask[k] = tri_mask[i];
        std::memcpy(&h.uv[6 * k], tri_uv + 6 * i, 6 * sizeof(float));
    }
}
// Face rules for the triangles as given to lb_build: tri_face[i] 0 both sides, 1 front only, 2 back only.
__declspec(dllexport) void lb_faces(void* hp, const uint8_t* tri_face, int64_t n_tris) {
    BVH& h = *(BVH*)hp;
    h.face.assign(h.ids.size(), 0);
    for (size_t k = 0; k < h.ids.size(); k++) {
        int64_t i = h.ids[k];
        if (i >= 0 && i < n_tris) h.face[k] = tri_face[i];
    }
}
__declspec(dllexport) int64_t lb_nodes(void* h) { return (int64_t)((BVH*)h)->nodes.size(); }

__declspec(dllexport) void lb_occluded(void* hp, const float* O, const float* D, int64_t n, float tmin, float tmax, uint8_t* out, int threads) {
    const BVH& h = *(BVH*)hp;
    par(n, threads, [&](int64_t i) { out[i] = any_hit(h, {O[3 * i], O[3 * i + 1], O[3 * i + 2]}, {D[3 * i], D[3 * i + 1], D[3 * i + 2]}, tmin, tmax); });
}

__declspec(dllexport) void lb_closest(void* hp, const float* O, const float* D, int64_t n, float tmin, float tmax, float* t, int64_t* id, float* u, float* v, int threads) {
    const BVH& h = *(BVH*)hp;
    par(n, threads, [&](int64_t i) {
        float b, bu = 0, bv = 0; int64_t bid;
        nearest(h, {O[3 * i], O[3 * i + 1], O[3 * i + 2]}, {D[3 * i], D[3 * i + 1], D[3 * i + 2]}, tmin, tmax, b, bid, bu, bv);
        t[i] = bid >= 0 ? b : INFINITY; id[i] = bid; u[i] = bu; v[i] = bv;
    });
}

// For each point: rays along m directions (dirs, unit, with weights w = solid angle each). sh[4 * i]: L0, L1 (y, z, x) of the visible ones;
// ao[i]: 1 - sum over directions with dot(dir, normal) > 0 of cos-weight * (hit within ao_radius) / sum of cos-weights (normal per point,
// or up when normals is null); shadow[i]: the share of the `light` directions along which nothing lies (null: skipped).
// lb_sky_n: the same over several hierarchies at once, as one scene (a ray's nearest hit is the nearest over all of them): the pieces a
// level kept, those it removed or added, and a ground tile's terrain, each built once and put together per bake (oot/groundlight.py).
__declspec(dllexport) void lb_sky_n(void* const* hps, int64_t nh, const float* P, const float* normals, int64_t n, const float* dirs, const float* w,
                                    int64_t m, float tmin, float ao_radius, const float* light, int64_t nlight, float* sh, float* ao, float* shadow,
                                    int threads) {
    const BVH* const* hs = (const BVH* const*)hps;
    par(n, threads, [&](int64_t i) {
        V3 o{P[3 * i], P[3 * i + 1], P[3 * i + 2]};
        V3 nn = normals ? V3{normals[3 * i], normals[3 * i + 1], normals[3 * i + 2]} : V3{0, 1, 0};
        double s0 = 0, sy = 0, sz = 0, sx = 0, aw = 0, ah = 0;
        for (int64_t k = 0; k < m; k++) {
            V3 d{dirs[3 * k], dirs[3 * k + 1], dirs[3 * k + 2]};
            float bt = INFINITY; bool hit = false;
            for (int64_t q = 0; q < nh; q++) {
                float t, u, v; int64_t id;
                if (nearest(*hs[q], o, d, tmin, bt, t, id, u, v)) { bt = t; hit = true; }
            }
            if (!hit) { s0 += 0.28209479 * w[k]; sy += 0.48860251 * d.y * w[k]; sz += 0.48860251 * d.z * w[k]; sx += 0.48860251 * d.x * w[k]; }
            float c = dot(d, nn);
            if (c > 0) { aw += c * w[k]; if (hit && bt < ao_radius) ah += c * w[k]; }
        }
        sh[4 * i] = (float)s0; sh[4 * i + 1] = (float)sy; sh[4 * i + 2] = (float)sz; sh[4 * i + 3] = (float)sx;
        if (ao) ao[i] = aw > 0 ? (float)(1 - ah / aw) : 1.0f;
        if (shadow && light && nlight > 0) {
            int64_t open = 0;
            for (int64_t k = 0; k < nlight; k++) {
                V3 d{light[3 * k], light[3 * k + 1], light[3 * k + 2]};
                bool hit = false;
                for (int64_t q = 0; q < nh && !hit; q++) hit = any_hit(*hs[q], o, d, tmin, INFINITY);
                if (!hit) open++;
            }
            shadow[i] = (float)open / (float)nlight;
        }
    });
}
__declspec(dllexport) void lb_sky(void* hp, const float* P, const float* normals, int64_t n, const float* dirs, const float* w, int64_t m,
                                  float tmin, float ao_radius, const float* light, int64_t nlight, float* sh, float* ao, float* shadow, int threads) {
    void* one[1] = {hp};
    lb_sky_n(one, 1, P, normals, n, dirs, w, m, tmin, ao_radius, light, nlight, sh, ao, shadow, threads);
}
}

// ------------------------------------------------------------------------------------------------------------- the ground light kernel
// (oot/groundlight.py relight). The ground as height grids, not triangles: a grid of heights on a lattice (corners a (i, j), b (i+1, j),
// c (i, j+1), d (i+1, j+1); triangles a c b and b c d, as lightbake._grid_tris meshes the ground, both faces solid), the old heights and
// the new (the level's ground: the same array where nothing moved). Blocks of HB x HB cells keep their highest corner, so a ray over a
// block passes it without looking at its cells. A ray walks the cells under it (a 2-D walk), testing only the triangles there.
namespace {
int GL_EQ = 1;      // (lb_gl_tune: 0 traces both grounds whole on every ray of unmoved ground, as before the early stops; the test that they agree)
const int HB = 16;
struct HF {
    int nx = 0, nz = 0, bx = 0, bz = 0;
    float x0 = 0, z0 = 0, step = 1, gmax = -1e30f;
    std::vector<float> ho, hn, bmax;      // (hn empty: the same as ho)
    std::vector<uint8_t> differs;          // per cell: a corner's old and new heights differ
    int di0 = 1 << 30, di1 = -1, dj0 = 1 << 30, dj1 = -1;      // the cells that differ: their columns and rows (none: di1 -1)
    float dmax = -1e30f;                                      // and their highest corner, old or new
};

// whether no cell that differs lies along o + t d from t on (where it is, x z and y, and the way it goes: a ray on the far side of those
// cells, going away or not across, never comes back to them). One cell's margin each side and 1 cm over, so rounding in where it is
// never puts a ray past a cell it could still hit
inline bool hf_clear(const HF& g, V3 o, V3 d, double t) {
    if (g.di1 < 0) return true;
    double x = o.x + d.x * t, z = o.z + d.z * t, y = o.y + d.y * t;
    double xlo = g.x0 + (g.di0 - 1) * (double)g.step, xhi = g.x0 + (g.di1 + 2) * (double)g.step;
    double zlo = g.z0 + (g.dj0 - 1) * (double)g.step, zhi = g.z0 + (g.dj1 + 2) * (double)g.step;
    return (d.x >= 0 && x > xhi) || (d.x <= 0 && x < xlo) || (d.z >= 0 && z > zhi) || (d.z <= 0 && z < zlo) || (d.y >= 0 && y > g.dmax + 0.01);
}

inline float hget(const std::vector<float>& h, const HF& g, int i, int j) { return h[(size_t)j * g.nx + i]; }

// the two triangles of cell (i, j) of heights h, tested: true when one is hit within (tmin, tmax)
// ylo, yhi: the ray's heights where it crosses the cell (the least and most; -inf, inf: not known). A ray that stays `margin` over every
// corner, or under, cannot meet either triangle (each lies between its corners' heights), and is passed without the two tests: the
// same answer. (margin: cell_margin, wider than tri_hit's rounding: a hit it finds lies on the triangle to about 1e-7 of its size, and
// a steep ray's height there may be off the crossing's by that much times its slope)
inline double cell_margin(const HF& g, V3 d) {
    return 0.02 + 1e-4 * g.step * std::fabs(d.y) / std::max(1e-12, std::sqrt((double)d.x * d.x + (double)d.z * d.z));
}
inline bool cell_hit(const HF& g, const std::vector<float>& h, int i, int j, V3 o, V3 d, float tmin, float tmax, double ylo, double yhi, double margin) {
    float ya = hget(h, g, i, j), yb = hget(h, g, i + 1, j), yc = hget(h, g, i, j + 1), yd = hget(h, g, i + 1, j + 1);
    if (ylo > (double)std::fmax(std::fmax(ya, yb), std::fmax(yc, yd)) + margin || yhi < (double)std::fmin(std::fmin(ya, yb), std::fmin(yc, yd)) - margin)
        return false;      // (fmax, fmin pass over a missing corner; all missing: NaN, never passed here, and no triangle below)
    float xa = g.x0 + i * g.step, xb = xa + g.step, za = g.z0 + j * g.step, zc = za + g.step;
    V3 a{xa, ya, za}, b{xb, yb, za}, c{xa, yc, zc}, dd{xb, yd, zc};
    float th, u, v;
    if (std::isfinite(ya) && std::isfinite(yb) && std::isfinite(yc)) {
        Tri t{a, c - a, b - a};
        if (tri_hit(t, o, d, tmin, tmax, th, u, v)) return true;
    }
    if (std::isfinite(yb) && std::isfinite(yc) && std::isfinite(yd)) {
        Tri t{b, c - b, dd - b};
        if (tri_hit(t, o, d, tmin, tmax, th, u, v)) return true;
    }
    return false;
}

// whether the ray o + t d, t in (t0, t1), meets the old heights (ho) and the new (hn), as asked (want_o, want_n); stops when all asked are found.
// eq (both asked): only whether ho and hn come out the same is wanted, and nothing past this grid along the ray differs: while neither is
// met, once no cell ahead differs it stops, both false (every cell left would set both or neither: the same answer)
void hf_pair(const HF& g, V3 o, V3 d, float tmin, float t0, float t1, bool want_o, bool want_n, bool& ho, bool& hn, bool eq = false) {
    if (g.nx < 2 || g.nz < 2) return;
    eq = eq && want_o && want_n;
    const float X1 = g.x0 + (g.nx - 1) * g.step, Z1 = g.z0 + (g.nz - 1) * g.step;
    // (the ray's part over the grid)
    double ta = t0, tb = t1;
    auto clip = [&](double oo, double dd, double lo, double hi) {
        if (std::fabs(dd) < 1e-12) { if (oo < lo || oo > hi) tb = -1; return; }
        double u = (lo - oo) / dd, v = (hi - oo) / dd;
        if (u > v) std::swap(u, v);
        ta = std::max(ta, u); tb = std::min(tb, v);
    };
    clip(o.x, d.x, g.x0, X1); clip(o.z, d.z, g.z0, Z1);
    if (!(tb > ta)) return;
    const bool both = !g.hn.empty();
    const std::vector<float>& HN = both ? g.hn : g.ho;
    const double bs = (double)HB * g.step;
    const double margin = cell_margin(g, d);
    // (block walk)
    double px = o.x + d.x * ta, pz = o.z + d.z * ta;
    int bi = std::clamp((int)std::floor((px - g.x0) / bs), 0, g.bx - 1), bj = std::clamp((int)std::floor((pz - g.z0) / bs), 0, g.bz - 1);
    int si = d.x > 0 ? 1 : -1, sj = d.z > 0 ? 1 : -1;
    double tdx = std::fabs(d.x) > 1e-12 ? bs / std::fabs(d.x) : 1e300, tdz = std::fabs(d.z) > 1e-12 ? bs / std::fabs(d.z) : 1e300;
    double nbx = g.x0 + (bi + (si > 0 ? 1 : 0)) * bs, nbz = g.z0 + (bj + (sj > 0 ? 1 : 0)) * bs;
    double tmx = std::fabs(d.x) > 1e-12 ? (nbx - o.x) / d.x : 1e300, tmz = std::fabs(d.z) > 1e-12 ? (nbz - o.z) / d.z : 1e300;
    double tc = ta;
    while (tc < tb && bi >= 0 && bj >= 0 && bi < g.bx && bj < g.bz) {
        double tn = std::min(std::min(tmx, tmz), tb);
        double y0 = o.y + d.y * tc, y1 = o.y + d.y * tn;
        if (d.y > 0 && y0 > g.gmax) return;      // (above all the ground and climbing)
        if (eq && !ho && !hn && hf_clear(g, o, d, tc)) return;
        if (std::min(y0, y1) <= g.bmax[(size_t)bj * g.bx + bi]) {
            // (cell walk in this block, from tc to tn)
            double cx = o.x + d.x * (tc + 1e-7 * (tn - tc)), cz = o.z + d.z * (tc + 1e-7 * (tn - tc));
            int i = std::clamp((int)std::floor((cx - g.x0) / g.step), bi * HB, std::min(bi * HB + HB, g.nx - 1) - 1);
            int j = std::clamp((int)std::floor((cz - g.z0) / g.step), bj * HB, std::min(bj * HB + HB, g.nz - 1) - 1);
            double cdx = std::fabs(d.x) > 1e-12 ? g.step / std::fabs(d.x) : 1e300, cdz = std::fabs(d.z) > 1e-12 ? g.step / std::fabs(d.z) : 1e300;
            double cmx = std::fabs(d.x) > 1e-12 ? (g.x0 + (i + (si > 0 ? 1 : 0)) * (double)g.step - o.x) / d.x : 1e300;
            double cmz = std::fabs(d.z) > 1e-12 ? (g.z0 + (j + (sj > 0 ? 1 : 0)) * (double)g.step - o.z) / d.z : 1e300;
            const int i0 = bi * HB, i1 = std::min(bi * HB + HB, g.nx - 1), j0 = bj * HB, j1 = std::min(bj * HB + HB, g.nz - 1);
            // (the ray's heights over each cell, from where it comes in to where it goes out: the walk's first cell is not known whole (the
            // ray may have crossed into it before the walk began), so it is tested whole)
            double yin = tc == ta ? NAN : o.y + d.y * tc;
            for (;;) {
                double cn = std::min(cmx, cmz);
                double yout = o.y + d.y * cn;
                double ylo = std::isnan(yin) ? -INFINITY : std::min(yin, yout), yhi = std::isnan(yin) ? INFINITY : std::max(yin, yout);
                bool dif = both && g.differs[(size_t)j * (g.nx - 1) + i];
                bool need_o = want_o && !ho, need_n = want_n && !hn;
                if (!dif) {      // (the same triangles in both)
                    if ((need_o || need_n) && cell_hit(g, g.ho, i, j, o, d, tmin, t1, ylo, yhi, margin)) { ho = ho || need_o; hn = hn || need_n; }
                } else {
                    if (need_o && cell_hit(g, g.ho, i, j, o, d, tmin, t1, ylo, yhi, margin)) ho = true;
                    if (need_n && cell_hit(g, HN, i, j, o, d, tmin, t1, ylo, yhi, margin)) hn = true;
                }
                if ((!want_o || ho) && (!want_n || hn)) return;
                if (cn >= tn) break;
                if (cmx < cmz) { i += si; cmx += cdx; } else { j += sj; cmz += cdz; }
                if (i < i0 || i >= i1 || j < j0 || j >= j1) break;
                yin = yout;
            }
        }
        if (tn >= tb) break;
        if (tmx < tmz) { bi += si; tmx += tdx; } else { bj += sj; tmz += tdz; }
        tc = tn;
    }
}

// the ground along a ray from a point in the fine grid's box: the fine grid while the ray is over the fine box (fx0..fx1, fz0..fz1), the
// coarse beyond it (as lightbake.scene meshes it: fine near the baked spot, coarse elsewhere). eq: only whether ho and hn come out the
// same is wanted (hf_pair): the fine walk may stop early only when the coarse grid has no cell that differs ahead of the ray either
inline void ground_pair(const HF* fine, const HF* coarse, float fx0, float fx1, float fz0, float fz1, V3 o, V3 d, float tmin,
                        bool want_o, bool want_n, bool& ho, bool& hn, bool eq = false) {
    ho = false; hn = false;
    double tx = 1e300, tz = 1e300;
    if (d.x > 1e-12) tx = (fx1 - o.x) / d.x; else if (d.x < -1e-12) tx = (fx0 - o.x) / d.x;
    if (d.z > 1e-12) tz = (fz1 - o.z) / d.z; else if (d.z < -1e-12) tz = (fz0 - o.z) / d.z;
    float tex = (float)std::max(0.0, std::min(tx, tz));
    eq = eq && want_o && want_n;
    if (fine) hf_pair(*fine, o, d, tmin, tmin, tex, want_o, want_n, ho, hn, eq && (!coarse || hf_clear(*coarse, o, d, std::max(tex, tmin))));
    if ((want_o && !ho) || (want_n && !hn)) {
        bool co = false, cn = false;
        if (coarse) hf_pair(*coarse, o, d, tmin, std::max(tex, tmin), 1e30f, want_o && !ho, want_n && !hn, co, cn, eq);
        ho = ho || co; hn = hn || cn;
    }
}
}  // namespace

extern "C" {
__declspec(dllexport) void* lb_hf_build(const float* ho, const float* hn, int64_t nx, int64_t nz, float x0, float z0, float step) {
    HF* g = new HF();
    g->nx = (int)nx; g->nz = (int)nz; g->x0 = x0; g->z0 = z0; g->step = step;
    g->ho.assign(ho, ho + nx * nz);
    bool same = hn == nullptr;
    if (!same) {
        same = true;
        for (int64_t k = 0; k < nx * nz && same; k++) same = (ho[k] == hn[k]) || (std::isnan(ho[k]) && std::isnan(hn[k]));
        if (!same) g->hn.assign(hn, hn + nx * nz);
    }
    int cx = std::max(1, (int)nx - 1), cz = std::max(1, (int)nz - 1);
    g->bx = (cx + HB - 1) / HB; g->bz = (cz + HB - 1) / HB;
    g->bmax.assign((size_t)g->bx * g->bz, -1e30f);
    if (!g->hn.empty()) g->differs.assign((size_t)cx * cz, 0);
    for (int j = 0; j + 1 < nz; j++)
        for (int i = 0; i + 1 < nx; i++) {
            float m = -1e30f; bool dif = false;
            for (int q = 0; q < 4; q++) {
                int64_t k = (int64_t)(j + (q >> 1)) * nx + i + (q & 1);
                if (std::isfinite(ho[k])) m = std::max(m, ho[k]);
                if (!g->hn.empty()) {
                    if (std::isfinite(hn[k])) m = std::max(m, hn[k]);
                    dif = dif || !((ho[k] == hn[k]) || (std::isnan(ho[k]) && std::isnan(hn[k])));
                }
            }
            float& b = g->bmax[(size_t)(j / HB) * g->bx + i / HB];
            b = std::max(b, m);
            g->gmax = std::max(g->gmax, m);
            if (!g->hn.empty()) g->differs[(size_t)j * cx + i] = dif;
            if (dif) {
                g->di0 = std::min(g->di0, i); g->di1 = std::max(g->di1, i); g->dj0 = std::min(g->dj0, j); g->dj1 = std::max(g->dj1, j);
                g->dmax = std::max(g->dmax, m);
            }
        }
    return g;
}
__declspec(dllexport) void lb_hf_free(void* g) { delete (HF*)g; }
__declspec(dllexport) void lb_gl_tune(int eq) { GL_EQ = eq; }

// The ground light's rays for one tile's texels (oot/groundlight.py relight), each point by its mode:
//   1 (ground that did not move): the change new - old of its baked sky (L0, L1 (y, z, x)) and sun share, over the directions of the n
//     given (the Fibonacci set, y = 1 - 2 (k + 0.5) / n) that point into one of the spheres round what changed (`sph`, k of them: (centre,
//     radius)); no other direction can differ. When those spheres can block no more than `limit` of its light (sum of their solid angles
//     x KSH, plus `far`: the bound of the spheres left out for this tile), the sky is left as it is. The sun: its disc's directions
//     (`light`), when the disc round `sun_axis` points at one of the `sun` spheres.
//   2 (ground that moved): its sky and sun baked whole in the level's scene (open directions).
//   0: nothing.
// Scenes: old = kept + removed + the old ground, new = kept + added + the new ground. A ray is open in one and closed in the other only
// when removed-or-old-ground and added-or-new-ground differ along it and the kept pieces leave it open: kept is traced last, only then.
__declspec(dllexport) void lb_gl(void* fine_p, void* coarse_p, float fx0, float fx1, float fz0, float fz1, void* kept_p, void* rem_p, void* add_p,
                                 const float* P, const float* Po, const int8_t* mode, int64_t n, const float* dirs, const float* w, int64_t m,
                                 const float* sph, int64_t nsph, const float* msph, int64_t nmsph, float far, float limit, float ksh,
                                 const float* light, int64_t nlight, const float* sun_axis, const float* sunsph, int64_t nsun, float sun_radius, float tmin,
                                 const int32_t* order, const int32_t* gstart, int64_t ngroups, float* sh, float* sun, int32_t* hits, int threads) {
    const HF* fine = (const HF*)fine_p; const HF* coarse = (const HF*)coarse_p;
    const BVH* K = (const BVH*)kept_p; const BVH* R = (const BVH*)rem_p; const BVH* A = (const BVH*)add_p;
    auto anyb = [&](const BVH* h, V3 o, V3 d) { return h && any_hit(*h, o, d, tmin, INFINITY); };
    const double PI = 3.14159265358979;
    const float tsun = std::tan(sun_radius) * 1.01f + 1e-4f;
    // the sky's directions in rows of 64 (the spiral's order: each row a band of heights), each row sorted by azimuth
    const int64_t mrows = (std::min<int64_t>(m, 4096) + 63) / 64;
    std::vector<float> rphi(64 * mrows, INFINITY); std::vector<int16_t> ridx(64 * mrows, 0);
    for (int64_t row = 0; row < mrows; row++) {
        int cnt = (int)std::min<int64_t>(64, std::min<int64_t>(m, 4096) - 64 * row);
        std::pair<float, int16_t> e[64];
        for (int j = 0; j < cnt; j++) { int64_t k = 64 * row + j; e[j] = {std::atan2(dirs[3 * k + 2], dirs[3 * k]), (int16_t)j}; }
        std::sort(e, e + cnt);
        for (int j = 0; j < cnt; j++) { rphi[64 * row + j] = e[j].first; ridx[64 * row + j] = e[j].second; }
    }
    // and binned on the six faces of a cube, CG x CG cells a face (the face of a direction: its largest component; u, v the other two over it)
    const int CG = 32;
    auto face_uv = [](V3 d, int& f, float& u, float& v) {
        float ax = std::fabs(d.x), ay = std::fabs(d.y), az = std::fabs(d.z);
        if (ax >= ay && ax >= az) { f = d.x < 0; u = d.y / ax; v = d.z / ax; }
        else if (ay >= az) { f = 2 + (d.y < 0); u = d.x / ay; v = d.z / ay; }
        else { f = 4 + (d.z < 0); u = d.x / az; v = d.y / az; }
    };
    auto cell_of = [&](float u) { return std::clamp((int)std::floor((u + 1) * 0.5f * CG), 0, CG - 1); };
    std::vector<int32_t> cstart(6 * CG * CG + 1, 0); std::vector<int16_t> clist(std::min<int64_t>(m, 4096));
    {
        std::vector<int32_t> cid(clist.size());
        for (int64_t k = 0; k < (int64_t)clist.size(); k++) {
            int f; float u, v; face_uv(V3{dirs[3 * k], dirs[3 * k + 1], dirs[3 * k + 2]}, f, u, v);
            cid[k] = (f * CG + cell_of(v)) * CG + cell_of(u); cstart[cid[k] + 1]++;
        }
        for (int q = 0; q < 6 * CG * CG; q++) cstart[q + 1] += cstart[q];
        std::vector<int32_t> fill(cstart.begin(), cstart.end() - 1);
        for (int64_t k = 0; k < (int64_t)clist.size(); k++) clist[fill[cid[k]]++] = (int16_t)k;
    }
    const int64_t mm = std::min<int64_t>(m, 4096);
    // which directions can meet a sphere grown by g, seen from o (every one inside it): bits in mark. The spheres are msph: those of `sph`
    // that hold something this tile's rays can meet (groundlight.relight: a tile traces only its own lattice in its fine box and the
    // coarse beyond it, so the other lattices' spheres and the coarse ones inside the box hold nothing it can hit). `sph` still decides
    // whether a texel is traced at all (om_from), so which texels change is as with every sphere
    auto mark_from = [&](V3 o, float g, uint64_t* mark) {
            for (int64_t c = 0; c < nmsph; c++) {
                V3 C{msph[4 * c], msph[4 * c + 1], msph[4 * c + 2]}; float r = msph[4 * c + 3] + g;
                V3 v = C - o; double dist = std::sqrt((double)dot(v, v));
                if (dist <= r) { for (int q = 0; q < 64; q++) mark[q] = ~0ull; return; }
                double sn = r / dist, ct = std::sqrt(std::max(0.0, 1 - sn * sn));
                V3 ax = v * (float)(1.0 / dist);
                float cmin = (float)ct - 1e-6f;
                {   // (a small cone inside one face: only the cells it can reach. A direction d in the cone is at most th <= tan th from the
                    // axis along a great circle that stays within angle a + th of the face's centre, where the face's map (x / x_major)
                    // stretches no more than 1 / cos^2(a + th): so its u, v are within th / cos^2(a + th) of the axis's)
                    int f; float u0, v0; face_uv(ax, f, u0, v0);
                    double ca = 1.0 / std::sqrt(1.0 + (double)u0 * u0 + (double)v0 * v0), sa = std::sqrt(std::max(0.0, 1 - ca * ca));
                    double cat = ca * ct - sa * sn;
                    if (ct > 0.9 && cat > 0.2) {
                        double del = (sn / ct) / (cat * cat) * 1.001 + 1e-5;
                        if (std::fabs(u0) + del < 0.999 && std::fabs(v0) + del < 0.999) {
                            int i0 = cell_of((float)(u0 - del)), i1 = cell_of((float)(u0 + del));
                            int j0 = cell_of((float)(v0 - del)), j1 = cell_of((float)(v0 + del));
                            for (int j = j0; j <= j1; j++) {
                                int base = (f * CG + j) * CG;
                                for (int q = cstart[base + i0]; q < cstart[base + i1 + 1]; q++) {
                                    int64_t k = clist[q];
                                    V3 d{dirs[3 * k], dirs[3 * k + 1], dirs[3 * k + 2]};
                                    if (dot(d, ax) >= cmin) mark[k >> 6] |= 1ull << (k & 63);
                                }
                            }
                            continue;
                        }
                    }
                }
                double th = std::asin(std::min(1.0, sn));
                double al = std::acos(std::clamp((double)ax.y, -1.0, 1.0));      // (its angle from up: the spiral's axis)
                double yhi = std::cos(std::max(0.0, al - th)), ylo = std::cos(std::min(PI, al + th));
                int64_t k0 = std::max<int64_t>(0, (int64_t)std::floor((1 - yhi) * mm / 2 - 0.5) - 1);
                int64_t k1 = std::min<int64_t>(mm - 1, (int64_t)std::ceil((1 - ylo) * mm / 2 - 0.5) + 1);
                // (round the axis, a cap reaches no further than asin(sin th / sin al) in azimuth unless it holds a pole: only the
                // directions of each row of 64 in that azimuth range are tested, found in the row's directions sorted by azimuth)
                bool pole = al <= th + 1e-3 || al + th >= PI - 1e-3;
                double half = pole ? PI : std::asin(std::min(1.0, std::sin(th) / std::max(1e-9, std::sin(al)))) + 1e-3;
                if (half >= PI) {
                    for (int64_t k = k0; k <= k1; k++) {
                        V3 d{dirs[3 * k], dirs[3 * k + 1], dirs[3 * k + 2]};
                        if (dot(d, ax) >= cmin) mark[k >> 6] |= 1ull << (k & 63);
                    }
                    continue;
                }
                double pc = std::atan2((double)ax.z, (double)ax.x);
                for (int64_t row = k0 >> 6; row <= (k1 >> 6); row++) {
                    const float* ph = rphi.data() + 64 * row; const int16_t* ix = ridx.data() + 64 * row;
                    int cnt = (int)std::min<int64_t>(64, mm - 64 * row);
                    auto scan = [&](double a, double b) {      // (azimuths a..b, within -pi..pi)
                        int lo = (int)(std::lower_bound(ph, ph + cnt, (float)a) - ph);
                        for (int j = lo; j < cnt && ph[j] <= (float)b; j++) {
                            int64_t k = 64 * row + ix[j];
                            V3 d{dirs[3 * k], dirs[3 * k + 1], dirs[3 * k + 2]};
                            if (dot(d, ax) >= cmin) mark[k >> 6] |= 1ull << (k & 63);
                        }
                    };
                    double a = pc - half, b = pc + half;
                    if (a < -PI) { scan(a + 2 * PI, PI); scan(-PI, b); }
                    else if (b > PI) { scan(a, PI); scan(-PI, b - 2 * PI); }
                    else scan(a, b);
                }
            
            }
    };
    // the solid angle of the spheres grown by g (shrunk, g < 0), seen from o; all: o inside one
    auto om_from = [&](V3 o, float g, bool& all) -> double {
        double om = 0; all = false;
        for (int64_t c = 0; c < nsph; c++) {
            V3 C{sph[4 * c], sph[4 * c + 1], sph[4 * c + 2]}; float r = sph[4 * c + 3] + g;
            if (r <= 0) continue;
            V3 v = C - o; double dist = std::sqrt((double)dot(v, v));
            if (dist <= r) { all = true; return om; }
            double sn = r / dist, ct = std::sqrt(std::max(0.0, 1 - sn * sn));
            om += 2 * PI * (1 - ct);
        }
        return om;
    };
    auto texel = [&](int64_t i, const uint64_t* gmark, int state) {
        sh[4 * i] = sh[4 * i + 1] = sh[4 * i + 2] = sh[4 * i + 3] = 0; if (sun) sun[i] = 0; if (hits) hits[i] = 0;
        if (mode[i] == 0) return;
        V3 o{P[3 * i], P[3 * i + 1], P[3 * i + 2]};
        double s0 = 0, sy = 0, sz = 0, sx = 0; int32_t nh = 0;
        if (mode[i] == 2) {      // (ground that moved: the level's scene from its new point less the game's from its old, each baked whole)
            V3 po{Po[3 * i], Po[3 * i + 1], Po[3 * i + 2]};
            auto open_new = [&](V3 d) {
                bool go, gn; ground_pair(fine, coarse, fx0, fx1, fz0, fz1, o, d, tmin, false, true, go, gn);
                return !(gn || anyb(A, o, d) || anyb(K, o, d));
            };
            auto open_old = [&](V3 d) {
                bool go, gn; ground_pair(fine, coarse, fx0, fx1, fz0, fz1, po, d, tmin, true, false, go, gn);
                return !(go || anyb(R, po, d) || anyb(K, po, d));
            };
            for (int64_t k = 0; k < m; k++) {
                V3 d{dirs[3 * k], dirs[3 * k + 1], dirs[3 * k + 2]};
                int dv = (int)open_new(d) - (int)open_old(d);
                if (!dv) continue;
                s0 += dv * 0.28209479 * w[k]; sy += dv * 0.48860251 * d.y * w[k]; sz += dv * 0.48860251 * d.z * w[k]; sx += dv * 0.48860251 * d.x * w[k];
            }
            if (sun && light && nlight > 0) {
                int64_t dopen = 0;
                for (int64_t k = 0; k < nlight; k++) {
                    V3 d{light[3 * k], light[3 * k + 1], light[3 * k + 2]};
                    dopen += (int)open_new(d) - (int)open_old(d);
                }
                sun[i] = (float)dopen / (float)nlight;
            }
            sh[4 * i] = (float)s0; sh[4 * i + 1] = (float)sy; sh[4 * i + 2] = (float)sz; sh[4 * i + 3] = (float)sx;
            if (hits) hits[i] = (int32_t)(2 * m);
            return;
        }
        // (ground that did not move: the difference, along the rays that can differ)
        // (the ground only as far as the answer needs it: none when removed and added pieces both block the ray (both scenes closed);
        // the new ground alone when a removed piece closes the old scene, the old alone the other way; when neither does, only whether
        // the old ground and the new differ along it (ground_pair eq). The same answers as both grounds traced whole)
        auto delta = [&](V3 d, int& dv) -> bool {      // (false: nothing that changed is on it)
            dv = 0;
            bool r = anyb(R, o, d), a = anyb(A, o, d), go = false, gn = false;
            if (!GL_EQ) ground_pair(fine, coarse, fx0, fx1, fz0, fz1, o, d, tmin, true, true, go, gn);
            else {
                if (r && a) return true;
                ground_pair(fine, coarse, fx0, fx1, fz0, fz1, o, d, tmin, !r, !a, go, gn, !r && !a);
            }
            bool xo = r || go, xn = a || gn, met = r || a || go != gn;
            if (xo == xn) return met;
            if (anyb(K, o, d)) return true;
            dv = (int)(!xn) - (int)(!xo);
            return true;
        };
        // the sky: left as it is when everything that changed can block no more than the limit (the group's answer, or the texel's own),
        // else traced along the group's directions (a superset of the texel's own: the rest meet nothing that changed and add nothing)
        bool trace = state == 1;
        if (state == 2) { bool all; double om = om_from(o, 0.0f, all); trace = all || om * ksh + far > limit; }
        if (trace) {
            const uint64_t* mark = gmark;
            for (int q = 0; q < 64; q++) {
                uint64_t bits = mark[q];
                while (bits) {
                    int b = __builtin_ctzll(bits); bits &= bits - 1;
                    int64_t k = q * 64 + b;
                    if (k >= mm) break;
                    V3 d{dirs[3 * k], dirs[3 * k + 1], dirs[3 * k + 2]};
                    int dv;
                    if (!delta(d, dv)) continue;
                    nh++;
                    if (!dv) continue;
                    s0 += dv * 0.28209479 * w[k]; sy += dv * 0.48860251 * d.y * w[k]; sz += dv * 0.48860251 * d.z * w[k]; sx += dv * 0.48860251 * d.x * w[k];
                }
            }
        }
        sh[4 * i] = (float)s0; sh[4 * i + 1] = (float)sy; sh[4 * i + 2] = (float)sz; sh[4 * i + 3] = (float)sx;
        // the sun: its disc, when it points at one of the sun's spheres
        if (sun && light && nlight > 0 && nsun > 0) {
            V3 L{sun_axis[0], sun_axis[1], sun_axis[2]};
            bool near = false;
            for (int64_t c = 0; c < nsun && !near; c++) {
                V3 C{sunsph[4 * c], sunsph[4 * c + 1], sunsph[4 * c + 2]}; float r = sunsph[4 * c + 3];
                V3 v = C - o; float along = dot(v, L);
                if (along < -r) continue;
                V3 perp = v - L * along;
                near = std::sqrt(dot(perp, perp)) <= r + std::max(0.0f, along) * tsun + 1e-3f;
            }
            if (near) {
                int64_t dopen = 0;
                for (int64_t k = 0; k < nlight; k++) {
                    V3 d{light[3 * k], light[3 * k + 1], light[3 * k + 2]};
                    int dv;
                    if (!delta(d, dv)) continue;
                    nh++; dopen += dv;
                }
                sun[i] = (float)dopen / (float)nlight;
            }
        }
        if (hits) hits[i] = nh;
    };
    // the texels in groups (`order` by group, `gstart`): the spheres looked at once a group, from its middle with each grown by the group's
    // reach; whether the group's sky can be left is decided from bounds both ways (spheres grown and shrunk), per texel only between them
    const int64_t ng = order ? ngroups : n;
    par(ng, threads, [&](int64_t gi) {
        int64_t a = order ? gstart[gi] : gi, b = order ? gstart[gi + 1] : gi + 1;
        auto at = [&](int64_t q) { return order ? (int64_t)order[q] : q; };
        float lo[3] = {INFINITY, INFINITY, INFINITY}, hi[3] = {-INFINITY, -INFINITY, -INFINITY}; int64_t c1 = 0;
        for (int64_t q = a; q < b; q++) {
            int64_t i = at(q); if (mode[i] != 1) continue;
            c1++; for (int k = 0; k < 3; k++) { lo[k] = std::min(lo[k], P[3 * i + k]); hi[k] = std::max(hi[k], P[3 * i + k]); }
        }
        uint64_t gmark[64] = {0}; int state = 0;
        if (c1) {
            V3 ctr{(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2};
            float g = 0;
            for (int64_t q = a; q < b; q++) {
                int64_t i = at(q); if (mode[i] != 1) continue;
                V3 d = V3{P[3 * i], P[3 * i + 1], P[3 * i + 2]} - ctr; g = std::max(g, std::sqrt(dot(d, d)));
            }
            g = g * 1.0001f + 1e-4f;
            bool allu, alll; double up = om_from(ctr, g, allu), lw = om_from(ctr, -g, alll);
            state = (alll || lw * ksh + far > limit) ? 1 : (!allu && up * ksh + far <= limit) ? 0 : 2;
            if (state) mark_from(ctr, g, gmark);
        }
        for (int64_t q = a; q < b; q++) texel(at(q), gmark, state);
    }, 1);      // (one group a fetch: a group of moved ground costs thousands of rays a texel, one of unchanged sky none, and they lie together)
}
}

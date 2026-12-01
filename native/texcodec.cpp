/* BLOCK-COMPRESSED PICTURES the game's baked light is stored in, decoded and encoded. Built into oot/lightbake.dll with lightbake.cpp
(native/build_lightbake.sh); Python: oot/texcodec.py; proof: tests/test_texcodec.py.

BC6H (the ground's light, TerrainArc *.bake_gi.extm, SIGNED half floats): the D3D11 format, all 14 modes and 32 two-region shapes.
The decoder gives the game's blocks bit for bit. The game's own encoder used every mode (Lost Woods, Kokiri Forest, Hyrule Field,
Desert Colossus, every layer: mode 1, two regions with 10-bit endpoints, on 54-65 % of blocks, the rest spread over all others), so
this one searches every mode and shape:
  - the error is the plain values' (the light the shader reads). Measured in half-float steps (DirectXTex's way) it gave up large
    values to hold tiny ones near zero: errors to 0.19 where the game's blocks keep 0.01 (fresh values, Kokiri 140000003B);
  - a region's endpoints: the line through its pixels, AND its two extreme pixels put on every pair of palette steps, solved and
    quantized in the mode's own steps (the game's encoder puts endpoints past the pixels: one at step 5 of 7, Lost Woods 030000000C;
    a line through the pixels' ends never finds those), then least squares;
  - the best 6 are refined in the mode's quantized steps: one endpoint channel, a region's two, or a whole channel (which keeps a
    transformed mode's differences) at a time.
  On fresh values (the game's own values plus 0.3 % noise, where the game's block is one valid answer) the total error is 0.1 to
  0.85 of the game's blocks', and 0 to 2 % of blocks come out worse than the game's (tests/test_texcodec.py).

BC5 (the ground's AO, *.bake_ao.extm): two BC4 channels, endpoints searched around the values' range in both of BC4's palettes; the
game's AO blocks come back bit for bit.

BC7 (the baked light's direction pictures, Tex/RBake_Scene_*_d1_shgi0_un3: a room turned from home has its directions turned, oot/roomlight.py):
all 8 modes decoded as texture2ddecoder decodes them (the game's blocks and random blocks of every mode); the encoder (below, "the BC7
encoder") searches modes 0-6, alpha always 255. The game's decoded blocks encoded again: 98.4 % exact, none more than 8 off (one step of
mode 2's 5-bit endpoints), mean 0.001 (128,423 blocks of 8 pictures); 120,000 of those blocks a second on 16 threads, 50,000 to 70,000 of
turned light directions (no block exact: about 210 us of CPU each).
*/
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <thread>
#include <emmintrin.h>
#include <vector>

namespace tc {

template <class F> void par(int64_t n, int threads, F f) {
    if (threads <= 0) threads = (int)std::max(1u, std::thread::hardware_concurrency());
    std::atomic<int64_t> next{0};
    auto work = [&] {
        for (;;) {
            int64_t i = next.fetch_add(16);
            if (i >= n) break;
            for (int64_t k = i; k < std::min(n, i + 16); k++) f(k);
        }
    };
    std::vector<std::thread> ts;
    for (int k = 1; k < threads; k++) ts.emplace_back(work);
    work();
    for (auto& t : ts) t.join();
}

// ---------------------------------------------------------------- BC6H tables (D3D11)
struct Mode {
    int value, mbits, prec, db[3];
    bool tr;
    int regions;
    const char* layout;
    int nf;
    uint8_t field[128], bit[128];      // field: channel * 4 + endpoint (w x y z), 12 the shape
};

Mode MODES[14] = {
    {0x00, 2, 10, {5, 5, 5}, true, 2, "gy4 by4 bz4 rw9:0 gw9:0 bw9:0 rx4:0 gz4 gy3:0 gx4:0 bz0 gz3:0 bx4:0 bz1 by3:0 ry4:0 bz2 rz4:0 bz3 d4:0"},
    {0x01, 2, 7, {6, 6, 6}, true, 2, "gy5 gz4 gz5 rw6:0 bz0 bz1 by4 gw6:0 by5 bz2 gy4 bw6:0 bz3 bz5 bz4 rx5:0 gy3:0 gx5:0 gz3:0 bx5:0 by3:0 ry5:0 rz5:0 d4:0"},
    {0x02, 5, 11, {5, 4, 4}, true, 2, "rw9:0 gw9:0 bw9:0 rx4:0 rw10 gy3:0 gx3:0 gw10 bz0 gz3:0 bx3:0 bw10 bz1 by3:0 ry4:0 bz2 rz4:0 bz3 d4:0"},
    {0x06, 5, 11, {4, 5, 4}, true, 2, "rw9:0 gw9:0 bw9:0 rx3:0 rw10 gz4 gy3:0 gx4:0 gw10 gz3:0 bx3:0 bw10 bz1 by3:0 ry3:0 bz0 bz2 rz3:0 gy4 bz3 d4:0"},
    {0x0A, 5, 11, {4, 4, 5}, true, 2, "rw9:0 gw9:0 bw9:0 rx3:0 rw10 by4 gy3:0 gx3:0 gw10 bz0 gz3:0 bx4:0 bw10 by3:0 ry3:0 bz1 bz2 rz3:0 bz4 bz3 d4:0"},
    {0x0E, 5, 9, {5, 5, 5}, true, 2, "rw8:0 by4 gw8:0 gy4 bw8:0 bz4 rx4:0 gz4 gy3:0 gx4:0 bz0 gz3:0 bx4:0 bz1 by3:0 ry4:0 bz2 rz4:0 bz3 d4:0"},
    {0x12, 5, 8, {6, 5, 5}, true, 2, "rw7:0 gz4 by4 gw7:0 bz2 gy4 bw7:0 bz3 bz4 rx5:0 gy3:0 gx4:0 bz0 gz3:0 bx4:0 bz1 by3:0 ry5:0 rz5:0 d4:0"},
    {0x16, 5, 8, {5, 6, 5}, true, 2, "rw7:0 bz0 by4 gw7:0 gy5 gy4 bw7:0 gz5 bz4 rx4:0 gz4 gy3:0 gx5:0 gz3:0 bx4:0 bz1 by3:0 ry4:0 bz2 rz4:0 bz3 d4:0"},
    {0x1A, 5, 8, {5, 5, 6}, true, 2, "rw7:0 bz1 by4 gw7:0 by5 gy4 bw7:0 bz5 bz4 rx4:0 gz4 gy3:0 gx4:0 bz0 gz3:0 bx5:0 by3:0 ry4:0 bz2 rz4:0 bz3 d4:0"},
    {0x1E, 5, 6, {6, 6, 6}, false, 2, "rw5:0 gz4 bz0 bz1 by4 gw5:0 gy5 by5 bz2 gy4 bw5:0 gz5 bz3 bz5 bz4 rx5:0 gy3:0 gx5:0 gz3:0 bx5:0 by3:0 ry5:0 rz5:0 d4:0"},
    {0x03, 5, 10, {10, 10, 10}, false, 1, "rw9:0 gw9:0 bw9:0 rx9:0 gx9:0 bx9:0"},
    {0x07, 5, 11, {9, 9, 9}, true, 1, "rw9:0 gw9:0 bw9:0 rx8:0 rw10 gx8:0 gw10 bx8:0 bw10"},
    {0x0B, 5, 12, {8, 8, 8}, true, 1, "rw9:0 gw9:0 bw9:0 rx7:0 rw10:11 gx7:0 gw10:11 bx7:0 bw10:11"},
    {0x0F, 5, 16, {4, 4, 4}, true, 1, "rw9:0 gw9:0 bw9:0 rx3:0 rw10:15 gx3:0 gw10:15 bx3:0 bw10:15"},
};
const uint16_t PART[32] = {0xCCCC, 0x8888, 0xEEEE, 0xECC8, 0xC880, 0xFEEC, 0xFEC8, 0xEC80, 0xC800, 0xFFEC, 0xFE80, 0xE800, 0xFFE8, 0xFF00,
                           0xFFF0, 0xF000, 0xF710, 0x008E, 0x7100, 0x08CE, 0x008C, 0x7310, 0x3100, 0x8CCE, 0x088C, 0x3110, 0x6666, 0x366C,
                           0x17E8, 0x0FF0, 0x718E, 0x399C};
const int ANCHOR[32] = {15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 2, 8, 2, 2, 8, 8, 15, 2, 8, 2, 2, 8, 8, 2, 2};
const int W3[8] = {0, 9, 18, 27, 37, 46, 55, 64};
const int W4[16] = {0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64};
int MODE_OF[32];          // mode bits (5) -> index in MODES, -1 reserved
const int F16MAX = 0x7BFF;

void push(Mode& m, int f, int b) { m.field[m.nf] = (uint8_t)f; m.bit[m.nf] = (uint8_t)b; m.nf++; }

void parse(Mode& m) {
    // "rw9:0" bits 0..9 stored low first; "rw10:15" bits 15..10 stored high first; "gy4" one bit (oot/texcodec.py says the same)
    const char* s = m.layout;
    m.nf = 0;
    while (*s) {
        while (*s == ' ') s++;
        if (!*s) break;
        int f;
        if (*s == 'd') { f = 12; s++; }
        else { f = (s[0] == 'r' ? 0 : s[0] == 'g' ? 1 : 2) * 4 + (s[1] - 'w'); s += 2; }
        int a = 0;
        while (*s >= '0' && *s <= '9') a = a * 10 + (*s++ - '0');
        if (*s == ':') {
            s++;
            int b = 0;
            while (*s >= '0' && *s <= '9') b = b * 10 + (*s++ - '0');
            if (a >= b) for (int k = b; k <= a; k++) push(m, f, k);
            else for (int k = b; k >= a; k--) push(m, f, k);
        } else push(m, f, a);
    }
}

struct Init {
    Init() {
        for (int k = 0; k < 32; k++) MODE_OF[k] = -1;
        for (int i = 0; i < 14; i++) {
            parse(MODES[i]);
            if (MODES[i].mbits == 2) { for (int k = 0; k < 32; k++) if ((k & 3) == MODES[i].value) MODE_OF[k] = i; }
            else MODE_OF[MODES[i].value] = i;
        }
    }
} init_;

inline int getbit(const uint8_t* b, int p) { return (b[p >> 3] >> (p & 7)) & 1; }
inline void setbit(uint8_t* b, int p, int v) { if (v) b[p >> 3] |= (uint8_t)(1 << (p & 7)); }
inline int sext(int v, int nb) { return (v & (1 << (nb - 1))) ? v - (1 << nb) : v; }

inline int unq(int v, int prec, bool sg) {
    if (!sg) {
        if (prec >= 15) return v;
        if (v == 0) return 0;
        if (v == (1 << prec) - 1) return 0xFFFF;
        return ((v << 16) + 0x8000) >> prec;
    }
    if (prec >= 16) return v;
    int a = v < 0 ? -v : v, q;
    if (a == 0) q = 0;
    else if (a >= (1 << (prec - 1)) - 1) q = 0x7FFF;
    else q = ((a << 15) + 0x4000) >> (prec - 1);
    return v < 0 ? -q : q;
}

// the interpolated value -> the half's bits as a signed number (sign and magnitude), the space errors are measured in
inline int finish_int(int r, bool sg) {
    if (!sg) return (r * 31) >> 6;
    return r < 0 ? -(((-r) * 31) >> 5) : (r * 31) >> 5;
}
inline uint16_t to_half(int f) { return f < 0 ? (uint16_t)(0x8000 | -f) : (uint16_t)f; }
inline int from_half(uint16_t h, bool sg) {
    int m = h & 0x7FFF;
    if (m > F16MAX) m = F16MAX;       // inf and NaN: the largest finite
    if (h & 0x8000) return sg ? -m : 0;
    return m;
}

void decode_block(const uint8_t* b, bool sg, uint16_t* out) {
    int mi = MODE_OF[b[0] & 31];       // (modes 1 and 2 use two mode bits: every 5-bit value ending 00 or 01 maps to them)
    if (mi < 0) { memset(out, 0, 96); return; }
    const Mode& M = MODES[mi];
    int F[13] = {0};
    int pos = M.mbits;
    for (int i = 0; i < M.nf; i++, pos++) F[M.field[i]] |= getbit(b, pos) << M.bit[i];
    int ep[4][3];
    for (int c = 0; c < 3; c++) {
        int e[4] = {F[c * 4], F[c * 4 + 1], F[c * 4 + 2], F[c * 4 + 3]};
        if (sg) e[0] = sext(e[0], M.prec);
        for (int i = 1; i < 4; i++) {
            if (M.tr) {
                e[i] = (e[0] + sext(e[i], M.db[c])) & ((1 << M.prec) - 1);
                if (sg) e[i] = sext(e[i], M.prec);
            } else if (sg) e[i] = sext(e[i], M.prec);
        }
        for (int i = 0; i < 4; i++) ep[i][c] = unq(e[i], M.prec, sg);
    }
    int shape = M.regions == 2 ? F[12] : 0;
    pos = M.regions == 2 ? 82 : 65;
    const int* W = M.regions == 2 ? W3 : W4;
    for (int p = 0; p < 16; p++) {
        int nb = M.regions == 2 ? ((p == 0 || p == ANCHOR[shape]) ? 2 : 3) : (p == 0 ? 3 : 4);
        int idx = 0;
        for (int k = 0; k < nb; k++) idx |= getbit(b, pos + k) << k;
        pos += nb;
        int s = M.regions == 2 ? (PART[shape] >> p) & 1 : 0;
        for (int c = 0; c < 3; c++) {
            int r = ((64 - W[idx]) * ep[2 * s][c] + W[idx] * ep[2 * s + 1][c] + 32) >> 6;
            out[p * 3 + c] = to_half(finish_int(r, sg));
        }
    }
}

// ---------------------------------------------------------------- BC6H encoder
float HALF[65536];       // half bits -> float
struct HalfTable {
    HalfTable() {
        for (int h = 0; h < 65536; h++) {
            int e = (h >> 10) & 31, m = h & 1023;
            float v = e == 0 ? std::ldexp((float)m, -24) : e == 31 ? (m ? NAN : INFINITY) : std::ldexp((float)(m | 1024), e - 25);
            HALF[h] = (h & 0x8000) ? -v : v;
        }
    }
} half_table_;
inline float int_to_float(int f) { return f < 0 ? -HALF[-f] : HALF[f]; }

int METRIC = 1;          // 1: error in plain values, 0: in half-float steps (DirectXTex's; tc_bc6h_metric, for the comparison)

struct Block {
    bool sg;
    int T[16][3];        // the target as half bits, signed
    double U[16][3];     // the same before the decoder's last step (the space endpoints interpolate in)
    float Tf[16][3];     // the target's values
    double Wp[16];       // how much one step of U moves a pixel's value, squared (METRIC 1; else 1): weights the fits so they measure
                         // what the pick measures
};

// the size of one step of U at a value with half bits f (signed): a half's step there, times 31/32 (or 31/64) for the decoder's last step
inline double step_at(int f, bool sg) {
    int m = f < 0 ? -f : f;
    int e = m >> 10;
    double ulp = e == 0 ? std::ldexp(1.0, -24) : std::ldexp(1.0, e - 25);
    return ulp * (sg ? 31.0 / 32.0 : 31.0 / 64.0);
}

void fill(Block& B, const uint16_t* half, bool sg) {
    B.sg = sg;
    for (int p = 0; p < 16; p++) {
        double w = 0;
        for (int c = 0; c < 3; c++) {
            B.T[p][c] = from_half(half[p * 3 + c], sg);
            B.U[p][c] = B.T[p][c] * (sg ? 32.0 / 31.0 : 64.0 / 31.0);
            B.Tf[p][c] = int_to_float(B.T[p][c]);
            double st = step_at(B.T[p][c], sg);
            w += st * st;
        }
        B.Wp[p] = METRIC == 1 ? w / 3 * 1e8 : 1.0;
    }
}

struct Cand {
    int mode = -1, shape = 0;
    int q[4][3];         // quantized endpoints: region 0 (q[0], q[1]), region 1 (q[2], q[3])
    uint8_t idx[16];
    double re[2] = {0, 0};       // each region's error
    double err = HUGE_VAL;
};

inline int qmax(int prec, bool sg) { return sg ? (prec >= 16 ? 32767 : (1 << (prec - 1)) - 1) : (prec >= 16 ? 65535 : (1 << prec) - 1); }
inline int qmin(int prec, bool sg) { return sg ? -qmax(prec, sg) : 0; }

// the quantized endpoint whose unquantized value is nearest u
struct QuantScale {      // (quant's scale per signedness and precision, worked out once: the same values, ldexp is costly per call)
    double s[2][17];
    QuantScale() {
        for (int sg = 0; sg < 2; sg++)
            for (int prec = 1; prec <= 16; prec++)
                s[sg][prec] = prec >= (sg ? 16 : 15) ? 1.0 : sg ? std::ldexp(1.0, prec - 1) / 32768.0 : std::ldexp(1.0, prec) / 65536.0;
    }
} quant_scale_;

int quant(double u, int prec, bool sg) {
    int lo = qmin(prec, sg), hi = qmax(prec, sg);
    double scale = quant_scale_.s[sg][prec];
    double v = std::clamp(u * scale, -1e9, 1e9);
    int q0 = (int)v;      // (floor: v is within +-1e9; std::floor is a library call here)
    if ((double)q0 > v) q0--;
    int best = std::clamp(q0, lo, hi);
    double be = std::fabs(unq(best, prec, sg) - u);
    for (int d = -1; d <= 2; d++) {
        if (!d) continue;      // (q0 itself: where it starts)
        int q = std::clamp(q0 + d, lo, hi);
        double e = std::fabs(unq(q, prec, sg) - u);
        if (e < be) { be = e; best = q; }
    }
    return best;
}

inline int region_px(const Mode& M, int shape, int s, int* px) {
    int n = 0;
    for (int p = 0; p < 16; p++) if ((M.regions == 2 ? ((PART[shape] >> p) & 1) : 0) == s) px[n++] = p;
    return n;
}

// one region's error with quantized endpoints a, b, choosing each pixel's best palette step (into idx)
double region_err(const Block& B, const Mode& M, const int* px, int n, const int* a, const int* b, uint8_t* idx, double bound = HUGE_VAL) {
    int levels = M.regions == 2 ? 8 : 16;
    const int* W = M.regions == 2 ? W3 : W4;
    int pal[16][3];
    for (int c = 0; c < 3; c++) {
        int ua = unq(a[c], M.prec, B.sg), ub = unq(b[c], M.prec, B.sg);
        for (int i = 0; i < levels; i++) pal[i][c] = finish_int(((64 - W[i]) * ua + W[i] * ub + 32) >> 6, B.sg);
    }
    double tot = 0;
    if (METRIC == 1) {      // squared value error
        // (4 steps at a time: each the same float differences, squared and summed in double in the same order, and the first least
        // kept, as one step at a time gives it: the same answer bit for bit)
        alignas(16) float pf[3][16];
        for (int i = 0; i < levels; i++) for (int c = 0; c < 3; c++) pf[c][i] = int_to_float(pal[i][c]);
        for (int k = 0; k < n; k++) {
            const float* t = B.Tf[px[k]];
            const __m128 t0 = _mm_set1_ps(t[0]), t1 = _mm_set1_ps(t[1]), t2 = _mm_set1_ps(t[2]);
            alignas(16) double e[16];
            for (int i = 0; i < levels; i += 4) {
                __m128 a = _mm_sub_ps(t0, _mm_load_ps(pf[0] + i)), b = _mm_sub_ps(t1, _mm_load_ps(pf[1] + i)), c = _mm_sub_ps(t2, _mm_load_ps(pf[2] + i));
                __m128d al = _mm_cvtps_pd(a), bl = _mm_cvtps_pd(b), cl = _mm_cvtps_pd(c);
                __m128d ah = _mm_cvtps_pd(_mm_movehl_ps(a, a)), bh = _mm_cvtps_pd(_mm_movehl_ps(b, b)), ch = _mm_cvtps_pd(_mm_movehl_ps(c, c));
                _mm_store_pd(e + i, _mm_add_pd(_mm_add_pd(_mm_mul_pd(al, al), _mm_mul_pd(bl, bl)), _mm_mul_pd(cl, cl)));
                _mm_store_pd(e + i + 2, _mm_add_pd(_mm_add_pd(_mm_mul_pd(ah, ah), _mm_mul_pd(bh, bh)), _mm_mul_pd(ch, ch)));
            }
            double be = 1e300;
            int bi = 0;
            for (int i = 0; i < levels; i++) if (e[i] < be) { be = e[i]; bi = i; }
            tot += be;
            if (idx) idx[px[k]] = (uint8_t)bi;
            if (tot >= bound) return tot;      // already worse than what it is measured against
        }
        return tot;
    }
    for (int k = 0; k < n; k++) {
        const int* t = B.T[px[k]];
        double be = HUGE_VAL;
        int bi = 0;
        for (int i = 0; i < levels; i++) {
            double d0 = t[0] - pal[i][0], d1 = t[1] - pal[i][1], d2 = t[2] - pal[i][2];
            double e = d0 * d0 + d1 * d1 + d2 * d2;
            if (e < be) { be = e; bi = i; }
        }
        tot += be;
        if (idx) idx[px[k]] = (uint8_t)bi;
        if (tot >= bound) return tot;
    }
    return tot;
}

// the line through a region's pixels (their principal axis, each pixel weighted by Wp), as two end points in U
void line_fit(const Block& B, const int* px, int n, double* A, double* Bo) {
    double m[3] = {0, 0, 0}, ws = 0;
    for (int k = 0; k < n; k++) { ws += B.Wp[px[k]]; for (int c = 0; c < 3; c++) m[c] += B.Wp[px[k]] * B.U[px[k]][c]; }
    for (int c = 0; c < 3; c++) m[c] /= ws;
    double C[3][3] = {{0}};
    for (int k = 0; k < n; k++) {
        double d[3] = {B.U[px[k]][0] - m[0], B.U[px[k]][1] - m[1], B.U[px[k]][2] - m[2]};
        for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) C[i][j] += B.Wp[px[k]] * d[i] * d[j];
    }
    // start from the widest channel's extent so a one-channel block finds its axis at once
    double v[3], mx[3] = {-1e30, -1e30, -1e30}, mn[3] = {1e30, 1e30, 1e30};
    for (int k = 0; k < n; k++) for (int c = 0; c < 3; c++) { mx[c] = std::max(mx[c], B.U[px[k]][c]); mn[c] = std::min(mn[c], B.U[px[k]][c]); }
    for (int c = 0; c < 3; c++) v[c] = mx[c] - mn[c] + 1e-9;
    for (int it = 0; it < 8; it++) {
        double w[3] = {0, 0, 0};
        for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) w[i] += C[i][j] * v[j];
        double l = std::sqrt(w[0] * w[0] + w[1] * w[1] + w[2] * w[2]);
        if (l < 1e-300) break;
        for (int i = 0; i < 3; i++) v[i] = w[i] / l;
    }
    double l = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
    for (int i = 0; i < 3; i++) v[i] /= l;
    double t0 = 1e30, t1 = -1e30;
    for (int k = 0; k < n; k++) {
        double t = (B.U[px[k]][0] - m[0]) * v[0] + (B.U[px[k]][1] - m[1]) * v[1] + (B.U[px[k]][2] - m[2]) * v[2];
        t0 = std::min(t0, t); t1 = std::max(t1, t);
    }
    for (int c = 0; c < 3; c++) { A[c] = m[c] + v[c] * t0; Bo[c] = m[c] + v[c] * t1; }
}

// a region's endpoints in a mode: (1) the line through its pixels' ends, and the four diagonals of their box, quantized; (2) its two extreme pixels put on every pair of
// palette steps i < j, the endpoints solved from them and quantized (the game's encoder often puts endpoints past the pixels: one pixel
// at step 5 of 7, Lost Woods 030000000C; and on a mode's coarse steps an endpoint far out loses less to rounding at the pixels);
// (3) least squares to the steps the best of those gave. Returns the region's error.
int RAMP_EDGE = 16;      // the extreme pixels go on steps this near each end: all (3 is twice as fast but up to 0.08 off, tc_bc6h_tune)

double fit_region(const Block& B, const Mode& M, const int* px, int n, int* qa, int* qb) {
    int levels = M.regions == 2 ? 8 : 16;
    const int* W = M.regions == 2 ? W3 : W4;
    double A[3], Bo[3];
    line_fit(B, px, n, A, Bo);
    for (int c = 0; c < 3; c++) { qa[c] = quant(A[c], M.prec, B.sg); qb[c] = quant(Bo[c], M.prec, B.sg); }
    uint8_t idx[16];
    double err = region_err(B, M, px, n, qa, qb, idx);
    if (err == 0) return 0;
    {   // the corners of the pixels' box: each channel's least and most, along the box's four diagonals
        double lo3[3] = {1e300, 1e300, 1e300}, hi3[3] = {-1e300, -1e300, -1e300};
        for (int k = 0; k < n; k++) for (int c = 0; c < 3; c++) { lo3[c] = std::min(lo3[c], B.U[px[k]][c]); hi3[c] = std::max(hi3[c], B.U[px[k]][c]); }
        for (int diag = 0; diag < 4 && err > 0; diag++) {
            int na[3], nb[3];
            for (int c = 0; c < 3; c++) {
                bool flip = c > 0 && ((diag >> (c - 1)) & 1);
                na[c] = quant(flip ? hi3[c] : lo3[c], M.prec, B.sg);
                nb[c] = quant(flip ? lo3[c] : hi3[c], M.prec, B.sg);
            }
            uint8_t i2[16];
            double e = region_err(B, M, px, n, na, nb, i2, err);
            if (e < err) { err = e; memcpy(qa, na, sizeof na); memcpy(qb, nb, sizeof nb); memcpy(idx, i2, 16); }
        }
    }
    if (err == 0) return 0;
    double d[3] = {Bo[0] - A[0], Bo[1] - A[1], Bo[2] - A[2]};
    int lo = px[0], hi = px[0];
    double tl = 1e300, th = -1e300;
    for (int k = 0; k < n; k++) {
        const double* u = B.U[px[k]];
        double t = (u[0] - A[0]) * d[0] + (u[1] - A[1]) * d[1] + (u[2] - A[2]) * d[2];
        if (t < tl) { tl = t; lo = px[k]; }
        if (t > th) { th = t; hi = px[k]; }
    }
    if (lo != hi) {
        // (pairs of steps often round to endpoints already tried: the same error, never better, so tried once)
        int seen[136][6]; int ns = 0;
        for (int i = 0; i < std::min(levels, RAMP_EDGE) && err > 0; i++)
            for (int j = std::max(i + 1, levels - RAMP_EDGE); j < levels; j++) {
                double wi = W[i] / 64.0, wj = W[j] / 64.0;
                int na[3], nb[3];
                for (int c = 0; c < 3; c++) {
                    double span = (B.U[hi][c] - B.U[lo][c]) / (wj - wi), a = B.U[lo][c] - span * wi;
                    na[c] = quant(a, M.prec, B.sg);
                    nb[c] = quant(a + span, M.prec, B.sg);
                }
                bool dup = false;
                for (int q = 0; q < ns && !dup; q++)
                    dup = seen[q][0] == na[0] && seen[q][1] == na[1] && seen[q][2] == na[2] && seen[q][3] == nb[0] && seen[q][4] == nb[1] && seen[q][5] == nb[2];
                if (dup) continue;
                if (ns < 136) { int* s = seen[ns++]; s[0] = na[0]; s[1] = na[1]; s[2] = na[2]; s[3] = nb[0]; s[4] = nb[1]; s[5] = nb[2]; }
                uint8_t i2[16];
                double e = region_err(B, M, px, n, na, nb, i2, err);
                if (e < err) { err = e; memcpy(qa, na, sizeof na); memcpy(qb, nb, sizeof nb); memcpy(idx, i2, 16); }
            }
    }
    for (int it = 0; it < 2 && err > 0; it++) {
        double s00 = 0, s01 = 0, s11 = 0, r0[3] = {0, 0, 0}, r1[3] = {0, 0, 0};
        for (int k = 0; k < n; k++) {
            double t = W[idx[px[k]]] / 64.0, s = 1 - t, wp = B.Wp[px[k]];
            s00 += wp * s * s; s01 += wp * s * t; s11 += wp * t * t;
            for (int c = 0; c < 3; c++) { r0[c] += wp * s * B.U[px[k]][c]; r1[c] += wp * t * B.U[px[k]][c]; }
        }
        double det = s00 * s11 - s01 * s01;
        if (std::fabs(det) < 1e-12 * (s00 * s11 + 1e-300)) break;
        int na[3], nb[3];
        for (int c = 0; c < 3; c++) {
            na[c] = quant((r0[c] * s11 - r1[c] * s01) / det, M.prec, B.sg);
            nb[c] = quant((r1[c] * s00 - r0[c] * s01) / det, M.prec, B.sg);
        }
        uint8_t i2[16];
        double e2 = region_err(B, M, px, n, na, nb, i2, err);
        if (e2 >= err) break;
        err = e2;
        memcpy(qa, na, sizeof na); memcpy(qb, nb, sizeof nb); memcpy(idx, i2, 16);
    }
    return err;
}

double region_eval(const Block& B, const Mode& M, Cand& c, int s) {
    int px[16], n = region_px(M, c.shape, s, px);
    return c.re[s] = region_err(B, M, px, n, c.q[2 * s], c.q[2 * s + 1], c.idx);
}

double cand_err(const Block& B, const Mode& M, Cand& c) {
    c.err = 0;
    for (int s = 0; s < M.regions; s++) c.err += region_eval(B, M, c, s);
    return c.err;
}

// the anchor pixels' top index bit must be 0: swap a region's endpoints (and flip its indices) where it is not; then whether the
// endpoints fit the mode (a transformed mode stores the others as differences from the first)
bool finalize(const Mode& M, Cand& c) {
    int levels = M.regions == 2 ? 8 : 16;
    for (int s = 0; s < M.regions; s++) {
        int anchor = s == 0 ? 0 : ANCHOR[c.shape];
        if (c.idx[anchor] >= levels / 2) {
            for (int k = 0; k < 3; k++) std::swap(c.q[2 * s][k], c.q[2 * s + 1][k]);
            for (int p = 0; p < 16; p++)
                if ((M.regions == 2 ? ((PART[c.shape] >> p) & 1) : 0) == s) c.idx[p] = (uint8_t)(levels - 1 - c.idx[p]);
        }
    }
    if (!M.tr) return true;
    for (int i = 1; i < 2 * M.regions; i++)
        for (int k = 0; k < 3; k++) {
            int d = c.q[i][k] - c.q[0][k];
            if (d < -(1 << (M.db[k] - 1)) || d > (1 << (M.db[k] - 1)) - 1) return false;
        }
    return true;
}

// a transformed mode whose differences do not fit: pull the other endpoints toward the first until they do
void clamp_deltas(const Mode& M, Cand& c, bool sg) {
    if (!M.tr) return;
    for (int i = 1; i < 2 * M.regions; i++)
        for (int k = 0; k < 3; k++) {
            int lo = -(1 << (M.db[k] - 1)), hi = (1 << (M.db[k] - 1)) - 1;
            c.q[i][k] = std::clamp(c.q[0][k] + std::clamp(c.q[i][k] - c.q[0][k], lo, hi), qmin(M.prec, sg), qmax(M.prec, sg));
        }
}

// a candidate in a mode and shape: each region fitted, then made to fit the mode (its differences clamped if they must be); false if not
struct FitCache {        // a region's fit depends on its pixels and the mode's precision only: modes sharing a precision share it
    int prec[4] = {-1, -1, -1, -1};
    int q[4][33][2][2][3];
};

bool candidate(const Block& B, int mi, int shape, Cand& c, FitCache* fc = nullptr) {
    const Mode& M = MODES[mi];
    c.mode = mi;
    c.shape = M.regions == 2 ? shape : 0;
    int slot = -1;
    if (fc && M.regions == 2) {
        for (int k = 0; k < 4 && slot < 0; k++) if (fc->prec[k] == M.prec) slot = k;
        if (slot >= 0 && shape < 32 && fc->q[slot][shape][0][0][0] != INT32_MIN) {
            for (int s = 0; s < 2; s++) for (int e = 0; e < 2; e++) memcpy(c.q[2 * s + e], fc->q[slot][shape][s][e], 12);
            cand_err(B, M, c);
            goto fitted;
        }
    }
    for (int s = 0; s < M.regions; s++) {
        int px[16], n = region_px(M, c.shape, s, px);
        fit_region(B, M, px, n, c.q[2 * s], c.q[2 * s + 1]);
    }
    if (slot >= 0) for (int s = 0; s < 2; s++) for (int e = 0; e < 2; e++) memcpy(fc->q[slot][shape][s][e], c.q[2 * s + e], 12);
    cand_err(B, M, c);
fitted:
    if (finalize(M, c)) return true;
    clamp_deltas(M, c, B.sg);
    cand_err(B, M, c);
    return finalize(M, c);
}

// moves endpoints in the mode's quantized steps (halving the step) while the block's error falls and they still fit: one endpoint
// channel, both endpoints of a region together or apart, and every endpoint of a channel together (which keeps a transformed mode's
// differences, so a fit held by its difference limit can still move). A move inside one region measures that region only.
bool try_move(const Block& B, const Mode& M, Cand& c, int first, int count, int region, int k, int step, int spread = 0) {
    Cand t = c;
    for (int e = first; e < first + count; e++) {
        int v = t.q[e][k] + (spread ? ((e - first) & 1 ? step : -step) : step);
        if (v < qmin(M.prec, B.sg) || v > qmax(M.prec, B.sg)) return false;
        t.q[e][k] = v;
    }
    if (region >= 0) { region_eval(B, M, t, region); t.err = t.re[0] + (M.regions == 2 ? t.re[1] : 0); }
    else cand_err(B, M, t);
    if (t.err >= c.err || !finalize(M, t)) return false;
    c = t;
    return true;
}

// steps from 2^top down to 1: at least 8 (a 6-bit mode's endpoints sit 4 % of the range apart, and the right one can be 8 steps off)
void refine(const Block& B, Cand& c) {
    const Mode& M = MODES[c.mode];
    int top = std::max(3, M.prec - 7);
    for (int pass = 0; pass < 6 && c.err > 0; pass++) {
        bool better = false;
        for (int k = 0; k < 3; k++)
            for (int sh = top; sh >= 0; sh--)
                for (int dir = -1; dir <= 1; dir += 2) {
                    int step = dir * (1 << sh);
                    for (int e = 0; e < 2 * M.regions; e++) better |= try_move(B, M, c, e, 1, e / 2, k, step);
                    for (int r = 0; r < M.regions; r++) {
                        better |= try_move(B, M, c, 2 * r, 2, r, k, step);
                        better |= try_move(B, M, c, 2 * r, 2, r, k, step, 1);      // (the two apart, or together)
                    }
                    if (M.regions == 2) better |= try_move(B, M, c, 0, 4, -1, k, step);
                }
        if (!better) break;
    }
}

void pack(const Cand& c, uint8_t* out) {
    const Mode& M = MODES[c.mode];
    memset(out, 0, 16);
    for (int k = 0; k < M.mbits; k++) setbit(out, k, (M.value >> k) & 1);
    int F[13] = {0};
    for (int k = 0; k < 3; k++)
        for (int i = 0; i < 2 * M.regions; i++) {
            int v = c.q[i][k];
            if (M.tr && i > 0) F[k * 4 + i] = (v - c.q[0][k]) & ((1 << M.db[k]) - 1);
            else F[k * 4 + i] = v & ((1 << M.prec) - 1);
        }
    F[12] = c.shape;
    int pos = M.mbits;
    for (int i = 0; i < M.nf; i++, pos++) setbit(out, pos, (F[M.field[i]] >> M.bit[i]) & 1);
    pos = M.regions == 2 ? 82 : 65;
    for (int p = 0; p < 16; p++) {
        int nb = M.regions == 2 ? ((p == 0 || p == ANCHOR[c.shape]) ? 2 : 3) : (p == 0 ? 3 : 4);
        for (int k = 0; k < nb; k++) setbit(out, pos + k, (c.idx[p] >> k) & 1);
        pos += nb;
    }
}

int REFINED = 6;             // the best candidates refined in quantized steps (tc_bc6h_tune)

void encode_block(const uint16_t* half, bool sg, uint8_t* out) {
    Block B;
    fill(B, half, sg);
    std::vector<Cand> all;
    all.reserve(10 * 32 + 4);
    FitCache fc;      // the shared precisions of the two-region modes: 11 (three modes), 8 (three), and 10, 7, 9, 6 alone
    fc.prec[0] = 11; fc.prec[1] = 8;
    for (int k = 0; k < 2; k++) for (int sh = 0; sh < 33; sh++) fc.q[k][sh][0][0][0] = INT32_MIN;
    bool exact = false;
    for (int mi = 0; mi < 14 && !exact; mi++) {
        int shapes = MODES[mi].regions == 2 ? 32 : 1;      // every shape (picking 8 by an unquantized estimate missed the game's own)
        for (int si = 0; si < shapes && !exact; si++) {
            Cand c;
            if (!candidate(B, mi, si, c, &fc)) continue;
            all.push_back(c);
            exact = c.err == 0;
        }
    }
    std::sort(all.begin(), all.end(), [](const Cand& a, const Cand& b) { return a.err < b.err; });
    Cand best = all[0];
    for (int k = 0; k < (int)all.size() && k < REFINED && best.err > 0; k++) {
        Cand c = all[k];
        refine(B, c);
        if (c.err < best.err) best = c;
    }
    pack(best, out);
}

// diagnosis (tc_bc6h_try): one block in a given mode and shape; stage 1: fitted, 2: and refined. Returns its error, -1 if it cannot fit
double encode_forced(const uint16_t* half, bool sg, int mi, int shape, uint8_t* out, int stage) {
    Block B;
    fill(B, half, sg);
    Cand c;
    if (!candidate(B, mi, shape, c)) return -1;
    if (stage >= 2) refine(B, c);
    pack(c, out);
    return c.err;
}

// ---------------------------------------------------------------- BC4 / BC5
inline void bc4_palette(int r0, int r1, int* pal) {
    pal[0] = r0; pal[1] = r1;
    if (r0 > r1) for (int i = 2; i < 8; i++) pal[i] = ((8 - i) * r0 + (i - 1) * r1) / 7;
    else {
        for (int i = 2; i < 6; i++) pal[i] = ((6 - i) * r0 + (i - 1) * r1) / 5;
        pal[6] = 0; pal[7] = 255;
    }
}

void bc4_decode(const uint8_t* b, uint8_t* out, int stride) {
    int pal[8];
    bc4_palette(b[0], b[1], pal);
    uint64_t bits = 0;
    for (int k = 0; k < 6; k++) bits |= (uint64_t)b[2 + k] << (8 * k);
    for (int p = 0; p < 16; p++) out[p * stride] = (uint8_t)pal[(bits >> (3 * p)) & 7];
}

int bc4_err(const uint8_t* v, int r0, int r1, uint8_t* idx) {
    int pal[8];
    bc4_palette(r0, r1, pal);
    int tot = 0;
    for (int p = 0; p < 16; p++) {
        int be = 1 << 30, bi = 0;
        for (int i = 0; i < 8; i++) {
            int d = v[p] - pal[i];
            if (d * d < be) { be = d * d; bi = i; }
        }
        tot += be;
        if (idx) idx[p] = (uint8_t)bi;
    }
    return tot;
}

void bc4_encode(const uint8_t* v, uint8_t* out) {
    int mn = 255, mx = 0, mn6 = 255, mx6 = 0;
    for (int p = 0; p < 16; p++) {
        mn = std::min(mn, (int)v[p]); mx = std::max(mx, (int)v[p]);
        if (v[p] != 0 && v[p] != 255) { mn6 = std::min(mn6, (int)v[p]); mx6 = std::max(mx6, (int)v[p]); }
    }
    int b0 = mx, b1 = mn, be = 1 << 30;
    const int R = 4;
    if (mx == mn) { b0 = b1 = mx; be = 0; }
    else {
        for (int r0 = std::max(0, mx - R); r0 <= std::min(255, mx + R); r0++)          // eight steps: r0 > r1
            for (int r1 = std::max(0, mn - R); r1 <= std::min(255, mn + R); r1++) {
                if (r0 <= r1) continue;
                int e = bc4_err(v, r0, r1, nullptr);
                if (e < be) { be = e; b0 = r0; b1 = r1; }
            }
        if (mn6 <= mx6)                                                               // six steps and 0, 255: r0 <= r1
            for (int r0 = std::max(0, mn6 - R); r0 <= std::min(255, mn6 + R); r0++)
                for (int r1 = std::max(0, mx6 - R); r1 <= std::min(255, mx6 + R); r1++) {
                    if (r0 > r1) continue;
                    int e = bc4_err(v, r0, r1, nullptr);
                    if (e < be) { be = e; b0 = r0; b1 = r1; }
                }
    }
    uint8_t idx[16];
    bc4_err(v, b0, b1, idx);
    out[0] = (uint8_t)b0; out[1] = (uint8_t)b1;
    uint64_t bits = 0;
    for (int p = 0; p < 16; p++) bits |= (uint64_t)idx[p] << (3 * p);
    for (int k = 0; k < 6; k++) out[2 + k] = (uint8_t)(bits >> (8 * k));
}

// ---------------------------------------------------------------- BC7 (D3D11's format; RGBA 8 bits, opaque here)
struct Mode7 { int ns, pb, rb, isb, cb, ab, epb, spb, ib, ib2; };
//                        subsets, partition bits, rotation bits, index-selection bit, colour bits, alpha bits, p-bit per endpoint, shared
//                        p-bit per subset, index bits, second index bits
const Mode7 M7[8] = {{3, 4, 0, 0, 4, 0, 1, 0, 3, 0}, {2, 6, 0, 0, 6, 0, 0, 1, 3, 0}, {3, 6, 0, 0, 5, 0, 0, 0, 2, 0}, {2, 6, 0, 0, 7, 0, 1, 0, 2, 0},
                     {1, 0, 2, 1, 5, 6, 0, 0, 2, 3}, {1, 0, 2, 0, 7, 8, 0, 0, 2, 2}, {1, 0, 0, 0, 7, 7, 1, 0, 4, 0}, {2, 6, 0, 0, 5, 5, 1, 0, 2, 0}};
const uint16_t P2[64] = {0xcccc, 0x8888, 0xeeee, 0xecc8, 0xc880, 0xfeec, 0xfec8, 0xec80, 0xc800, 0xffec, 0xfe80, 0xe800, 0xffe8, 0xff00, 0xfff0, 0xf000,
                         0xf710, 0x008e, 0x7100, 0x08ce, 0x008c, 0x7310, 0x3100, 0x8cce, 0x088c, 0x3110, 0x6666, 0x366c, 0x17e8, 0x0ff0, 0x718e, 0x399c,
                         0xaaaa, 0xf0f0, 0x5a5a, 0x33cc, 0x3c3c, 0x55aa, 0x9696, 0xa55a, 0x73ce, 0x13c8, 0x324c, 0x3bdc, 0x6996, 0xc33c, 0x9966, 0x0660,
                         0x0272, 0x04e4, 0x4e40, 0x2720, 0xc936, 0x936c, 0x39c6, 0x639c, 0x9336, 0x9cc6, 0x817e, 0xe718, 0xccf0, 0x0fcc, 0x7744, 0xee22};
const uint32_t P3[64] = {0xaa685050, 0x6a5a5040, 0x5a5a4200, 0x5450a0a8, 0xa5a50000, 0xa0a05050, 0x5555a0a0, 0x5a5a5050, 0xaa550000, 0xaa555500,
                         0xaaaa5500, 0x90909090, 0x94949494, 0xa4a4a4a4, 0xa9a59450, 0x2a0a4250, 0xa5945040, 0x0a425054, 0xa5a5a500, 0x55a0a0a0,
                         0xa8a85454, 0x6a6a4040, 0xa4a45000, 0x1a1a0500, 0x0050a4a4, 0xaaa59090, 0x14696914, 0x69691400, 0xa08585a0, 0xaa821414,
                         0x50a4a450, 0x6a5a0200, 0xa9a58000, 0x5090a0a8, 0xa8a09050, 0x24242424, 0x00aa5500, 0x24924924, 0x24499224, 0x50a50a50,
                         0x500aa550, 0xaaaa4444, 0x66660000, 0xa5a0a5a0, 0x50a050a0, 0x69286928, 0x44aaaa44, 0x66666600, 0xaa444444, 0x54a854a8,
                         0x95809580, 0x96969600, 0xa85454a8, 0x80959580, 0xaa141414, 0x96960000, 0xaaaa1414, 0xa05050a0, 0xa0a5a5a0, 0x96000000,
                         0x40804080, 0xa9a8a9a8, 0xaaaaaa44, 0x2a4a5254};
const uint8_t A2[64] = {15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 2, 8, 2, 2, 8, 8, 15, 2, 8, 2, 2, 8, 8, 2, 2,
                        15, 15, 6, 8, 2, 8, 15, 15, 2, 8, 2, 2, 2, 15, 15, 6, 6, 2, 6, 8, 15, 15, 2, 2, 15, 15, 15, 15, 15, 2, 2, 15};
const uint8_t A3a[64] = {3, 3, 15, 15, 8, 3, 15, 15, 8, 8, 6, 6, 6, 5, 3, 3, 3, 3, 8, 15, 3, 3, 6, 10, 5, 8, 8, 6, 8, 5, 15, 15,
                         8, 15, 3, 5, 6, 10, 8, 15, 15, 3, 15, 5, 15, 15, 15, 15, 3, 15, 5, 5, 5, 8, 5, 10, 5, 10, 8, 13, 15, 12, 3, 3};
const uint8_t A3b[64] = {15, 8, 8, 3, 15, 15, 3, 8, 15, 15, 15, 15, 15, 15, 15, 8, 15, 8, 15, 3, 15, 8, 15, 8, 3, 15, 6, 10, 15, 15, 10, 8,
                         15, 3, 15, 10, 10, 8, 9, 10, 6, 15, 8, 15, 3, 6, 6, 8, 15, 3, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 3, 15, 15, 8};
const int W2[4] = {0, 21, 43, 64};
inline const int* weights7(int bits) { return bits == 2 ? W2 : bits == 3 ? W3 : W4; }
inline int subset7(int ns, int part, int p) { return ns == 1 ? 0 : ns == 2 ? (P2[part] >> p) & 1 : (P3[part] >> (2 * p)) & 3; }
inline int anchor7(int ns, int part, int s) { return s == 0 ? 0 : ns == 2 ? A2[part] : s == 1 ? A3a[part] : A3b[part]; }
inline int expand7(int v, int bits) { v <<= 8 - bits; return v | (v >> bits); }

void bc7_decode_block(const uint8_t* b, uint8_t* out) {      // -> 16 texels RGBA
    int mode = 0;
    while (mode < 8 && !((b[0] >> mode) & 1)) mode++;
    if (mode == 8) { memset(out, 0, 64); return; }           // (reserved: the format says transparent black)
    const Mode7& M = M7[mode];
    int pos = mode + 1;
    auto get = [&](int n) { int v = 0; for (int k = 0; k < n; k++) v |= getbit(b, pos + k) << k; pos += n; return v; };
    int part = get(M.pb), rotation = get(M.rb), isel = get(M.isb);
    int ep[6][4], pb[6] = {0, 0, 0, 0, 0, 0};
    int ne = 2 * M.ns;
    for (int c = 0; c < 3; c++) for (int e = 0; e < ne; e++) ep[e][c] = get(M.cb);
    for (int e = 0; e < ne; e++) ep[e][3] = M.ab ? get(M.ab) : 0;
    if (M.epb) for (int e = 0; e < ne; e++) pb[e] = get(1);
    if (M.spb) for (int s = 0; s < M.ns; s++) { int p = get(1); pb[2 * s] = pb[2 * s + 1] = p; }
    bool hasp = M.epb || M.spb;
    for (int e = 0; e < ne; e++) {
        for (int c = 0; c < 3; c++) ep[e][c] = hasp ? expand7(ep[e][c] << 1 | pb[e], M.cb + 1) : expand7(ep[e][c], M.cb);
        ep[e][3] = !M.ab ? 255 : M.epb ? expand7(ep[e][3] << 1 | pb[e], M.ab + 1) : expand7(ep[e][3], M.ab);
    }
    int i1[16], i2[16];
    for (int p = 0; p < 16; p++) { int s = subset7(M.ns, part, p); i1[p] = get(M.ib - (p == anchor7(M.ns, part, s))); }
    if (M.ib2) for (int p = 0; p < 16; p++) i2[p] = get(M.ib2 - (p == 0));
    const int *ci = i1, *ai = i1;
    int cbits = M.ib, abits = M.ib;
    if (M.ib2) { if (isel) { ci = i2; cbits = M.ib2; } else { ai = i2; abits = M.ib2; } }
    const int *Wc = weights7(cbits), *Wa = weights7(abits);
    for (int p = 0; p < 16; p++) {
        int s = subset7(M.ns, part, p);
        uint8_t* o = out + 4 * p;
        for (int c = 0; c < 3; c++) o[c] = (uint8_t)(((64 - Wc[ci[p]]) * ep[2 * s][c] + Wc[ci[p]] * ep[2 * s + 1][c] + 32) >> 6);
        o[3] = (uint8_t)(((64 - Wa[ai[p]]) * ep[2 * s][3] + Wa[ai[p]] * ep[2 * s + 1][3] + 32) >> 6);
        if (rotation) std::swap(o[3], o[rotation - 1]);
    }
}

// the BC7 encoder. The game's light-direction pictures (`..._d1_shgi0_un3`, all 485, 128,086,362 blocks: files 2026-11-26) use modes 0-6:
// mode 6 48.0 %, 3 27.9 %, 1 9.9 %, 5 6.8 %, 2 4.2 %, 4 3.0 %, 0 0.3 %, 7 never; every partition of modes 1-3 and all 16 of mode 0; modes 4
// and 5 mostly with a colour channel rotated into the alpha slot (rotation 0 on 0.07 % / 0.7 % of them); every texel's alpha 255 and both of
// mode 6's p-bits 1 (a sample of 8.7 M texels). So this one searches modes 0-6 (7 is mode 1's colour with less precision for an alpha these
// pictures do not have), every rotation and index selection of modes 4 and 5, and the partitions of modes 0-3 ranked by a quick estimate (a
// line through each subset, its points snapped to the index steps) of which the best PARTS7 each are fitted in full; alpha is always 255.
// A subset's endpoints, as for BC6H: the line through its pixels, the corners of their box, its two extreme pixels on every pair of index
// steps (RAMP7 from each end), least squares; quantized with the best p-bits; the best REFINED7 blocks refined a step at a time (and p-bits
// flipped).
// Settings (tc_bc7_tune), measured 2026-11-26 on 146,642 home blocks of Forest, Fire Temple and Gerudo Training cells turned 37 degrees, 16
// threads: every partition fitted (64) and all steps gives the same worst texels as 6 (the estimate ranks well: it is a line fit, started from
// the covariance, see line7); 6 partitions, 3 refined, all 16 ramp steps: 344 us CPU a block, mean error 0.414 of a step; 4, 2, 4: 211 us,
// 0.418 (1.4 % more squared error), the same 99.9th percentile (6.7) and worst (31.5). The game's own blocks encoded again with 4, 2, 4: 98.2 %
// exact, none more than 5 off (128,423 blocks of 8 pictures).
int PARTS7 = 4, REFINED7 = 2, RAMP7 = 4;      // (RAMP7: the extreme pixels go on index steps this near each end. These defaults are oot/texcodec.py
                                               // BC7_TUNE; any change to the BC7 encoder's output: bump oot/texcodec.py BC7_ENCODER, kept patches use it)

struct Tables7 {      // val: a stored endpoint's 8-bit value; near: the stored endpoint nearest an 8-bit value. [bits][0 no p-bit, 1 p 0, 2 p 1]
    uint8_t val[9][3][256], near[9][3][256];
    Tables7() {
        memset(val, 0, sizeof val); memset(near, 0, sizeof near);
        for (int bits = 4; bits <= 8; bits++)
            for (int pk = 0; pk < 3; pk++) {
                int nb = bits + (pk ? 1 : 0);
                if (nb > 8) continue;
                for (int q = 0; q < (1 << bits); q++) val[bits][pk][q] = (uint8_t)expand7(pk ? (q << 1 | (pk - 1)) : q, nb);
                for (int v = 0; v < 256; v++) {
                    int bq = 0, bd = 1 << 30;
                    for (int q = 0; q < (1 << bits); q++) { int d = std::abs(val[bits][pk][q] - v); if (d < bd) { bd = d; bq = q; } }
                    near[bits][pk][v] = (uint8_t)bq;
                }
            }
    }
} T7;

struct Job7 {        // one set of endpoints and indices: a subset's colour, or mode 4/5's colour or scalar
    int n, px[16];
    int nc, ch[3];   // the fitted slots of the stored RGBA
    int nfix, fix[2];      // slots held at their largest value (decoding to 255, the alpha they stand for)
    int bits, pmode, ib;   // stored bits; p-bits 0 none, 1 one per endpoint, 2 one shared, 3 both 1; index bits
    const uint8_t (*T)[4]; // the stored target (the block's, rotated)
};
struct Res7 { int q[2][4]; int p[2]; uint8_t idx[16]; int err; };

inline int pk7(const Job7& J, int p) { return J.pmode ? 1 + p : 0; }

int err7(const Job7& J, Res7& R, int bound) {
    if (J.nc == 0) { for (int k = 0; k < J.n; k++) R.idx[J.px[k]] = 0; return 0; }
    int L = 1 << J.ib;
    const int* W = weights7(J.ib);
    int pal[16][3];
    for (int k = 0; k < J.nc; k++) {
        int c = J.ch[k];
        int a = T7.val[J.bits][pk7(J, R.p[0])][R.q[0][c]], b = T7.val[J.bits][pk7(J, R.p[1])][R.q[1][c]];
        for (int i = 0; i < L; i++) pal[i][k] = ((64 - W[i]) * a + W[i] * b + 32) >> 6;
    }
    int tot = 0;
    for (int j = 0; j < J.n; j++) {
        const uint8_t* t = J.T[J.px[j]];
        int be = 1 << 30, bi = 0;
        for (int i = 0; i < L; i++) {
            int e = 0;
            for (int k = 0; k < J.nc; k++) { int d = t[J.ch[k]] - pal[i][k]; e += d * d; }
            if (e < be) { be = e; bi = i; }
        }
        tot += be;
        R.idx[J.px[j]] = (uint8_t)bi;
        if (tot >= bound) return tot;
    }
    return tot;
}

// endpoints (values of the fitted channels) -> stored, with the p-bits that quantize them best
void quant7(const Job7& J, const double* A, const double* B, Res7& R) {
    int top = (1 << J.bits) - 1;
    auto qe = [&](const double* X, int pk, int* q) {
        double e = 0;
        for (int k = 0; k < J.nc; k++) {
            int v = (int)std::lround(std::clamp(X[k], 0.0, 255.0));
            int qq = T7.near[J.bits][pk][v];
            q[J.ch[k]] = qq;
            double d = T7.val[J.bits][pk][qq] - X[k];
            e += d * d;
        }
        return e;
    };
    for (int e = 0; e < 2; e++) for (int c = 0; c < 4; c++) R.q[e][c] = 0;
    for (int f = 0; f < J.nfix; f++) R.q[0][J.fix[f]] = R.q[1][J.fix[f]] = top;
    if (J.pmode == 0) { qe(A, 0, R.q[0]); qe(B, 0, R.q[1]); R.p[0] = R.p[1] = 0; }
    else if (J.pmode == 3) { qe(A, 2, R.q[0]); qe(B, 2, R.q[1]); R.p[0] = R.p[1] = 1; }
    else if (J.pmode == 1) {
        for (int e = 0; e < 2; e++) {
            int q0[4], q1[4];
            memcpy(q0, R.q[e], sizeof q0); memcpy(q1, R.q[e], sizeof q1);
            double e0 = qe(e ? B : A, 1, q0), e1 = qe(e ? B : A, 2, q1);
            if (e1 < e0) { memcpy(R.q[e], q1, sizeof q1); R.p[e] = 1; } else { memcpy(R.q[e], q0, sizeof q0); R.p[e] = 0; }
        }
    } else {
        int a0[4], b0[4], a1[4], b1[4];
        memcpy(a0, R.q[0], 16); memcpy(b0, R.q[1], 16); memcpy(a1, R.q[0], 16); memcpy(b1, R.q[1], 16);
        double e0 = qe(A, 1, a0) + qe(B, 1, b0), e1 = qe(A, 2, a1) + qe(B, 2, b1);
        if (e1 < e0) { memcpy(R.q[0], a1, 16); memcpy(R.q[1], b1, 16); R.p[0] = R.p[1] = 1; }
        else { memcpy(R.q[0], a0, 16); memcpy(R.q[1], b0, 16); R.p[0] = R.p[1] = 0; }
    }
}

// the line through a job's pixels: mean m and unit axis v (fitted channels), the projections' least and most
void line7(const Job7& J, double* m, double* v, double& t0, double& t1, int& lo, int& hi) {
    int nc = J.nc;
    for (int k = 0; k < nc; k++) m[k] = 0;
    for (int j = 0; j < J.n; j++) for (int k = 0; k < nc; k++) m[k] += J.T[J.px[j]][J.ch[k]];
    for (int k = 0; k < nc; k++) m[k] /= J.n;
    double C[3][3] = {{0}}, mn[3] = {1e9, 1e9, 1e9}, mx[3] = {-1e9, -1e9, -1e9};
    for (int j = 0; j < J.n; j++) {
        double d[3];
        for (int k = 0; k < nc; k++) {
            double x = J.T[J.px[j]][J.ch[k]];
            d[k] = x - m[k];
            mn[k] = std::min(mn[k], x); mx[k] = std::max(mx[k], x);
        }
        for (int a = 0; a < nc; a++) for (int b = 0; b < nc; b++) C[a][b] += d[a] * d[b];
    }
    // (start from the covariance's longest column, not the box's extents: those are square to the axis of two colours along (-1, 0, 1),
    // e.g. (148, 82, 66) and (49, 82, 165) in one of the game's un3 blocks, and the iteration never turns)
    int best = 0;
    double bl = -1;
    for (int b = 0; b < nc; b++) {
        double l = 0;
        for (int a = 0; a < nc; a++) l += C[a][b] * C[a][b];
        if (l > bl) { bl = l; best = b; }
    }
    for (int k = 0; k < nc; k++) v[k] = bl > 1e-18 ? C[k][best] : mx[k] - mn[k] + 1e-9;
    for (int it = 0; it < 8; it++) {
        double w[3] = {0, 0, 0};
        for (int a = 0; a < nc; a++) for (int b = 0; b < nc; b++) w[a] += C[a][b] * v[b];
        double l = 0;
        for (int a = 0; a < nc; a++) l += w[a] * w[a];
        l = std::sqrt(l);
        if (l < 1e-12) break;
        for (int a = 0; a < nc; a++) v[a] = w[a] / l;
    }
    double l = 0;
    for (int a = 0; a < nc; a++) l += v[a] * v[a];
    l = std::sqrt(l);
    for (int a = 0; a < nc; a++) v[a] /= l;
    t0 = 1e30; t1 = -1e30; lo = hi = J.px[0];
    for (int j = 0; j < J.n; j++) {
        double t = 0;
        for (int k = 0; k < nc; k++) t += (J.T[J.px[j]][J.ch[k]] - m[k]) * v[k];
        if (t < t0) { t0 = t; lo = J.px[j]; }
        if (t > t1) { t1 = t; hi = J.px[j]; }
    }
}

// the partition ranking's quick estimate of a subset's error: its pixels' distance from their line, each snapped to the nearest of the index steps
struct Masks7 {      // each partition's subsets as pixel masks
    uint16_t m2[64][2], m3[64][3];
    Masks7() {
        for (int part = 0; part < 64; part++) {
            m2[part][0] = m2[part][1] = m3[part][0] = m3[part][1] = m3[part][2] = 0;
            for (int p = 0; p < 16; p++) { m2[part][subset7(2, part, p)] |= (uint16_t)(1 << p); m3[part][subset7(3, part, p)] |= (uint16_t)(1 << p); }
        }
    }
} MASK7;

// estimate7's error for the pixels of a mask, with 8 and with 4 index steps (out[0], out[1]), from the pixels' moments: the part off the line
// is the covariance's trace less the line's share, only the snapping to the steps needs the pixels again
void line_est7(const double (*X)[3], int mask, double* out) {
    int n = 0, px[16];
    double S[3] = {0, 0, 0}, Q[3][3] = {{0}};
    for (int p = 0; p < 16; p++) {
        if (!((mask >> p) & 1)) continue;
        px[n++] = p;
        const double* x = X[p];
        for (int a = 0; a < 3; a++) { S[a] += x[a]; for (int b = a; b < 3; b++) Q[a][b] += x[a] * x[b]; }
    }
    out[0] = out[1] = 0;
    if (n <= 1) return;
    double m[3] = {S[0] / n, S[1] / n, S[2] / n}, C[3][3];
    for (int a = 0; a < 3; a++) for (int b = a; b < 3; b++) C[a][b] = C[b][a] = Q[a][b] - S[a] * S[b] / n;
    double tr = C[0][0] + C[1][1] + C[2][2];
    if (tr <= 1e-9) return;
    int best = 0;
    double bl = -1;
    for (int b = 0; b < 3; b++) { double l = C[0][b] * C[0][b] + C[1][b] * C[1][b] + C[2][b] * C[2][b]; if (l > bl) { bl = l; best = b; } }
    double v[3] = {C[0][best], C[1][best], C[2][best]};
    for (int it = 0; it < 8; it++) {
        double w[3];
        for (int a = 0; a < 3; a++) w[a] = C[a][0] * v[0] + C[a][1] * v[1] + C[a][2] * v[2];
        double l = std::sqrt(w[0] * w[0] + w[1] * w[1] + w[2] * w[2]);
        if (l < 1e-12) break;
        for (int a = 0; a < 3; a++) v[a] = w[a] / l;
    }
    double l = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
    for (int a = 0; a < 3; a++) v[a] /= l;
    double vCv = 0;
    for (int a = 0; a < 3; a++) for (int b = 0; b < 3; b++) vCv += v[a] * C[a][b] * v[b];
    double off = std::max(0.0, tr - vCv), t[16], t0 = 1e30, t1 = -1e30;
    for (int k = 0; k < n; k++) {
        const double* x = X[px[k]];
        t[k] = (x[0] - m[0]) * v[0] + (x[1] - m[1]) * v[1] + (x[2] - m[2]) * v[2];
        t0 = std::min(t0, t[k]); t1 = std::max(t1, t[k]);
    }
    double span = t1 - t0;
    for (int li = 0; li < 2; li++) {
        int L = li ? 4 : 8;
        double e = off;
        if (span > 0)
            for (int k = 0; k < n; k++) { double s = t0 + std::round((t[k] - t0) / span * (L - 1)) / (L - 1) * span; e += (t[k] - s) * (t[k] - s); }
        out[li] = e;
    }
}

int fit7(const Job7& J, Res7& R) {
    if (J.nc == 0) {
        quant7(J, nullptr, nullptr, R);
        if (J.pmode == 3) R.p[0] = R.p[1] = 1;
        return R.err = err7(J, R, 1 << 30);
    }
    int nc = J.nc, L = 1 << J.ib;
    const int* W = weights7(J.ib);
    double m[3], v[3], t0, t1;
    int lo, hi;
    line7(J, m, v, t0, t1, lo, hi);
    double A[3], B[3];
    for (int k = 0; k < nc; k++) { A[k] = m[k] + v[k] * t0; B[k] = m[k] + v[k] * t1; }
    quant7(J, A, B, R);
    R.err = err7(J, R, 1 << 30);
    if (R.err == 0) return 0;
    Res7 t;
    auto attempt = [&](const double* a, const double* b) {
        quant7(J, a, b, t);
        t.err = err7(J, t, R.err);
        if (t.err < R.err) R = t;
    };
    if (nc >= 2) {      // the corners of the pixels' box, along its diagonals
        double lo3[3] = {255, 255, 255}, hi3[3] = {0, 0, 0};
        for (int j = 0; j < J.n; j++) for (int k = 0; k < nc; k++) {
            double x = J.T[J.px[j]][J.ch[k]];
            lo3[k] = std::min(lo3[k], x); hi3[k] = std::max(hi3[k], x);
        }
        for (int diag = 0; diag < (1 << (nc - 1)) && R.err > 0; diag++) {
            double a[3], b[3];
            for (int k = 0; k < nc; k++) {
                bool flip = k > 0 && ((diag >> (k - 1)) & 1);
                a[k] = flip ? hi3[k] : lo3[k]; b[k] = flip ? lo3[k] : hi3[k];
            }
            attempt(a, b);
        }
    }
    if (lo != hi)      // its two extreme pixels put on every pair of index steps i < j
        for (int i = 0; i < std::min(L, RAMP7) && R.err > 0; i++)
            for (int j = std::max(i + 1, L - RAMP7); j < L && R.err > 0; j++) {
                double wi = W[i] / 64.0, wj = W[j] / 64.0, a[3], b[3];
                for (int k = 0; k < nc; k++) {
                    double xl = J.T[lo][J.ch[k]], xh = J.T[hi][J.ch[k]];
                    double span = (xh - xl) / (wj - wi);
                    a[k] = xl - span * wi; b[k] = a[k] + span;
                }
                attempt(a, b);
            }
    for (int it = 0; it < 2 && R.err > 0; it++) {      // least squares to the steps the best has
        double s00 = 0, s01 = 0, s11 = 0, r0[3] = {0, 0, 0}, r1[3] = {0, 0, 0};
        for (int j = 0; j < J.n; j++) {
            double w = W[R.idx[J.px[j]]] / 64.0, s = 1 - w;
            s00 += s * s; s01 += s * w; s11 += w * w;
            for (int k = 0; k < nc; k++) { r0[k] += s * J.T[J.px[j]][J.ch[k]]; r1[k] += w * J.T[J.px[j]][J.ch[k]]; }
        }
        double det = s00 * s11 - s01 * s01;
        if (std::fabs(det) < 1e-9) break;
        double a[3], b[3];
        for (int k = 0; k < nc; k++) { a[k] = (r0[k] * s11 - r1[k] * s01) / det; b[k] = (r1[k] * s00 - r0[k] * s01) / det; }
        int before = R.err;
        attempt(a, b);
        if (R.err >= before) break;
    }
    return R.err;
}

// a step at a time in the stored endpoints (one, both together, both apart), and the p-bits flipped, while the error falls
void refine7(const Job7& J, Res7& R) {
    int top = (1 << J.bits) - 1;
    for (int pass = 0; pass < 8 && R.err > 0; pass++) {
        bool better = false;
        Res7 t;
        auto tryit = [&]() { t.err = err7(J, t, R.err); if (t.err < R.err) { R = t; better = true; } };
        for (int k = 0; k < J.nc; k++) {
            int c = J.ch[k];
            for (int step : {1, -1, 2, -2, 4, -4}) {
                for (int e = 0; e < 2; e++) {
                    t = R;
                    t.q[e][c] += step;
                    if (t.q[e][c] < 0 || t.q[e][c] > top) continue;
                    tryit();
                }
                for (int sp = -1; sp <= 1; sp += 2) {
                    t = R;
                    t.q[0][c] += step; t.q[1][c] += sp * step;
                    if (t.q[0][c] < 0 || t.q[0][c] > top || t.q[1][c] < 0 || t.q[1][c] > top) continue;
                    tryit();
                }
            }
        }
        if (J.pmode == 1) for (int e = 0; e < 2; e++) { t = R; t.p[e] ^= 1; tryit(); }
        if (J.pmode == 2) { t = R; t.p[0] ^= 1; t.p[1] ^= 1; tryit(); }
        if (!better) break;
    }
}

struct Cand7 { int mode, part, rot, isel, nj, err; Job7 J[3]; Res7 R[3]; };

// the anchor pixels' top index bit must be 0: swap a job's endpoints (and p-bits) and flip its indices where it is not
void anchor_fix7(Cand7& c) {
    const Mode7& M = M7[c.mode];
    for (int j = 0; j < c.nj; j++) {
        Job7& J = c.J[j];
        Res7& R = c.R[j];
        int L = 1 << J.ib;
        int anc = M.ns > 1 ? anchor7(M.ns, c.part, j) : 0;
        if (R.idx[anc] < L / 2) continue;
        for (int ch = 0; ch < 4; ch++) std::swap(R.q[0][ch], R.q[1][ch]);
        std::swap(R.p[0], R.p[1]);
        for (int k = 0; k < J.n; k++) R.idx[J.px[k]] = (uint8_t)(L - 1 - R.idx[J.px[k]]);
    }
}

void pack7(const Cand7& c, uint8_t* out) {
    const Mode7& M = M7[c.mode];
    memset(out, 0, 16);
    int pos = 0;
    auto put = [&](int v, int n) { for (int k = 0; k < n; k++) setbit(out, pos + k, (v >> k) & 1); pos += n; };
    put(1 << c.mode, c.mode + 1);
    put(c.part, M.pb); put(c.rot, M.rb); put(c.isel, M.isb);
    int ne = 2 * M.ns, ep[6][4], pb[6];
    if (M.ns > 1 || c.mode == 6) {
        for (int s = 0; s < M.ns; s++) for (int e = 0; e < 2; e++) { memcpy(ep[2 * s + e], c.R[s].q[e], 16); pb[2 * s + e] = c.R[s].p[e]; }
        if (c.mode == 6) ep[0][3] = ep[1][3] = 127;
    } else {      // modes 4, 5: the colour job and the scalar job
        for (int e = 0; e < 2; e++) { memcpy(ep[e], c.R[0].q[e], 16); ep[e][3] = c.R[1].q[e][3]; pb[e] = 0; }
    }
    for (int ch = 0; ch < 3; ch++) for (int e = 0; e < ne; e++) put(ep[e][ch], M.cb);
    if (M.ab) for (int e = 0; e < ne; e++) put(ep[e][3], M.ab);
    if (M.epb) for (int e = 0; e < ne; e++) put(pb[e], 1);
    if (M.spb) for (int s = 0; s < M.ns; s++) put(pb[2 * s], 1);
    uint8_t i1[16], i2[16];
    if (M.ib2) {
        const Res7 &col = c.R[0], &sca = c.R[1];
        for (int p = 0; p < 16; p++) { i1[p] = c.isel ? sca.idx[p] : col.idx[p]; i2[p] = c.isel ? col.idx[p] : sca.idx[p]; }
    } else
        for (int p = 0; p < 16; p++) i1[p] = c.R[subset7(M.ns, c.part, p)].idx[p];
    for (int p = 0; p < 16; p++) { int s = subset7(M.ns, c.part, p); put(i1[p], M.ib - (p == anchor7(M.ns, c.part, s))); }
    if (M.ib2) for (int p = 0; p < 16; p++) put(i2[p], M.ib2 - (p == 0));
}

void bc7_encode_block(const uint8_t* rgba, uint8_t* out) {
    uint8_t S[4][16][4];      // the target, and with alpha swapped into R, G, B (rotations 1-3)
    for (int p = 0; p < 16; p++) for (int ch = 0; ch < 4; ch++) S[0][p][ch] = rgba[4 * p + ch];
    for (int r = 1; r < 4; r++) for (int p = 0; p < 16; p++) {
        memcpy(S[r][p], S[0][p], 4);
        std::swap(S[r][p][3], S[r][p][r - 1]);
    }
    thread_local std::vector<Cand7> cs_(13 + 3 * 64 + 16);      // (a thread's own, made once: up to every partition of every mode, tc_bc7_tune)
    Cand7* cs = cs_.data();
    int nc_ = 0;
    bool exact = false;
    auto add = [&](Cand7& c) {
        c.err = 0;
        for (int j = 0; j < c.nj; j++) c.err += fit7(c.J[j], c.R[j]);
        exact = c.err == 0;
        nc_++;
    };
    auto job = [&](Job7& J, int r, int bits, int pmode, int ib) {
        J.T = S[r]; J.bits = bits; J.pmode = pmode; J.ib = ib; J.nc = 0; J.nfix = 0;
    };
    // mode 6: RGB, alpha 127 with p-bits 1 (255)
    {
        Cand7& c = cs[nc_];
        c.mode = 6; c.part = c.rot = c.isel = 0; c.nj = 1;
        Job7& J = c.J[0];
        job(J, 0, 7, 3, 4);
        J.n = 16; for (int p = 0; p < 16; p++) J.px[p] = p;
        J.nc = 3; J.ch[0] = 0; J.ch[1] = 1; J.ch[2] = 2; J.nfix = 1; J.fix[0] = 3;
        add(c);
    }
    // modes 5 and 4: every rotation (and index selection)
    for (int mode = 5; mode >= 4 && !exact; mode--) {
        const Mode7& M = M7[mode];
        for (int r = 0; r < 4 && !exact; r++)
            for (int isel = 0; isel <= M.isb && !exact; isel++) {
                Cand7& c = cs[nc_];
                c.mode = mode; c.part = 0; c.rot = r; c.isel = isel; c.nj = 2;
                Job7 &J = c.J[0], &K = c.J[1];
                job(J, r, M.cb, 0, isel ? M.ib2 : M.ib);
                job(K, r, M.ab, 0, isel ? M.ib : M.ib2);
                J.n = K.n = 16;
                for (int p = 0; p < 16; p++) J.px[p] = K.px[p] = p;
                for (int ch = 0; ch < 3; ch++) { if (r && ch == r - 1) J.fix[J.nfix++] = ch; else J.ch[J.nc++] = ch; }
                if (r) { K.nc = 1; K.ch[0] = 3; } else { K.nfix = 1; K.fix[0] = 3; }
                add(c);
            }
    }
    // modes 3, 1, 2, 0: the partitions ranked by the estimate, the best PARTS7 of each fitted. Each partition's subsets' lines are worked out
    // once for the modes that share them (two subsets: modes 1 and 3; three: modes 2 and 0, whose 16 are the first 16 of mode 2's)
    double e2[2][64], e3[2][64];      // [0] 8 index steps, [1] 4
    if (!exact) {
        double X[16][3];
        for (int p = 0; p < 16; p++) for (int ch = 0; ch < 3; ch++) X[p][ch] = S[0][p][ch];
        for (int part = 0; part < 64; part++) {
            double a[2], b[2], c[2];
            line_est7(X, MASK7.m2[part][0], a); line_est7(X, MASK7.m2[part][1], b);
            e2[0][part] = a[0] + b[0]; e2[1][part] = a[1] + b[1];
            line_est7(X, MASK7.m3[part][0], a); line_est7(X, MASK7.m3[part][1], b); line_est7(X, MASK7.m3[part][2], c);
            e3[0][part] = a[0] + b[0] + c[0]; e3[1][part] = a[1] + b[1] + c[1];
        }
    }
    for (int mode : {3, 1, 2, 0}) {
        if (exact) break;
        const Mode7& M = M7[mode];
        int np = 1 << M.pb;
        std::pair<double, int> est[64];
        Job7 J;
        job(J, 0, M.cb, M.epb ? 1 : M.spb ? 2 : 0, M.ib);
        J.nc = 3; J.ch[0] = 0; J.ch[1] = 1; J.ch[2] = 2;
        const double* e = M.ns == 2 ? e2[M.ib == 3 ? 0 : 1] : e3[M.ib == 3 ? 0 : 1];
        for (int part = 0; part < np; part++) est[part] = {e[part], part};
        int k = std::min(PARTS7, np);
        std::partial_sort(est, est + k, est + np);
        for (int i = 0; i < k && !exact; i++) {
            Cand7& c = cs[nc_];
            c.mode = mode; c.part = est[i].second; c.rot = c.isel = 0; c.nj = M.ns;
            for (int s = 0; s < M.ns; s++) {
                c.J[s] = J;
                c.J[s].n = 0;
                for (int p = 0; p < 16; p++) if (subset7(M.ns, c.part, p) == s) c.J[s].px[c.J[s].n++] = p;
            }
            add(c);
        }
    }
    int order[13 + 3 * 64 + 16];
    for (int i = 0; i < nc_; i++) order[i] = i;
    std::sort(order, order + nc_, [&](int a, int b) { return cs[a].err < cs[b].err; });
    int best = order[0];
    for (int i = 0; i < nc_ && i < REFINED7 && cs[best].err > 0; i++) {
        Cand7& c = cs[order[i]];
        c.err = 0;
        for (int j = 0; j < c.nj; j++) { refine7(c.J[j], c.R[j]); c.err += c.R[j].err; }
        if (c.err < cs[best].err) best = order[i];
    }
    anchor_fix7(cs[best]);
    pack7(cs[best], out);
}

}  // namespace tc

extern "C" {
// n BC7 blocks -> n * 16 texels RGBA
__declspec(dllexport) void tc_bc7_decode(const uint8_t* blocks, int64_t n, uint8_t* out, int threads) {
    tc::par(n, threads, [&](int64_t i) { tc::bc7_decode_block(blocks + 16 * i, out + 64 * i); });
}
// n * 16 texels RGBA (alpha 255) -> n BC7 blocks
__declspec(dllexport) void tc_bc7_encode(const uint8_t* rgba, int64_t n, uint8_t* out, int threads) {
    tc::par(n, threads, [&](int64_t i) { tc::bc7_encode_block(rgba + 64 * i, out + 16 * i); });
}
__declspec(dllexport) void tc_bc7_tune(int parts, int refined, int ramp) {
    tc::PARTS7 = std::clamp(parts, 1, 64); tc::REFINED7 = std::max(refined, 0); tc::RAMP7 = std::clamp(ramp, 1, 16);
}
// n blocks of 16 bytes -> n * 16 texels * 3 half floats (bits)
__declspec(dllexport) void tc_bc6h_decode(const uint8_t* blocks, int64_t n, int sg, uint16_t* out, int threads) {
    tc::par(n, threads, [&](int64_t i) { tc::decode_block(blocks + 16 * i, sg != 0, out + 48 * i); });
}
// n * 16 texels * 3 half floats (bits) -> n blocks
__declspec(dllexport) void tc_bc6h_encode(const uint16_t* half, int64_t n, int sg, uint8_t* out, int threads) {
    tc::par(n, threads, [&](int64_t i) { tc::encode_block(half + 48 * i, sg != 0, out + 16 * i); });
}
__declspec(dllexport) void tc_bc6h_metric(int m) { tc::METRIC = m; }
__declspec(dllexport) void tc_bc6h_tune(int ramp, int refined) { tc::RAMP_EDGE = ramp; tc::REFINED = refined; }
// diagnosis: one block in a given mode (index in MODES) and shape, fitted and refined; returns its error (-1: does not fit)
__declspec(dllexport) double tc_bc6h_try(const uint16_t* half, int sg, int mode, int shape, uint8_t* out, int stage) {
    return tc::encode_forced(half, sg != 0, mode, shape, out, stage);
}
// n BC5 blocks (16 bytes) -> n * 16 texels * 2 bytes (R, G)
__declspec(dllexport) void tc_bc5_decode(const uint8_t* blocks, int64_t n, uint8_t* out, int threads) {
    tc::par(n, threads, [&](int64_t i) {
        tc::bc4_decode(blocks + 16 * i, out + 32 * i, 2);
        tc::bc4_decode(blocks + 16 * i + 8, out + 32 * i + 1, 2);
    });
}
__declspec(dllexport) void tc_bc5_encode(const uint8_t* rg, int64_t n, uint8_t* out, int threads) {
    tc::par(n, threads, [&](int64_t i) {
        uint8_t r[16], g[16];
        for (int p = 0; p < 16; p++) { r[p] = rg[32 * i + 2 * p]; g[p] = rg[32 * i + 2 * p + 1]; }
        tc::bc4_encode(r, out + 16 * i);
        tc::bc4_encode(g, out + 16 * i + 8);
    });
}
}

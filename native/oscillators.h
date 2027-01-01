// Sound sources of a voice: wavetables, plucked strings, struck bodies and recordings read at any speed.
#pragma once
#include <memory>
#include "dsp.h"
#if defined(__SSE2__) || defined(_M_X64)
#include <emmintrin.h>
#endif

// What a jump of 2 and a corner lose when everything above half the sample rate is taken away: the difference between the
// integral of a windowed sinc and the ideal step, and the integral of that difference. The tables are filled at the start.
struct Edges {
    static constexpr int kReach = 8, kFine = 64, kCount = 2 * kReach * kFine;
    double jump[kCount + 2]{}, corner[kCount + 2]{};

    Edges() {
        constexpr int kSteps = 32;
        const double h = 1.0 / (kFine * kSteps);
        std::vector<double> sums(kCount + 1);
        double sum = 0;
        for (int i = 0; i < kCount; ++i) {
            for (int k = 0; k < kSteps; ++k) {
                const double t = (i * kSteps + k + 0.5) * h - kReach, w = 0.5 + 0.5 * t / kReach;
                const double window = 0.35875 - 0.48829 * std::cos(2 * kPi * w) + 0.14128 * std::cos(4 * kPi * w) - 0.01168 * std::cos(6 * kPi * w);
                sum += window * std::sin(kPi * 0.9 * t) / (kPi * t) * h;
            }
            sums[static_cast<size_t>(i + 1)] = sum;
        }
        // The jump lies between the two halves, so the point in the middle belongs to neither: it is read as the left one.
        for (int i = 0; i <= kCount; ++i) jump[i] = 2 * (sums[static_cast<size_t>(i)] / sum - (i > kCount / 2 ? 1 : 0));
        for (int i = 1; i <= kCount; ++i) {
            const double right = i == kCount / 2 + 1 ? jump[i - 1] - 2 : jump[i - 1];
            corner[i] = corner[i - 1] + 0.25 * (right + jump[i]) / kFine;
        }
    }

    double at_jump(double t) const {  // t: samples after the jump
        const double x = (t + kReach) * kFine;
        const int i = static_cast<int>(x);
        const double from = i == kCount / 2 ? jump[i] - 2 : jump[i];
        return from + (jump[i + 1] - from) * (x - i);
    }

    double at_corner(double t) const {
        const double x = (t + kReach) * kFine;
        const int i = static_cast<int>(x);
        return corner[i] + (corner[i + 1] - corner[i]) * (x - i);
    }
};

inline const Edges kEdges;

template <typename Shape>
double around(double phase, double step, Shape shape) {
    const double reach = Edges::kReach * std::min(step, 0.5);
    double sum = 0;
    for (double p = phase; p < reach; p += 1) sum += shape(p / step);
    for (double p = phase - 1; p > -reach; p -= 1) sum += shape(p / step);
    return sum;
}

inline double blep(double phase, double step) {
    return around(phase, step, [](double t) { return kEdges.at_jump(t); });
}

inline double blamp(double phase, double step) {
    return step * around(phase, step, [](double t) { return kEdges.at_corner(t); });
}

// Saturation of a voice at twice the sample rate. It averages the curve between two samples, so the new harmonics hardly fold
// back, then removes the offset that lopsided waves get. The two filters delay the voice by seven samples.
struct Drive {
    static constexpr int kTaps = 8;
    double x[kTaps]{}, odd[kTaps]{}, even[4]{}, last = 0, area = 1, bright = 0, in = 0, out = 0;

    struct Half {  // samples halfway between two others
        double c[kTaps];
        Half() {
            double sum = 0;
            for (int i = 0; i < kTaps; ++i) {
                const double t = i - 3.5, w = std::cos(kPi * t / (kTaps + 1.0));
                sum += c[i] = w * w * std::sin(kPi * t) / (kPi * t);
            }
            for (double& v : c) v /= sum;
        }
        double at(const double* v) const {
            double sum = 0;
            for (int i = 0; i < kTaps; ++i) sum += c[i] * v[i];
            return sum;
        }
    };
    static inline const Half kHalf;

    // The curve is v / sqrt(1 + v * v), its integral the root itself. The mean between two samples is the difference of the
    // integrals over the distance, which this form gives without a division by zero.
    static double integral(double v) { return std::sqrt(1 + v * v); }

    double shaped(double v) {
        const double now = integral(v), y = (v + last) / (now + area);
        last = v, area = now;
        return y;
    }

    double tick(double v, double block) {
        std::copy_backward(x, x + kTaps - 1, x + kTaps), x[0] = v;
        std::copy_backward(even, even + 3, even + 4), even[0] = shaped(x[4]);
        std::copy_backward(odd, odd + kTaps - 1, odd + kTaps), odd[0] = shaped(kHalf.at(x));
        const double y = bright = 1.09 * 0.5 * (even[3] + kHalf.at(odd)) - 0.09 * bright;
        out = y - in + block * out, in = y;
        return out;
    }

    void begin(double v) {
        const double y = v / integral(v);
        std::fill_n(x, kTaps, v), std::fill_n(odd, kTaps, y), std::fill_n(even, 4, y);
        last = v, area = integral(v), in = bright = y;
    }
};

// Halves the rate of a stereo sum with two short allpass chains. Flat to 22 kHz at 48 kHz, 100 dB below that beyond 26 kHz.
struct Halver {
    static constexpr int kSize = 8;
    double in[2][kSize]{}, out[2][kSize]{};

    struct Design {  // elliptic half-band filter, see Valenzuela and Constantinides 1983
        double c[kSize];
        Design() {
            constexpr int order = 2 * kSize + 1;
            const double slope = std::tan((1 - 2 * 0.04) * kPi / 4), k = slope * slope, root = std::pow(1 - k * k, 0.25);
            const double e = 0.5 * (1 - root) / (1 + root), e4 = e * e * e * e, q = e * (1 + e4 * (2 + e4 * (15 + 150 * e4)));
            for (int n = 0; n < kSize; ++n) {
                double above = 0, below = 0.5, sign = 1;
                for (int i = 0; i < 8; ++i, sign = -sign) {
                    above += sign * std::pow(q, i * (i + 1)) * std::sin((2 * i + 1) * (n + 1) * kPi / order);
                    below -= sign * std::pow(q, (i + 1) * (i + 1)) * std::cos(2 * (i + 1) * (n + 1) * kPi / order);
                }
                const double w = above * std::pow(q, 0.25) / below, x = std::sqrt((1 - w * w * k) * (1 - w * w / k)) / (1 + w * w);
                c[n] = (1 - x) / (1 + x);
            }
        }
    };
    static inline const Design kDesign;

    void begin(int side, double x) { std::fill_n(in[side], kSize, x), std::fill_n(out[side], kSize, x); }

    double tick(int side, double first, double second) {
        double path[2] = {second, first};
        for (int n = 0; n < kSize; ++n) {
            double& s = path[n & 1];
            const double y = in[side][n] + kDesign.c[n] * (s - out[side][n]);
            in[side][n] = s, out[side][n] = s = y;
        }
        return 0.5 * (path[0] + path[1]);
    }
};

struct Noise {
    uint32_t state = 0x9e3779b9;
    double next() {
        state ^= state << 13, state ^= state >> 17, state ^= state << 5;
        return state * (2.0 / 4294967296.0) - 1;
    }
};

// ---------------------------------------------------------------------- wavetables
// audio/wavetables.py writes them: for every level all frames, each level with fewer harmonics by half an octave.
constexpr int kTableSize = 2048, kTableLevels = 19, kTableHarmonics = 512;

struct Wavetable {
    std::shared_ptr<void> keep;
    const float* data = nullptr;
    int frames = 0;

    // The highest harmonic may pass half the sample rate as far as its mirror image stays inaudible.
    static int level(double step) {
        return std::clamp(static_cast<int>(std::ceil(2 * std::log2(std::max(1e-9, kTableHarmonics * step / 0.58)))), 0, kTableLevels - 1);
    }

    static double cubic(const float* x, double at) {
        const int i = static_cast<int>(at);
        const double f = at - i, a = x[(i - 1) & (kTableSize - 1)], b = x[i & (kTableSize - 1)];
        const double c = x[(i + 1) & (kTableSize - 1)], d = x[(i + 2) & (kTableSize - 1)];
        return b + 0.5 * f * (c - a + f * (2 * a - 5 * b + 4 * c - d + f * (3 * (b - c) + d - a)));
    }

    double read(int level, double position, double phase) const {
        const double place = std::clamp(position, 0.0, 1.0) * (frames - 1);
        const int frame = std::min(static_cast<int>(place), frames - 1);
        const float* x = data + (static_cast<int64_t>(level) * frames + frame) * kTableSize;
        const double at = phase * kTableSize, part = place - frame;
#if defined(__SSE2__) || defined(_M_X64)
        const int i = static_cast<int>(at);
        if (i >= 1 && i < kTableSize - 2) {  // both frames share the weights of the curve
            const auto f = static_cast<float>(at - i), blend = static_cast<float>(part);
            const float square = f * f, cube = square * f;
            const __m128 weights = _mm_setr_ps(0.5f * (2 * square - cube - f), 0.5f * (3 * cube - 5 * square) + 1,
                                               0.5f * (f + 4 * square - 3 * cube), 0.5f * (cube - square));
            __m128 points = _mm_loadu_ps(x + i - 1);
            if (part > 0) points = _mm_add_ps(points, _mm_mul_ps(_mm_set1_ps(blend), _mm_sub_ps(_mm_loadu_ps(x + kTableSize + i - 1), points)));
            const __m128 y = _mm_mul_ps(points, weights), pairs = _mm_add_ps(y, _mm_movehl_ps(y, y));
            return _mm_cvtss_f32(_mm_add_ss(pairs, _mm_shuffle_ps(pairs, pairs, 1)));
        }
#endif
        const double first = cubic(x, at);
        return part > 0 ? first + (cubic(x + kTableSize, at) - first) * part : first;
    }
};

enum Warp { kNoWarp, kWarpBend, kWarpSync, kWarpPulse };

inline double warp_slope(int mode, double amount) {  // how much faster the wave is read at most
    if (mode == kWarpBend) return 1 + 2.5 * amount;
    if (mode == kWarpSync) return 1 + 7 * amount;
    if (mode == kWarpPulse) return 1 / (1 - 0.92 * amount);
    return 1;
}

inline double wavetable(const Wavetable& table, int level, double position, double phase, double step, int mode, double amount) {
    if (mode == kNoWarp || amount <= 0) return table.read(level, position, phase);
    if (mode == kWarpBend) {
        const double moved = phase - 2.5 * amount / (2 * kPi) * sine(phase);
        return table.read(level, position, moved - whole(moved));
    }
    if (mode == kWarpPulse) return table.read(level, position, std::min(0.999999, phase / (1 - 0.92 * amount)));
    const double fast = phase * (1 + 7 * amount), length = std::min(0.5, std::max(0.04, 6 * step));
    const double value = table.read(level, position, fast - whole(fast));
    if (phase < 1 - length) return value;
    const double rest = (1 - phase) / length, start = table.read(level, position, 0);  // meets the next cycle without a jump
    return start + (value - start) * rest * rest * (3 - 2 * rest);
}

// ---------------------------------------------------------------------- plucked string
constexpr int kStringVoices = 64;

struct Strings {  // the delay lines of a strip, made outside the audio thread
    int size;
    std::vector<float> data;
    explicit Strings(double rate) : size(rate > 100000 ? 8192 : rate > 50000 ? 4096 : 2048), data(static_cast<size_t>(2 * kStringVoices * size)) {}
    float* line(int voice, int oscillator) { return data.data() + static_cast<int64_t>(2 * voice + oscillator) * size; }
};

struct StringLine {
    float* x = nullptr;
    int mask = 0, at = 0;
    double last = 0;

    // `shape` is the brightness of the pluck. The string starts as one period of shaped noise.
    void pluck(float* line, int size, double period, double shape, double velocity, Noise& noise) {
        x = line, mask = size - 1, last = 0;
        const int n = std::clamp(static_cast<int>(period), 4, size - 8), pick = std::max(1, static_cast<int>(n * (0.28 - 0.18 * shape)));
        const double soft = std::clamp(0.06 + 0.94 * std::pow(shape, 1.4) * (0.35 + 0.65 * velocity), 0.02, 1.0);
        std::fill_n(x, size, 0.f);
        double low = 0, mean = 0, power = 0;
        for (int i = -64; i < n; ++i) {
            low += soft * (noise.next() - low);
            if (i >= 0) x[i] = static_cast<float>(low);
        }
        // A string that is plucked near its end lacks the harmonics with a node there.
        float wrapped[64];
        const int kept = std::min(64, pick);
        std::copy_n(x + n - kept, kept, wrapped);
        for (int i = n - 1; i >= pick; --i) x[i] -= 0.9f * x[i - pick];
        for (int i = 0; i < kept; ++i) x[i] -= 0.9f * wrapped[i];
        for (int i = 0; i < n; ++i) mean += x[i];
        mean /= n;
        for (int i = 0; i < n; ++i) x[i] -= static_cast<float>(mean), power += x[i] * x[i];
        const auto scale = static_cast<float>(0.42 / std::sqrt(std::max(1e-12, power / n)));
        for (int i = 0; i < n; ++i) x[i] *= scale;
        at = n;
    }

    // `loss` darkens every round trip by averaging neighbours, `keep` is the level after it.
    double tick(double period, double loss, double keep) {
        const double delay = std::clamp(period - loss, 3.0, static_cast<double>(mask - 4)), place = at - delay;
        const double under = whole(place), f = place - under;
        const int i = static_cast<int>(under);
        const double a = x[(i - 1) & mask], b = x[i & mask], c = x[(i + 1) & mask], d = x[(i + 2) & mask];
        const double y = -f * (f - 1) * (f - 2) / 6 * a + (f + 1) * (f - 1) * (f - 2) / 2 * b - (f + 1) * f * (f - 2) / 2 * c + (f + 1) * f * (f - 1) / 6 * d;
        x[at & mask] = static_cast<float>(keep * ((1 - loss) * y + loss * last));
        last = y, at = (at + 1) & 0x3fffffff;
        return y;
    }
};

// ---------------------------------------------------------------------- struck body
constexpr int kPartials = 8;

struct Body {  // wood bar, metal bar, bell, glass: frequency, level and decay of the partials
    double ratio[kPartials]{}, level[kPartials]{}, fall[kPartials]{};  // `fall` is the factor per frame
    double material = -1, damping = -1, tap = 0;

    // `seconds` since the stroke. Without a change of the settings the partials go on as they are.
    void choose(double new_material, double new_damping, double base, double velocity, double seconds, double rate) {
        if (new_material == material && new_damping == damping) return;
        if (material < 0) tap = 0.5 * velocity * std::exp(-seconds / 0.0025);
        material = new_material, damping = new_damping;
        static constexpr double kRatio[4][kPartials] = {
            {1, 3.93, 9.24, 10.6, 16.3, 19.1, 24.6, 30.2}, {1, 2.76, 5.40, 8.93, 13.34, 18.64, 24.8, 31.9},
            {1, 2, 2.51, 3.01, 4.16, 1.5, 1.19, 0.5}, {1, 2.32, 4.25, 6.63, 9.38, 12.2, 15.6, 19.4}};
        static constexpr double kLevel[4][kPartials] = {
            {1, 0.34, 0.12, 0.06, 0.04, 0.03, 0.02, 0.01}, {1, 0.52, 0.34, 0.22, 0.14, 0.09, 0.05, 0.03},
            {1, 0.62, 0.3, 0.26, 0.2, 0.4, 0.55, 0.55}, {1, 0.4, 0.26, 0.12, 0.07, 0.04, 0.02, 0.01}};
        static constexpr double kFall[4][kPartials] = {
            {0.42, 0.13, 0.06, 0.05, 0.03, 0.03, 0.02, 0.02}, {2.2, 1.2, 0.7, 0.45, 0.3, 0.2, 0.15, 0.1},
            {3.6, 2.1, 1.6, 1.3, 0.9, 2.6, 3.1, 5}, {2.8, 1.7, 1.1, 0.7, 0.5, 0.35, 0.25, 0.2}};
        const double place = std::clamp(material, 0.0, 1.0) * 3, longer = std::exp2(2 - 5 * damping) * std::sqrt(260 / std::max(30.0, base));
        const int a = std::min(2, static_cast<int>(place));
        const double part = place - a;
        double sum = 0;
        for (int k = 0; k < kPartials; ++k) {
            ratio[k] = std::exp2(std::log2(kRatio[a][k]) * (1 - part) + std::log2(kRatio[a + 1][k]) * part);
            level[k] = (kLevel[a][k] * (1 - part) + kLevel[a + 1][k] * part) * (k ? 0.35 + 0.9 * velocity : 1);
            if (base * ratio[k] > 19000) level[k] = 0;
            sum += level[k];
            const double time = std::max(0.008, (kFall[a][k] * (1 - part) + kFall[a + 1][k] * part) * longer);
            level[k] *= std::exp(-seconds / time), fall[k] = std::exp(-1 / (rate * time));
        }
        for (double& x : level) x *= 1.2 / std::max(0.1, sum);
    }
};

// ---------------------------------------------------------------------- recordings
struct Sinc {  // band-limited reading between frames, with lower bands for recordings that play faster
    static constexpr int kTaps = 24, kPhases = 256, kBands = 13;
    std::vector<float> table = std::vector<float>(static_cast<size_t>(kBands * (kPhases + 1) * kTaps));

    Sinc() {
        auto bessel = [](double x) {
            double sum = 1, term = 1;
            for (int k = 1; k < 32; ++k) term *= x * x / (4.0 * k * k), sum += term;
            return sum;
        };
        for (int b = 0; b < kBands; ++b) {
            const double cutoff = 0.96 * std::exp2(-b / 4.0);
            for (int p = 0; p <= kPhases; ++p) {
                float* row = table.data() + (static_cast<int64_t>(b) * (kPhases + 1) + p) * kTaps;
                double sum = 0, value[kTaps];
                for (int k = 0; k < kTaps; ++k) {
                    const double at = k - (kTaps / 2 - 1) - static_cast<double>(p) / kPhases, edge = 2 * at / kTaps;
                    const double window = std::abs(edge) >= 1 ? 0 : bessel(6.2 * std::sqrt(1 - edge * edge)) / bessel(6.2);
                    value[k] = window * (std::abs(at) < 1e-9 ? cutoff : std::sin(kPi * cutoff * at) / (kPi * at));
                    sum += value[k];
                }
                for (int k = 0; k < kTaps; ++k) row[k] = static_cast<float>(value[k] / sum);
            }
        }
    }

    static const Sinc& get() { static const Sinc sinc; return sinc; }

    const float* band(double step) const {
        const int b = step <= 1.0001 ? 0 : std::min(kBands - 1, static_cast<int>(std::ceil(4 * std::log2(step))));
        return table.data() + static_cast<int64_t>(b) * (kPhases + 1) * kTaps;
    }

    // `x` is the first of the stereo frames around the place, `part` the fraction behind frame kTaps / 2 - 1.
    static void read(const float* band, const float* x, double part, float* out) {
        const double place = part * kPhases;
        const int p = std::min(kPhases - 1, static_cast<int>(place));
        const float *a = band + p * kTaps, *b = a + kTaps;
        const auto f = static_cast<float>(place - p);
#if defined(__SSE2__) || defined(_M_X64)
        const __m128 blend = _mm_set1_ps(f);
        __m128 sum = _mm_setzero_ps(), more = _mm_setzero_ps();
        for (int k = 0; k < kTaps; k += 4) {
            const __m128 low = _mm_loadu_ps(a + k), c = _mm_add_ps(low, _mm_mul_ps(blend, _mm_sub_ps(_mm_loadu_ps(b + k), low)));
            sum = _mm_add_ps(sum, _mm_mul_ps(_mm_unpacklo_ps(c, c), _mm_loadu_ps(x + 2 * k)));
            more = _mm_add_ps(more, _mm_mul_ps(_mm_unpackhi_ps(c, c), _mm_loadu_ps(x + 2 * k + 4)));
        }
        sum = _mm_add_ps(sum, more);
        sum = _mm_add_ps(sum, _mm_movehl_ps(sum, sum));
        _mm_store_ss(out, sum), _mm_store_ss(out + 1, _mm_shuffle_ps(sum, sum, 1));
#else
        float l = 0, r = 0;
        for (int k = 0; k < kTaps; ++k) {
            const float c = a[k] + f * (b[k] - a[k]);
            l += c * x[2 * k], r += c * x[2 * k + 1];
        }
        out[0] = l, out[1] = r;
#endif
    }
};

enum Loop { kNoLoop, kLoopAlways, kLoopHeld, kOneShot };

// One recording and when it plays. audio/engine_graph.py writes the rows in this order; places are frames of the file.
struct Zone {
    const float* audio;  // travels as the number of the file
    double frames, rate, root, key_track, left, right, start, end, loop, loop_start, loop_end, loop_fade;
    double low_key, high_key, low_velocity, high_velocity, in_low, in_high, out_low, out_high;
    double turn, turns, on_release, fall, group, stopped_by, articulation, track, shape, full, release, steps;  // `steps` recordings of one length lie behind each other

    bool plays(int pitch, int velocity, int64_t count, int64_t style, bool released) const {
        return pitch >= low_key && pitch <= high_key && velocity >= low_velocity && velocity <= high_velocity &&
            (on_release != 0) == released && (turns <= 1 || static_cast<double>(count % static_cast<int64_t>(turns)) == turn) &&
            (articulation < 0 || articulation == static_cast<double>(style));
    }

    double level(int velocity) const {  // of a note, with the fades between neighbouring layers
        double gain = 1 - track + track * std::pow(std::min(1.0, velocity / full), shape);
        if (in_high > in_low) gain *= std::sqrt(std::clamp((velocity - in_low) / (in_high - in_low), 0.0, 1.0));
        if (out_high > out_low) gain *= std::sqrt(std::clamp((out_high - velocity) / (out_high - out_low), 0.0, 1.0));
        return gain;
    }
};
static_assert(sizeof(Zone) == 33 * 8);

struct SampleMap {
    std::vector<Zone> zones;
    std::vector<int> keys[128];
    std::vector<std::shared_ptr<void>> keep;  // mapped files
    size_t warm = 0;                          // how far the files were read ahead, only used by the background thread
};

struct Reader32 {  // reads a zone
    double at = 0;

    static bool looped(const Zone& z, bool held) {
        return z.loop_end - z.loop_start >= 8 && (is(z.loop, kLoopAlways) || (is(z.loop, kLoopHeld) && held));
    }

    void wrap(const Zone& z) {
        const double length = z.loop_end - z.loop_start;
        if (at >= z.loop_end) at = z.loop_start + std::fmod(at - z.loop_start, length);
    }

    // `place` lies between the first and the last step of a morph.
    static void frame(const Zone& z, const float* band, double at, bool loops, double place, float* out) {
        const auto step = static_cast<int64_t>(place), size = 2 * static_cast<int64_t>(z.frames);
        const auto part = static_cast<float>(place - static_cast<double>(step));
        frame(z, z.audio + step * size, band, at, loops, out);
        if (part <= 0) return;
        float other[2];
        frame(z, z.audio + (step + 1) * size, band, at, loops, other);
        out[0] += part * (other[0] - out[0]), out[1] += part * (other[1] - out[1]);
    }

    static void frame(const Zone& z, const float* audio, const float* band, double at, bool loops, float* out) {
        constexpr int before = Sinc::kTaps / 2 - 1;
        const auto place = static_cast<int64_t>(at), first = place - before;
        const double part = at - static_cast<double>(place);
        const auto last = static_cast<int64_t>(loops ? z.loop_end : z.end);
        if (first >= 0 && first + Sinc::kTaps <= last) return Sinc::read(band, audio + 2 * first, part, out);
        float near[2 * Sinc::kTaps];  // around the ends of the file and of the loop
        const auto length = static_cast<int64_t>(z.loop_end - z.loop_start);
        for (int k = 0; k < Sinc::kTaps; ++k) {
            int64_t i = first + k;
            if (loops && i >= last) i = static_cast<int64_t>(z.loop_start) + (i - last) % length;
            const bool inside = i >= 0 && i < static_cast<int64_t>(z.frames);
            near[2 * k] = inside ? audio[2 * i] : 0, near[2 * k + 1] = inside ? audio[2 * i + 1] : 0;
        }
        Sinc::read(band, near, part, out);
    }

    // Returns false behind the end of the recording.
    bool next(const Zone& z, const float* band, double step, bool held, double fade, double place, float* out) {
        const bool loops = looped(z, held);
        if (loops) wrap(z);
        else if (at >= z.end - 1) return false;
        frame(z, band, at, loops, place, out);
        if (loops && z.loop_fade > 0 && at > z.loop_end - z.loop_fade) {  // the end of the loop turns into what precedes it
            const double p = (at - z.loop_end + z.loop_fade) / z.loop_fade, back = at - (z.loop_end - z.loop_start);
            float other[2];
            frame(z, band, std::max(0.0, back), false, place, other);
            const auto x = static_cast<float>(1 - p), y = static_cast<float>(p);
            out[0] = out[0] * x + other[0] * y, out[1] = out[1] * x + other[1] * y;
        }
        if (!loops && z.end - 1 - at < fade * step) {
            const auto x = static_cast<float>((z.end - 1 - at) / (fade * step));
            out[0] *= x, out[1] *= x;
        }
        at += step;
        return true;
    }
};

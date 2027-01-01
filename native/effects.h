// The insert effects. Each one hears the signal in blocks of at most `kBlock` frames, between two parameter steps.
// The Python versions in audio/effects.py and audio/dynamics.py are the reference for their sound.
#pragma once
#include "dsp.h"
#include <atomic>
#if defined(__SSE2__) || defined(_M_X64)
#include <emmintrin.h>
#endif

enum Kind {
    kGain, kFilter, kChannelEq, kCompressor, kGate, kLimiter, kTremolo, kDelay, kDrive, kCrush, kChorus, kPhaser,
    kWidth, kShimmer, kConvolution, kPitch, kRack, kPlugin, kReverb, kVintageEq, kStereoDelay, kMultiband, kDeEsser,
    kTransient, kAutoFilter, kAmp, kRotary, kHardware, kKinds
};
constexpr int kMaxParams = 64;
constexpr int kQuantum = 128;  // longest block the engine works on
constexpr int kDynamicsDelay = kBlock + kBlock / 2;

struct Moment {  // where on the timeline a block lies
    double frame;
    bool jumped;  // the first block, or the position moved
};

// What an insert lets out, for the picture in its window.
struct Scope {
    static constexpr int kSize = 8192;
    std::atomic<float> data[kSize]{};
    std::atomic<int64_t> head{0};
    void push(const float* x, int n) {
        const auto at = head.load(std::memory_order_relaxed);
        for (int i = 0; i < n; ++i) data[(at + i) % kSize].store(0.5f * (x[2 * i] + x[2 * i + 1]), std::memory_order_relaxed);
        head.store(at + n, std::memory_order_release);
    }
};

struct Node {
    int kind;
    double rate;
    int64_t count = 0;
    bool fresh = true;
    double value[kMaxParams]{}, mix = 0;
    std::atomic<bool> live_param_on[kMaxParams]{};
    std::atomic<double> live_param[kMaxParams]{};
    std::atomic<bool> live_mix_on{false};
    std::atomic<double> live_mix{1.0};
    Ring dry, held;  // for the dry signal and for waiting on a side chain
    int dry_delay = 0;

    void clear_live() {
        live_mix_on.store(false, std::memory_order_relaxed);
        for (int i = 0; i < kMaxParams; ++i) live_param_on[i].store(false, std::memory_order_relaxed);
    }

    Node(int kind, double rate, int latency = 0) : kind(kind), rate(rate), dry_delay(latency) {
        if (latency) dry.resize(latency + 2 * kQuantum);
        if (kind == kCompressor || kind == kGate || kind == kAutoFilter || kind == kPlugin)
            held.resize(kHeldRing);
    }
    virtual ~Node() { delete scope.load(); }
    std::atomic<Scope*> scope{nullptr};
    std::atomic<float> reduction[4]{};  // in dB, falls at once and recovers slowly enough to be seen
    void reduce(int band, double db, int frames) {
        const float shown = reduction[band].load(std::memory_order_relaxed) + static_cast<float>(60.0 * frames / rate);
        reduction[band].store(std::min(static_cast<float>(db), std::min(shown, 0.f)), std::memory_order_relaxed);
    }
    virtual void update(const double*, Moment) {}
    virtual void respond(const Ir*) {}
    virtual void run(float* data, int frames, const float* key) = 0;
    virtual bool discrete(int) const { return false; }
};

struct GainNode : Node {
    double left = 1, right = 1, to_left = 1, to_right = 1;
    int step = 0;
    explicit GainNode(double rate) : Node(kGain, rate) {}
    bool discrete(int index) const override { return index == 2; }
    void update(const double* p, Moment at) override {
        const double level = from_db(p[0]) * (p[2] > 0.5 ? -1 : 1);
        if (!at.jumped) left = to_left, right = to_right;
        to_left = level * std::min(1.0, 1 - p[1]), to_right = level * std::min(1.0, 1 + p[1]);
        if (at.jumped) left = to_left, right = to_right;
        step = 0;
    }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i, ++step) {
            const double t = static_cast<double>(step) / kBlock;
            x[2 * i] = static_cast<float>(x[2 * i] * (left + (to_left - left) * t));
            x[2 * i + 1] = static_cast<float>(x[2 * i + 1] * (right + (to_right - right) * t));
        }
    }
};

// Parameters: shape, frequency, gain in dB, q.
struct FilterNode : Node {
    Biquad filter;
    BiquadState state;
    explicit FilterNode(double rate) : Node(kFilter, rate) {}
    bool discrete(int index) const override { return index == 0; }
    void update(const double* p, Moment) override {
        filter = Biquad::design(static_cast<Shape>(static_cast<int>(p[0])), p[1], rate, p[3], p[2]);
    }
    void run(float* x, int n, const float*) override { state.run(filter, x, n); }
};

// Parameters: output gain, then shape, enabled, frequency, gain, q, dynamic_db, threshold of eight bands.
struct ChannelEqNode : Node {
    Biquad filters[8], det_filters[8];
    Shape shapes[8]{};
    bool on[8]{}, twice[8]{}, dynamic[8]{};
    BiquadState states[8][2], det_states[8];
    double base_freq[8]{}, base_gain[8]{}, base_q[8]{}, dyn_range[8]{}, dyn_thresh[8]{};
    double env[8]{}, dyn_amount[8]{};
    double gain = 1;
    explicit ChannelEqNode(double rate) : Node(kChannelEq, rate) {}
    bool discrete(int index) const override { return index && (index - 1) % 7 < 2; }
    void update(const double* p, Moment) override {
        gain = from_db(p[0]);
        for (int b = 0; b < 8; ++b) {
            const double* q = p + 1 + 7 * b;
            const auto shape = static_cast<Shape>(static_cast<int>(q[0]));
            shapes[b] = shape;
            twice[b] = shape == Shape::Lowpass || shape == Shape::Highpass;
            base_freq[b] = q[2];
            base_gain[b] = q[3];
            base_q[b] = q[4];
            dyn_range[b] = q[5];
            dyn_thresh[b] = q[6];
            dynamic[b] = !twice[b] && std::abs(dyn_range[b]) > 0.01;
            const bool active = q[1] > 0.5 && (twice[b] || base_gain[b] != 0 || dynamic[b]);
            if (active && !on[b]) {
                states[b][0] = states[b][1] = {};
                det_states[b] = {};
                env[b] = 0;
                dyn_amount[b] = 0;
            }
            on[b] = active;
            if (active) {
                const double eff_gain = dynamic[b] ? std::clamp(base_gain[b] + dyn_amount[b], -24.0, 24.0) : base_gain[b];
                filters[b] = Biquad::design(shape, base_freq[b], rate, base_q[b], eff_gain);
                if (dynamic[b]) {
                    const Shape det_shape = shape == Shape::Lowshelf ? Shape::Lowpass
                        : shape == Shape::Highshelf ? Shape::Highpass : Shape::Peak;
                    // For shelf detectors use unity-gain LP/HP; for peak use bandpass-like peak detector.
                    if (det_shape == Shape::Peak)
                        det_filters[b] = Biquad::design(Shape::Peak, base_freq[b], rate, std::max(0.7, base_q[b]), 6.0);
                    else
                        det_filters[b] = Biquad::design(det_shape, base_freq[b], rate, 0.707);
                }
            }
        }
    }
    void run(float* x, int n, const float*) override {
        double worst_cut = 0.0;
        const double att = 1.0 - std::exp(-static_cast<double>(n) / (rate * 0.008));
        const double rel = 1.0 - std::exp(-static_cast<double>(n) / (rate * 0.090));
        for (int b = 0; b < 8; ++b) {
            if (!on[b]) continue;
            if (dynamic[b]) {
                double sq = 0.0;
                for (int i = 0; i < n; ++i) {
                    const double dl = det_states[b].tick(det_filters[b], 0, x[2 * i]);
                    const double dr = det_states[b].tick(det_filters[b], 1, x[2 * i + 1]);
                    const double m = std::max(std::abs(dl), std::abs(dr));
                    sq += m * m;
                }
                const double rms = std::sqrt(sq / std::max(1, n));
                const double coeff = rms > env[b] ? att : rel;
                env[b] += coeff * (rms - env[b]);
                const double db = 20.0 * std::log10(std::max(env[b], 1e-6));
                const double over = std::max(0.0, db - dyn_thresh[b]);
                const double ratio = std::clamp(over / 18.0, 0.0, 1.0);
                const double target_dyn = dyn_range[b] * ratio;
                if (std::abs(target_dyn - dyn_amount[b]) > 0.02) {
                    dyn_amount[b] = target_dyn;
                    const double eff_gain = std::clamp(base_gain[b] + dyn_amount[b], -24.0, 24.0);
                    filters[b] = Biquad::design(shapes[b], base_freq[b], rate, base_q[b], eff_gain);
                }
                if (dyn_amount[b] < worst_cut) worst_cut = dyn_amount[b];
            }
            states[b][0].run(filters[b], x, n);
            if (twice[b]) states[b][1].run(filters[b], x, n);
        }
        reduce(0, worst_cut, n);
        if (gain != 1) for (int i = 0; i < 2 * n; ++i) x[i] = static_cast<float>(x[i] * gain);
    }
};

inline double follow(double value, double goal, double falling, double rising) {
    return goal + (value - goal) * (goal < value ? falling : rising);
}
inline double pole(double ms, double rate) { return std::exp(-kBlock / (rate * ms / 1000)); }

// Compressor and gate: a gain per block of 32 frames, drawn as a line between the block centres.
// Parameters: threshold, ratio, knee, attack, release, make-up gain.
struct DynamicsNode : Node {
    double threshold = 0, ratio = 1, knee = 0, fall = 0, rise = 0, makeup = 0;
    double level = 0, before = 0, after = 0, peak = 0, cut = 0, low[2]{};
    int64_t blocks = 0;
    Ring input;
    DynamicsNode(int kind, double rate) : Node(kind, rate, kDynamicsDelay) { input.resize(4 * kBlock); }

    void update(const double* p, Moment) override {
        threshold = p[0], ratio = p[1], knee = p[2], makeup = p[5];
        const bool gate = kind == kGate;
        fall = pole(gate ? p[4] : p[3], rate), rise = pole(gate ? p[3] : p[4], rate);
        cut = p[6] > 20.5 ? std::exp(-2 * kPi * p[6] / rate) : 0;
    }
    double target(double db) const {
        if (kind == kGate) return db >= threshold ? 0 : -80;
        const double over = db - threshold, slope = 1 / ratio - 1;
        if (knee <= 0 || over > knee / 2) return std::max(over, 0.0) * slope;
        const double bent = std::clamp(over + knee / 2, 0.0, knee);
        return bent * bent / (2 * knee) * slope;
    }
    void run(float* x, int n, const float* key) override {
        const int offset = static_cast<int>(count % kBlock);
        const double extra = kind == kGate ? 0 : makeup;
        double gain = from_db(before + (after - before) * offset / kBlock + extra);
        const double factor = from_db((after - before) / kBlock);
        const float* listen = key ? key : x;
        for (int i = 0; i < n; ++i) {
            if (cut > 0)  // deaf to the bass
                for (int c = 0; c < 2; ++c) low[c] = listen[2 * i + c] + (low[c] - listen[2 * i + c]) * cut,
                                            peak = std::max(peak, std::abs(listen[2 * i + c] - low[c]));
            else peak = std::max({peak, std::abs(double(listen[2 * i])), std::abs(double(listen[2 * i + 1]))});
            input.push(x + 2 * i);
            const float* past = input.back(kDynamicsDelay);
            x[2 * i] = static_cast<float>(past[0] * gain), x[2 * i + 1] = static_cast<float>(past[1] * gain);
            gain *= factor;
        }
        if (offset + n < kBlock) return;
        level = follow(level, target(20 * std::log10(std::max(peak, 1e-6))), fall, rise);
        before = blocks ? after : level, after = level, peak = 0, ++blocks;
        reduce(0, level, kBlock);
    }
};

// Forward declaration: Oversampler is defined below Drive/Delay helpers.
struct Oversampler;

// Look-ahead brickwall limiter with optional 4x true-peak oversampling. Parameters: input gain, ceiling, release.
struct LimiterNode : Node {
    int window, size, factor;
    double drive = 1, ceiling = 1, release = 0, slow = 0, sum = 0;
    std::vector<double> need, low, gains;  // rings over the look-ahead
    std::vector<int64_t> queue;            // frames whose need can still become the minimum
    int64_t first = 0, last = 0, at = 0;
    Ring input;
    double block[kBlock]{}, ready[kBlock];
    // Inline polyphase 4x true-peak detector / clipper state (allocated once in constructor when factor > 1).
    std::vector<float> tp_taps, tp_phases[8], tp_up, tp_down;
    int64_t tp_at = 0;
    int64_t det_at = 0;
    std::vector<float> det_up;

    static int width(double rate) { return std::max(3, static_cast<int>(std::nearbyint(rate * 0.003))) | 1; }
    static int delay(double rate, int oversample = 1) { return width(rate) - 1 + kBlock + (oversample > 1 ? 20 : 0); }

    static float tp_dot(const float* a, const float* b, int n) {
        int i = 0;
        float s = 0;
#if defined(__SSE2__) || defined(_M_X64)
        __m128 lo = _mm_setzero_ps(), hi = lo;
        for (; i + 8 <= n; i += 8) {
            lo = _mm_add_ps(lo, _mm_mul_ps(_mm_loadu_ps(a + i), _mm_loadu_ps(b + i)));
            hi = _mm_add_ps(hi, _mm_mul_ps(_mm_loadu_ps(a + i + 4), _mm_loadu_ps(b + i + 4)));
        }
        alignas(16) float part[4];
        _mm_store_ps(part, _mm_add_ps(lo, hi));
        s = part[0] + part[1] + part[2] + part[3];
#endif
        for (; i < n; ++i) s += a[i] * b[i];
        return s;
    }

    explicit LimiterNode(double rate, int oversample = 1)
        : Node(kLimiter, rate, delay(rate, oversample)), window(width(rate)), size(1),
          factor(oversample > 1 ? 4 : 1) {
        while (size < window + 2 * kBlock) size *= 2;
        need.assign(size, 1), low.assign(size, 1), queue.assign(size, 0), sum = window;
        input.resize(width(rate) - 1 + kBlock + 2 * kBlock);
        std::fill_n(ready, kBlock, 1.0);
        if (factor > 1) {
            const int half = 10 * factor;
            auto bessel = [](double x) {
                double s = 1, term = 1;
                for (int k = 1; k < 40; ++k) term *= x * x / (4.0 * k * k), s += term;
                return s;
            };
            std::vector<double> h(2 * half + 1);
            double total = 0;
            for (int k = 0; k <= 2 * half; ++k) {
                const double t = static_cast<double>(k - half) / factor, r = static_cast<double>(k - half) / half;
                h[k] = (t == 0 ? 1 : std::sin(kPi * t) / (kPi * t)) * bessel(5 * std::sqrt(1 - r * r));
                total += h[k];
            }
            for (double v : h) tp_taps.push_back(static_cast<float>(v / total));
            for (int p = 0; p < factor; ++p)
                for (int k = p; k <= 2 * half; k += factor)
                    tp_phases[p].insert(tp_phases[p].begin(), tp_taps[k] * static_cast<float>(factor));
            tp_up.assign(2 * 2 * 32, 0.f);
            det_up.assign(2 * 2 * 32, 0.f);
            tp_down.assign(2 * 2 * 256, 0.f);
        }
    }
    void update(const double* p, Moment) override {
        drive = from_db(p[0]), ceiling = from_db(p[1]), release = pole(p[2], rate);
    }
    void run(float* x, int n, const float*) override {
        const int offset = static_cast<int>(count % kBlock), wait = width(rate) - 1 + kBlock;
        for (int i = 0; i < n; ++i) {
            float driven[2] = {static_cast<float>(x[2 * i] * drive), static_cast<float>(x[2 * i + 1] * drive)};
            double peak = std::max(std::abs(driven[0]), std::abs(driven[1]));
            if (factor > 1) {
                for (int c = 0; c < 2; ++c) {
                    float* u = &det_up[c * 64];
                    u[det_at & 31] = u[(det_at & 31) + 32] = driven[c];
                    const float* recent = u + (det_at & 31) + 32;
                    for (int p = 0; p < factor; ++p) {
                        const int cnt = static_cast<int>(tp_phases[p].size());
                        peak = std::max(peak, static_cast<double>(std::abs(tp_dot(tp_phases[p].data(), recent - cnt + 1, cnt))));
                    }
                }
                ++det_at;
            }
            block[offset + i] = std::min(1.0, ceiling / std::max<double>(peak, 1e-9));
            input.push(driven);
            const float* past = input.back(wait);
            if (factor > 1) {
                for (int c = 0; c < 2; ++c) {
                    const float val = static_cast<float>(past[c] * ready[offset + i]);
                    float* u = &tp_up[c * 64];
                    float* d = &tp_down[c * 512];
                    u[tp_at & 31] = u[(tp_at & 31) + 32] = val;
                    const float* recent = u + (tp_at & 31) + 32;
                    const int length = static_cast<int>(tp_taps.size());
                    for (int p = 0; p < factor; ++p) {
                        const int cnt = static_cast<int>(tp_phases[p].size());
                        const float s = tp_dot(tp_phases[p].data(), recent - cnt + 1, cnt);
                        const int64_t slot = (tp_at * factor + p) & 255;
                        d[slot] = d[slot + 256] = static_cast<float>(std::clamp(static_cast<double>(s), -ceiling, ceiling));
                        if (p == 0) x[2 * i + c] = tp_dot(tp_taps.data(), d + slot + 256 - length + 1, length);
                    }
                }
                ++tp_at;
            } else {
                for (int c = 0; c < 2; ++c)
                    x[2 * i + c] = static_cast<float>(std::clamp(past[c] * ready[offset + i], -ceiling, ceiling));
            }
        }
        if (offset + n < kBlock) return;
        const double lowest = 20 * std::log10(*std::min_element(block, block + kBlock));
        slow = std::min(lowest, follow(slow, lowest, 0, release));
        reduce(0, slow, kBlock);
        const double hold = std::pow(10, slow / 20);
        const int mask = size - 1;
        for (int i = 0; i < kBlock; ++i, ++at) {
            const double now = need[at & mask] = std::min(block[i], hold);
            while (last > first && need[queue[(last - 1) & mask] & mask] >= now) --last;
            queue[last++ & mask] = at;
            while (queue[first & mask] <= at - window) ++first;
            const double least = need[queue[first & mask] & mask];
            sum += least - low[(at - window) & mask];
            low[at & mask] = least;
            ready[i] = std::min(1.0, sum / window);
        }
        if (at % 4096 == 0) {  // forget rounding errors of the running sum
            sum = 0;
            for (int i = 1; i <= window; ++i) sum += low[(at - i) & mask];
        }
    }
};

// Rate and depth.
struct TremoloNode : Node {
    double phase = 0, step = 0, depth = 0;
    explicit TremoloNode(double rate) : Node(kTremolo, rate) {}
    void update(const double* p, Moment at) override {
        step = p[0] / rate, depth = p[1];
        if (at.jumped) phase = at.frame * step;
    }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i, phase += step) {
            const double gain = 1 - depth * (0.5 - 0.5 * sine(phase + 0.25));
            x[2 * i] = static_cast<float>(x[2 * i] * gain), x[2 * i + 1] = static_cast<float>(x[2 * i + 1] * gain);
        }
    }
};

// Time, feedback, and the cutoff of the filtered delay (0 leaves it open).
struct DelayNode : Node {
    Ring line;
    double wait = 1, to = 1, feedback = 0, cutoff = 0;
    Biquad filter;
    BiquadState state;
    explicit DelayNode(double rate) : Node(kDelay, rate) { line.resize(static_cast<int64_t>(2.01 * rate) + 4); }
    void update(const double* p, Moment at) override {
        to = std::max(1.0, std::nearbyint(p[0] * rate)), feedback = p[1] * 0.8, cutoff = p[2];
        if (at.jumped) wait = to;
        if (cutoff > 0) filter = Biquad::design(Shape::Lowpass, cutoff, rate, 0.707);
    }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i) {
            if (wait != to) wait = std::abs(to - wait) < 0.01 ? to : wait + (to - wait) * 0.002;
            float in[2];
            for (int c = 0; c < 2; ++c) {
                const double wet = line.read(wait - 1, c);
                in[c] = static_cast<float>(x[2 * i + c] + feedback * wet);
                x[2 * i + c] = static_cast<float>(cutoff > 0 ? state.tick(filter, c, wet) : wet);
            }
            line.push(in);
        }
    }
};

// Runs a curved function at a multiple of the sample rate, so that its overtones do not fold back.
inline float dot(const float* a, const float* b, int n) {
    int i = 0;
    float sum = 0;
#if defined(__SSE2__) || defined(_M_X64)
    __m128 low = _mm_setzero_ps(), high = low;
    for (; i + 8 <= n; i += 8) {
        low = _mm_add_ps(low, _mm_mul_ps(_mm_loadu_ps(a + i), _mm_loadu_ps(b + i)));
        high = _mm_add_ps(high, _mm_mul_ps(_mm_loadu_ps(a + i + 4), _mm_loadu_ps(b + i + 4)));
    }
    alignas(16) float part[4];
    _mm_store_ps(part, _mm_add_ps(low, high));
    sum = part[0] + part[1] + part[2] + part[3];
#endif
    for (; i < n; ++i) sum += a[i] * b[i];
    return sum;
}

struct Oversampler {
    int factor;
    std::vector<float> taps, phases[8], up, down;  // the filter is symmetrical, so it reads the past in either direction
    int64_t at = 0;

    static int delay(int factor) { return factor > 1 ? 20 : 0; }

    explicit Oversampler(int factor) : factor(factor) {
        if (factor == 1) return;
        const int half = 10 * factor;
        auto bessel = [](double x) {
            double sum = 1, term = 1;
            for (int k = 1; k < 40; ++k) term *= x * x / (4.0 * k * k), sum += term;
            return sum;
        };
        std::vector<double> h(2 * half + 1);
        double total = 0;
        for (int k = 0; k <= 2 * half; ++k) {
            const double t = static_cast<double>(k - half) / factor, r = static_cast<double>(k - half) / half;
            h[k] = (t == 0 ? 1 : std::sin(kPi * t) / (kPi * t)) * bessel(5 * std::sqrt(1 - r * r));
            total += h[k];
        }
        for (double v : h) taps.push_back(static_cast<float>(v / total));
        for (int p = 0; p < factor; ++p) {
            for (int k = p; k <= 2 * half; k += factor) phases[p].insert(phases[p].begin(), taps[k] * static_cast<float>(factor));
        }
        up.assign(2 * 2 * 32, 0.f), down.assign(2 * 2 * 256, 0.f);
    }
    template <typename Shaper> void run(float* x, int n, const Shaper& shape) {  // shape(value, channel)
        if (factor == 1) {
            for (int i = 0; i < 2 * n; ++i) x[i] = static_cast<float>(shape(x[i], i & 1));
            return;
        }
        const int length = static_cast<int>(taps.size());
        for (int i = 0; i < n; ++i, ++at) {
            for (int c = 0; c < 2; ++c) {
                float *u = &up[c * 64], *d = &down[c * 512];
                u[at & 31] = u[(at & 31) + 32] = x[2 * i + c];
                const float* recent = u + (at & 31) + 32;
                for (int p = 0; p < factor; ++p) {
                    const int count = static_cast<int>(phases[p].size());
                    const float sum = dot(phases[p].data(), recent - count + 1, count);
                    const int64_t slot = (at * factor + p) & 255;
                    d[slot] = d[slot + 256] = static_cast<float>(shape(sum, c));
                    if (p == 0) x[2 * i + c] = dot(taps.data(), d + slot + 256 - length + 1, length);
                }
            }
        }
    }
};

// Amount and shape: 0 clips hard, 1 saturates. Oversampling is chosen when the node is made.
struct DriveNode : Node {
    Oversampler over;
    double gain = 1;
    bool soft = false;
    DriveNode(double rate, int factor) : Node(kDrive, rate, Oversampler::delay(factor)), over(factor) {}
    bool discrete(int index) const override { return index == 1; }
    void update(const double* p, Moment) override { soft = p[1] > 0.5, gain = 1 + (soft ? 6 : 15) * p[0]; }
    void run(float* x, int n, const float*) override {
        over.run(x, n, [this](double y, int) { return soft ? std::tanh(y * gain) : std::clamp(y * gain, -1.0, 1.0); });
    }
};

struct CrushNode : Node {
    int step = 1, phase = 0;
    double levels = 1;
    float held_[2]{};
    explicit CrushNode(double rate) : Node(kCrush, rate) {}
    void update(const double* p, Moment) override {
        step = 1 + static_cast<int>(std::nearbyint(31 * p[0])), levels = std::exp2(std::nearbyint(15 - 12 * p[0]));
    }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i) {
            if (phase % step == 0) {
                for (int c = 0; c < 2; ++c) held_[c] = static_cast<float>(std::nearbyint(x[2 * i + c] * levels) / levels);
                phase = 0;
            }
            ++phase;
            x[2 * i] = held_[0], x[2 * i + 1] = held_[1];
        }
    }
};

// Rate, amount, and 1 for the flanger.
struct ChorusNode : Node {
    Ring line;
    double phase = 0, step = 0, base = 0, depth = 0;
    bool flanger = false;
    explicit ChorusNode(double rate) : Node(kChorus, rate) { line.resize(static_cast<int64_t>(0.03 * rate) + 8); }
    bool discrete(int index) const override { return index == 2; }
    void update(const double* p, Moment at) override {
        flanger = p[2] > 0.5, step = p[0] / rate;
        base = rate * (flanger ? 0.003 : 0.017), depth = rate * (flanger ? 0.0028 : 0.009) * p[1];
        if (at.jumped) phase = at.frame * step;
    }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i, phase += step) {
            line.push(x + 2 * i);
            for (int c = 0; c < 2; ++c) {
                const double wet = line.read(base + depth * sine(phase + 0.25 * c), c);
                x[2 * i + c] = static_cast<float>(flanger ? (wet + x[2 * i + c]) / 2 : wet);
            }
        }
    }
};

struct PhaserNode : Node {
    static constexpr int kMost = 8;
    const int stages;  // one is the plain phaser; more give deeper notches that ring and differ between left and right
    double phase = 0, back[2]{}, feedback = 0;
    Biquad filter, second;
    BiquadState state, states[kMost];
    PhaserNode(double rate, int stages) : Node(kPhaser, rate), stages(std::clamp(stages, 1, kMost)) {}
    void update(const double* p, Moment at) override {
        if (at.jumped) phase = at.frame * p[0] / rate;
        filter = Biquad::design(Shape::Allpass, p[2] * std::exp2(2 * p[1] * sine(phase)), rate, 0.7);
        if (stages > 1) {
            second = Biquad::design(Shape::Allpass, p[2] * std::exp2(2 * p[1] * sine(phase + 0.25)), rate, 0.5);
            filter = Biquad::design(Shape::Allpass, p[2] * std::exp2(2 * p[1] * sine(phase)), rate, 0.5);
            feedback = (stages > 4 ? 0.6 : 0.35) * p[1];
        }
        phase += kBlock * p[0] / rate;
    }
    void run(float* x, int n, const float*) override {
        if (stages > 1) {
            for (int i = 0; i < n; ++i)
                for (int c = 0; c < 2; ++c) {
                    double y = x[2 * i + c] + feedback * back[c];
                    for (int s = 0; s < stages; ++s) y = states[s].tick(c ? second : filter, c, y);
                    back[c] = y, x[2 * i + c] = static_cast<float>((y + x[2 * i + c]) / 2);
                }
            return;
        }
        for (int i = 0; i < n; ++i)
            for (int c = 0; c < 2; ++c)
                x[2 * i + c] = static_cast<float>((state.tick(filter, c, x[2 * i + c]) + x[2 * i + c]) / 2);
    }
};

struct WidthNode : Node {
    double amount = 1;
    explicit WidthNode(double rate) : Node(kWidth, rate) {}
    void update(const double* p, Moment) override { amount = p[0]; }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i) {
            const double mid = (double(x[2 * i]) + x[2 * i + 1]) / 2;
            for (int c = 0; c < 2; ++c) x[2 * i + c] = static_cast<float>(mid + (x[2 * i + c] - mid) * 2 * amount);
        }
    }
};

struct ShimmerNode : Node {
    Ring ring;
    int64_t window, wait, at = 0;
    double damping, feedback = 0, state[2]{}, source[2]{};
    explicit ShimmerNode(double rate) : Node(kShimmer, rate) {
        window = std::max<int64_t>(1024, static_cast<int64_t>(std::nearbyint(rate * 0.052)));
        window += window % 2;
        wait = static_cast<int64_t>(std::nearbyint(rate * 0.17)) + window;
        ring.resize(wait + window + 1024);
        damping = std::exp(-2 * kPi * std::min(4200.0, rate * 0.35) / rate);
    }
    void update(const double* p, Moment) override { feedback = 0.18 + 0.60 * p[0]; }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i, ++at) {
            const int64_t phase = at % window;
            const double s = sine(0.5 * static_cast<double>(phase) / static_cast<double>(window)), weight = s * s;
            const float *a = ring.back(wait - 1 - phase), *b = ring.back(wait - 1 - (phase + window / 2) % window);
            const float* r = ring.back(wait - 1 - window / 4);
            float in[2];
            for (int c = 0; c < 2; ++c) {
                const double mixed = 0.84 * (a[c] * weight + b[c] * (1 - weight)) + 0.16 * r[1 - c];
                state[c] = (1 - damping) * mixed + damping * state[c];
                source[c] = (1 - damping) * x[2 * i + c] + damping * source[c];
            }
            for (int c = 0; c < 2; ++c) {
                in[c] = static_cast<float>(source[c] + feedback * state[1 - c]);
                x[2 * i + c] = static_cast<float>(state[c]);
            }
            ring.push(in);
        }
    }
};

struct ConvolutionNode : Node {
    Convolver convolver;
    double from = 0, to = 0;
    int step = 0;
    explicit ConvolutionNode(double rate) : Node(kConvolution, rate), convolver(rate) {}
    void respond(const Ir* ir) override { convolver.next = ir; }
    void update(const double* p, Moment at) override { from = at.jumped ? p[0] : to, to = p[0], step = 0; }
    void run(float* x, int n, const float*) override {
        if (!convolver.next) { std::fill_n(x, 2 * n, 0.f); return; }
        convolver.run(x, n);
        for (int i = 0; i < n; ++i, ++step) {
            const auto gain = static_cast<float>(from + (to - from) * step / kBlock);
            x[2 * i] *= gain, x[2 * i + 1] *= gain;
        }
    }
};

// Transposes with one moving read head. Before it leaves the buffered range it jumps to the most similar place.
struct PitchNode : Node {
    Ring line;
    double ratio = 1, wait, other = 0;
    int fade = 0, overlap, nominal, reach;

    static int delay(double rate) { return static_cast<int>(rate * 0.02); }

    explicit PitchNode(double rate) : Node(kPitch, rate, delay(rate)), wait(delay(rate)), overlap(static_cast<int>(rate * 0.006)),
                                      nominal(delay(rate)), reach(static_cast<int>(rate * 0.014)) {
        line.resize(static_cast<int64_t>(rate * 0.08));
    }
    void update(const double* p, Moment) override { ratio = std::exp2(p[0] / 12); }
    double similar(double from) const {
        // Compare the coming frames of the current head with every candidate around the nominal delay.
        double best = -1e30, chosen = nominal;
        for (int lag = nominal - reach + overlap; lag <= nominal + reach; lag += 2) {
            if (std::abs(lag - from) < rate * 0.002) continue;
            double product = 0, energy = 1e-9;
            for (int k = 0; k < overlap; k += 4) {
                const float *a = line.back(static_cast<int64_t>(from) + k), *b = line.back(lag + k);
                product += (a[0] + a[1]) * (b[0] + b[1]), energy += (b[0] + b[1]) * (b[0] + b[1]);
            }
            const double score = product / std::sqrt(energy) * (1 - 0.1 * std::abs(lag - nominal) / reach);
            if (score > best) best = score, chosen = lag;
        }
        return chosen;
    }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i) {
            line.push(x + 2 * i);
            if (ratio == 1 && !fade && std::abs(wait - nominal) > 0.5) other = wait, wait = nominal, fade = overlap;
            if (!fade && (wait < overlap * std::max(0.0, ratio - 1) + 2 || wait > nominal + reach + overlap))
                other = wait, wait = similar(wait), fade = overlap;
            const double phase = fade ? static_cast<double>(fade) / overlap : 0;
            for (int c = 0; c < 2; ++c) {
                double y = line.read(std::max(0.0, wait), c);
                if (fade) y = y * (1 - phase) + phase * line.read(std::max(0.0, other), c);
                x[2 * i + c] = static_cast<float>(y);
            }
            wait += 1 - ratio, other += 1 - ratio;
            if (fade) --fade;
        }
    }
};

struct RackNode : Node {  // its children do the work
    explicit RackNode(double rate, int latency) : Node(kRack, rate, latency) {}
    void run(float*, int, const float*) override {}
};

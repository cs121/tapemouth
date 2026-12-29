// The insert effects. Each one hears the signal in blocks of at most `kBlock` frames, between two parameter steps.
// The Python versions in audio/effects.py and audio/dynamics.py are the reference for their sound.
#pragma once
#include "dsp.h"

enum Kind {
    kGain, kFilter, kChannelEq, kCompressor, kGate, kLimiter, kTremolo, kDelay, kDrive, kCrush, kChorus, kPhaser,
    kWidth, kShimmer, kConvolution, kPitch, kRack, kPlugin
};
constexpr int kMaxParams = 48;
constexpr int kQuantum = 128;  // longest block the engine works on
constexpr int kDynamicsDelay = kBlock + kBlock / 2;

struct Moment {  // where on the timeline a block lies
    double frame;
    bool jumped;  // the first block, or the position moved
};

struct Node {
    int kind;
    double rate;
    int64_t count = 0;
    bool fresh = true;
    double value[kMaxParams]{}, mix = 0;
    Ring dry, held;  // for the dry signal and for waiting on a side chain
    int dry_delay = 0;

    Node(int kind, double rate, int latency = 0) : kind(kind), rate(rate), dry_delay(latency) {
        if (latency) dry.resize(latency + 2 * kQuantum);
        held.resize(8192);
    }
    virtual ~Node() = default;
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

// Parameters: output gain, then shape, enabled, frequency, gain and q of eight bands.
struct ChannelEqNode : Node {
    Biquad filters[8];
    bool on[8]{}, twice[8]{};
    BiquadState states[8][2];
    double gain = 1;
    explicit ChannelEqNode(double rate) : Node(kChannelEq, rate) {}
    bool discrete(int index) const override { return index && (index - 1) % 5 < 2; }
    void update(const double* p, Moment) override {
        gain = from_db(p[0]);
        for (int b = 0; b < 8; ++b) {
            const double* q = p + 1 + 5 * b;
            const auto shape = static_cast<Shape>(static_cast<int>(q[0]));
            twice[b] = shape == Shape::Lowpass || shape == Shape::Highpass;
            const bool active = q[1] > 0.5 && (twice[b] || q[3] != 0);
            if (active && !on[b]) states[b][0] = states[b][1] = {};
            on[b] = active;
            if (active) filters[b] = Biquad::design(shape, q[2], rate, q[4], q[3]);
        }
    }
    void run(float* x, int n, const float*) override {
        for (int b = 0; b < 8; ++b) {
            if (!on[b]) continue;
            states[b][0].run(filters[b], x, n);
            if (twice[b]) states[b][1].run(filters[b], x, n);
        }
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
    double level = 0, before = 0, after = 0, peak = 0;
    int64_t blocks = 0;
    Ring input;
    DynamicsNode(int kind, double rate) : Node(kind, rate, kDynamicsDelay) { input.resize(4 * kBlock); }

    void update(const double* p, Moment) override {
        threshold = p[0], ratio = p[1], knee = p[2], makeup = p[5];
        const bool gate = kind == kGate;
        fall = pole(gate ? p[4] : p[3], rate), rise = pole(gate ? p[3] : p[4], rate);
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
            peak = std::max({peak, std::abs(double(listen[2 * i])), std::abs(double(listen[2 * i + 1]))});
            input.push(x + 2 * i);
            const float* past = input.back(kDynamicsDelay);
            x[2 * i] = static_cast<float>(past[0] * gain), x[2 * i + 1] = static_cast<float>(past[1] * gain);
            gain *= factor;
        }
        if (offset + n < kBlock) return;
        level = follow(level, target(20 * std::log10(std::max(peak, 1e-6))), fall, rise);
        before = blocks ? after : level, after = level, peak = 0, ++blocks;
    }
};

// Look-ahead brickwall limiter. Parameters: input gain, ceiling, release.
struct LimiterNode : Node {
    int window, size;
    double drive = 1, ceiling = 1, release = 0, slow = 0, sum = 0;
    std::vector<double> need, low, gains;  // rings over the look-ahead
    std::vector<int64_t> queue;            // frames whose need can still become the minimum
    int64_t first = 0, last = 0, at = 0;
    Ring input;
    double block[kBlock]{}, ready[kBlock];

    static int width(double rate) { return std::max(3, static_cast<int>(std::nearbyint(rate * 0.003))) | 1; }
    static int delay(double rate) { return width(rate) - 1 + kBlock; }

    explicit LimiterNode(double rate) : Node(kLimiter, rate, delay(rate)), window(width(rate)), size(1) {
        while (size < window + 2 * kBlock) size *= 2;
        need.assign(size, 1), low.assign(size, 1), queue.assign(size, 0), sum = window;
        input.resize(delay(rate) + 2 * kBlock);
        std::fill_n(ready, kBlock, 1.0);
    }
    void update(const double* p, Moment) override {
        drive = from_db(p[0]), ceiling = from_db(p[1]), release = pole(p[2], rate);
    }
    void run(float* x, int n, const float*) override {
        const int offset = static_cast<int>(count % kBlock), wait = delay(rate);
        for (int i = 0; i < n; ++i) {
            float driven[2] = {static_cast<float>(x[2 * i] * drive), static_cast<float>(x[2 * i + 1] * drive)};
            block[offset + i] = std::min(1.0, ceiling / std::max<double>(std::max(std::abs(driven[0]), std::abs(driven[1])), 1e-9));
            input.push(driven);
            const float* past = input.back(wait);
            for (int c = 0; c < 2; ++c)
                x[2 * i + c] = static_cast<float>(std::clamp(past[c] * ready[offset + i], -ceiling, ceiling));
        }
        if (offset + n < kBlock) return;
        const double lowest = 20 * std::log10(*std::min_element(block, block + kBlock));
        slow = std::min(lowest, follow(slow, lowest, 0, release));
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

// Amount and shape: 0 clips hard, 1 saturates. Oversampling is chosen when the node is made.
struct DriveNode : Node {
    int factor;
    double gain = 1;
    bool soft = false;
    std::vector<float> taps, up, down;
    int64_t at = 0;

    static int delay(int factor) { return factor > 1 ? 20 : 0; }

    DriveNode(double rate, int factor) : Node(kDrive, rate, delay(factor)), factor(factor) {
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
        up.assign(2 * 2 * 32, 0.f), down.assign(2 * 2 * 256, 0.f);
    }
    bool discrete(int index) const override { return index == 1; }
    void update(const double* p, Moment) override { soft = p[1] > 0.5, gain = 1 + (soft ? 6 : 15) * p[0]; }
    float shape(double x) const {
        return static_cast<float>(soft ? std::tanh(x * gain) : std::clamp(x * gain, -1.0, 1.0));
    }
    void run(float* x, int n, const float*) override {
        if (factor == 1) {
            for (int i = 0; i < 2 * n; ++i) x[i] = shape(x[i]);
            return;
        }
        const int length = static_cast<int>(taps.size());
        for (int i = 0; i < n; ++i, ++at) {
            for (int c = 0; c < 2; ++c) {
                float *u = &up[c * 64], *d = &down[c * 512];
                u[at & 31] = u[(at & 31) + 32] = x[2 * i + c];
                const float* recent = u + (at & 31) + 32;
                for (int p = 0; p < factor; ++p) {
                    double sum = 0;
                    for (int k = p, j = 0; k < length; k += factor, ++j) sum += double(taps[k]) * recent[-j];
                    const int64_t slot = (at * factor + p) & 255;
                    d[slot] = d[slot + 256] = shape(sum * factor);
                    if (p == 0) {
                        const float* w = d + slot + 256;
                        double y = 0;
                        for (int k = 0; k < length; ++k) y += double(taps[k]) * w[-k];
                        x[2 * i + c] = static_cast<float>(y);
                    }
                }
            }
        }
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
    double phase = 0;
    Biquad filter;
    BiquadState state;
    explicit PhaserNode(double rate) : Node(kPhaser, rate) {}
    void update(const double* p, Moment at) override {
        if (at.jumped) phase = at.frame * p[0] / rate;
        filter = Biquad::design(Shape::Allpass, p[2] * std::exp2(2 * p[1] * sine(phase)), rate, 0.7);
        phase += kBlock * p[0] / rate;
    }
    void run(float* x, int n, const float*) override {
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

inline int effect_latency(int kind, double rate, int oversample) {
    if (kind == kCompressor || kind == kGate) return kDynamicsDelay;
    if (kind == kLimiter) return LimiterNode::delay(rate);
    if (kind == kDrive) return DriveNode::delay(oversample);
    return kind == kPitch ? PitchNode::delay(rate) : 0;
}

inline std::unique_ptr<Node> make_node(int kind, double rate, int option) {
    switch (kind) {
        case kGain: return std::make_unique<GainNode>(rate);
        case kFilter: return std::make_unique<FilterNode>(rate);
        case kChannelEq: return std::make_unique<ChannelEqNode>(rate);
        case kCompressor: case kGate: return std::make_unique<DynamicsNode>(kind, rate);
        case kLimiter: return std::make_unique<LimiterNode>(rate);
        case kTremolo: return std::make_unique<TremoloNode>(rate);
        case kDelay: return std::make_unique<DelayNode>(rate);
        case kDrive: return std::make_unique<DriveNode>(rate, option);
        case kCrush: return std::make_unique<CrushNode>(rate);
        case kChorus: return std::make_unique<ChorusNode>(rate);
        case kPhaser: return std::make_unique<PhaserNode>(rate);
        case kWidth: return std::make_unique<WidthNode>(rate);
        case kShimmer: return std::make_unique<ShimmerNode>(rate);
        case kConvolution: return std::make_unique<ConvolutionNode>(rate);
        case kPitch: return std::make_unique<PitchNode>(rate);
        case kRack: return std::make_unique<RackNode>(rate, option);
        default: return nullptr;
    }
}

inline void run_effect(const Effect& effect, float* data, int frames, double frame, bool jumped, const float* key) {
    Node& node = *effect.node;
    if (effect.delay) {
        for (int i = 0; i < frames; ++i) {
            node.held.push(data + 2 * i);
            std::memcpy(data + 2 * i, node.held.back(effect.delay), 2 * sizeof(float));
        }
        frame -= effect.delay;
    }
    float dry[2 * kQuantum];
    const int longest = effect.kind == kPlugin ? kQuantum : kBlock;  // plug-ins prefer whole blocks
    while (frames) {
        const int offset = static_cast<int>(node.count % longest), n = std::min(frames, longest - offset % longest);
        const Moment at{frame, node.fresh || jumped};
        double mix = node.mix;
        if (offset == 0 || at.jumped) {
            for (size_t i = 0; i < effect.params.size(); ++i) {
                const Param& p = effect.params[i];
                double& now = node.value[i];
                const double goal = p.curve.empty() ? p.value : curve_at(p.curve, frame);
                const bool near = std::abs(goal - now) <= 1e-4 * (std::abs(goal) + 1e-3);
                now = at.jumped || !p.curve.empty() || near || node.discrete(static_cast<int>(i)) ? goal : now + (goal - now) * 0.12;
            }
            node.update(node.value, at);
            if (!effect.irs.empty()) {
                auto next = std::upper_bound(effect.irs.begin() + 1, effect.irs.end(), frame,
                                             [](double f, const IrStep& s) { return f < s.frame; });
                node.respond((next - 1)->ir);
            }
            mix = effect.mix.curve.empty() ? effect.mix.value : curve_at(effect.mix.curve, frame);
            if (at.jumped) node.mix = mix;
        }
        if (node.dry_delay) {
            for (int i = 0; i < n; ++i) node.dry.push(data + 2 * i);
            node.dry.copy(dry, n, node.dry_delay);
        } else {
            std::memcpy(dry, data, 2 * n * sizeof(float));
        }
        if (effect.kind == kRack)
            for (const Effect& child : effect.children) run_effect(child, data, n, frame, jumped, nullptr);
        else node.run(data, n, key);
        if (mix != 1 || node.mix != 1) {
            for (int i = 0; i < n; ++i) {
                const auto wet = static_cast<float>(node.mix + (mix - node.mix) * i / n);
                data[2 * i] = dry[2 * i] + (data[2 * i] - dry[2 * i]) * wet;
                data[2 * i + 1] = dry[2 * i + 1] + (data[2 * i + 1] - dry[2 * i + 1]) * wet;
            }
        }
        node.mix = mix;
        node.count += n, node.fresh = false, jumped = false;
        data += 2 * n, frames -= n, frame += n;
        if (key) key += 2 * n;
    }
}

// Inserts with a character of their own: compressors, a room, equalisers, delays and amplifiers after classic devices.
// They exist only here. audio/native_effects.py sends regions and sounds through them as well.
#pragma once
#include "effects.h"

constexpr int kStep = 8;  // detectors decide once per this many frames
static_assert(kBlock % kStep == 0);

inline double loudness(float x) { return std::abs(static_cast<double>(x)); }
inline double to_db(double level) { return 20 * std::log10(std::max(level, 1e-6)); }
inline double decay_of(double ms, double rate, int frames = 1) { return std::exp(-frames / (rate * std::max(ms, 1e-3) / 1000)); }

struct OnePole {  // a gentle filter: `low` follows the signal, the rest is what lies above
    double low[2]{};
    double tick(double keep, int c, double x) { return low[c] = x + (low[c] - x) * keep; }
    static double keep(double frequency, double rate) { return std::exp(-2 * kPi * std::min(frequency, rate * 0.45) / rate); }
};

// Linkwitz-Riley halves whose sum is flat in level.
struct Split {
    Biquad low, high;
    BiquadState lows[2], highs[2];
    void tune(double frequency, double rate) {
        low = Biquad::design(Shape::Lowpass, frequency, rate, std::sqrt(0.5));
        high = Biquad::design(Shape::Highpass, frequency, rate, std::sqrt(0.5));
    }
    void tick(int c, double x, double& below, double& above) {
        below = lows[1].tick(low, c, lows[0].tick(low, c, x));
        above = highs[1].tick(high, c, highs[0].tick(high, c, x));
    }
};

inline double squeeze(double db, double threshold, double ratio, double knee) {  // gain change of a compressor in dB
    const double over = db - threshold, slope = 1 / ratio - 1;
    if (knee <= 0 || over > knee / 2) return std::max(over, 0.0) * slope;
    const double bent = std::clamp(over + knee / 2, 0.0, knee);
    return bent * bent / (2 * knee) * slope;
}

// ---------------------------------------------------------------------------------- compressors
// Option 2 FET: fast, bites and adds odd harmonics. 3 Opto: slow and soft, lets go in two stages. 4 Bus: glues a mix.
// Parameters as for the plain compressor.
struct CharacterNode : Node {
    enum { Fet = 2, Opto, Bus };
    int style;
    double threshold = 0, ratio = 1, knee = 0, fall = 0, rise = 0, slow_rise = 0, makeup = 0, cut = 0;
    double energy = 0, loudest = 0, fast = 0, slow = 0, memory = 0, before = 0, after = 0, averaging, direct[2]{};
    int step = 0;
    OnePole bass;
    Ring input;

    CharacterNode(double rate, int style) : Node(kCompressor, rate, kDynamicsDelay), style(style),
                                            averaging(decay_of(style == Opto ? 12 : 5, rate)) { input.resize(4 * kBlock); }
    void update(const double* p, Moment) override {
        threshold = p[0], ratio = p[1], makeup = p[5];
        knee = style == Fet ? p[2] * 0.5 : style == Opto ? p[2] + 8 : p[2];
        fall = decay_of(style == Opto ? std::max(8.0, p[3]) : style == Fet ? p[3] * 0.25 : p[3], rate, kStep);
        rise = decay_of(style == Opto ? std::min(60.0, p[4]) : p[4], rate, kStep);
        // The longer an optical cell was lit, the longer it glows.
        slow_rise = decay_of(style == Opto ? p[4] * (2 + 10 * memory / (memory + 6)) : p[4] * 6, rate, kStep);
        cut = p[6] > 20.5 ? OnePole::keep(p[6], rate) : 0;
    }
    void decide() {
        const double db = style == Fet ? to_db(loudest) : 10 * std::log10(std::max(energy, 1e-12)) + 3;
        const double goal = squeeze(db, threshold, ratio, knee);
        fast = follow(fast, goal, fall, rise), slow = follow(slow, goal, fall, slow_rise);
        memory += (-slow - memory) * 0.5 * kStep / rate;
        before = after, loudest = 0;
        after = style == Fet ? fast : style == Opto ? 0.5 * (fast + slow) : 0.65 * fast + 0.35 * slow;
        reduce(0, after, kStep);
    }
    double color(double x, int c) {
        if (style == Bus) return x - 0.02 * x * x * x;
        if (style == Fet) return x - (0.05 + 0.004 * std::min(12.0, -after)) * x * x * x;
        const double bent = x + 0.045 * x * x;  // a valve bends one half of the wave more, which also shifts its centre
        direct[c] += (bent - direct[c]) * 60 / rate;
        return bent - direct[c];
    }
    void run(float* x, int n, const float* key) override {
        const float* listen = key ? key : x;
        for (int i = 0; i < n; ++i) {
            double heard[2] = {listen[2 * i], listen[2 * i + 1]};
            if (cut > 0) for (int c = 0; c < 2; ++c) heard[c] -= bass.tick(cut, c, heard[c]);
            const double top = std::max(std::abs(heard[0]), std::abs(heard[1]));
            loudest = std::max(loudest, top), energy = top * top + (energy - top * top) * averaging;
            input.push(x + 2 * i);
            const float* past = input.back(kDynamicsDelay);
            const double gain = from_db(before + (after - before) * step / kStep), out = from_db(makeup);
            for (int c = 0; c < 2; ++c) x[2 * i + c] = static_cast<float>(color(std::clamp<double>(past[c] * gain, -1.6, 1.6), c) * out);
            if (++step == kStep) step = 0, decide();
        }
    }
};

// Four bands. Parameters: three crossovers, ratio, attack, release, then threshold and gain of each band.
struct MultibandNode : Node {
    Split middle, lower, upper;
    Biquad pass_low, pass_high;
    BiquadState align_low[2], align_high[2];
    double ratio = 1, threshold[4]{}, gain[4]{}, fall[4]{}, rise[4]{}, level[4]{}, before[4]{}, after[4]{}, loudest[4]{};
    int step = 0;
    explicit MultibandNode(double rate) : Node(kMultiband, rate) {}
    void update(const double* p, Moment) override {
        const double a = p[0], b = std::max(p[1], a * 1.2), c = std::max(p[2], b * 1.2);
        lower.tune(a, rate), middle.tune(b, rate), upper.tune(c, rate);
        pass_low = Biquad::design(Shape::Allpass, a, rate, std::sqrt(0.5)), pass_high = Biquad::design(Shape::Allpass, c, rate, std::sqrt(0.5));
        ratio = p[3];
        static constexpr double kPace[] = {2.2, 1.4, 1, 0.7};  // low notes need more time than one of their waves
        for (int band = 0; band < 4; ++band) {
            fall[band] = decay_of(p[4] * kPace[band], rate, kStep), rise[band] = decay_of(p[5] * kPace[band], rate, kStep);
            threshold[band] = p[6 + 2 * band], gain[band] = p[7 + 2 * band];
        }
    }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i) {
            double bands[4][2];
            for (int c = 0; c < 2; ++c) {
                double below, above;
                middle.tick(c, x[2 * i + c], below, above);
                lower.tick(c, align_low[0].tick(pass_high, c, below), bands[0][c], bands[1][c]);
                upper.tick(c, align_high[0].tick(pass_low, c, above), bands[2][c], bands[3][c]);
            }
            double sum[2]{};
            for (int b = 0; b < 4; ++b) {
                loudest[b] = std::max({loudest[b], std::abs(bands[b][0]), std::abs(bands[b][1])});
                const double g = from_db(before[b] + (after[b] - before[b]) * step / kStep);
                sum[0] += bands[b][0] * g, sum[1] += bands[b][1] * g;
            }
            x[2 * i] = static_cast<float>(sum[0]), x[2 * i + 1] = static_cast<float>(sum[1]);
            if (++step < kStep) continue;
            step = 0;
            for (int b = 0; b < 4; ++b) {
                level[b] = follow(level[b], squeeze(to_db(loudest[b]), threshold[b], ratio, 6), fall[b], rise[b]);
                before[b] = after[b], after[b] = level[b] + gain[b], loudest[b] = 0;
                reduce(b, level[b], kStep);
            }
        }
    }
};

// Turns the sharp part of a voice down while it hisses. Parameters: frequency, threshold, amount.
struct DeEsserNode : Node {
    Split split;
    double threshold = 0, range = 0, level = 0, before = 0, loudest = 0, fall, rise;
    int step = 0;
    explicit DeEsserNode(double rate) : Node(kDeEsser, rate), fall(decay_of(0.6, rate, kStep)), rise(decay_of(45, rate, kStep)) {}
    void update(const double* p, Moment) override { split.tune(p[0], rate), threshold = p[1], range = 24 * p[2]; }
    void run(float* x, int n, const float* key) override {
        for (int i = 0; i < n; ++i) {
            double below[2], above[2];
            for (int c = 0; c < 2; ++c) split.tick(c, x[2 * i + c], below[c], above[c]);
            loudest = std::max({loudest, std::abs(above[0]), std::abs(above[1])});
            const double g = from_db(before + (level - before) * step / kStep);
            for (int c = 0; c < 2; ++c) x[2 * i + c] = static_cast<float>(below[c] + above[c] * g);
            if (++step < kStep) continue;
            step = 0, before = level;
            level = follow(level, std::max(-range, squeeze(to_db(loudest), threshold, 6, 4)), fall, rise), loudest = 0;
            reduce(0, level, kStep);
        }
        (void)key;
    }
};

// Shapes the beginning and the ringing of a sound regardless of its level. Parameters: attack, sustain (-1 to 1), gain.
struct TransientNode : Node {
    double punch = 0, tail = 0, gain = 0, quick = 0, lazy = 0, brief = 0, lasting = 0, before = 0, after = 0, loudest = 0;
    int step = 0;
    explicit TransientNode(double rate) : Node(kTransient, rate) {}
    void update(const double* p, Moment) override { punch = p[0], tail = p[1], gain = p[2]; }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i) {
            loudest = std::max({loudest, loudness(x[2 * i]), loudness(x[2 * i + 1])});
            const double g = from_db(before + (after - before) * step / kStep);
            x[2 * i] = static_cast<float>(x[2 * i] * g), x[2 * i + 1] = static_cast<float>(x[2 * i + 1] * g);
            if (++step < kStep) continue;
            step = 0;
            const double now = std::max(loudest, 1e-5), fade = decay_of(70, rate, kStep);
            loudest = 0;
            quick = follow(quick, now, fade, decay_of(0.4, rate, kStep));
            lazy = follow(lazy, now, fade, decay_of(28, rate, kStep));
            brief = follow(brief, now, decay_of(35, rate, kStep), 0);
            lasting = follow(lasting, now, decay_of(480, rate, kStep), 0);
            const double starting = std::clamp(to_db(quick) - to_db(lazy), 0.0, 14.0);
            const double ringing = lasting < 2e-4 ? 0 : std::clamp(to_db(lasting) - to_db(brief), 0.0, 24.0);
            before = after, after = std::clamp(1.2 * punch * starting + 0.8 * tail * ringing, -30.0, 18.0) + gain;
        }
    }
};

// ---------------------------------------------------------------------------------- room
// A network of sixteen delays. Option 1 room, 2 hall, 3 plate, 4 chamber.
// Parameters: decay, pre-delay in ms, size, damping, low cut, high cut, motion, width.
struct ReverbNode : Node {
    static constexpr int kLines = 16, kDiffusers = 4, kTaps = 7;
    struct Style { double scale, spread, early, diffusion, bright, wobble; };
    static const Style& style_of(int option) {
        static constexpr Style kStyles[] = {{0.42, 1.0, 0.9, 0.62, 0.8, 0.5}, {1.25, 1.35, 0.35, 0.72, 0.75, 1.0},
                                            {0.62, 0.55, 0.0, 0.78, 1.25, 0.8}, {0.8, 1.0, 0.55, 0.7, 0.95, 0.7}};
        return kStyles[std::clamp(option, 1, 4) - 1];
    }
    const Style style;
    std::vector<float> lines, diffuser[2][kDiffusers];
    int64_t mask = 0, at = 0;
    Ring input;
    double base[kLines], length[kLines]{}, goal[kLines]{}, feedback[kLines]{}, keep[kLines]{}, store[kLines]{}, sway[kLines]{}, phase[kLines], speed[kLines];
    int hop[2][kDiffusers], place[2][kDiffusers]{};
    double tap[2][kTaps], tap_level[kTaps];
    double wait = 0, wait_goal = 0, depth = 0, width = 1, level = 1, low_keep = 0, high_keep = 0;
    OnePole low_a, low_b, high_a, high_b;

    ReverbNode(double rate, int option) : Node(kReverb, rate), style(style_of(option)) {
        static constexpr double kMs[] = {29.7, 31.3, 34.9, 37.1, 41.3, 43.9, 47.7, 50.9, 53.3, 57.1, 61.7, 64.9, 69.1, 73.3, 77.9, 81.1};
        static constexpr double kHopMs[] = {4.77, 3.59, 12.73, 9.31};
        int64_t size = 1024;
        while (size < rate * 0.001 * 81.1 * 1.25 * 1.6 * 1.35 + 256) size *= 2;
        mask = size - 1, lines.assign(static_cast<size_t>(size) * kLines, 0.f);
        const double middle = 54;
        for (int i = 0; i < kLines; ++i) {
            base[i] = (middle + (kMs[i] - middle) * std::min(1.0, style.spread)) * style.scale * rate / 1000;
            phase[i] = i * 0.618, speed[i] = (0.31 + 0.047 * i) / rate;
        }
        for (int c = 0; c < 2; ++c)
            for (int d = 0; d < kDiffusers; ++d) {
                hop[c][d] = std::max(8, static_cast<int>(kHopMs[d] * (c ? 1.07 : 1) * (0.5 + 0.5 * style.scale) * rate / 1000));
                diffuser[c][d].assign(static_cast<size_t>(hop[c][d]), 0.f);
            }
        static constexpr double kTapMs[2][kTaps] = {{7.1, 11.9, 17.3, 23.9, 31.1, 38.3, 47.9}, {8.3, 13.7, 19.9, 26.3, 33.7, 41.9, 51.1}};
        for (int t = 0; t < kTaps; ++t) {
            tap_level[t] = style.early * std::pow(0.78, t) * (t % 3 == 1 ? -0.5 : 0.5);
            for (int c = 0; c < 2; ++c) tap[c][t] = kTapMs[c][t] * (0.5 + 0.8 * style.scale) * rate / 1000;
        }
        input.resize(static_cast<int64_t>(rate * 0.38) + 2 * kQuantum);
    }
    void update(const double* p, Moment at_) override {
        const double size = 0.45 + 1.1 * p[2];
        wait_goal = p[1] * rate / 1000;
        if (at_.jumped) wait = wait_goal;
        double power = 0;
        const double dark = 15000 * style.bright * std::pow(0.055, p[3]);
        for (int i = 0; i < kLines; ++i) {
            goal[i] = std::min(base[i] * size, static_cast<double>(mask) - 80);
            if (length[i] == 0) length[i] = goal[i];
            feedback[i] = std::min(0.9995, std::pow(10, -3 * goal[i] / (rate * p[0])));
            keep[i] = OnePole::keep(dark, rate);
            power += feedback[i] * feedback[i] / kLines;
        }
        level = 0.8 * std::pow(1 - std::min(power, 0.999), 0.32);  // long rooms may be louder, but not without end
        low_keep = p[4] > 20.5 ? OnePole::keep(p[4], rate) : 0, high_keep = p[5] < 19900 ? OnePole::keep(p[5], rate) : 0;
        depth = p[6] * style.wobble * rate * 0.00034, width = p[7];
    }
    void run(float* x, int n, const float*) override {
        double reach[kLines], drift[kLines];  // the lengths move so slowly that a line from block to block is exact enough
        for (int k = 0; k < kLines; ++k) {
            const double from = length[k] + sway[k];
            length[k] += (goal[k] - length[k]) * (1 - std::pow(1 - 0.0002, n));
            sway[k] = depth > 0 ? depth * sine(phase[k] += speed[k] * n) : 0;
            reach[k] = from, drift[k] = (length[k] + sway[k] - from) / n;
        }
        for (int i = 0; i < n; ++i, ++at) {
            input.push(x + 2 * i);
            wait += (wait_goal - wait) * 0.0004;
            double in[2], out[2]{};
            for (int c = 0; c < 2; ++c) {
                in[c] = input.read(wait, c);
                if (style.early > 0) for (int t = 0; t < kTaps; ++t) out[c] += tap_level[t] * input.back(static_cast<int64_t>(wait + tap[c][t]))[t % 2 ? c : 1 - c];
                for (int d = 0; d < kDiffusers; ++d) {
                    float& slot = diffuser[c][d][static_cast<size_t>(place[c][d])];
                    const double old = slot, next = in[c] - style.diffusion * old;
                    slot = static_cast<float>(next), in[c] = old + style.diffusion * next;
                    if (++place[c][d] == hop[c][d]) place[c][d] = 0;
                }
            }
            double v[kLines];
            for (int k = 0; k < kLines; ++k) {
                reach[k] += drift[k];
                const auto whole_part = static_cast<int64_t>(reach[k]);
                const double f = reach[k] - static_cast<double>(whole_part);
                const float* line = &lines[static_cast<size_t>(k) * static_cast<size_t>(mask + 1)];
                const double a = line[(at - whole_part + 1) & mask], b = line[(at - whole_part) & mask];
                const double c = line[(at - whole_part - 1) & mask], d = line[(at - whole_part - 2) & mask];
                // A curve through four points keeps the treble that a straight line would lose on every turn.
                const double y = b + 0.5 * f * (c - a + f * (2 * a - 5 * b + 4 * c - d + f * (3 * (b - c) + d - a)));
                store[k] = y + (store[k] - y) * keep[k];
                v[k] = store[k] * feedback[k];
            }
            for (int k = 0; k < kLines; ++k) out[k & 1] += (k & 2 ? -1 : 1) * v[k];
            for (int span = 1; span < kLines; span *= 2)
                for (int k = 0; k < kLines; k += 2 * span)
                    for (int j = k; j < k + span; ++j) { const double a = v[j], b = v[j + span]; v[j] = a + b, v[j + span] = a - b; }
            for (int k = 0; k < kLines; ++k)
                lines[static_cast<size_t>(k) * static_cast<size_t>(mask + 1) + static_cast<size_t>(at & mask)] =
                    static_cast<float>(0.25 * v[k] + in[k & 1] * (k & 4 ? -0.5 : 0.5));
            for (int c = 0; c < 2; ++c) {
                if (low_keep > 0) out[c] -= low_a.tick(low_keep, c, out[c]), out[c] -= low_b.tick(low_keep, c, out[c]);
                if (high_keep > 0) out[c] = high_b.tick(high_keep, c, high_a.tick(high_keep, c, out[c]));
            }
            const double mid = 0.5 * (out[0] + out[1]), side = 0.5 * (out[0] - out[1]) * width;
            x[2 * i] = static_cast<float>((mid + side) * level), x[2 * i + 1] = static_cast<float>((mid - side) * level);
        }
        if (!std::isfinite(lines[static_cast<size_t>((at - 1) & mask)])) std::fill(lines.begin(), lines.end(), 0.f);
    }
};

// ---------------------------------------------------------------------------------- equalisers and amplifiers
inline double bend(double x, double drive, double bias) {  // a soft knee whose middle keeps its slope of one
    const double t = std::tanh(bias);
    return (std::tanh(drive * x + bias) - t) / (drive * (1 - t * t));
}

// Three broad bands and a touch of saturation. Option 1 British, 2 American, 3 Tube.
// Parameters: gain and frequency of low, mid and high, then drive.
struct VintageEqNode : Node {
    int style;
    Biquad filters[4];
    BiquadState states[4];
    Oversampler over{2};
    double drive = 0.2, direct[2]{};
    VintageEqNode(double rate, int style) : Node(kVintageEq, rate, Oversampler::delay(2)), style(style) {}
    void update(const double* p, Moment) override {
        const auto steep = [](double gain) { return 0.5 + std::abs(gain) * 0.09; };  // more gain, narrower band
        filters[3] = {};
        if (style == 2) {
            filters[0] = Biquad::design(Shape::Lowshelf, p[1], rate, 0.9, p[0]);
            filters[1] = Biquad::design(Shape::Peak, p[3], rate, steep(p[2]), p[2]);
            filters[2] = Biquad::design(Shape::Highshelf, p[5], rate, 0.9, p[4]);
        } else if (style == 3) {  // a boost takes something away above itself, and the treble is a wide hill
            filters[0] = Biquad::design(Shape::Lowshelf, p[1], rate, 0.6, p[0]);
            filters[3] = Biquad::design(Shape::Peak, p[1] * 2.6, rate, 0.8, -0.32 * std::abs(p[0]));
            filters[1] = Biquad::design(Shape::Peak, p[3], rate, 0.55, p[2]);
            filters[2] = Biquad::design(Shape::Peak, p[5], rate, 0.45, p[4]);
        } else {
            filters[0] = Biquad::design(Shape::Lowshelf, p[1], rate, 1.1, p[0]);
            filters[1] = Biquad::design(Shape::Peak, p[3], rate, 0.75, p[2]);
            filters[2] = Biquad::design(Shape::Highshelf, p[5], rate, 0.6, p[4]);
        }
        drive = 0.12 + 2.4 * p[6] * p[6];
    }
    void run(float* x, int n, const float*) override {
        for (int f = 0; f < 4; ++f) if (f < 3 || style == 3) states[f].run(filters[f], x, n);
        const double bias = style == 2 ? 0 : style == 3 ? 0.3 : 0.12;
        over.run(x, n, [&](double y, int) { return bend(y, drive, bias); });
        for (int i = 0; i < 2 * n; ++i) {
            double& still = direct[i & 1];
            still += (x[i] - still) * 25 / rate, x[i] = static_cast<float>(x[i] - still);
        }
    }
};

// Amplifier and loudspeaker for guitars. Option 1 clean, 2 crunch, 3 lead, 4 bass.
// Parameters: gain, bass, middle, treble, output level, 1 with loudspeaker. Supports optional Cabinet IR.
struct AmpNode : Node {
    int style;
    double first = 1, second = 1, level = 1, direct[2]{};
    bool speaker = true, use_ir = false;
    Biquad tight, voice, bass, middle, treble, box[5];
    BiquadState states[10];
    Oversampler over{4};
    std::unique_ptr<Convolver> cab;
    AmpNode(double rate, int style) : Node(kAmp, rate, Oversampler::delay(4)), style(std::clamp(style, 1, 4)) {
        const bool low = this->style == 4;
        static constexpr double kTight[] = {60, 110, 160, 30}, kVoice[] = {700, 900, 1100, 500}, kLift[] = {1, 4, 7, 2};
        tight = Biquad::design(Shape::Highpass, kTight[this->style - 1], rate, 0.6);
        voice = Biquad::design(Shape::Peak, kVoice[this->style - 1], rate, 0.6, kLift[this->style - 1]);
        box[0] = Biquad::design(Shape::Highpass, low ? 38 : 78, rate, 0.8);
        box[1] = Biquad::design(Shape::Peak, low ? 85 : 118, rate, 1.4, 3.5);
        box[2] = Biquad::design(Shape::Peak, low ? 650 : 420, rate, 0.8, -4);
        box[3] = Biquad::design(Shape::Peak, low ? 1700 : 2900, rate, 1.1, low ? 3 : 6);
        box[4] = Biquad::design(Shape::Lowpass, low ? 3400 : 4700, rate, 0.75);
    }
    bool discrete(int index) const override { return index == 5; }
    void enable_ir() {  // non-audio thread only
        if (!cab) cab = std::make_unique<Convolver>(rate);
    }
    void respond(const Ir* ir) override {
        if (!cab) { use_ir = false; return; }
        if (ir != cab->next) {
            cab->next = ir;
            use_ir = ir != nullptr;
            if (!use_ir) cab->reset();
        }
    }
    void update(const double* p, Moment) override {
        static constexpr double kFrom[] = {0, 10, 20, 0}, kRange[] = {24, 28, 34, 30};
        const double gain = kFrom[style - 1] + kRange[style - 1] * p[0];
        first = from_db(gain * 0.6), second = from_db(gain * 0.4);
        bass = Biquad::design(Shape::Lowshelf, style == 4 ? 80 : 130, rate, 0.7, p[1]);
        middle = Biquad::design(Shape::Peak, style == 4 ? 500 : 650, rate, 0.6, p[2]);
        treble = Biquad::design(Shape::Highshelf, 2300, rate, 0.7, p[3]);
        level = from_db(p[4] - 13 * (1 - std::exp(-std::pow(gain / 17, 1.5)))), speaker = p[5] > 0.5;
    }
    void run(float* x, int n, const float*) override {
        states[0].run(tight, x, n), states[1].run(voice, x, n);
        over.run(x, n, [&](double y, int) {
            const double stage = bend(y * first, 1, 0.22);
            return bend(stage * second, 0.8, -0.1);
        });
        states[2].run(bass, x, n), states[3].run(middle, x, n), states[4].run(treble, x, n);
        if (speaker) {
            if (use_ir && cab && cab->next) cab->run(x, n);
            else for (int b = 0; b < 5; ++b) states[5 + b].run(box[b], x, n);
        }
        for (int i = 0; i < 2 * n; ++i) {
            double& still = direct[i & 1];
            const double y = x[i] * level;
            still += (y - still) * 25 / rate, x[i] = static_cast<float>(std::tanh(y - still));
        }
    }
};

// ---------------------------------------------------------------------------------- rotating speaker
// A horn and a drum that turn in opposite directions in front of two microphones and take their time to change speed.
// Parameters: speed from slow to fast, drive, depth, balance from drum to horn, width.
struct RotaryNode : Node {
    double drive = 0, depth = 0, horn_level = 1, drum_level = 1, width = 1, horn = 0, drum = 0;
    double horn_hz = 0.8, drum_hz = 0.67, horn_goal = 0.8, drum_goal = 0.67;
    OnePole split, split2, shade;
    Ring air;
    explicit RotaryNode(double rate) : Node(kRotary, rate) { air.resize(static_cast<int64_t>(rate * 0.004) + 8); }
    void update(const double* p, Moment at) override {
        horn_goal = 0.8 * std::pow(6.8 / 0.8, p[0]), drum_goal = 0.67 * std::pow(5.7 / 0.67, p[0]);
        if (at.jumped) horn_hz = horn_goal, drum_hz = drum_goal;
        drive = 1 + 7 * p[1], depth = p[2], horn_level = std::min(1.0, 2 * p[3]), drum_level = std::min(1.0, 2 - 2 * p[3]), width = p[4];
    }
    void run(float* x, int n, const float*) override {
        const double cut = OnePole::keep(800, rate), dark = OnePole::keep(1900, rate);
        const double quick = 1 / (0.45 * rate), lazy = 1 / (1.8 * rate), makeup = std::pow(drive, -0.6);
        for (int i = 0; i < n; ++i) {
            const double in = 0.5 * (x[2 * i] + x[2 * i + 1]);
            const double y = drive > 1.001 ? makeup * (std::tanh(drive * in + 0.12) - 0.11942729853438588) : in;
            const double low = split2.tick(cut, 0, split.tick(cut, 0, y));
            const float part[2] = {static_cast<float>(y - low), static_cast<float>(low)};
            air.push(part);
            horn_hz += (horn_goal - horn_hz) * quick, drum_hz += (drum_goal - drum_hz) * lazy;
            horn += horn_hz / rate, drum -= drum_hz / rate;
            for (int c = 0; c < 2; ++c) {
                const double seat = 0.25 + (c ? 0.25 : -0.25) * width;
                const double near = sine(horn + seat), close = sine(drum + seat);  // 1 while it points at the microphone
                const double high = air.read(1 + rate * 0.00055 * depth * (1 - near), 0), deep = air.read(1 + rate * 0.0003 * depth * (1 - close), 1);
                const double away = 0.5 * depth * (1 - near), soft = shade.tick(dark, c, high);
                x[2 * i + c] = static_cast<float>((high + (soft - high) * 0.75 * away) * (1 - 0.6 * away) * horn_level
                                                  + deep * (1 - 0.18 * depth * (1 - close)) * drum_level);
            }
        }
        horn -= whole(horn), drum -= whole(drum);
    }
};

// ---------------------------------------------------------------------------------- delay and filter
// Two delays that can feed each other. Option 1 digital, 2 tape, 3 analog.
// Parameters: left and right time, feedback, 1 for ping-pong, low cut, high cut, motion, drive.
struct StereoDelayNode : Node {
    enum { Digital = 1, Tape, Analog };
    int style;
    Ring line;
    double to[2]{1, 1}, wait[2]{1, 1}, other[2]{1, 1}, fade = 0, feedback = 0, low = 0, high = 0, motion = 0, drive = 0, wow = 0, flutter = 0.3;
    bool crossing = false;
    OnePole cuts, tops, tops2;
    StereoDelayNode(double rate, int style) : Node(kStereoDelay, rate), style(style) { line.resize(static_cast<int64_t>(4.2 * rate) + 64); }
    bool discrete(int index) const override { return index < 2 || index == 3; }
    void update(const double* p, Moment at) override {
        const double most = 4.1 * rate;
        double next[2] = {std::clamp(p[0] * rate, 2.0, most), std::clamp(p[1] * rate, 2.0, most)};
        if (at.jumped) wait[0] = to[0] = next[0], wait[1] = to[1] = next[1], fade = 0;
        // Digital delays blend over to a new time. On tape and in a bucket chain the pitch bends until it is reached.
        if (style != Digital) to[0] = next[0], to[1] = next[1];
        else if (fade <= 0 && (next[0] != to[0] || next[1] != to[1]))
            for (int c = 0; c < 2; ++c) other[c] = to[c], wait[c] = to[c] = next[c], fade = 1;
        feedback = p[2], crossing = p[3] > 0.5;
        low = p[4] > 20.5 ? OnePole::keep(p[4], rate) : 0;
        const double top = style == Analog ? std::min(p[5], 3600.0) : style == Tape ? std::min(p[5], 9000.0) : p[5];
        high = top < 19900 ? OnePole::keep(top, rate) : 0;
        motion = p[6] * (style == Digital ? 0.5 : 1), drive = 0.25 + 3 * p[7] + (style == Digital ? 0 : 0.35);
    }
    void run(float* x, int n, const float*) override {
        for (int i = 0; i < n; ++i) {
            double sway = 0;
            if (motion > 0) {
                wow += 0.63 / rate, flutter += 5.7 / rate;
                sway = motion * rate * (0.0011 * sine(wow) + 0.00006 * sine(flutter));
            }
            double wet[2];
            for (int c = 0; c < 2; ++c) {
                if (style != Digital) wait[c] += (to[c] - wait[c]) * 0.00012;
                const double shift = c ? -sway : sway;
                double y = line.read(std::max(1.0, wait[c] - 1 + shift), c);
                if (fade > 0) y += (line.read(std::max(1.0, other[c] - 1 + shift), c) - y) * fade;
                if (low > 0) y -= cuts.tick(low, c, y);
                if (high > 0) y = tops2.tick(high, c, tops.tick(high, c, y));
                wet[c] = y;
            }
            if (fade > 0) fade -= 1 / (0.03 * rate);
            float in[2];
            const double centre = 0.5 * (x[2 * i] + x[2 * i + 1]);
            for (int c = 0; c < 2; ++c) {
                const double fresh_part = crossing ? (c ? 0 : centre) : x[2 * i + c];
                const double back = crossing ? wet[1 - c] * (c ? 1 : feedback) : wet[c] * feedback;
                in[c] = static_cast<float>(style == Digital && drive < 0.3 ? std::clamp(fresh_part + back, -4.0, 4.0) :
                                           bend(fresh_part + back, drive, 0));
                x[2 * i + c] = static_cast<float>(wet[c]);
            }
            line.push(in);
        }
    }
};

// A filter that follows the level of the sound and an oscillator. Option 1 low-pass, 2 band-pass, 3 high-pass.
// Parameters: frequency, emphasis, envelope depth, attack, release, LFO depth, LFO rate, drive.
struct AutoFilterNode : Node {
    int style;
    double frequency = 1000, damping = 1, sweep = 0, fall = 0, rise = 0, depth = 0, turning = 0, drive = 0, phase = 0, level = 0, loudest = 0;
    double g = 0.1, a[2][2]{}, b[2][2]{};
    int step = 0;
    AutoFilterNode(double rate, int style) : Node(kAutoFilter, rate), style(style) {}
    void update(const double* p, Moment at) override {
        frequency = p[0], damping = 2 - 1.9 * p[1], sweep = 6 * p[2];
        rise = decay_of(p[3], rate, kStep), fall = decay_of(p[4], rate, kStep);
        depth = 3 * p[5], turning = p[6] / rate, drive = p[7];
        if (at.jumped) phase = at.frame * turning;
    }
    double cell(int stage, int c, double x) {  // one state variable filter, stable for any cutoff
        const double k = stage ? std::max(damping, 1.0) : damping, h = 1 / (1 + g * (g + k));
        const double v3 = x - b[stage][c], v1 = h * (a[stage][c] + g * v3), v2 = b[stage][c] + g * v1;
        a[stage][c] = 2 * v1 - a[stage][c], b[stage][c] = 2 * v2 - b[stage][c];
        return style == 1 ? v2 : style == 2 ? k * v1 : x - k * v1 - v2;
    }
    void run(float* x, int n, const float* key) override {
        const float* listen = key ? key : x;
        for (int i = 0; i < n; ++i, phase += turning) {
            loudest = std::max({loudest, loudness(listen[2 * i]), loudness(listen[2 * i + 1])});
            if (step == 0) {
                level = follow(level, loudest, fall, rise), loudest = 0;
                const double octaves = sweep * std::sqrt(std::min(1.0, level)) + depth * sine(phase);
                g = std::tan(kPi * std::clamp(frequency * std::exp2(octaves), 20.0, std::min(20000.0, rate * 0.45)) / rate);
            }
            step = (step + 1) % kStep;
            for (int c = 0; c < 2; ++c) {
                double y = x[2 * i + c];
                if (drive > 0) y = bend(y, 0.2 + 4 * drive, 0);
                y = cell(0, c, y);
                x[2 * i + c] = static_cast<float>(style == 1 ? cell(1, c, y) : y);
            }
        }
    }
};

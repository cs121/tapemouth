// Loudness after ITU-R BS.1770 and the true peak between the samples.
#pragma once
#include "mixing.h"

namespace tapemouth {

// The highest point of the curve through the samples: seven places between any two of them.
struct TruePeak {
    static constexpr int taps = 32, delay = taps / 2;
    std::array<std::array<float, taps>, 7> between{};
    std::array<std::array<float, 2 * taps>, 2> past{};
    int at = 0, step = 1;
    // Above 80 kHz the samples lie close enough for a single place in the middle.
    void prepare(float rate) { step = rate > 80000 ? 4 : 1; reset(); }
    TruePeak() {
        for (int p = 0; p < 7; ++p) {
            float sum = 0;
            for (int i = 0; i < taps; ++i) {
                const float t = float(i) - float(taps / 2) + 1 - float(p + 1) / 8, x = tau / 2 * t, w = std::sqrt(std::max(0.f, std::cos(tau / 4 * t / (float(taps) / 2 + 0.25f))));
                sum += between[size_t(p)][size_t(i)] = (std::abs(t) < 1.e-6f ? 1.f : std::sin(x) / x) * w * w;
            }
            for (auto& v : between[size_t(p)]) v /= sum;
        }
    }
    void reset() { for (auto& p : past) p.fill(0); at = 0; }
    // Of the sample `delay` steps ago and the stretch behind it.
    std::array<float, 2> push(float l, float r) {
        std::array<float, 2> most;
        for (size_t c = 0; c < 2; ++c) {
            auto& p = past[c];
            p[size_t(at)] = p[size_t(at + taps)] = c ? r : l;
            const float* x = p.data() + at + 1;
            float top = std::abs(x[taps - 1 - delay]);
            for (int place = step > 1 ? 3 : 0; place < 7; place += step) {
                const auto& h = between[size_t(place)];
                float sum[4]{};
                for (int i = 0; i < taps; i += 4) for (int k = 0; k < 4; ++k) sum[k] += x[i + k] * h[size_t(i + k)];
                top = std::max(top, std::abs(sum[0] + sum[1] + sum[2] + sum[3]));
            }
            most[c] = top;
        }
        at = (at + 1) % taps;
        return most;
    }
};

struct Loudness {
    static constexpr int bins = 800;  // of 0.1 LU from -70 on
    Biquad shelf, cut;
    BiquadState states[2];
    int size = 4800, count = 0, blocks = 0;
    double sum = 0;
    std::array<double, 30> recent{};  // blocks of a tenth of a second
    std::array<std::atomic<uint32_t>, bins> seen{};
    std::atomic<float> momentary{-120}, shortTerm{-120}, peak{0};
    std::atomic<bool> restart{false};
    void prepare(float rate) {
        const auto filter = [&](double hz, double q, double vh, double vb) {
            const double k = std::tan(kPi * hz / rate), a0 = 1 + k / q + k * k;
            const bool top = vh > 0;
            Biquad f;
            f.b0 = top ? (vh + vb * k / q + k * k) / a0 : 1, f.b1 = top ? 2 * (k * k - vh) / a0 : -2, f.b2 = top ? (vh - vb * k / q + k * k) / a0 : 1;
            f.a1 = 2 * (k * k - 1) / a0, f.a2 = (1 - k / q + k * k) / a0;
            return f;
        };
        const double vh = std::pow(10, 3.999843853973347 / 20);
        shelf = filter(1681.974450955533, 0.7071752369554196, vh, std::pow(vh, 0.4996667741545416));
        cut = filter(38.13547087602444, 0.5003270373238773, 0, 0);
        size = int(rate / 10);
        reset();
    }
    void reset() {
        for (auto& s : states) s = {};
        count = blocks = 0, sum = 0;
        recent.fill(0);
        for (auto& s : seen) s.store(0, std::memory_order_relaxed);
        momentary.store(-120), shortTerm.store(-120), peak.store(0);
    }
    static float lufs(double power) { return -0.691f + 10 * float(std::log10(power + 1.e-12)); }
    void push(float l, float r) {
        const double a = states[1].tick(cut, 0, states[0].tick(shelf, 0, l)), b = states[1].tick(cut, 1, states[0].tick(shelf, 1, r));
        sum += a * a + b * b;
        if (++count < size) return;
        if (restart.exchange(false)) { blocks = 0; for (auto& s : seen) s.store(0, std::memory_order_relaxed); peak.store(0); }
        recent[size_t(blocks++ % 30)] = sum / size;
        count = 0, sum = 0;
        const auto mean = [&](int n) { double all = 0; for (int i = 1; i <= n; ++i) all += recent[size_t((blocks - i + 30) % 30)]; return all / n; };
        momentary.store(lufs(mean(std::min(blocks, 4))), std::memory_order_relaxed), shortTerm.store(lufs(mean(std::min(blocks, 30))), std::memory_order_relaxed);
        if (blocks < 4) return;
        const int bin = int((lufs(mean(4)) + 70) * 10);
        if (bin >= 0) seen[size_t(std::min(bin, bins - 1))].fetch_add(1, std::memory_order_relaxed);
    }
    float integrated() const {  // in the window
        double all = 0, n = 0;
        const auto gather = [&](int from) {
            all = n = 0;
            for (int i = std::max(0, from); i < bins; ++i) if (const double c = seen[size_t(i)].load(std::memory_order_relaxed); c > 0) all += c * std::pow(10, (double(i) / 10 - 69.95 + 0.691) / 10), n += c;
        };
        gather(0);
        if (n == 0) return -120;
        gather(int((lufs(all / n) - 10 + 70) * 10));
        return n > 0 ? lufs(all / n) : -120;
    }
};
} // namespace tapemouth

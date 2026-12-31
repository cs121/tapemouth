// Filters, curves and the partitioned convolution. Nothing here allocates once it is constructed.
#pragma once
#include "graph.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>

constexpr int kBlock = 32;  // parameters move once per block
constexpr double kPi = 3.14159265358979323846;
constexpr double kLogGain = 0.115129254649702284;  // ln(10) / 20

inline bool is(double setting, int value) { return static_cast<int>(setting) == value; }

inline double from_db(double db) { return db == 0 ? 1.0 : std::exp(db * kLogGain); }

inline double curve_at(const Curve& curve, double frame) {
    const auto end = curve.end();
    const auto next = std::upper_bound(curve.begin(), end, frame, [](double at, const Point& p) { return at < p.frame; });
    if (next == end) return (end - 1)->value;
    if (next == curve.begin()) return next->value;
    const auto prior = next - 1;
    return prior->value + (frame - prior->frame) * (next->value - prior->value) / (next->frame - prior->frame);
}

// Sine of a phase in cycles.
inline double whole(double x) {  // std::floor without its function call
    const auto i = static_cast<double>(static_cast<int64_t>(x));
    return i > x ? i - 1 : i;
}

inline double sine(double cycles) {
    static const auto table = [] {
        std::vector<double> t(4098);
        for (int i = 0; i < 4098; ++i) t[i] = std::sin(2 * kPi * i / 4096);
        return t;
    }();
    const double x = (cycles - whole(cycles)) * 4096;
    const int i = static_cast<int>(x);
    return table[i] + (x - i) * (table[i + 1] - table[i]);
}

enum class Shape { Lowpass, Highpass, Allpass, Peak, Lowshelf, Highshelf };

struct Biquad {
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;

    static Biquad design(Shape shape, double frequency, double rate, double q, double gain_db = 0) {
        const double angle = 2 * kPi * std::min(frequency, rate * 0.45) / rate;
        double c = std::cos(angle);
        double b0, b1, b2, a0, a1, a2;
        if (shape == Shape::Lowshelf || shape == Shape::Highshelf) {
            const double g = std::pow(10, gain_db / 40), alpha = std::sin(angle) / (2 * std::min(q, 2.0));
            const double root = 2 * std::sqrt(g) * alpha;
            const bool high = shape == Shape::Highshelf;
            if (high) c = -c;
            b0 = g * ((g + 1) - (g - 1) * c + root);
            b1 = 2 * g * ((g - 1) - (g + 1) * c);
            b2 = g * ((g + 1) - (g - 1) * c - root);
            a0 = (g + 1) + (g - 1) * c + root;
            a1 = -2 * ((g - 1) + (g + 1) * c);
            a2 = (g + 1) + (g - 1) * c - root;
            if (high) b1 = -b1, a1 = -a1;
        } else {
            const double alpha = std::sin(angle) / (2 * q);
            a0 = 1 + alpha, a1 = -2 * c, a2 = 1 - alpha;
            if (shape == Shape::Lowpass) b0 = (1 - c) / 2, b1 = 1 - c, b2 = b0;
            else if (shape == Shape::Highpass) b0 = (1 + c) / 2, b1 = -(1 + c), b2 = b0;
            else if (shape == Shape::Allpass) b0 = a2, b1 = a1, b2 = a0;
            else {
                const double g = std::pow(10, gain_db / 40);
                b0 = 1 + alpha * g, b1 = -2 * c, b2 = 1 - alpha * g;
                a0 = 1 + alpha / g, a2 = 1 - alpha / g;
            }
        }
        return {b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0};
    }
};

struct BiquadState {
    double z1[2]{}, z2[2]{};

    double tick(const Biquad& f, int channel, double x) {
        const double y = f.b0 * x + z1[channel];
        z1[channel] = f.b1 * x - f.a1 * y + z2[channel];
        z2[channel] = f.b2 * x - f.a2 * y;
        return y;
    }

    void run(const Biquad& f, float* data, int frames) {
        for (int i = 0; i < frames; ++i) {
            data[2 * i] = static_cast<float>(tick(f, 0, data[2 * i]));
            data[2 * i + 1] = static_cast<float>(tick(f, 1, data[2 * i + 1]));
        }
    }
};

// Stereo ring whose length is a power of two.
struct Ring {
    std::vector<float> data;
    int64_t mask = 0, head = 0;

    void resize(int64_t frames) {
        int64_t size = 64;
        while (size < frames) size *= 2;
        data.assign(2 * size, 0.f);
        mask = size - 1;
    }
    void push(const float* x) {
        float* p = &data[2 * (head++ & mask)];
        p[0] = x[0], p[1] = x[1];
    }
    // `delay` 0 is the frame pushed last.
    const float* back(int64_t delay) const { return &data[2 * ((head - 1 - delay) & mask)]; }
    double read(double delay, int channel) const {
        const auto whole = static_cast<int64_t>(delay);
        const double part = delay - static_cast<double>(whole);
        const double a = back(whole)[channel];
        return part == 0 ? a : a + part * (back(whole + 1)[channel] - a);
    }
    void copy(float* output, int frames, int64_t delay) const {  // the block pushed last, `delay` frames earlier
        for (int i = 0; i < frames; ++i) std::memcpy(output + 2 * i, back(delay + frames - 1 - i), 2 * sizeof(float));
    }
};

// Complex FFT on split arrays. Two real channels travel through it as one complex signal.
struct Fft {
    int size, bits = 0;
    std::vector<float> wr, wi;
    std::vector<int> swap;

    explicit Fft(int n) : size(n), wr(n), wi(n), swap(n) {
        while ((1 << bits) < n) ++bits;
        for (int half = 1; half < n; half *= 2)
            for (int k = 0; k < half; ++k) {
                wr[half + k] = static_cast<float>(std::cos(kPi * k / half));
                wi[half + k] = static_cast<float>(-std::sin(kPi * k / half));
            }
        for (int i = 0; i < n; ++i) {
            int r = 0;
            for (int b = 0; b < bits; ++b) r |= ((i >> b) & 1) << (bits - 1 - b);
            swap[i] = r;
        }
    }

    void run(float* re, float* im) const {
        for (int i = 0; i < size; ++i)
            if (swap[i] > i) std::swap(re[i], re[swap[i]]), std::swap(im[i], im[swap[i]]);
        for (int half = 1; half < size; half *= 2) {
            const float *cr = &wr[half], *ci = &wi[half];
            for (int start = 0; start < size; start += 2 * half) {
                float *ar = re + start, *ai = im + start, *br = ar + half, *bi = ai + half;
                for (int k = 0; k < half; ++k) {
                    const float tr = br[k] * cr[k] - bi[k] * ci[k], ti = br[k] * ci[k] + bi[k] * cr[k];
                    br[k] = ar[k] - tr, bi[k] = ai[k] - ti;
                    ar[k] += tr, ai[k] += ti;
                }
            }
        }
    }
};

constexpr int kSmall = 256, kLarge = 4096;
constexpr int kSmallParts = 2 * kLarge / kSmall - 1;  // the small partitions reach up to frame 2 * kLarge
constexpr int kStages = kLarge / kSmall;

inline const Fft& small_fft() { static const Fft fft(2 * kSmall); return fft; }
inline const Fft& large_fft() { static const Fft fft(2 * kLarge); return fft; }

// Half spectra of both channels, one after the other: left real, left imaginary, right real, right imaginary.
struct Spectra {
    int bins = 0, count = 0;
    std::vector<float> data;
    void resize(int block, int number) { bins = block + 1, count = number, data.assign(size_t(4) * bins * number, 0.f); }
    float* at(int index) { return &data[size_t(4) * bins * index]; }
    const float* at(int index) const { return &data[size_t(4) * bins * index]; }
};

inline void split(const Fft& fft, float* re, float* im, float* out) {  // `re` left, `im` right
    fft.run(re, im);
    const int bins = fft.size / 2 + 1;
    float *lr = out, *li = out + bins, *rr = out + 2 * bins, *ri = out + 3 * bins;
    for (int k = 0; k < bins; ++k) {
        const int m = (fft.size - k) & (fft.size - 1);
        lr[k] = 0.5f * (re[k] + re[m]), li[k] = 0.5f * (im[k] - im[m]);
        rr[k] = 0.5f * (im[k] + im[m]), ri[k] = 0.5f * (re[m] - re[k]);
    }
}

inline void merge(const Fft& fft, const float* in, float* re, float* im) {
    const int n = fft.size, bins = n / 2 + 1;
    const float *lr = in, *li = in + bins, *rr = in + 2 * bins, *ri = in + 3 * bins;
    // The conjugate spectrum turns the forward transform into the inverse one.
    for (int k = 0; k < bins; ++k) {
        re[k] = lr[k] - ri[k], im[k] = -(li[k] + rr[k]);
        if (k && k < n / 2) re[n - k] = lr[k] + ri[k], im[n - k] = -(rr[k] - li[k]);
    }
    fft.run(re, im);
    const float scale = 1.f / static_cast<float>(n);
    for (int i = 0; i < n; ++i) re[i] *= scale, im[i] *= -scale;
}

inline void multiply(const float* a, const float* b, float* sum, int bins) {
    for (int channel = 0; channel < 2; ++channel) {
        const float *ar = a + 2 * channel * bins, *ai = ar + bins, *br = b + 2 * channel * bins, *bi = br + bins;
        float *sr = sum + 2 * channel * bins, *si = sr + bins;
        for (int k = 0; k < bins; ++k) {
            sr[k] += ar[k] * br[k] - ai[k] * bi[k];
            si[k] += ar[k] * bi[k] + ai[k] * br[k];
        }
    }
}

struct Ir {
    std::vector<float> head;  // both channels, latest frame first
    Spectra small, large;

    Ir(const float* audio, int frames) : head(2 * kSmall) {
        for (int i = 0; i < std::min(frames, kSmall); ++i)
            for (int c = 0; c < 2; ++c) head[c * kSmall + kSmall - 1 - i] = audio[2 * i + c];
        fill(small_fft(), small, audio, frames, kSmall, kSmall, std::min(kSmallParts, (frames - 1) / kSmall));
        fill(large_fft(), large, audio, frames, 2 * kLarge, kLarge, std::max(0, (frames - kLarge - 1) / kLarge));
    }

    static void fill(const Fft& fft, Spectra& out, const float* audio, int frames, int offset, int block, int parts) {
        out.resize(block, std::max(0, parts));
        std::vector<float> re(fft.size), im(fft.size);
        for (int part = 0; part < out.count; ++part) {
            std::fill(re.begin(), re.end(), 0.f), std::fill(im.begin(), im.end(), 0.f);
            const int first = offset + part * block;
            for (int i = 0; i < block && first + i < frames; ++i)
                re[i] = audio[2 * (first + i)], im[i] = audio[2 * (first + i) + 1];
            split(fft, re.data(), im.data(), out.at(part));
        }
    }
};

// Convolution without latency: the first 256 frames directly, up to 8192 in short blocks and the rest in long
// ones, whose work is spread over the 16 short blocks before the result is due.
struct Convolver {
    static constexpr int kMaxLarge = 384000 * 4 / kLarge + 2;  // 8 s at 192 kHz
    Spectra small, large;
    std::vector<float> history[2], input[2], re, im, sum[2], out, tail, large_sum[2];
    const Ir *ir = nullptr, *old = nullptr, *next = nullptr, *large_ir = nullptr, *large_old = nullptr;
    int fill = 0, small_at = 0, large_at = 0, stage = 0;
    int valid_small = 0, valid_large = 0;

    explicit Convolver(double rate) {
        small.resize(kSmall, kSmallParts);
        large.resize(kLarge, std::min<int>(kMaxLarge, static_cast<int>(8.1 * rate / kLarge) + 2));
        for (auto& h : history) h.assign(2 * kSmall, 0.f);
        for (auto& i : input) i.assign(2 * kLarge, 0.f);
        re.resize(2 * kLarge), im.resize(2 * kLarge);
        for (auto& s : sum) s.resize(4 * (kSmall + 1));
        for (auto& s : large_sum) s.assign(4 * (kLarge + 1), 0.f);
        out.assign(2 * kSmall, 0.f), tail.assign(2 * kLarge, 0.f);
        small_fft(), large_fft();
    }

    // Several convolutions that begin at different places of their cycle do not all have their long block at once.
    // Only for a new one: the sound is the same, because nothing but silence came before.
    void stagger(int number) { fill = number % 2 * (kSmall / 2), stage = number * 5 % kStages; }

    // Drop old partitions without clearing megabytes of spectra in the callback.
    void reset() {
        fill = small_at = large_at = stage = valid_small = valid_large = 0;
        ir = old = large_ir = large_old = nullptr;
        for (auto* buffer : {&history[0], &history[1], &input[0], &input[1], &large_sum[0], &large_sum[1], &out, &tail})
            std::fill(buffer->begin(), buffer->end(), 0.f);
    }

    void run(float* data, int frames) {
        if (!ir) ir = large_ir = next;
        while (frames) {
            const int n = std::min(frames, kSmall - fill);
            const int large_base = stage * kSmall;
            for (int c = 0; c < 2; ++c) {
                float *h = history[c].data() + kSmall + fill, *x = input[c].data() + kLarge + large_base + fill;
                for (int i = 0; i < n; ++i) h[i] = x[i] = data[2 * i + c];
            }
            for (int i = 0; i < n; ++i) {
                const int at = fill + i;
                const float phase = static_cast<float>(at) / kSmall;
                for (int c = 0; c < 2; ++c) {
                    const float* x = history[c].data() + at + 1;
                    float y = direct(ir, c, x);
                    if (old) y = direct(old, c, x) * (1 - phase) + y * phase;
                    data[2 * i + c] = y + out[2 * at + c] + tail[2 * (large_base + at) + c];
                }
            }
            fill += n, data += 2 * n, frames -= n;
            if (fill == kSmall) finish_block();
        }
    }

private:
    static float direct(const Ir* ir, int channel, const float* x) {
        const float* h = ir->head.data() + channel * kSmall;
        float sums[8]{};
        for (int k = 0; k < kSmall; k += 8)
            for (int j = 0; j < 8; ++j) sums[j] += h[k + j] * x[k + j];
        float total = 0;
        for (float s : sums) total += s;
        return total;
    }

    void convolve(const Ir* response, float* total) {
        std::fill_n(total, 4 * (kSmall + 1), 0.f);
        for (int part = 0; part < std::min(valid_small, response->small.count); ++part)
            multiply(small.at((small_at - part + kSmallParts) % kSmallParts), response->small.at(part), total, kSmall + 1);
    }

    void finish_block() {
        fill = 0;
        const Ir* before = ir;
        old = next != ir ? ir : nullptr;
        ir = next;
        small_at = (small_at + 1) % kSmallParts;
        valid_small = std::min(valid_small + 1, kSmallParts);
        std::copy(history[0].begin(), history[0].end(), re.begin());
        std::copy(history[1].begin(), history[1].end(), im.begin());
        split(small_fft(), re.data(), im.data(), small.at(small_at));
        for (auto& h : history) std::copy_n(h.data() + kSmall, kSmall, h.data());
        convolve(ir, sum[0].data());
        merge(small_fft(), sum[0].data(), re.data(), im.data());
        for (int i = 0; i < kSmall; ++i) out[2 * i] = re[kSmall + i], out[2 * i + 1] = im[kSmall + i];
        if (old) {
            convolve(before, sum[1].data());
            merge(small_fft(), sum[1].data(), re.data(), im.data());
            for (int i = 0; i < kSmall; ++i) {
                const float phase = static_cast<float>(i) / kSmall;
                out[2 * i] = re[kSmall + i] * (1 - phase) + out[2 * i] * phase;
                out[2 * i + 1] = im[kSmall + i] * (1 - phase) + out[2 * i + 1] * phase;
            }
        }
        // Work of this short block for the long block that begins after the current one.
        accumulate(large_ir, large_sum[0].data());
        if (large_old) accumulate(large_old, large_sum[1].data());
        if (++stage == kStages) finish_large();
    }

    void accumulate(const Ir* response, float* total) {
        const int parts = std::min(response->large.count, valid_large);
        for (int part = parts * stage / kStages; part < parts * (stage + 1) / kStages; ++part)
            multiply(large.at((large_at - part + large.count) % large.count), response->large.at(part), total, kLarge + 1);
    }

    void finish_large() {
        stage = 0;
        merge(large_fft(), large_sum[0].data(), re.data(), im.data());
        for (int i = 0; i < kLarge; ++i) tail[2 * i] = re[kLarge + i], tail[2 * i + 1] = im[kLarge + i];
        if (large_old) {
            merge(large_fft(), large_sum[1].data(), re.data(), im.data());
            for (int i = 0; i < kLarge; ++i) {
                const float phase = std::min(1.f, static_cast<float>(i) / kSmall);
                tail[2 * i] = re[kLarge + i] * (1 - phase) + tail[2 * i] * phase;
                tail[2 * i + 1] = im[kLarge + i] * (1 - phase) + tail[2 * i + 1] * phase;
            }
        }
        large_at = (large_at + 1) % large.count;
        valid_large = std::min(valid_large + 1, large.count);
        std::copy(input[0].begin(), input[0].end(), re.begin());
        std::copy(input[1].begin(), input[1].end(), im.begin());
        split(large_fft(), re.data(), im.data(), large.at(large_at));
        for (auto& x : input) std::copy_n(x.data() + kLarge, kLarge, x.data());
        for (auto& s : large_sum) std::fill(s.begin(), s.end(), 0.f);
        large_old = ir != large_ir ? large_ir : nullptr;
        large_ir = ir;
    }
};

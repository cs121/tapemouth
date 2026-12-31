#pragma once
#include "instrument.h"
#include <complex>

namespace tapemouth {

// Complex FFT. Real and imaginary parts lie apart and the factors of every stage in a row: loops a compiler can widen.
struct Fft {
    int size = 0;
    std::vector<float> cosine, sine, re, im;
    std::vector<int> order;
    void prepare(int n) {
        size = n;
        re.assign(size_t(n), 0), im.assign(size_t(n), 0);
        cosine.clear(), sine.clear();
        for (int half = 1; half < n; half *= 2)
            for (int k = 0; k < half; ++k) cosine.push_back(std::cos(tau * float(k) / float(2 * half))), sine.push_back(-std::sin(tau * float(k) / float(2 * half)));
        order.assign(size_t(n), 0);
        for (int i = 1, j = 0; i < n; ++i) {
            int bit = n >> 1;
            for (; j & bit; bit >>= 1) j ^= bit;
            order[size_t(i)] = j ^= bit;
        }
    }
    void run(std::complex<float>* x, bool inverse) {
        const float way = inverse ? -1.f : 1.f;
        for (int i = 0; i < size; ++i) re[size_t(i)] = x[order[size_t(i)]].real(), im[size_t(i)] = x[order[size_t(i)]].imag() * way;
        const float *c = cosine.data(), *s = sine.data();
        for (int half = 1; half < size; c += half, s += half, half *= 2)
            for (int from = 0; from < size; from += 2 * half) {
                float *ar = re.data() + from, *ai = im.data() + from, *br = ar + half, *bi = ai + half;
                for (int k = 0; k < half; ++k) {
                    const float r = br[k] * c[k] - bi[k] * s[k], i = br[k] * s[k] + bi[k] * c[k];
                    br[k] = ar[k] - r, bi[k] = ai[k] - i;
                    ar[k] += r, ai[k] += i;
                }
            }
        for (int i = 0; i < size; ++i) x[i] = {re[size_t(i)], im[size_t(i)] * way};
    }
};

// Cuts the input into overlapping frames, hands over spectra of middle and sides and puts the result together again.
// One complex transform carries both signals: middle + i * sides. The delay is one frame.
struct Spectral {
    using Bin = std::complex<float>;
    int size = 0, hop = 0, at = 0, due = 0;
    Fft fft;
    std::vector<float> window;
    std::vector<Bin> past, keyed, sum, frame, keyFrame;

    void prepare(int frameSize) {
        size = frameSize, hop = size / 4;
        fft.prepare(size);
        window.resize(size_t(size));
        for (int i = 0; i < size; ++i) window[size_t(i)] = std::sqrt(0.5f - 0.5f * std::cos(tau * float(i) / float(size)));
        for (auto* v : {&past, &keyed, &sum, &frame, &keyFrame}) v->assign(size_t(size), {});
        reset();
    }
    void reset() {
        for (auto* v : {&past, &keyed, &sum}) std::fill(v->begin(), v->end(), Bin{});
        at = due = 0;
    }
    // `change(frame, keyFrame)` edits the packed spectrum in place.
    template<class F> Stereo push(Stereo x, Stereo key, bool hasKey, F&& change) {
        const auto i = size_t(at);
        const Bin y = sum[i];
        sum[i] = {};
        past[i] = {(x.left + x.right) / 2, (x.left - x.right) / 2};
        keyed[i] = {key.left * 0.70711f, key.right * 0.70711f};  // same scale as middle and sides
        at = at + 1 < size ? at + 1 : 0;
        if (++due >= hop) {
            due = 0;
            for (int k = 0; k < size; ++k) {
                const auto from = size_t((at + k) & (size - 1));
                frame[size_t(k)] = past[from] * window[size_t(k)];
                keyFrame[size_t(k)] = keyed[from] * window[size_t(k)];
            }
            fft.run(frame.data(), false);
            if (hasKey) fft.run(keyFrame.data(), false);
            change(frame.data(), hasKey ? keyFrame.data() : nullptr);
            fft.run(frame.data(), true);
            const float scale = 0.5f / float(size);
            for (int k = 0; k < size; ++k) sum[size_t((at + k) & (size - 1))] += frame[size_t(k)] * (window[size_t(k)] * scale);
        }
        return {y.real() + y.imag(), y.real() - y.imag()};
    }
    float power(const Bin* z, int k) const { return 0.5f * (std::norm(z[k]) + std::norm(z[(size - k) & (size - 1)])); }
    // Different gains for middle and sides of bin k and its mirror.
    void scale(Bin* z, int k, float middle, float sides) const {
        auto &a = z[k], &b = z[(size - k) & (size - 1)];
        const Bin m = 0.5f * (a + std::conj(b)), s = 0.5f * (a - std::conj(b));
        a = m * middle + s * sides;
        if (&a != &b) b = std::conj(m * middle - s * sides);
    }
};

// Loudness over pitch: narrow bands with equal distance to the ear, whatever the frame size.
struct Bands {
    static constexpr int count = 112;
    static constexpr float lowest = 40, highest = 20000;
    static float hertz(float band) { return lowest * std::pow(highest / lowest, band / float(count - 1)); }
    static float band(float hz) { return float(count - 1) * std::log(std::max(hz, 1.f) / lowest) / std::log(highest / lowest); }
    static constexpr float perOctave = float(count - 1) / 8.9658f;
    std::array<float, count + 1> edge{};  // in bins
    std::vector<float> place;             // of every bin on the scale of bands
    int bins = 0;
    void prepare(float rate, int size) {
        bins = size / 2;
        const float width = rate / float(size);
        for (int b = 0; b <= count; ++b) edge[size_t(b)] = std::min(hertz(float(b) - 0.5f) / width, float(bins));
        place.resize(size_t(bins) + 1);
        for (int k = 0; k <= bins; ++k) place[size_t(k)] = std::clamp(band(float(k) * width), 0.f, float(count - 1));
    }
    // Decibels per band. Full scale is about 0 dB.
    void measure(const Spectral& s, const Spectral::Bin* z, std::array<float, count>& db) const {
        const float unit = 16.f / (float(s.size) * float(s.size));
        for (int b = 0; b < count; ++b) {
            float low = edge[size_t(b)] + 0.5f, high = edge[size_t(b) + 1] + 0.5f;  // bin k reaches from k to k + 1 here
            if (high - low < 1.5f) { const float middle = (low + high) / 2; low = middle - 0.75f, high = middle + 0.75f; }
            low = std::clamp(low, 0.f, float(bins) + 1), high = std::clamp(high, low, float(bins) + 1);
            float sum = 0;
            for (int k = int(low); k <= std::min(int(high), bins); ++k) sum += s.power(z, k) * std::max(0.f, std::min(high, float(k) + 1) - std::max(low, float(k)));
            db[size_t(b)] = 10 * std::log10(sum * unit + 1.e-12f);
        }
    }
    float gain(const std::array<float, count>& g, int bin) const {
        const float x = place[size_t(bin)];
        const int b = std::min(int(x), count - 2);
        return g[size_t(b)] + (g[size_t(b) + 1] - g[size_t(b)]) * (x - float(b));
    }
};
} // namespace tapemouth

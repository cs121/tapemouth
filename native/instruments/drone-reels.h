// More sources for the drone. Loops tuned to 110 Hz. Whatever happens in them sits on the sixteenths of the loop,
// so that it falls on the grid of the cycle. Only roots and fifths, they fit every key.
#pragma once
#include "ensemble.h"
#include <future>

namespace tapemouth {
const juce::StringArray kReels{"Off", "Tape Loop", "Short Wave", "Old Piano", "Ballroom", "Valve Hum", "Pulse Grid", "Rumble", "Vapour", "Vowels", "Static"};

class Reel {
    static constexpr int size = 1 << 18, rate = 44100;
    std::array<std::vector<float>, 2> side{std::vector<float>(size), std::vector<float>(size)};
    Random random;

    static double turn(int i, int times, double phase = 0) { return std::sin(2 * std::numbers::pi * (double(times) * i / size + phase)); }
    template <class F> void each(F f) { for (int c = 0; c < 2; ++c) for (int i = 0; i < size; ++i) side[size_t(c)][size_t(i)] = f(side[size_t(c)][size_t(i)], i, c); }
    template <class F> void add(const std::vector<Band>& bands, F gain) {  // gain(place in the loop, channel)
        for (int c = 0; c < 2; ++c) {
            const auto part = ensemble("", bands, random.seed = random.seed * 31 + 7, 0.3f, 18);
            const float* p = part->data.getReadPointer(0);
            for (int i = 0; i < size; ++i) side[size_t(c)][size_t(i)] += p[i] * float(gain(double(i) / size, c));
        }
    }
    static std::vector<Band> series(float hz, float fall, float cents, float top = 9000, float level = 1) {
        std::vector<Band> b;
        for (int h = 1; float(h) * hz < top; ++h) b.push_back({float(h) * hz, level * std::pow(float(h), -fall), cents});
        return b;
    }
    // A tone that falls silent. It may run over the end and goes on at the start.
    void strike(double step, float hz, float level, float seconds, float bright, float place, float stretch = 0) {
        const int from = int(step * size / 16), length = std::min(size, int(4.6f * seconds * rate));
        for (int h = 1; h < 24; ++h) {
            const float f = hz * float(h) * std::sqrt(1 + stretch * float(h * h)), gain = level * std::pow(float(h), -2 + 1.6f * bright);
            if (f > 9000) break;
            const float fall = std::exp(-(0.6f + 0.4f * float(h)) / (seconds * rate));
            const float cosine = fall * std::cos(tau * f / rate), sine = fall * std::sin(tau * f / rate);
            const int heard = std::min(length, int(std::log(2.e-4f / std::max(2.1e-4f, gain)) / std::log(fall)));
            float a = gain, b = 0;  // turns and falls silent
            for (int i = 0; i < heard; ++i) {
                const float x = b * std::min(1.f, float(i) / 60), next = a * cosine - b * sine;
                b = a * sine + b * cosine, a = next;
                side[0][size_t((from + i) % size)] += x * (1 - std::max(0.f, place));
                side[1][size_t((from + i) % size)] += x * (1 + std::min(0.f, place));
            }
        }
    }
    void burst(double step, float level, float seconds, float hz, float width, float place) {  // of noise around a frequency
        const int from = int(step * size / 16), length = int(6 * seconds * rate);
        const float g = std::tan(std::numbers::pi_v<float> * hz / rate), k = width, a = 1 / (1 + g * (g + k));
        float p = 0, q = 0;
        for (int i = 0; i < length; ++i) {
            const float in = random.bipolar(), v3 = in - q, v1 = a * p + g * a * v3, v2 = q + g * a * p + g * g * a * v3;
            p = 2 * v1 - p, q = 2 * v2 - q;
            const float x = level * k * v1 * std::exp(-float(i) / (seconds * rate)) * std::min(1.f, float(i) / 40);
            side[0][size_t((from + i) % size)] += x * (1 - std::max(0.f, place));
            side[1][size_t((from + i) % size)] += x * (1 + std::min(0.f, place));
        }
    }
    void dim(float hz, bool high = false) {  // runs round twice, so that the end meets the start
        const float a = 1 - std::exp(-tau * hz / rate);
        for (auto& x : side) {
            float s = 0, t = 0;
            for (int i = 0; i < 2 * size; ++i) {
                s += a * (x[size_t(i % size)] - s), t += a * (s - t);
                if (i >= size) x[size_t(i - size)] = high ? x[size_t(i - size)] - s : t;
            }
        }
    }
    void waver(float depth, int slow, int fast) {  // a tape that does not run evenly, depth in samples
        for (int c = 0; c < 2; ++c) {
            const auto old = side[size_t(c)];
            for (int i = 0; i < size; ++i) {
                const double at = i + size + depth * (turn(i, slow) + 0.35 * turn(i, slow * 2 + 1, 0.3) + 0.04 * turn(i, fast));
                const int whole = int(at);
                const float t = float(at - whole), a = old[size_t(whole % size)], b = old[size_t((whole + 1) % size)];
                side[size_t(c)][size_t(i)] = a + t * (b - a);
            }
        }
    }
    void dust(int count, float level) {
        for (int n = 0; n < count; ++n) burst(16 * double(random.unit()), level * (0.3f + 0.7f * random.unit()), 0.0006f + 0.001f * random.unit(), 1500 + 3500 * random.unit(), 1, random.bipolar() * 0.5f);
    }

public:
    SamplePtr make(int kind) {
        random.seed = uint32_t(977 * kind);
        const auto steady = [](double, int) { return 1.; };
        const auto wave = [](double x, int times, double phase = 0) { return 0.5 + 0.5 * std::sin(2 * std::numbers::pi * (times * x + phase)); };
        switch (kind) {
        case 1:  // a loop of tape, worn and swaying
            add(series(110, 1.2f, 9, 5000), steady);
            add(series(165, 1.3f, 9, 4000), [&](double x, int) { return 0.5 * wave(x, 2); });
            add(series(220, 1.1f, 12, 5000), [&](double x, int c) { return 0.6 * wave(x, 3, 0.2 * c); });
            waver(260, 2, 37);
            each([&](float x, int i, int) { return std::tanh(1.6f * x) * float(1 - 0.75 * std::pow(0.5 + 0.5 * turn(i, 5, 0.1), 14)); });
            dim(2600);
            break;
        case 2: {  // stations between the stations
            add({{1300, 1, 700}, {700, 0.7f, 500}, {2300, 0.4f, 600}}, [&](double x, int) { return 0.22 + 0.5 * std::pow(wave(x, 11) * wave(x, 29, 0.3), 2.); });  // somebody speaks
            double phase = 0, other = 0;
            for (int i = 0; i < size; ++i) {
                const double place = double(i) / size, slide = std::pow(wave(place, 2), 6.);
                phase += std::round(880. * size / rate) / size;
                other += (std::round(880. * size / rate) + 0) / size;
                const double whistle = 0.09 * std::sin(2 * std::numbers::pi * (phase + 90 * slide)), beat = 0.05 * std::sin(2 * std::numbers::pi * other + 3 * turn(i, 3));
                side[0][size_t(i)] += float(whistle + beat), side[1][size_t(i)] += float(whistle - beat);
            }
            for (double s : {0., 1., 1.5, 2., 5., 6., 6.5, 10., 10.5, 11., 12.}) for (int k = 0; k < 6; ++k) strike(s + 0.05 * k, 880, 0.05f, 0.02f, 0, 0.3f);
            dust(90, 0.5f);
            dim(230, true), dim(3400);
            each([&](float x, int i, int c) { return x * float(0.45 + 0.55 * (0.5 + 0.5 * turn(i, 3, 0.15 * c))); });
            break;
        }
        case 3: {  // an upright that nobody tunes any more
            struct Note { double step; float hz, level; };
            constexpr Note notes[] = {{0., 110.f, 1.f}, {2., 220.f, 0.6f}, {3., 330.f, 0.5f}, {5., 440.f, 0.45f}, {6., 165.f, 0.7f}, {8., 110.f, 0.8f}, {10., 330.f, 0.5f}, {11., 660.f, 0.3f}, {13., 220.f, 0.6f}, {14., 440.f, 0.4f}};
            for (const auto& [step, hz, level] : notes)
                for (int string = -1; string <= 1; ++string) strike(step, hz * std::exp2(float(string) * 4.f / 1200), 0.2f * level, 0.9f, 0.35f, 0.4f * float(string), 0.0004f);
            for (int k = 0; k < 10; ++k) burst(16 * double(random.unit()), 0.12f, 0.02f, 300, 0.8f, 0);
            waver(60, 3, 41);
            dim(3000);
            dust(30, 0.12f);
            break;
        }
        case 4: {  // dancing, long ago and far away
            for (const float hz : {110.f, 220.f, 330.f, 440.f, 660.f}) {
                const float at = random.unit();
                add(series(hz, 1.1f, 14, 6000), [&](double x, int) { return (hz < 200 ? 0.5 : 0.7) * (0.35 + 0.65 * wave(x, hz < 300 ? 4 : 2, double(at))); });
            }
            dim(260, true), dim(2300);
            waver(110, 1, 5);
            each([](float x, int, int) { return std::tanh(1.5f * x); });
            dust(420, 0.22f);
            add({{3000, 1, 900}}, [](double, int) { return 0.05; });
            break;
        }
        case 5:  // transformers and valves
            for (int h = 1; h < 40; ++h) {
                const double level = (h % 2 ? 1. : 0.35) * std::pow(double(h), -1.15), at = double(random.unit());
                const int turns = int(std::lround(55. * h * size / rate)), beat = 1 + h % 5;
                const double step = 2 * std::numbers::pi * turns / size, cosine = std::cos(step), sine = std::sin(step);
                for (int c = 0; c < 2; ++c) {
                    double a = std::cos(2 * std::numbers::pi * at), b = std::sin(2 * std::numbers::pi * at), swell = 0;
                    for (int i = 0; i < size; ++i) {
                        if (i % 64 == 0) swell = 0.3 * level * (0.65 + 0.35 * turn(i, beat, at + 0.1 * c));
                        side[size_t(c)][size_t(i)] += float(swell * b);
                        const double next = a * cosine - b * sine;
                        b = a * sine + b * cosine, a = next;
                    }
                }
            }
            dust(60, 0.1f);
            break;
        case 6: {  // sixteen steps
            constexpr float notes[] = {1, 1, 2, 1, 1, 3, 1, 2, 1, 1, 2, 1.5f, 1, 4, 1, 2}, lights[] = {1, 0.35f, 0.6f, 0.3f, 0.8f, 0.5f, 0.25f, 0.7f, 0.95f, 0.3f, 0.55f, 0.65f, 0.4f, 0.75f, 0.3f, 0.6f};
            for (int s = 0; s < 16; ++s) {
                strike(s, 110 * notes[s], 0.32f, 0.07f + 0.05f * lights[s], 0.45f + 0.5f * lights[s], s % 3 == 0 ? 0 : s % 2 ? 0.4f : -0.4f);
                burst(s, 0.12f * lights[s], 0.012f, 6000, 0.7f, s % 2 ? -0.3f : 0.3f);
            }
            break;
        }
        case 7:  // what is left of a bass drum in a large hall
            for (int s = 0; s < 16; s += 4) strike(s, 55, 0.8f, 0.24f, 0.1f, 0);
            add({{55, 1, 60}, {110, 0.5f, 90}, {82, 0.4f, 120}, {200, 0.16f, 500}}, [](double x, int) { const double t = x * 4 - std::floor(x * 4); return 1.1 * std::min(1., t * 5) * std::exp(-1.6 * t); });
            each([](float x, int, int) { return std::tanh(2 * x); });
            for (int s = 2; s < 16; s += 4) burst(s, 0.1f, 0.05f, 7000, 0.8f, s % 8 == 2 ? 0.4f : -0.4f);
            break;
        case 8:  // light that wanders
            add(series(110, 1.5f, 24, 2000), steady);
            add(series(440, 0.6f, 30, 6000), [&](double x, int c) { return 0.55 * wave(x, 1, 0.12 * c); });
            add(series(660, 0.5f, 34, 9000), [&](double x, int c) { return 0.4 * wave(x, 2, 0.4 + 0.12 * c); });
            add({{6500, 1, 900}, {9500, 0.6f, 600}}, [&](double x, int) { return 0.12 * wave(x, 3, 0.7); });
            break;
        case 9: {  // ah, oh, ee, oo
            constexpr float places[4][3] = {{700, 1150, 2600}, {450, 800, 2500}, {290, 2250, 3000}, {320, 700, 2300}};
            for (int v = 0; v < 4; ++v) {
                std::vector<Band> b;
                for (int h = 1; h < 40; ++h) {
                    const float f = 110.f * float(h);
                    b.push_back({f, 0.12f / float(h) + 0.9f * peakAt(f, places[v][0], 130) + 0.5f * peakAt(f, places[v][1], 170) + 0.22f * peakAt(f, places[v][2], 320), 14});
                }
                add(b, [&](double x, int) { const double d = std::abs(std::remainder(x * 4 - v, 4.)); return std::clamp(3 - 5 * d, 0., 1.); });
            }
            break;
        }
        default:  // digital dust that rings on the notes
            for (int n = 0; n < 150; ++n) {
                constexpr float notes[] = {220, 330, 440, 660, 880, 1320, 1760, 2640};
                strike(std::floor(64 * double(random.unit())) / 4, notes[size_t(random.unit() * 8) & 7], 0.12f + 0.1f * random.unit(), 0.008f + 0.05f * random.unit() * random.unit(), 0.2f, random.bipolar());
            }
            dust(160, 0.45f);
            add({{110, 1, 8}, {220, 0.3f, 8}}, [](double, int) { return 0.12; });
        }
        auto s = std::make_shared<Sample>();
        s->name = kReels[kind];
        s->rate = rate;
        s->data.setSize(2, size);
        for (int c = 0; c < 2; ++c) s->data.copyFrom(c, 0, side[size_t(c)].data(), size);
        // Equally loud, as far as single strikes allow it. Their tips are rounded.
        const float peak = std::max(0.01f, s->data.getMagnitude(0, size)), mean = std::max(1.e-3f, 0.5f * (s->data.getRMSLevel(0, 0, size) + s->data.getRMSLevel(1, 0, size)));
        const float gain = std::clamp(0.24f / mean, 0.6f / peak, 3.2f / peak);
        for (int c = 0; c < 2; ++c) {
            auto* p = s->data.getWritePointer(c);
            for (int i = 0; i < size; ++i) p[i] = 0.85f * std::tanh(gain * p[i] / 0.85f);
        }
        return s;
    }
};

inline const std::array<SamplePtr, 10>& droneReels() {
    static const auto all = [] {
        std::array<std::future<SamplePtr>, 10> work;
        for (int k = 0; k < 10; ++k) work[size_t(k)] = std::async(std::launch::async, [k] { return Reel().make(k + 1); });
        std::array<SamplePtr, 10> made;
        for (size_t k = 0; k < made.size(); ++k) made[k] = work[k].get();
        return made;
    }();
    return all;
}
} // namespace tapemouth

#pragma once
#include "instrument.h"

namespace tapemouth {

const juce::StringArray kKeys{"C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"};
const juce::StringArray kScales{"Chromatic", "Major", "Minor", "Harm. minor", "Dorian", "Mixolydian", "Major penta", "Minor penta", "Blues"};

// Notes of a key. Steps count its notes upwards, so that chords and second voices stay inside.
struct Scale {
    std::array<int, 12> step{};
    int count = 12, root = 0;
    static Scale of(int root, int kind) {
        static constexpr int notes[][12] = {{0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11}, {0, 2, 4, 5, 7, 9, 11}, {0, 2, 3, 5, 7, 8, 10}, {0, 2, 3, 5, 7, 8, 11},
                                            {0, 2, 3, 5, 7, 9, 10}, {0, 2, 4, 5, 7, 9, 10}, {0, 2, 4, 7, 9}, {0, 3, 5, 7, 10}, {0, 3, 5, 6, 7, 10}};
        static constexpr int counts[] = {12, 7, 7, 7, 7, 7, 5, 5, 6};
        Scale s;
        s.root = root, s.count = counts[kind];
        std::copy_n(notes[kind], s.count, s.step.begin());
        return s;
    }
    int note(int index) const {  // 0 is the root in octave 0
        const int octave = int(std::floor(float(index) / float(count)));
        return root + 12 * octave + step[size_t(index - octave * count)];
    }
    int nearest(float midi) const {  // index of the closest note
        const int octave = int(std::floor((midi - float(root)) / 12)) * count;
        int best = octave;
        for (int i = octave - 1; i <= octave + count; ++i) if (std::abs(float(note(i)) - midi) < std::abs(float(note(best)) - midi)) best = i;
        return best;
    }
    bool holds(int midi) const { return note(nearest(float(midi))) == midi; }
};

// Pitch of a single voice from about 65 to 1000 Hz: normalised difference of the signal and itself one period earlier.
class PitchFinder {
    static constexpr int kWindow = 400, kLongest = 190;
    std::array<float, 2048> past{};
    std::array<float, kLongest + 2> alike{};
    int at = 0, divide = 4, phase = 0, due = 0, every = 60;
    float slowRate = 12000, a = 0, state[4]{};
public:
    float hertz = 0, clarity = 0, level = 0;  // of the last measurement
    void prepare(float rate, int deeper = 1) {  // 2 listens one octave lower, 32 to 500 Hz, and needs twice as long
        divide = std::max(1, int(rate / 11800)) * deeper;
        slowRate = rate / float(divide);
        a = 1 - std::exp(-tau * std::min(2600.f, 0.2f * slowRate) / rate);
        every = std::max(1, int(0.005f * slowRate));
        reset();
    }
    void reset() { past.fill(0); at = phase = due = 0; hertz = clarity = level = 0; for (auto& s : state) s = 0; }
    // True when there is a new measurement, every five milliseconds.
    bool push(float x) {
        for (auto& s : state) x = s += a * (x - s);
        if (++phase < divide) return false;
        phase = 0;
        past[size_t(at)] = x;
        at = (at + 1) & 2047;
        if (++due < every) return false;
        due = 0;
        measure();
        return true;
    }
private:
    void measure() {
        std::array<float, kWindow + kLongest + 2> x;
        float mean = 0;
        for (size_t i = 0; i < x.size(); ++i) mean += x[i] = past[size_t(at - int(x.size()) + int(i)) & 2047];
        mean /= float(x.size());
        for (auto& v : x) v -= mean;
        constexpr int offset = kLongest + 2;
        float now = 0, then = 0;
        for (int i = 0; i < kWindow; ++i) now += x[size_t(offset + i)] * x[size_t(offset + i)];
        then = now;
        level = std::sqrt(now / kWindow);
        if (level < 0.0008f) { clarity = 0; return; }
        for (int lag = 1; lag <= kLongest + 1; ++lag) {
            const float in = x[size_t(offset - lag)], gone = x[size_t(offset - lag + kWindow)];
            then += in * in - gone * gone;
            const float *p = x.data() + offset, *q = p - lag;
            float sum[4]{};
            for (int i = 0; i < kWindow; i += 4) for (int k = 0; k < 4; ++k) sum[k] += p[i + k] * q[i + k];
            alike[size_t(lag)] = 2 * (sum[0] + sum[1] + sum[2] + sum[3]) / (now + then + 1.e-9f);
        }
        // The first peak that is nearly as good as the best one. Later ones are whole multiples of the period.
        const int shortest = int(slowRate / 1050);
        int lag = 1;
        while (lag < kLongest && alike[size_t(lag)] > 0) ++lag;  // leave the top at zero
        float best = 0;
        for (int i = std::max(lag, shortest); i <= kLongest; ++i) best = std::max(best, alike[size_t(i)]);
        int found = 0;
        for (int i = std::max({lag, shortest, 2}); i <= kLongest && !found; ++i)
            if (alike[size_t(i)] > 0.9f * best && alike[size_t(i)] >= alike[size_t(i - 1)] && alike[size_t(i)] >= alike[size_t(i + 1)]) found = i;
        if (!found || best < 0.3f) { clarity = 0; return; }
        const float l = alike[size_t(found - 1)], m = alike[size_t(found)], r = alike[size_t(found + 1)], bend = l - 2 * m + r;
        hertz = slowRate / (float(found) + (bend < 0 ? std::clamp(0.5f * (l - r) / bend, -0.5f, 0.5f) : 0.f));
        clarity = m;
    }
};
inline float midiOf(float hertz) { return 69 + 12 * std::log2(hertz / 440); }
inline float hertzOf(float midi) { return 440 * std::exp2((midi - 69) / 12); }
} // namespace tapemouth

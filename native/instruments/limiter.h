// Looks ahead and turns the level down in time, so that nothing passes the limit, not even between the samples.
#pragma once
#include "loudness.h"

namespace tapemouth {
struct PeakStop {
    struct Times {
        float slowest, quick, settle;
        int patience;
        Times(float release, float rate)  // in ms
            : slowest(1 - std::exp(-1 / (0.001f * release * rate))), quick(1 - std::exp(-1 / (std::clamp(0.0002f * release, 0.012f, 0.06f) * rate))),
              settle(1 - std::exp(-1 / (0.08f * rate))), patience(int(std::min(0.012f, 0.0001f * release) * rate)) {}
    };
    TruePeak finder;
    int wide = 64;                             // look-ahead in samples
    std::vector<Stereo> line;                  // the sound, waiting for its gain
    struct Side {
        std::vector<float> need, least;        // over the look-ahead
        std::vector<int64_t> queue;
        int64_t first = 0, last = 0;
        double sum = 0;
        float fast = 1, slow = 1;
        int rest = 0;                          // before the gain may come back: a low note must not wobble it
    } sides[2];
    int64_t count = 0;
    float gain[2]{1, 1};                       // of the sample that came out last

    int latency() const { return TruePeak::delay + wide - 1; }
    void prepare(float rate) {
        wide = std::max(16, int(0.0015f * rate));
        size_t n = 64;
        while (int(n) < 2 * wide + 64) n *= 2;
        line.assign(n, {});
        for (auto& s : sides) s.need.assign(n, 1), s.least.assign(n, 1), s.queue.assign(n, 0);
        finder.prepare(rate);
    }
    void reset() {
        finder.reset();
        std::fill(line.begin(), line.end(), Stereo{});
        for (auto& s : sides) {
            std::fill(s.need.begin(), s.need.end(), 1.f), std::fill(s.least.begin(), s.least.end(), 1.f);
            s.first = s.last = 0, s.sum = wide, s.fast = s.slow = 1, s.rest = 0;
        }
        count = 0, gain[0] = gain[1] = 1;
    }
    Stereo push(Stereo in, float limit, float link, const Times& t) {
        const int64_t m = int64_t(line.size()) - 1;
        const auto peaks = finder.push(in.left, in.right);
        const float both = std::max(peaks[0], peaks[1]);
        line[size_t(count & m)] = in;
        for (int k = 0; k < 2; ++k) {
            auto& s = sides[k];
            const float heard = peaks[size_t(k)] + link * (both - peaks[size_t(k)]);
            const float wanted = std::min(1.f, limit / std::max(heard, 1.e-9f));
            // A long passage pulls the slow value down, single peaks hardly. The gain returns to it at once and from there slowly.
            s.slow += ((s.fast < s.slow ? t.settle : t.slowest)) * (s.fast - s.slow);
            const float home = std::min(1.f, std::max(s.slow, s.fast));
            if (wanted <= s.fast) s.rest = t.patience;
            if (s.rest > 0) --s.rest, s.fast = std::min(s.fast, wanted);
            else s.fast += t.quick * (std::min(wanted, home) - s.fast) + t.slowest * std::max(0.f, wanted - home);
            s.fast = std::min(s.fast, wanted);
            s.need[size_t(count & m)] = s.fast;
            while (s.last > s.first && s.need[size_t(s.queue[size_t((s.last - 1) & m)] & m)] >= s.fast) --s.last;
            s.queue[size_t(s.last++ & m)] = count;
            while (s.queue[size_t(s.first & m)] <= count - wide) ++s.first;
            const float least = s.need[size_t(s.queue[size_t(s.first & m)] & m)];
            s.sum += double(least) - double(s.least[size_t((count - wide) & m)]);
            s.least[size_t(count & m)] = least;
            if ((count & 4095) == 0) { s.sum = 0; for (int j = 0; j < wide; ++j) s.sum += s.least[size_t((count - j) & m)]; }  // forget rounding errors
            gain[k] = float(s.sum / wide);
        }
        const auto& y = line[size_t((count - TruePeak::delay - wide + 1) & m)];
        ++count;
        return {std::clamp(y.left * gain[0], -limit, limit), std::clamp(y.right * gain[1], -limit, limit)};
    }
};
} // namespace tapemouth

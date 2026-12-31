// Loops without a seam that sound like many players at once: every partial is a narrow band of noise.
#pragma once
#include "instrument.h"
#include "../dsp.h"
#include <map>
#include <mutex>

namespace tapemouth {
struct Band { float hz, level, cents; };  // cents: how far the players stray

inline SamplePtr ensemble(const juce::String& name, const std::vector<Band>& bands, uint32_t seed, float loudness = 0.36f, int bits = 17) {
    static std::mutex lock;
    static std::map<int, std::unique_ptr<Fft>> plans;
    const int size = 1 << bits;
    const Fft* plan;
    {
        const std::scoped_lock guard(lock);
        auto& entry = plans[bits];
        if (!entry) entry = std::make_unique<Fft>(size);
        plan = entry.get();
    }
    auto s = std::make_shared<Sample>();
    s->name = name;
    s->rate = 44100;
    std::vector<float> re(size_t(size), 0.f), im(size_t(size), 0.f);
    Random random{seed};
    const float bin = 44100.f / float(size);
    for (const auto& b : bands) {
        const float centre = b.hz / bin, wide = std::max(0.25f, centre * (std::exp2(b.cents / 1200) - 1));
        const int from = std::max(1, int(centre - 3.5f * wide)), to = std::min(size / 2 - 1, int(centre + 3.5f * wide) + 1);
        float energy = 0;
        const auto weight = [&](int k) { const float d = (float(k) - centre) / wide; return std::exp(-0.5f * d * d); };
        for (int k = from; k <= to; ++k) energy += weight(k) * weight(k);
        if (energy <= 0) continue;
        for (int k = from; k <= to; ++k) {
            const float level = b.level * weight(k) / std::sqrt(energy), phase = tau * random.unit();
            re[size_t(k)] += level * std::cos(phase), im[size_t(k)] += level * std::sin(phase);
        }
    }
    plan->run(re.data(), im.data());
    double sum = 0;
    for (const float x : re) sum += double(x) * x;
    const float gain = loudness / float(std::sqrt(sum / size + 1.e-20));
    s->data.setSize(1, size);
    for (int i = 0; i < size; ++i) s->data.setSample(0, i, gain * re[size_t(i)]);
    return s;
}
inline float peakAt(float hz, float place, float width) { const float d = (hz - place) / width; return std::exp(-d * d); }
} // namespace tapemouth

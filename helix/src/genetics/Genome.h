#pragma once
#include <array>
#include <bitset>
#include <cstdint>
#include <algorithm>
#include <cmath>

namespace helix {
enum Gene : size_t {
    wave, level, pitch, fine, pulse,
    waveB, levelB, pitchB, fineB, pulseB,
    waveC, levelC, pitchC, fineC, pulseC,
    waveD, levelD, pitchD, fineD, pulseD,
    cutoff, resonance, mode, contour, noise, partials, tilt, stretch,
    attack, decay, sustain, release, hit, sweep,
    rate, depth, vibrato, shape, indexPM, ratio, feedback, route,
    sizeGrain, density, position, scatter, spray, grains,
    spread, pan, motion, echo, timeEcho, regeneration, damp, offset,
    drive, warmth, rough, drift, wobble, age, velocity, output,
    hardSync, syncSweep, pwm, slope,
    count
};
enum Macro : size_t {
    bright, synthetic, dirty, aggressive, evolving, atonal, cold, dense,
    chaotic, spatial, future, metallic, macroCount
};
constexpr size_t total = count + size_t(macroCount);
constexpr size_t firstGenes = hardSync;  // genes of format versions 0 and 1
using Genes = std::array<float, count>;
using Values = std::array<float, total>;
using Locks = std::bitset<count>;
struct Family { const char* name; size_t begin, end; };
inline constexpr std::array families {
    Family{"Oscillator", 0, 20}, Family{"Spectral", 20, 28}, Family{"Temporal", 28, 34},
    Family{"Modulation", 34, 42}, Family{"Granular", 42, 48}, Family{"Spatial", 48, 56},
    Family{"Character", 56, 64}, Family{"Analog", 64, 68}
};
constexpr size_t familyOf(size_t i) {
    for (size_t f = 0; f < families.size(); ++f)
        if (i < families[f].end) return f;
    return families.size();
}
struct Parameter { const char* id; const char* name; float initial; };
extern const std::array<Parameter, total> params;
extern const std::array<const char*, 15> profiles;
inline float unit(float x, float fallback = 0.5f) noexcept {
    return std::isfinite(x) ? std::clamp(x, 0.f, 1.f) : fallback;
}

struct Random {
    uint32_t state;
    uint32_t next() noexcept {
        state = state * 747796405u + 2891336453u;
        uint32_t a = ((state >> ((state >> 28u) + 4u)) ^ state) * 277803737u;
        return (a >> 22u) ^ a;
    }
    float uniform() noexcept { return static_cast<float>(next() >> 8) * (1.f / 16777216.f); }
    float bipolar() noexcept { return 2.f * uniform() - 1.f; }
};

struct Genome {
    Values values{};
    Locks locks{};
    uint32_t seed = 1, parentA = 0, parentB = 0;
    int profile = 0;
    bool operator==(const Genome&) const = default;
};
enum class Cross { uniform, single, multi, blend };
Genome initial();
Genome generate(int profile, uint32_t seed);
Genome mutate(Genome, uint32_t seed, float strength, int family = -1);
Genome cross(const Genome&, const Genome&, uint32_t seed, Cross, float mix, int family = -1);
float distance(const Genome&, const Genome&);
Genes express(const Values&) noexcept;
}

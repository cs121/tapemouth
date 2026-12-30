#pragma once
#include <array>
#include <cmath>

namespace helix::tempo {
struct Division { double beats; const char* name; };
inline constexpr std::array divisions{
    Division{32,"8 bars"}, Division{16,"4 bars"}, Division{8,"2 bars"}, Division{4,"1 bar"}, Division{3,"1/2 dot"}, Division{2,"1/2"},
    Division{1.5,"1/4 dot"}, Division{1,"1/4"}, Division{.75,"1/8 dot"}, Division{.5,"1/8"}, Division{1./3,"1/8 triplet"},
    Division{.25,"1/16"}, Division{1./6,"1/16 triplet"}, Division{.125,"1/32"}};
// The note value closest to a duration, as a ratio.
inline const Division& nearest(double seconds, double bpm) noexcept {
    const double beats = seconds*bpm/60;
    const Division* best = &divisions[0];
    for (const auto& d : divisions)
        if (std::abs(std::log2(d.beats/beats)) < std::abs(std::log2(best->beats/beats))) best = &d;
    return *best;
}
inline double snap(double seconds, double bpm) noexcept { return nearest(seconds, bpm).beats*60/bpm; }
}

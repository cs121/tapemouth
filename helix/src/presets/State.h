#pragma once
#include "genetics/Genome.h"
#include "genetics/Morph.h"
#include <juce_core/juce_core.h>
#include <optional>
#include <vector>

namespace helix {
juce::String encode(const Genome&);
std::optional<Genome> decode(const void* data, int bytes);

// What a project remembers besides the sound. Older versions ignore it.
struct Session {
    std::vector<Genome> favourites;  // at most kFavourites
    std::optional<Genome> donor;
    float amount = .32f;
    bool sync = false;
    Morph morph;
};
constexpr size_t kFavourites = 32;
juce::String encode(const Genome&, const Session&);
Session decodeSession(const void* data, int bytes);  // call only after decode() accepted the data
}

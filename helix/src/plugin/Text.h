#pragma once
#include "genetics/Genome.h"
#include <juce_core/juce_core.h>

namespace helix {
// How gene and macro values read in the editor and in the host. bpm 0: LFO and echo run free.
juce::String display(size_t gene, float value, float bpm = 0);
float parse(size_t gene, const juce::String& typed);
const char* help(size_t gene);
}

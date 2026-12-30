#pragma once
#include "Genome.h"
#include <vector>

namespace helix {
// Finished sounds to start from. Every one can be mutated, crossed and locked like any other genome.
struct Sound { const char* group; const char* name; Genome genome; };
const std::vector<Sound>& factory();
}

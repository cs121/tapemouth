#pragma once
#include "Evolution.h"
#include <memory>
#include <string>
#include <vector>

namespace helix {
// A short mono recording, trimmed, in tune with its note and at the rate of the offline analysis.
struct Recording {
    static constexpr int rate=24000, frames=32768;
    std::vector<float> samples;  // always `frames` long, silent at the end
    int length=0, note=60;       // sounding frames, detected MIDI note
    bool pitched=false;
    std::string name;
};
// Null for silence and for less than 20 ms of sound.
std::shared_ptr<const Recording> record(const std::vector<float>& mono, double sampleRate, std::string name);

// How close a sound comes to the recording, 0 to 1. Its loudness does not count.
class Listener {
public:
    explicit Listener(const Recording&);
    ~Listener();
    float match(const float* left, const float* right) const;
private:
    struct Picture;
    Picture look(const float* left, const float* right) const;
    std::unique_ptr<const Picture> target;
};

// Searches for genomes that sound like the recording. Locked genes keep their value.
// The same start always gives the same result, no matter how many threads take part.
Generation grow(const Genome& source, std::shared_ptr<const Recording>, uint32_t sequence=0, const std::vector<Genome>& more={},
                std::stop_token stop={}, std::atomic<int>* progress=nullptr, int trials=3000);
}

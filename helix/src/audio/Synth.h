#pragma once
#include "genetics/Genome.h"
#include <memory>

namespace helix {
class Synth {
public:
    static constexpr int polyphony = 16;
    Synth();
    ~Synth();
    void prepare(double sampleRate, const Values&);
    void reset() noexcept;
    void set(const Values&) noexcept;
    void tempo(float bpm) noexcept;  // 0: LFO and echo run free
    void midi(int status, int data1, int data2) noexcept;
    void render(float* left, float* right, int frames) noexcept;
    int activeVoices() const noexcept;
    float peak() const noexcept;
private:
    struct Engine;
    std::unique_ptr<Engine> engine;
};
}

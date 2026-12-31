#pragma once
#include "Genome.h"
#include <atomic>
#include <memory>
#include <stop_token>

namespace helix {
struct Traits {
    float rms=0, peak=0, brightness=0, bass=0, harmonicity=0, periodicity=0;
    float transient=0, motion=0, stereo=0, crest=0;
    std::array<float,48> envelope{};
};
struct Candidate {
    Genome genome;
    Traits traits;
    float score=0, distance=0;
    int rating=0;
};
struct Recording;
struct Generation {
    Candidate parent;
    std::array<Candidate,8> children{};
    size_t size=0;
    float strength=0;
    int family=-1;
    uint32_t sequence=0;
    std::shared_ptr<const Recording> recording;  // what the children were grown from
};
constexpr int auditionNote(int profile) { return profile==12 ? 40 : profile==14 ? 48 : 60; }
Traits analyse(const float* left, const float* right, int frames, float sampleRate, float pitchHz);
Generation evolve(const Genome&, float amount, int family, uint32_t sequence,
                  std::stop_token stop={}, std::atomic<int>* progress=nullptr);
}

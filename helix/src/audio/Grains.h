#pragma once
#include "genetics/Genome.h"
#include "Oscillators.h"

namespace helix::dsp {
// Circular live source, one history per voice. Only samples recorded after note-on are visible.
struct Cloud {
    static constexpr int length = 32768, mask = length - 1;
    struct Grain { float read = 0, step = 0, phase = 1, speed = 0; };
    std::array<Grain, 6> slots{};
    std::array<float, length> buffer{};
    int write = 0, valid = 0, wait = 0, active = 0;
    void reset() noexcept { write = valid = wait = active = 0; }
    float process(float input, const Genes& p, Random& rng, const Sine& sine, float sr) noexcept {
        buffer[write] = input;
        write = (write + 1) & mask;
        valid = std::min(valid + 1, length);
        if (valid < 64 || p[grains] < .0001f) return input;
        if (--wait <= 0) {
            wait = static_cast<int>(sr*(1 + .68f*rng.bipolar()*p[spray])/(5 + 65*p[density]));
            if (active < static_cast<int>(slots.size())) {
                float step = std::exp2(rng.bipolar()*p[scatter]);
                float size = std::min(sr*(.012f + .175f*square(p[sizeGrain])), length*.45f);
                float low = 3 + size*std::max(0.f,step-1);
                float high = std::min(static_cast<float>(valid-2), length-3 - size*std::max(0.f,1-step));
                if (high > low) {
                    float lag = std::lerp(low, high, unit(p[position] + rng.bipolar()*.4f*p[spray]));
                    slots[active++] = {static_cast<float>(write+length)-lag, step, 0, 1/size};
                }
            }
        }
        float y = 0;
        for (int n=0; n<active;) {
            auto& s = slots[n];
            int i = static_cast<int>(s.read);
            float x = mix(buffer[i&mask],buffer[(i+1)&mask], s.read-static_cast<float>(i));
            y += x*(.5f - .5f*sine(s.phase+.25f));
            s.read += s.step;
            s.phase += s.speed;
            if (s.phase>=1) s=slots[--active];
            else ++n;
        }
        return mix(input, y*.49f, .8f*p[grains]);
    }
};
}

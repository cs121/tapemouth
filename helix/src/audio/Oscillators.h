#pragma once
#include <array>
#include <algorithm>
#include <cmath>
#include <numbers>

namespace helix::dsp {
constexpr float pi = std::numbers::pi_v<float>;
// Signal phases are bounded to a few cycles. Avoid a libm floor per partial.
inline float wrap(float x) noexcept {
    const float y = x - static_cast<float>(static_cast<int>(x));
    return y < 0 ? y + 1 : y;
}
inline float advance(float p, float step) noexcept {
    const float x = p + step;
    return x >= 1 ? x - 1 : x;
}
inline float mix(float a, float b, float t) noexcept { return a + t*(b-a); }
inline float square(float x) noexcept { return x * x; }
struct Sine {
    std::array<float, 4097> table;
    Sine() {
        for (size_t i = 0; i < 4096; ++i) table[i] = std::sin(2*pi * static_cast<float>(i)/4096);
        table.back() = 0;
    }
    float cycle(float p) const noexcept {
        float x = p*4096;
        int i = std::min(static_cast<int>(x), 4095);
        return table[i] + (table[i+1] - table[i])*(x - static_cast<float>(i));
    }
    float operator()(float p) const noexcept { return cycle(wrap(p)); }
};

inline float blep(float p, float step) noexcept {
    if (p < step) return -square(1 - p / step);
    if (p > 1 - step) return square(1 + (p-1) / step);
    return 0;
}
inline float corner(float p, float step) noexcept {
    float x = std::min(p, 1-p);
    if (x >= step) return 0;
    float t = 1 - x / step;
    return t*t*t * step / 3;
}

inline float oscillator(const Sine& sine, float p, float step, float wave, float width) noexcept {
    float w = wave * 4;
    if (w < 2) {
        float tri = 4*std::abs(p-.5f) - 1 + 4*(corner(advance(p,.5f), step) - corner(p, step));
        if (w < 1) return mix(sine.cycle(p), tri, w);
        return mix(tri, 2*p - 1 - blep(p, step), w-1);
    }
    float duty = .5f + std::max(0.f,w-3) * .86f*(width-.5f);
    duty = std::clamp(duty, step, 1-step);
    float edge = blep(p,step);
    float pulse = (p < duty ? 2.f : 0.f) - 2*duty + edge - blep(wrap(p-duty),step);
    return mix(2*p - 1 - edge, pulse, std::min(1.f,w-2));
}

// Two substeps at the nonlinear stage, with linear interpolation and a three-tap downsampler.
struct Colour {
    float prev = 0, last = 0;
    float process(float x, float drive) noexcept {
        auto saturate = [drive](float s) {
            return s*(1 + drive*.36f) / (1 + drive*std::abs(s));
        };
        float mid = saturate((prev + x)*.5f);
        float end = saturate(x);
        float y = .25f*(last + 2*mid + end);
        prev = x;
        last = end;
        return y;
    }
};
struct Filter {
    float ic1 = 0, ic2 = 0;
    float process(float x, float g, float damping, float mode) noexcept {
        float band = (ic1 + g*(x - ic2)) / (1 + g*(g+damping));
        float low = ic2 + g*band;
        ic1 = 2*band - ic1;
        ic2 = 2*low - ic2;
        float high = x - low - damping*band;
        if (!std::isfinite(ic1) || !std::isfinite(ic2) || std::abs(ic1) > 24 || std::abs(ic2) > 24) {
            ic1 = ic2 = 0;
            return 0;
        }
        return mode < .5f ? mix(low,band,2*mode) : mix(band,high,2*mode-1);
    }
};
}

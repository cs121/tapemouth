#pragma once
#include "Oscillators.h"

namespace helix::dsp {
// Doubles the rate with two short allpass chains: 8 multiplications per input sample and almost no delay.
class Upsampler {
    static constexpr int size = 8;
    static constexpr double transition = .04; // of the output rate: flat to 22 kHz at 96 kHz
    std::array<float,size> coefficients{}, input{}, output{};
public:
    Upsampler() {
        // Elliptic half-band design, see Valenzuela and Constantinides 1983.
        constexpr double turn = std::numbers::pi;
        constexpr int order = 2*size+1;
        const double slope = std::tan((1-2*transition)*turn/4), k = slope*slope, root = std::pow(1-k*k,.25);
        const double e = .5*(1-root)/(1+root), e4 = e*e*e*e, q = e*(1+e4*(2+e4*(15+150*e4)));
        for (int n=0; n<size; ++n) {
            double above = 0, below = .5, sign = 1;
            for (int i=0; i<8; ++i, sign=-sign) {
                above += sign*std::pow(q,i*(i+1))*std::sin((2*i+1)*(n+1)*turn/order);
                below -= sign*std::pow(q,(i+1)*(i+1))*std::cos(2*(i+1)*(n+1)*turn/order);
            }
            const double w = above*std::pow(q,.25)/below, ww = w*w;
            const double x = std::sqrt((1-ww*k)*(1-ww/k))/(1+ww);
            coefficients[n] = static_cast<float>((1-x)/(1+x));
        }
    }
    void reset() noexcept { input = output = {}; }
    void process(float x, float& first, float& second) noexcept {
        float path[2]{x,x};
        for (int n=0; n<size; ++n) {
            float& s = path[n&1];
            const float y = input[n] + coefficients[n]*(s-output[n]);
            input[n] = s;
            output[n] = s = y;
        }
        first = path[0];
        second = path[1];
    }
};
}

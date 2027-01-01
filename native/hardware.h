// Sends a channel to a device outside the computer and takes back what comes out of it.
#pragma once
#include "effects.h"
#include <atomic>

struct Ports {  // the channels of the audio device in this block
    const float* const* in = nullptr;
    float* const* out = nullptr;
    int ins = 0, outs = 0;
    int64_t at = 0;
};

struct HardwareNode : Node {
    Ports ports;
    double send = 1, back = 1, to_send = 1, to_back = 1;
    int output = 0, input = 0, step = 0;
    bool mono = false;

    HardwareNode(double rate, int round_trip) : Node(kHardware, rate, round_trip) {}
    bool discrete(int index) const override { return index > 1; }
    void update(const double* p, Moment at) override {
        send = to_send, back = to_back, to_send = from_db(p[0]), to_back = from_db(p[1]);
        if (at.jumped) send = to_send, back = to_back;
        output = static_cast<int>(p[2]), input = static_cast<int>(p[3]), mono = p[4] > 0.5, step = 0;
    }
    static void add(float& to, float x) { std::atomic_ref<float>(to).fetch_add(x, std::memory_order_relaxed); }  // other channels may use the same output
    void run(float* x, int n, const float*) override {
        const int wide = mono ? 1 : 2;
        const bool there = ports.out && ports.in && output >= 0 && input >= 0 && output + wide <= ports.outs && input + wide <= ports.ins &&
                           ports.out[output] && ports.out[output + wide - 1] && ports.in[input] && ports.in[input + wide - 1];
        if (!there) {  // without the device the sound passes, just as late
            if (dry_delay) dry.copy(x, n, dry_delay);
            ports.at += n;
            return;
        }
        float *l = ports.out[output] + ports.at, *r = ports.out[output + wide - 1] + ports.at;
        const float *from_l = ports.in[input] + ports.at, *from_r = ports.in[input + wide - 1] + ports.at;
        for (int i = 0; i < n; ++i, ++step) {
            const double t = std::min(1.0, static_cast<double>(step) / kBlock);
            const auto there_gain = static_cast<float>(send + (to_send - send) * t), back_gain = static_cast<float>(back + (to_back - back) * t);
            if (mono) add(l[i], there_gain * 0.5f * (x[2 * i] + x[2 * i + 1]));
            else add(l[i], there_gain * x[2 * i]), add(r[i], there_gain * x[2 * i + 1]);
            x[2 * i] = back_gain * from_l[i], x[2 * i + 1] = back_gain * from_r[i];
        }
        ports.at += n;
    }
};

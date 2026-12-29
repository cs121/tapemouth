// One voice of the synthesizer. audio/instruments.py describes the same sound offline.
#pragma once
#include "dsp.h"

constexpr double kWheelHz = 5.5;
constexpr double kWheelDepth = 0.5;
constexpr double kBendRange = 2;
constexpr int64_t kHeld = int64_t(1) << 60;

inline double blep(double phase, double step) {
    if (phase < step) { const double t = phase / step; return 2 * t - t * t - 1; }
    if (phase > 1 - step) { const double t = (phase - 1) / step; return t * t + 2 * t + 1; }
    return 0;
}

struct Noise {
    uint32_t state = 0x9e3779b9;
    double next() {
        state ^= state << 13, state ^= state >> 17, state ^= state << 5;
        return state * (2.0 / 4294967296.0) - 1;
    }
};

inline double wave(int shape, double cycles, double step, Noise& noise) {
    if (shape == 4) return noise.next();
    if (shape == 0) return sine(cycles);
    const double phase = cycles - std::floor(cycles);
    if (shape == 1) return 4 * std::abs(phase - 0.5) - 1;
    const double saw = 2 * phase - 1 - blep(phase, step);
    if (shape == 2) return saw;
    const double other = phase < 0.5 ? phase + 0.5 : phase - 0.5;
    return saw - (2 * other - 1 - blep(other, step));
}

struct Voice {
    bool active = false, live = false;
    int64_t key = 0, age = 0, gate = 0, order = 0, cut = -1;
    int pitch = 60;
    double level = 0, gain = 0, held = 0, track = 0;
    double carrier[7]{}, second[7]{}, start[7]{}, bend = 0;
    Noise noise;
    Biquad filter;
    BiquadState state;

    void begin(int note, double velocity, double loudness, int64_t length, int64_t elapsed, double rate, const Synth& s) {
        *this = Voice{};
        active = true, pitch = note, level = velocity, gain = loudness, gate = length, age = elapsed;
        noise.state = 0x9e3779b9u * static_cast<uint32_t>(note + 71);
        const double base = 440 * std::exp2((note - 69) / 12.0), seconds = static_cast<double>(elapsed) / rate;
        for (int v = 0; v < 7; ++v) start[v] = s.voices > 1 ? 0.5 + 0.5 * noise.next() : 0;
        track = base * seconds;  // cycles of the played pitch so far
        if (elapsed > length) held = shape(length, s, rate);
    }

    static double shape(int64_t frame, const Synth& s, double rate) {
        const double t = static_cast<double>(frame) / rate, attack = std::max(s.attack, 0.0015);
        return t < attack ? t / attack : s.sustain + (1 - s.sustain) * std::exp(-4 * (t - attack) / s.decay);
    }

    void release() { gate = std::min(gate, age); }
    void kill(double rate) { if (cut < 0) cut = static_cast<int64_t>(0.005 * rate); }

    // `bend_from` and `bend_to` are semitones, `wheel` the depth of the vibrato from the modulation wheel.
    void render(const Synth& s, double rate, float* out, int frames, double bend_from, double bend_to) {
        const int64_t end = gate >= kHeld ? kHeld : gate + std::max<int64_t>(1, static_cast<int64_t>(s.release * rate * 1.2));
        const int64_t fade = std::max<int64_t>(2, static_cast<int64_t>(0.004 * rate));
        const int voices = static_cast<int>(s.voices), osc1 = static_cast<int>(s.osc1), osc2 = static_cast<int>(s.osc2);
        const double base = 440 * std::exp2((pitch - 69) / 12.0) / rate;
        double ratio1[7], ratio2[7], left[7], right[7];
        for (int v = 0; v < voices; ++v) {
            const double at = voices > 1 ? 2.0 * v / (voices - 1) - 1 : 0, cents = at * s.detune;
            ratio1[v] = std::exp2(cents / 1200);
            ratio2[v] = std::exp2((s.osc2_pitch + (s.detune - cents) / 100) / 12);
            const double angle = (1 + at * s.width) * kPi / 4, scale = std::sqrt(2.0 / voices) * 0.5;
            left[v] = std::cos(angle) * scale, right[v] = std::sin(angle) * scale;
        }
        const double cutoff = s.cutoff * std::exp2((pitch - 60) / 24.0 + 1.5 * (level - 0.8));
        const bool filtered = s.env_amount != 0 || cutoff < 18000;
        const double drive = 1 + 9 * s.drive, undrive = 1 / std::sqrt(drive);
        const double fm_fall = std::exp(-1 / (rate * s.fm_decay)), loudness = gain * s.gain;
        for (int done = 0; done < frames && active;) {
            const int n = std::min(16, frames - done);
            const double seconds = static_cast<double>(age) / rate;
            if (filtered) {
                double f = cutoff;
                if (s.env_amount != 0) f *= std::exp2(s.env_amount * level * std::exp(-seconds / s.filter_decay));
                filter = Biquad::design(Shape::Lowpass, std::clamp(f, 20.0, 20000.0), rate, s.resonance);
            }
            auto semitones = [&](int at) {
                const double t = seconds + at / rate;
                double b = bend_from + (bend_to - bend_from) * (done + at) / frames;
                if (s.vibrato > 0) b += s.vibrato * std::min(1.0, t / 0.35) * sine(s.vibrato_rate * t);
                return b;
            };
            const double b0 = semitones(0), b1 = semitones(n);
            double speed = b0 == 0 && b1 == 0 ? 1 : std::exp2(b0 / 12);
            const double faster = b0 == b1 ? 1 : std::exp2((b1 - b0) / 12 / n);
            double index = s.fm > 0 ? s.fm * level * std::exp(-seconds / s.fm_decay) / (2 * kPi) : 0;
            for (int i = 0; i < n; ++i, ++age) {
                if (age >= end) { active = false; break; }
                double l = 0, r = 0;
                for (int v = 0; v < voices; ++v) {
                    double sum = 0;
                    if (s.osc_mix < 1) {
                        double cycles = track * ratio1[v] + start[v];
                        if (index > 0) cycles += index * sine(track * ratio1[v] * s.fm_ratio);
                        sum += (1 - s.osc_mix) * wave(osc1, cycles, base * ratio1[v] * speed, noise);
                    }
                    if (s.osc_mix > 0) sum += s.osc_mix * wave(osc2, track * ratio2[v] + start[v] * 0.7, base * ratio2[v] * speed, noise);
                    l += sum * left[v], r += sum * right[v];
                }
                if (s.sub > 0) { const double low = 0.5 * s.sub * sine(0.5 * track); l += low, r += low; }
                if (s.noise > 0) l += 0.35 * s.noise * noise.next(), r += 0.35 * s.noise * noise.next();
                if (filtered) l = state.tick(filter, 0, l), r = state.tick(filter, 1, r);
                if (s.drive > 0) l = std::tanh(l * drive) * undrive, r = std::tanh(r * drive) * undrive;
                double amp;
                if (age < gate) {
                    amp = held = shape(age, s, rate);
                } else {
                    if (age == gate) held = shape(gate, s, rate);
                    amp = held * std::exp(-5 * static_cast<double>(age - gate) / (s.release * rate));
                }
                if (end - age <= fade) amp *= static_cast<double>(end - age - 1) / static_cast<double>(fade - 1);
                if (cut >= 0) {
                    amp *= static_cast<double>(cut) / (0.005 * rate);
                    if (cut-- == 0) active = false;
                }
                amp *= loudness;
                out[2 * (done + i)] += static_cast<float>(l * amp), out[2 * (done + i) + 1] += static_cast<float>(r * amp);
                track += base * speed, speed *= faster, index *= fm_fall;
            }
            done += n;
        }
    }
};

// One voice of the synthesizer or the sampler. Envelopes and LFOs are functions of its age, so it can start in mid-note.
#pragma once
#include "oscillators.h"

constexpr double kWheelHz = 5.5;
constexpr double kWheelDepth = 0.5;
constexpr double kBendRange = 2;
constexpr double kTouchRange = 48;  // semitones of a single note, as MPE has it
constexpr double kTouchSwell = 0.6, kTouchBright = 4;  // what full pressure adds to the level, and octaves of the filter from end to end
constexpr int64_t kHeld = int64_t(1) << 60;
constexpr int kSegment = 16;  // modulation moves once per segment

enum Oscillator { kSine, kTriangle, kSaw, kSquare, kNoise, kWavetable, kString, kBody };
enum FilterType { kFilterOff, kLow12, kLow24, kBand, kHigh, kNotch };
enum PlayMode { kPoly, kMono, kLegato };
enum Source { kEnvelope2, kLfo1, kLfo2, kVelocity, kKey, kWheel, kRandom };
enum Target { kNotePitch, kSecondPitch, kShape1, kShape2, kWarp1, kWarp2, kMix, kFm, kNoiseLevel, kCutoff, kCutoff2, kResonance, kDriveAmount,
              kVolume, kPan, kMorph, kTargets };

struct Svf {  // stays calm while its frequency moves
    double low[2]{}, band[2]{};

    double tick(int type, double g, double k, int c, double x) {
        const double a1 = 1 / (1 + g * (g + k)), a2 = g * a1, a3 = g * a2;
        const double v3 = x - low[c], v1 = a1 * band[c] + a2 * v3, v2 = low[c] + a2 * band[c] + a3 * v3;
        band[c] = 2 * v1 - band[c], low[c] = 2 * v2 - low[c];
        if (type == kBand) return k * v1;
        if (type == kHigh) return x - k * v1 - v2;
        if (type == kNotch) return x - k * v1;
        return v2;
    }
};

struct Filter {
    Svf first, second;
    double g = 0;
    bool ready = false;

    static double warped(double frequency, double rate) { return std::tan(kPi * std::clamp(frequency, 16.0, 0.47 * rate) / rate); }

    double tick(int type, double at, double k, int c, double x) {
        const double y = first.tick(type, at, k, c, x);
        return type == kLow24 ? second.tick(type, at, 1.4142135623730951, c, y) : y;
    }
};

inline double wave(int shape, double phase, double step, double width, Noise& noise) {
    if (shape == kNoise) return noise.next();
    if (shape == kSine) return sine(phase);
    if (shape == kTriangle) return 4 * std::abs(phase - 0.5) - 1 + 8 * (blamp(phase < 0.5 ? phase + 0.5 : phase - 0.5, step) - blamp(phase, step));
    const double saw = 2 * phase - 1 - blep(phase, step);
    if (shape == kSaw) return saw;
    const double half = 0.5 - 0.45 * width, other = phase < 1 - half ? phase + half : phase + half - 1;
    return saw - (2 * other - 1 - blep(other, step));
}

inline double lfo(int shape, double cycles, uint32_t seed) {
    const double cycle = whole(cycles), phase = cycles - cycle;
    if (shape == 0) return sine(phase);
    if (shape == 1) return 1 - 4 * std::abs(phase < 0.75 ? phase - 0.25 : phase - 1.25);
    if (shape == 2) return 1 - 2 * phase;
    if (shape == 3) return phase < 0.5 ? 1 : -1;
    Noise steps;  // a new value every cycle
    steps.state = (static_cast<uint32_t>(static_cast<int64_t>(cycle)) * 2654435761u ^ seed) | 1u;
    steps.next(), steps.next();
    return steps.next();
}

struct Grain {
    double at = 0;
    float left = 0, right = 0;
    int age = 0, length = 0;
};
constexpr int kGrains = 6;

struct Voice {
    bool active = false, live = false, ringing = false;  // a ringing voice ignores the end of its note
    int64_t key = 0, control = 0, age = 0, gate = 0, order = 0, cut = -1, cut_length = 1;
    int pitch = 60, slot = 0;
    double level = 0, gain = 0, held = 0, pressure = 0, track = 0, track2 = 0, random = 0, length = 1;  // `length` scales the release
    double start[7]{}, slide_from = 0, slide_to = 0;  // semitones above `pitch`
    int64_t slide_at = 0, turn_at = -1, turn_gate = 0;
    double turn_to = 0;
    const Events* events = nullptr;
    int64_t touch = 0;  // what belongs to this note alone: its Control, and where its finger is now
    double leaned = 0, pressed = 0, bright = 0;
    uint32_t seed = 1;
    Noise noise;
    Filter filters[2];
    Drive drives[2];
    bool driving = false;
    double before[kTargets]{};
    bool primed = false;
    StringLine strings[2];
    Body bodies[2];
    Halver halver;
    bool doubled[2]{};  // FM and hard warps make overtones without end, so these oscillators run at twice the rate
    const Zone* zone = nullptr;
    Reader32 reader;
    bool granular = false;
    Grain grains[kGrains];
    double until_grain = 0;
    double morph = -1, morph_step = 0;  // place between the steps of a morph

    void begin(int note, double velocity, double loudness, int64_t frames, int64_t elapsed, double rate, uint32_t chance) {
        const int place = slot;
        *this = Voice{};
        slot = place, active = true, pitch = note, level = velocity, gain = loudness, gate = frames, age = elapsed;
        seed = chance * 2654435761u ^ static_cast<uint32_t>(note + 71) * 0x9e3779b9u;
        noise.state = seed | 1u;
        noise.next(), noise.next();
        random = noise.next();
        for (double& s : start) s = 0.5 + 0.5 * noise.next();
        track = track2 = base(rate) * static_cast<double>(std::max<int64_t>(0, elapsed));  // cycles of the played pitch so far
    }

    void sample(const Zone& z, double rate) {
        zone = &z;
        const double step = std::exp2((pitch - z.root) * z.key_track / 12) * z.rate / rate;
        reader.at = z.start + static_cast<double>(std::max<int64_t>(0, age)) * step;
        if (granular) return;
        if (Reader32::looped(z, true)) reader.wrap(z);
        else if (reader.at >= z.end - 1) active = false;
    }

    double base(double rate) const { return 440 * std::exp2((pitch - 69) / 12.0) / rate; }

    static double shape(int64_t frame, const Synth& s, double rate) {
        const double t = static_cast<double>(frame) / rate, attack = std::max(s.attack, 0.0015);
        return t < attack ? t / attack : s.sustain + (1 - s.sustain) * std::exp(-4 * (t - attack) / s.decay);
    }

    double loudness(int64_t frame, const Synth& s, double rate) const {
        return ringing ? 1 : shape(frame, s, rate);
    }

    // Falls to its sustain level like the first version did, so that old sounds keep their character.
    double envelope(const Synth& s, double t, double held_for) const {
        const double attack = s.filter_attack;
        double value = t < attack ? t / attack : s.filter_sustain + (1 - s.filter_sustain) * std::exp(-(t - attack) / s.filter_decay);
        if (t > held_for) value -= std::min(value, s.filter_sustain) * (1 - std::exp(-5 * (t - held_for) / s.filter_release));
        return value;
    }

    void release() {
        if (age < 0 && !live) active = false;
        gate = std::min(gate, std::max<int64_t>(0, age));
    }
    void kill(double rate, double seconds = 0.005) {
        if (age < 0) active = false;
        if (cut < 0) cut = cut_length = std::max<int64_t>(1, static_cast<int64_t>(seconds * rate));
    }

    double slide(double rate, double glide, int64_t at) const {
        if (slide_from == slide_to) return slide_to;
        const double p = glide <= 0 ? 1 : std::clamp(static_cast<double>(at - slide_at) / (glide * rate), 0.0, 1.0);
        return slide_from + (slide_to - slide_from) * p;
    }

    void modulate(const Synth& s, double rate, int64_t at, double wheel, double* m) const {
        std::fill_n(m, kTargets, 0.0);
        const double t = static_cast<double>(at) / rate, held_for = static_cast<double>(gate) / rate;
        for (const Modulation& x : s.modulations) {
            if (x.amount == 0) continue;
            double value = 0;
            switch (static_cast<int>(x.source)) {
                case kEnvelope2: value = envelope(s, t, held_for); break;
                case kLfo1: value = lfo(static_cast<int>(s.lfo1_shape), t * s.lfo1_rate, seed) * (s.lfo1_fade > 0 ? std::min(1.0, t / s.lfo1_fade) : 1); break;
                case kLfo2: value = lfo(static_cast<int>(s.lfo2_shape), t * s.lfo2_rate, seed * 7u) * (s.lfo2_fade > 0 ? std::min(1.0, t / s.lfo2_fade) : 1); break;
                case kVelocity: value = level; break;
                case kKey: value = (pitch - 60) / 60.0; break;
                case kWheel: value = std::min(1.0, wheel + pressure); break;
                case kRandom: value = random; break;
            }
            m[std::clamp(static_cast<int>(x.target), 0, kTargets - 1)] += value * x.amount;
        }
        if (s.env_amount != 0) m[kCutoff] += s.env_amount * level * envelope(s, t, held_for);
        m[kCutoff] += bright;
        m[kNotePitch] += slide(rate, s.glide, at);
        if (pressure > 0 && s.wheel_vibrato != 0) m[kNotePitch] += kWheelDepth * pressure * sine(kWheelHz * t);
        if (s.vibrato > 0) m[kNotePitch] += s.vibrato * std::min(1.0, t / 0.35) * sine(s.vibrato_rate * t);
    }

    // `bend_from` and `bend_to` are semitones, `wheel` is the position of the modulation wheel.
    void render(const Channel& c, double rate, float* out, int frames, double bend_from, double bend_to, double wheel) {
        const Synth& s = c.synth;
        auto finish = [&] {
            return gate >= kHeld ? kHeld : gate + std::max<int64_t>(1, static_cast<int64_t>(s.release * length * rate * 1.2));
        };
        const int64_t fade = std::max<int64_t>(2, static_cast<int64_t>(0.004 * rate));
        const int voices = static_cast<int>(s.voices), osc[2] = {static_cast<int>(s.osc1), static_cast<int>(s.osc2)};
        const int warps[2] = {static_cast<int>(s.warp_mode1), static_cast<int>(s.warp_mode2)};
        const double base = this->base(rate);
        double ratio[2][7]{}, left[7]{}, right[7]{};
        if (!zone)
            for (int v = 0; v < voices; ++v) {
                const double at = voices > 1 ? 2.0 * v / (voices - 1) - 1 : 0, cents = at * s.detune;
                ratio[0][v] = std::exp2(cents / 1200);
                ratio[1][v] = std::exp2((s.osc2_pitch + (s.detune - cents) / 100) / 12);
                const double angle = (1 + at * s.width) * kPi / 4, scale = std::sqrt(2.0 / voices) * 0.5;
                left[v] = std::cos(angle) * scale, right[v] = std::sin(angle) * scale;
            }
        const int filter1 = static_cast<int>(s.filter1), filter2 = static_cast<int>(s.filter2);
        const double fm_fall = std::exp(-1 / (rate * s.fm_decay)), loud = gain * s.gain;
        const double tracked = (pitch - 60) / 12.0 * s.key_track + s.velocity_track * (level - 0.8);
        const double zone_step = zone ? std::exp2((pitch - zone->root) * zone->key_track / 12) * zone->rate / rate : 0;
        for (int done = 0; done < frames && active;) {
            int n = std::min(kSegment, frames - done);
            if (turn_at >= 0) {  // a tied note begins
                if (age >= turn_at) {
                    slide_from = slide(rate, s.glide, age), slide_to = turn_to, slide_at = age, gate = turn_gate, turn_at = -1;
                } else n = static_cast<int>(std::min<int64_t>(n, turn_at - age));
            }
            const int64_t end = finish();
            const double seconds = static_cast<double>(age) / rate;
            if (!primed) modulate(s, rate, age, wheel, before);
            double after[kTargets], now[kTargets], step[kTargets];
            modulate(s, rate, age + n, wheel, after);
            for (int k = 0; k < kTargets; ++k) now[k] = before[k], step[k] = (after[k] - before[k]) / n;
            double drift0 = 0, drift1 = 0;
            if (!zone && voices > 1 && static_cast<int>(s.osc1) != kNoise) {  // subtle deterministic analog pitch drift on multi-voice synth (±0.8 cents)
                const double phase_seed = static_cast<double>(seed & 0xffffu) / 65536.0;
                const double rate_hz = 0.17 + 0.15 * static_cast<double>((seed >> 16) & 0xffu) / 255.0;
                const double t0 = static_cast<double>(age) / rate, t1 = static_cast<double>(age + n) / rate;
                drift0 = 0.008 * sine(rate_hz * t0 + phase_seed);
                drift1 = 0.008 * sine(rate_hz * t1 + phase_seed);
            }
            const double bend0 = bend_from + (bend_to - bend_from) * done / frames + before[kNotePitch] + drift0;
            const double bend1 = bend_from + (bend_to - bend_from) * (done + n) / frames + after[kNotePitch] + drift1;
            double speed = bend0 == 0 && bend1 == 0 ? 1 : std::exp2(bend0 / 12);
            const double faster = bend0 == bend1 ? 1 : std::exp2((bend1 - bend0) / 12 / n);
            const double second = before[kSecondPitch] == 0 && after[kSecondPitch] == 0 ? 1 : std::exp2((before[kSecondPitch] + after[kSecondPitch]) / 24);

            // Filters. An open low-pass costs nothing.
            auto tune = [&](Filter& f, int type, double cutoff, double extra0, double extra1, double& g, double& dg) {
                if (type == kFilterOff || (type <= kLow24 && cutoff >= 18000 && extra0 == 0 && extra1 == 0)) return false;
                const double to = Filter::warped(std::min(20000.0, cutoff * std::exp2(extra1)), rate);
                if (!f.ready) f.g = Filter::warped(std::min(20000.0, cutoff * std::exp2(extra0)), rate), f.ready = true;
                g = f.g, dg = (to - f.g) / n, f.g = to;
                return true;
            };
            double g1 = 0, dg1 = 0, g2 = 0, dg2 = 0;
            const bool one = tune(filters[0], filter1, s.cutoff * std::exp2(tracked), before[kCutoff], after[kCutoff], g1, dg1);
            const bool two = tune(filters[1], filter2, s.cutoff2 * std::exp2(tracked), before[kCutoff2], after[kCutoff2], g2, dg2);
            const double k1 = 1 / std::clamp(s.resonance + after[kResonance], 0.3, 20.0), k2 = 1 / std::max(0.3, s.resonance2);
            const bool beside = s.parallel != 0 && one && two;
            const bool driven = s.drive + before[kDriveAmount] > 0 || s.drive + after[kDriveAmount] > 0;

            const double block = 1 - 2 * kPi * 4 / rate;  // 4 Hz
            float sound[2 * kSegment]{};
            int count = n;
            if (zone) follow_morph(s.morph + after[kMorph], n);
            if (zone && granular) play_grains(s, now[kShape1], now[kWarp1], zone_step * speed, faster, seconds, n, rate, sound);
            else if (zone) count = play_zone(zone_step * speed, faster, n, rate, sound);
            else play_oscillators(c, osc, warps, ratio, left, right, voices, base, second, fm_fall, seconds, n, rate, now, step, speed, faster, sound);

            for (int i = 0; i < n; ++i, ++age) {
                if (age >= end || i >= count) { active = false; break; }
                double x[2] = {sound[2 * i], sound[2 * i + 1]};
                const double drive = driven ? 1 + 9 * std::clamp(s.drive + now[kDriveAmount] + step[kDriveAmount] * i, 0.0, 1.5) : 1;
                const double undrive = driven ? 1 / std::sqrt(drive) : 1;
                const bool fresh = driven && !driving;
                driving = driven;
                for (int ch = 0; ch < 2; ++ch) {
                    const double dry = x[ch];
                    if (one) x[ch] = filters[0].tick(filter1, g1, k1, ch, dry);
                    if (beside) x[ch] = 0.7 * (x[ch] + filters[1].tick(filter2, g2, k2, ch, dry));
                    if (fresh) drives[ch].begin(x[ch] * drive);
                    if (driven) x[ch] = drives[ch].tick(x[ch] * drive, block) * undrive;
                    if (two && !beside) x[ch] = filters[1].tick(filter2, g2, k2, ch, x[ch]);
                }
                g1 += dg1, g2 += dg2;
                double amp;
                if (age < gate) amp = held = loudness(age, s, rate);
                else {
                    if (age == gate || held == 0) held = loudness(gate, s, rate);
                    amp = held * std::exp(-5 * static_cast<double>(age - gate) / (s.release * length * rate));
                }
                if (end - age <= fade) amp *= static_cast<double>(end - age - 1) / static_cast<double>(fade - 1);
                if (cut >= 0) {
                    amp *= std::min(1.0, static_cast<double>(cut) / static_cast<double>(cut_length));
                    if (cut-- == 0) { active = false; break; }
                }
                amp *= loud * std::max(0.0, 1 + now[kVolume] + step[kVolume] * i);
                const double pan = std::clamp(now[kPan] + step[kPan] * i, -1.0, 1.0);
                out[2 * (done + i)] += static_cast<float>(x[0] * amp * std::min(1.0, 1 - pan));
                out[2 * (done + i) + 1] += static_cast<float>(x[1] * amp * std::min(1.0, 1 + pan));
            }
            std::copy_n(after, kTargets, before), primed = true;
            done += n;
        }
        // A note that has faded away while its key is still down needs no work.
        if (!ringing && s.sustain == 0 && static_cast<double>(age) / rate > s.attack + 4 * s.decay) active = false;
    }

private:
    // A hand on the knob moves in steps, so the place follows it within a few milliseconds.
    void follow_morph(double goal, int n) {
        const double to = std::clamp(goal, 0.0, 1.0) * (zone->steps - 1);
        if (morph < 0) morph = to;
        const double next = std::abs(to - morph) < 1e-3 ? to : morph + 0.15 * (to - morph);
        morph_step = (next - morph) / n;
    }

    // Short pieces of the recording around a place that can stand still, wander or be modulated. Four sound at a time.
    void play_grains(const Synth& s, double moved, double more_spray, double speed, double faster, double seconds, int n, double rate, float* out) {
        const float* band = Sinc::get().band(speed);
        const double spray = std::clamp(s.grain_spray + more_spray, 0.0, 1.0), size = s.grain_size * rate, span = zone->end - zone->start;
        for (int i = 0; i < n; ++i, speed *= faster, morph += morph_step) {
            if (--until_grain <= 0) {
                until_grain += size / 4 * (1 + 0.5 * spray * noise.next());
                for (Grain& g : grains) {
                    if (g.age < g.length) continue;
                    double place = s.shape1 + moved + s.grain_speed * seconds * zone->rate / span;
                    place -= whole(std::min(place, 1e6));
                    if (s.shape1 + moved >= 1 && s.grain_speed == 0) place = 1;
                    const double needed = size * speed, centre = place * span + 0.5 * spray * spray * span * noise.next();
                    g.at = zone->start + std::clamp(centre, 0.0, std::max(0.0, span - needed - 1));
                    const double side = 0.8 * s.width * noise.next();
                    g.age = 0, g.length = static_cast<int>(size);
                    g.left = static_cast<float>(0.62 * zone->left * std::min(1.0, 1 - side)), g.right = static_cast<float>(0.62 * zone->right * std::min(1.0, 1 + side));
                    break;
                }
            }
            for (Grain& g : grains) {
                if (g.age >= g.length) continue;
                float x[2];
                Reader32::frame(*zone, band, g.at, false, std::clamp(morph, 0.0, zone->steps - 1), x);
                const auto window = static_cast<float>(0.5 - 0.5 * sine(0.25 + (g.age + 0.5) / g.length));
                out[2 * i] += x[0] * window * g.left, out[2 * i + 1] += x[1] * window * g.right;
                g.at += speed, ++g.age;
            }
        }
    }

    int play_zone(double speed, double faster, int n, double rate, float* out) {
        const float* band = Sinc::get().band(speed);
        const bool down = age < gate;
        for (int i = 0; i < n; ++i, speed *= faster, morph += morph_step) {
            if (!reader.next(*zone, band, speed, down, 0.003 * rate, std::clamp(morph, 0.0, zone->steps - 1), out + 2 * i)) return i;
            out[2 * i] *= static_cast<float>(zone->left), out[2 * i + 1] *= static_cast<float>(zone->right);
        }
        return n;
    }

    void play_oscillators(const Channel& c, const int* osc, const int* warps, const double (*ratio)[7], const double* left, const double* right,
                          int voices, double base, double second, double fm_fall, double seconds, int n, double rate, const double* now,
                          const double* step, double speed, double faster, float* out) {
        const Synth& s = c.synth;
        const double shapes[2] = {s.shape1, s.shape2}, amounts[2] = {s.warp1, s.warp2};
        double mix = std::clamp(s.osc_mix + now[kMix], 0.0, 1.0);
        const double mix_step = (std::clamp(s.osc_mix + now[kMix] + step[kMix] * n, 0.0, 1.0) - mix) / n;
        const bool used[2] = {mix < 1 || mix_step != 0, mix > 0 || mix_step != 0};
        const double noisy = std::clamp(s.noise + now[kNoiseLevel], 0.0, 2.0);
        const double depth = s.fm + now[kFm];
        double index = depth > 0 ? depth * level * std::exp(-seconds / s.fm_decay) / (2 * kPi) : 0;
        if (s.fm_decay >= 8) index = depth > 0 ? depth * level / (2 * kPi) : 0;
        const double first2 = std::exp2((s.osc2_pitch + s.detune / 100) / 12);
        float dense[4 * kSegment]{};
        const bool halving = doubled[0] || doubled[1];
        for (int o = 0; o < 2; ++o) {
            if (!used[o]) continue;
            const double turn = o ? track2 : track, above = o ? second : 1, shape = std::clamp(shapes[o] + now[kShape1 + o], 0.0, 1.0);
            const double shape_step = (std::clamp(shapes[o] + now[kShape1 + o] + step[kShape1 + o] * n, 0.0, 1.0) - shape) / n;
            const double amount = std::clamp(amounts[o] + now[kWarp1 + o], 0.0, 1.0);
            const double amount_step = (std::clamp(amounts[o] + now[kWarp1 + o] + step[kWarp1 + o] * n, 0.0, 1.0) - amount) / n;
            auto level_of = [&](int i) { return o ? mix + mix_step * i : 1 - mix - mix_step * i; };
            if (osc[o] == kString || osc[o] == kBody) {
                const double pitched = base * (o ? first2 : 1) * above;
                if (osc[o] == kString) {
                    if (!c.strings) continue;
                    if (!strings[o].x) strings[o].pluck(c.strings->line(slot, o), c.strings->size, 1 / (pitched * speed), shape, level, noise);
                    const double hertz = pitched * rate, ring = 0.18 * std::pow(70.0, 1 - amount) * std::sqrt(220 / hertz);
                    const double loss = 0.012 + 0.45 * (1 - shape) * (1 - shape) + 0.03 * amount, keep = std::exp(-6.9 / (ring * hertz));
                    double fast = pitched * speed;
                    for (int i = 0; i < n; ++i, fast *= faster) {
                        const double y = 0.95 * level_of(i) * strings[o].tick(1 / fast, loss, keep);
                        out[2 * i] += static_cast<float>(y), out[2 * i + 1] += static_cast<float>(y);
                    }
                } else {
                    Body& body = bodies[o];
                    body.choose(shape, amount, pitched * rate, level, seconds, rate);
                    double cycles = turn * (o ? first2 : 1), fast = pitched * speed;
                    const double tap_fall = std::exp(-1 / (rate * 0.0025));
                    for (int i = 0; i < n; ++i, cycles += fast, fast *= faster) {
                        double y = body.tap > 1e-5 ? body.tap * noise.next() : 0;
                        for (int k = 0; k < kPartials; ++k) y += body.level[k] * sine(cycles * body.ratio[k]), body.level[k] *= body.fall[k];
                        body.tap *= tap_fall, y *= 0.75 * level_of(i);
                        out[2 * i] += static_cast<float>(y), out[2 * i + 1] += static_cast<float>(y);
                    }
                }
                continue;
            }
            if (osc[o] == kWavetable && !c.tables[o]) continue;
            const bool bent = o == 0 && index > 0, rich = osc[o] == kWavetable || osc[o] == kSaw || osc[o] == kSquare || osc[o] == kTriangle;
            if ((bent && rich) || (osc[o] == kWavetable && warps[o] >= kWarpSync && (amount > 0 || amount_step > 0))) doubled[o] = true;
            const int times = doubled[o] ? 2 : 1;
            float* to = doubled[o] ? dense : out;
            const double part = 1.0 / times, slope = warp_slope(warps[o], amount) * (bent ? 1 + 2 * kPi * index * s.fm_ratio : 1);
            const double fastest = base * above * speed * std::max(1.0, faster) * part;
            const int band = osc[o] == kWavetable ? Wavetable::level(fastest * std::max(ratio[o][0], ratio[o][voices - 1]) * slope) : 0;
            for (int v = 0; v < voices; ++v) {
                const double r = ratio[o][v], seat = voices > 1 ? start[v] * (o ? 0.7 : 1) : 0;
                double cycles = turn, fast = base * above * speed, strength = o ? 0 : index;
                for (int i = 0; i < n; ++i) {
                    for (int k = 0; k < times; ++k) {
                        const double place = cycles + k * part * fast;
                        double at = place * r + seat, moved = fast * r * part;
                        if (strength > 0) {
                            const double turned = place * r * s.fm_ratio;
                            at += strength * sine(turned);
                            if (rich && osc[o] != kWavetable) moved *= std::max(0.02, std::abs(1 + 2 * kPi * strength * s.fm_ratio * sine(turned + 0.25)));  // the speed right here
                        }
                        at -= whole(at);
                        double y = osc[o] == kWavetable
                            ? wavetable(*c.tables[o], band, shape + shape_step * i, at, moved * times, warps[o], amount + amount_step * i)
                            : wave(osc[o], at, std::min(moved, 0.5), shape + shape_step * i, noise);
                        y *= level_of(i);
                        const int j = times * i + k;
                        to[2 * j] += static_cast<float>(y * left[v]), to[2 * j + 1] += static_cast<float>(y * right[v]);
                    }
                    cycles += fast, fast *= faster, strength *= fm_fall;
                }
            }
        }
        if (doubled[0] || doubled[1])
            for (int side = 0; side < 2; ++side) {
                if (!halving) halver.begin(side, dense[side]);
                for (int i = 0; i < n; ++i) out[2 * i + side] += static_cast<float>(halver.tick(side, dense[4 * i + side], dense[4 * i + 2 + side]));
            }
        for (int i = 0; i < n; ++i) {
            if (s.sub > 0) { const auto low = static_cast<float>(0.5 * s.sub * sine(0.5 * track)); out[2 * i] += low, out[2 * i + 1] += low; }
            if (noisy > 0) out[2 * i] += static_cast<float>(0.35 * noisy * noise.next()), out[2 * i + 1] += static_cast<float>(0.35 * noisy * noise.next());
            track += base * speed, track2 += base * second * speed, speed *= faster;
        }
    }
};

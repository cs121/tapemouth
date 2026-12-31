// A board with six places for twelve pedals. Their order is their sound: drag a pedal to another place.
#include "mixing.h"

namespace tapemouth {
namespace {
constexpr int kSlots = 6;
enum Pedal { empty, gate, squeeze, wah, overdrive, distortion, fuzz, octaver, chorus, phaser, tremolo, echo, spring, pedals };
struct Dial { const char* name; juce::String (*text)(float); };
struct Look_ { const char* name; uint32_t colour; std::array<Dial, 3> dials; std::array<float, 3> start; };

float speed(float x) { return 0.1f * std::pow(100.f, x); }
float wait(float x) { return 0.04f * std::pow(22.5f, x); }
juce::String percent(float x) { return juce::String(juce::roundToInt(100 * x)) + " %"; }
juce::String hertzText(float x) { return juce::String(speed(x), speed(x) < 1 ? 2 : 1) + " Hz"; }
juce::String timeText(float x) { return juce::String(juce::roundToInt(1000 * wait(x))) + " ms"; }
juce::String gateText(float x) { return juce::String(juce::roundToInt(-80 + 60 * x)) + " dB"; }

const std::array<Look_, pedals> kPedals{{
    {"Empty", kLine, {{{"", percent}, {"", percent}, {"", percent}}}, {0.5f, 0.5f, 0.5f}},
    {"Gate", 0xffb8c4ca, {{{"Threshold", gateText}, {"Release", percent}, {"Range", percent}}}, {0.35f, 0.35f, 1}},
    {"Squeeze", 0xffd9e07a, {{{"Sustain", percent}, {"Attack", percent}, {"Level", percent}}}, {0.5f, 0.3f, 0.5f}},
    {"Wah", 0xffff9d8a, {{{"Position", percent}, {"Peak", percent}, {"Touch", percent}}}, {0.3f, 0.5f, 0.5f}},
    {"Overdrive", kMint, {{{"Drive", percent}, {"Tone", percent}, {"Level", percent}}}, {0.45f, 0.5f, 0.5f}},
    {"Distortion", kAmber, {{{"Drive", percent}, {"Tone", percent}, {"Level", percent}}}, {0.55f, 0.5f, 0.5f}},
    {"Fuzz", 0xfff07878, {{{"Fuzz", percent}, {"Tone", percent}, {"Level", percent}}}, {0.65f, 0.45f, 0.5f}},
    {"Octave", kViolet, {{{"Down", percent}, {"Up", percent}, {"Dry", percent}}}, {0.6f, 0, 0.8f}},
    {"Chorus", kBlue, {{{"Rate", hertzText}, {"Depth", percent}, {"Mix", percent}}}, {0.42f, 0.5f, 0.5f}},
    {"Phaser", 0xfff0a0d8, {{{"Rate", hertzText}, {"Depth", percent}, {"Feedback", percent}}}, {0.3f, 0.7f, 0.4f}},
    {"Tremolo", kCyan, {{{"Rate", hertzText}, {"Depth", percent}, {"Edge", percent}}}, {0.83f, 0.6f, 0.2f}},
    {"Echo", 0xff7fd0a0, {{{"Time", timeText}, {"Repeats", percent}, {"Mix", percent}}}, {0.7f, 0.4f, 0.35f}},
    {"Spring", 0xffc0a890, {{{"Length", percent}, {"Tone", percent}, {"Mix", percent}}}, {0.5f, 0.5f, 0.3f}},
}};

// Twice the rate and back without a wait: chains of all-passes instead of a long filter.
struct Doubler {
    static constexpr std::array<float, 6> a{0.036681502f, 0.274631759f, 0.561098970f, 0.769741834f, 0.892260818f, 0.962094548f};
    static constexpr std::array<float, 6> b{0.136547625f, 0.423138617f, 0.677540050f, 0.839889625f, 0.931541960f, 0.987816371f};
    struct Chain {
        float in[6]{}, out[6]{};
        float tick(const std::array<float, 6>& k, float x) {
            for (size_t i = 0; i < 6; ++i) {
                const float y = k[i] * (x - out[i]) + in[i];
                in[i] = x, out[i] = y, x = y;
            }
            return x;
        }
    } up[2], down[2];
    template<class F> float run(float x, F&& f) {
        const float first = f(up[0].tick(a, x)), second = f(up[1].tick(b, x));
        return 0.5f * (down[0].tick(a, second) + down[1].tick(b, first));
    }
};

class Stompboxes final : public Effect {
    struct Slot {
        const float *pedal = nullptr, *on = nullptr;
        std::array<const float*, 3> dial{};
        int now = empty;
        float blend = 0;             // 0 bypassed, 1 played
        std::vector<Stereo> line;
        size_t at = 0, age = 0;      // how much of the line belongs to the present pedal, older sound counts as silence
        float s[2][24]{};            // whatever a pedal has to remember, per channel
        float env = 0, gain = 1, phase = 0, sign[2]{1, 1}, place = 0, late = 0;
        bool above[2]{};
        Doubler outer[2], inner[2][2];
        std::atomic<float> light{0};
        void clear() {
            age = 0;
            for (auto& row : s) for (auto& x : row) x = 0;
            env = 0, gain = 1, phase = 0, sign[0] = sign[1] = 1, place = 0, late = 0, above[0] = above[1] = false;
            for (auto& d : outer) d = {};
            for (auto& row : inner) for (auto& d : row) d = {};
        }
    };
    std::array<Slot, kSlots> slots_;
    const float& input = knob("input", "Input", 0, 2, 0, {.help = "A guitar on one channel of a stereo recording plays on both sides with Left or Right.", .choices = {"Stereo", "Left", "Right"}});
    const float& trim = knob("trim", "Trim", -24, 24, 0, {.step = 0.1f, .unit = "dB", .help = "Loudness before the first pedal. Drives answer to it like to the volume of the guitar."});

    void prepare() override { for (auto& s : slots_) s.line.assign(size_t(juce::nextPowerOfTwo(int(rate) + 16)), {}); }
    void silence() override {
        for (auto& s : slots_) s.clear(), s.now = int(*s.pedal), s.blend = *s.on > 0.5f && s.now ? 1.f : 0.f, s.light.store(0);
    }
    float pole(float hz) const { return 1 - std::exp(-tau * std::min(hz, 0.4f * rate) / rate); }
    float quick(float seconds) const { return 1 - std::exp(-1 / (seconds * rate)); }
    static float lp(float& s, float a, float x) { return s += a * (x - s); }
    static float read(const Slot& s, float back, int c) {
        const size_t mask = s.line.size() - 1;
        const auto whole_ = size_t(back);
        if (whole_ + 1 > s.age) return 0;
        const float t = back - float(whole_);
        const auto &p = s.line[(s.at - whole_) & mask], &q = s.line[(s.at - whole_ - 1) & mask];
        return c ? p.right + t * (q.right - p.right) : p.left + t * (q.left - p.left);
    }
    static void step_(Slot& s) { s.at = (s.at + 1) & (s.line.size() - 1), ++s.age; }
    template<class F> static float bent(Slot& s, int c, float x, F&& f) {  // at four times the rate
        return s.outer[c].run(x, [&](float y) { return s.inner[c][0].run(y, f); });
    }
    // As loud as before for a guitar at the usual level, however far it is driven.
    static float even(float g) { return 0.14f / std::tanh(0.14f * g); }

    void play(Slot& s, float* l, float* r, int n) {
        const float a = *s.dial[0], b = *s.dial[1], c = *s.dial[2];
        const auto both = [&](auto&& f) { for (int i = 0; i < n; ++i) f(i); };
        float shine = 0;
        switch (s.now) {
            case gate: {
                const float open = gainOf(-80 + 60 * a), shut = 0.6f * open, rest = 1 - c, up = quick(0.001f), down = quick(0.02f + 0.5f * b * b), hold = std::exp(-1 / (0.025f * rate));
                both([&](int i) {
                    s.env = std::max({std::abs(l[i]), std::abs(r[i]), s.env * hold});
                    if (s.env > open) s.above[0] = true; else if (s.env < shut) s.above[0] = false;
                    const float goal = s.above[0] ? 1.f : rest;
                    s.gain += (goal > s.gain ? up : down) * (goal - s.gain);
                    l[i] *= s.gain, r[i] *= s.gain;
                });
                shine = s.gain;
                break;
            }
            case squeeze: {
                const float top = gainOf(-14 - 30 * a), up = quick(0.0008f + 0.03f * b), down = quick(0.16f), power = 0.82f, makeup = gainOf(2 + 11 * a + 24 * (c - 0.5f));
                both([&](int i) {
                    const float x = std::max(std::abs(l[i]), std::abs(r[i]));
                    s.env += (x > s.env ? up : down) * (x - s.env);
                    const float g = s.env > top ? std::pow(top / s.env, power) : 1.f;
                    l[i] *= g * makeup, r[i] *= g * makeup;
                    shine = 1 - g;
                });
                break;
            }
            case wah: {
                const float up = quick(0.006f), down = quick(0.12f), q = 0.42f - 0.34f * b;
                both([&](int i) {
                    const float x = std::max(std::abs(l[i]), std::abs(r[i]));
                    s.env += (x > s.env ? up : down) * (x - s.env);
                    const float place = std::clamp(a + 1.6f * c * std::min(0.7f, 2.4f * s.env), 0.f, 1.f);
                    s.place += 0.004f * (place - s.place);
                    if (i % 4 == 0) s.late = 2 * std::sin(tau / 2 * std::min(0.16f, 380 * std::pow(6.2f, s.place) / rate));
                    for (int k = 0; k < 2; ++k) {
                        auto* m = s.s[k];
                        float& x_ = k ? r[i] : l[i];
                        const float high = x_ - m[0] - q * m[1];
                        m[1] += s.late * high, m[0] += s.late * m[1];
                        m[1] = std::clamp(m[1], -8.f, 8.f);
                        x_ = 0.95f * (0.9f * m[1] * (0.35f + q) * 1.9f + 0.22f * m[0]);
                    }
                    shine = s.place;
                });
                break;
            }
            case overdrive: case distortion: case fuzz: {
                const bool soft = s.now == overdrive, wild = s.now == fuzz;
                const float g = gainOf(soft ? 6 + 34 * a : wild ? 20 + 40 * a : 14 + 42 * a), out = even(soft ? 0.7f * g : g) * gainOf(30 * (c - 0.5f)) * (wild ? 0.8f : 1.f);
                const float thin = pole(soft ? 420.f : wild ? 60.f : 130.f), dull = pole(soft ? 7000.f : 9000.f), middle = pole(soft ? 900.f : 700.f), still = pole(15);
                const float bright = gainOf(20 * (b - 0.5f)), dark = 1 / bright, round = pole(wild ? 4200.f : soft ? 5200.f : 6200.f);
                both([&](int i) {
                    for (int k = 0; k < 2; ++k) {
                        auto* m = s.s[k];
                        float& x = k ? r[i] : l[i];
                        const float low = lp(m[0], thin, x);
                        const float v = soft ? low * std::min(g, 2.f) + (x - low) * g : (x - low) * g + (wild ? 0.6f * low * g : 0.25f * low * g);
                        float y = bent(s, k, lp(m[1], dull, v), [&](float u) {
                            if (soft) return u > 0 ? std::tanh(u) : 0.8f * std::tanh(u / 0.8f);
                            if (!wild) return std::clamp(u / (1 + 0.3f * std::abs(u)) * 1.2f, -1.f, 1.f);
                            const float w = u + 0.35f;  // one side collapses first
                            return w > 0 ? std::min(w, 1.f) - 0.35f : std::max(1.6f * w, -0.75f) - 0.35f;
                        });
                        y -= lp(m[2], still, y);
                        y = lp(m[4], round, lp(m[3], round, y));
                        const float below = lp(m[5], middle, y);
                        x = out * (dark * below + bright * (y - below)) * (soft ? 1.3f : wild ? 0.75f : 0.65f);
                    }
                    shine = std::min(1.f, std::abs(l[i] / out));
                });
                break;
            }
            case octaver: {
                const float deep = pole(260), half = pole(170), still = pole(200), fall = std::exp(-1 / (0.05f * rate));
                both([&](int i) {
                    for (int k = 0; k < 2; ++k) {
                        auto* m = s.s[k];
                        float& x = k ? r[i] : l[i];
                        const float y = lp(m[3], deep, lp(m[2], deep, lp(m[1], deep, lp(m[0], deep, x))));
                        m[4] = std::max(std::abs(y), m[4] * fall);
                        if (!s.above[k] && y > 0.03f * m[4]) s.above[k] = true, s.sign[k] = -s.sign[k];
                        else if (s.above[k] && y < -0.03f * m[4]) s.above[k] = false;
                        const float down = lp(m[6], half, lp(m[5], half, y * s.sign[k]));
                        float up = std::abs(x);
                        up -= lp(m[7], still, up);
                        x = c * x + 3.2f * a * down + 1.7f * b * up;
                    }
                });
                shine = a;
                break;
            }
            case chorus: {
                const float step = speed(a) / rate * 0.6f, wide = 0.0045f * b * rate, dull = pole(6500);
                both([&](int i) {
                    s.line[s.at] = {l[i], r[i]};
                    s.phase += step, s.phase -= float(int(s.phase));
                    for (int k = 0; k < 2; ++k) {
                        const float swing = 0.5f + 0.5f * std::sin(tau * (s.phase + 0.25f * float(k)));
                        const float wet = lp(s.s[k][0], dull, read(s, 0.006f * rate + wide * swing, k));
                        float& x = k ? r[i] : l[i];
                        x = (1 - 0.45f * c) * x + 0.9f * c * wet;
                    }
                    step_(s);
                });
                shine = 0.5f + 0.5f * std::sin(tau * s.phase);
                break;
            }
            case phaser: {
                const float step = 0.5f * speed(a) / rate, back = 0.75f * c;
                both([&](int i) {
                    s.phase += step, s.phase -= float(int(s.phase));
                    for (int k = 0; k < 2; ++k) {
                        auto* m = s.s[k];
                        if (i % 4 == 0) {
                            const float w = 0.5f - 0.5f * std::cos(tau * (s.phase + 0.08f * float(k))), t = std::tan(tau / 2 * std::min(0.2f, 300 * std::pow(9.f, b * w) / rate));
                            m[20] = (t - 1) / (t + 1);
                        }
                        float& x = k ? r[i] : l[i];
                        float y = x + back * std::clamp(m[21], -2.f, 2.f);
                        for (int q = 0; q < 6; ++q) {
                            const float z = m[20] * y + m[q];
                            m[q] = y - m[20] * z, y = z;
                        }
                        m[21] = y;
                        x = 0.62f * (x + y);
                    }
                });
                shine = 0.5f - 0.5f * std::cos(tau * s.phase);
                break;
            }
            case tremolo: {
                const float step = speed(a) / rate, edge = 1 + 8 * c * c, scale = 1 / std::tanh(edge), smooth = quick(0.002f);
                both([&](int i) {
                    s.phase += step, s.phase -= float(int(s.phase));
                    const float g = 1 - b * (0.5f - 0.5f * scale * std::tanh(edge * std::sin(tau * s.phase)));
                    s.gain += smooth * (g - s.gain);
                    l[i] *= s.gain * (1 + 0.3f * b), r[i] *= s.gain * (1 + 0.3f * b);
                });
                shine = s.gain;
                break;
            }
            case echo: {
                const float goal = wait(a) * rate, dull = pole(3000), thin = pole(140), back = 0.95f * b;
                both([&](int i) {
                    if (s.late <= 0) s.late = goal;
                    s.late += std::clamp(0.0004f * (goal - s.late), -0.5f, 0.5f);  // the tape changes its speed
                    float wet[2];
                    for (int k = 0; k < 2; ++k) {
                        auto* m = s.s[k];
                        float y = lp(m[0], dull, read(s, s.late + 0.0004f * rate * (1 + std::sin(tau * s.phase)), k));
                        y -= lp(m[1], thin, y);
                        wet[k] = std::tanh(1.1f * y);
                    }
                    s.phase += 0.7f / rate, s.phase -= float(int(s.phase));
                    s.line[s.at] = {l[i] + back * wet[0], r[i] + back * wet[1]};
                    step_(s);
                    l[i] += 1.2f * c * wet[0], r[i] += 1.2f * c * wet[1];
                    shine = std::max(shine, std::min(1.f, 4 * std::abs(wet[0])));
                });
                break;
            }
            case spring: {
                // Two springs. High tones run ahead of the low ones, that makes the chirp.
                const float back = 0.45f + 0.42f * a, dull = pole(1800 + 4200 * b), thin = pole(160), first = 0.0331f * rate, second = 0.0413f * rate;
                const int apart = std::max(1, int(rate / 24000));
                const size_t mask = s.line.size() - 1;
                // The chain of all-passes lives at the far end of the same memory.
                both([&](int i) {
                    const float in = 0.5f * (l[i] + r[i]);
                    float wet[2];
                    for (int k = 0; k < 2; ++k) {
                        auto* m = s.s[k];
                        float y = read(s, k ? second : first, k);
                        y = lp(m[0], dull, y), y -= lp(m[1], thin, y);
                        wet[k] = y;
                    }
                    float x[2]{0.6f * in + back * wet[1], 0.6f * in - back * wet[0]};
                    for (int q = 0; q < 24; ++q) {  // each stage reads its own past, a fixed distance apart
                        const size_t from = (s.at + mask + 1 - size_t(0.5f * rate) - size_t(64 * q)) & mask, past = (from - size_t(apart)) & mask;
                        const auto old = s.age < size_t(apart) ? Stereo{} : s.line[past];
                        const float yl = x[0] - 0.6f * old.left, yr = x[1] - 0.6f * old.right;
                        s.line[from] = {yl, yr};
                        x[0] = old.left + 0.6f * yl, x[1] = old.right + 0.6f * yr;
                    }
                    s.line[s.at] = {x[0], x[1]};
                    step_(s);
                    l[i] += 1.8f * c * wet[0], r[i] += 1.8f * c * (0.6f * wet[1] + 0.4f * wet[0]);
                    shine = std::max(shine, std::min(1.f, 5 * std::abs(wet[0])));
                });
                break;
            }
            default: break;
        }
        s.light.store(std::max(shine, s.light.load(std::memory_order_relaxed) * 0.98f), std::memory_order_relaxed);
    }
    void render(float* l, float* r, int n) override {
        const float g = gainOf(trim), ramp = 1 / (0.008f * rate);
        for (int i = 0; i < n; ++i) {
            const float a = g * (input > 1.5f ? r[i] : l[i]), b = g * (input > 0.5f && input < 1.5f ? l[i] : r[i]);
            l[i] = a, r[i] = b;
        }
        for (auto& s : slots_) {
            const int wanted = int(*s.pedal);
            const bool on = *s.on > 0.5f && wanted == s.now && s.now != empty;
            if (s.blend <= 0 && !on) {
                if (wanted != s.now) s.now = wanted, s.clear();
                continue;
            }
            std::array<float, kTick> dl, dr;
            std::copy(l, l + n, dl.begin()), std::copy(r, r + n, dr.begin());
            play(s, l, r, n);
            for (int i = 0; i < n; ++i) {
                s.blend = std::clamp(s.blend + (on ? ramp : -ramp), 0.f, 1.f);
                l[i] = dl[size_t(i)] + s.blend * (l[i] - dl[size_t(i)]), r[i] = dr[size_t(i)] + s.blend * (r[i] - dr[size_t(i)]);
            }
            if (s.blend <= 0) s.clear();
        }
        for (int i = 0; i < n; ++i) for (float* x : {l, r}) if (std::abs(x[i]) > 4) x[i] = std::copysign(4.f, x[i]);
    }

    // The pedals themselves. Their dials below are ordinary ones, so that curves and automation can turn them.
    class Board final : public Display {
        Stompboxes& owner;
        std::array<std::array<Field*, 3>, kSlots> dials;
        std::array<int, kSlots> known{};
        std::array<float, kSlots> glow{};
        int carried = -1, over = -1;
        juce::Point<float> where;
        bool foot = false;
        static juce::String id(int slot, const char* what) { return "slot" + juce::String(slot + 1) + what; }
        float wide() const { return float(getWidth()) / kSlots; }
        juce::Rectangle<float> box(int i) const { return {float(i) * wide() + 4, 4, wide() - 8, float(getHeight()) - 8}; }
        juce::Rectangle<float> pedalButton(int i) const { return juce::Rectangle<float>(46, 46).withCentre({box(i).getCentreX(), box(i).getBottom() - 38}); }
        int at(float x) const { return std::clamp(int(x / wide()), 0, kSlots - 1); }
        void put(const juce::String& name, float v) const {
            auto& p = *editor.find(name);
            if (p.get() == v) return;
            p.beginChangeGesture();
            p.setValueNotifyingHost(p.convertTo0to1(v));
            p.endChangeGesture();
        }
        void choose(int slot, int pedal) const {
            editor.remember();
            put(id(slot, "Pedal"), float(pedal));
            put(id(slot, "On"), 1);
            constexpr std::array<const char*, 3> names{"A", "B", "C"};
            for (size_t k = 0; k < 3; ++k) put(id(slot, names[k]), kPedals[size_t(pedal)].start[k]);
        }
        // Moves a pedal and pushes the others aside. What moves its dials goes with it.
        void move(int from, int to) const {
            if (from == to) return;
            editor.remember();
            constexpr std::array<const char*, 5> all{"Pedal", "On", "A", "B", "C"};
            std::array<int, kSlots> order;
            for (int i = 0; i < kSlots; ++i) order[size_t(i)] = i;
            const int step = from < to ? 1 : -1;
            for (int i = from; i != to; i += step) std::swap(order[size_t(i)], order[size_t(i + step)]);
            std::array<std::array<float, 5>, kSlots> old;
            for (int i = 0; i < kSlots; ++i) for (size_t k = 0; k < 5; ++k) old[size_t(i)][k] = editor.find(id(i, all[k]))->get();
            std::array<float, Motion::slots> aims;
            for (int m = 0; m < Motion::slots; ++m) {
                aims[size_t(m)] = editor.slot(m, Editor::aim).get();
                for (int i = 0; i < kSlots; ++i) for (size_t k = 2; k < 5; ++k)
                    if (int(editor.slot(m, Editor::aim).get()) == Control::codeOf(id(order[size_t(i)], all[k]))) aims[size_t(m)] = float(Control::codeOf(id(i, all[k])));
            }
            for (int i = 0; i < kSlots; ++i) for (size_t k = 0; k < 5; ++k) put(id(i, all[k]), old[size_t(order[size_t(i)])][k]);
            for (int m = 0; m < Motion::slots; ++m) {
                auto& p = editor.slot(m, Editor::aim);
                if (p.get() == aims[size_t(m)]) continue;
                p.beginChangeGesture();
                p.setValueNotifyingHost(p.convertTo0to1(aims[size_t(m)]));
                p.endChangeGesture();
            }
        }
        void menu(int slot) {
            juce::PopupMenu m;
            for (int i = 0; i < pedals; ++i) m.addItem(i + 1, i ? kPedals[size_t(i)].name : "Remove", i || known[size_t(slot)], i == known[size_t(slot)]);
            m.setLookAndFeel(&getLookAndFeel());
            m.showMenuAsync(juce::PopupMenu::Options().withTargetScreenArea(localAreaToGlobal(box(slot).toNearestInt())), [self = juce::Component::SafePointer<Board>(this), slot](int id_) {
                if (self && id_) self->choose(slot, id_ - 1);
            });
        }
    public:
        Board(Editor& e, Stompboxes& o, const std::array<std::array<Field*, 3>, kSlots>& fields) : Display(e), owner(o), dials(fields) {
            help = "Click a pedal to choose another one, step on its switch to turn it on or off, drag it to another place. The sound runs from left to right.";
            known.fill(-1);
        }
        void refresh() override {
            for (int i = 0; i < kSlots; ++i) {
                const int now = int(editor.find(id(i, "Pedal"))->get());
                glow[size_t(i)] = owner.slots_[size_t(i)].light.load();
                if (now == known[size_t(i)]) continue;
                known[size_t(i)] = now;
                for (size_t k = 0; k < 3; ++k) {
                    auto& f = *dials[size_t(i)][k];
                    const auto& d = kPedals[size_t(now)].dials[k];
                    f.caption = d.name, f.reading = d.text;
                    f.setVisible(now != empty), f.recolour(kPedals[size_t(now)].colour);
                    f.refresh(), f.repaint();
                }
            }
            repaint();
        }
        void paint(juce::Graphics& g) override {
            for (int i = 0; i < kSlots; ++i) {
                const int what = std::max(0, known[size_t(i)]);
                const auto& look = kPedals[size_t(what)];
                const bool on = editor.find(id(i, "On"))->get() > 0.5f;
                if (i + 1 < kSlots) { g.setColour(juce::Colour(kLine)); g.fillRect(box(i).getRight(), box(i).getY() + 34, 8.f, 3.f); }
                if (carried == i && over >= 0) continue;
                draw(g, box(i), look, what, on, glow[size_t(i)], over == i && carried != i);
            }
            if (carried >= 0 && over >= 0) {
                const auto& look = kPedals[size_t(std::max(0, known[size_t(carried)]))];
                draw(g, box(carried).withCentre({where.x, box(carried).getCentreY() - 4}), look, known[size_t(carried)], editor.find(id(carried, "On"))->get() > 0.5f, 0, true);
            }
        }
        static void draw(juce::Graphics& g, juce::Rectangle<float> b, const Look_& look, int what, bool on, float light, bool marked) {
            const auto ink = juce::Colour(look.colour);
            if (what == empty) {
                g.setColour(juce::Colour(marked ? kText : kLine));
                g.drawRoundedRectangle(b.reduced(1), 10, marked ? 2.f : 1.2f);
                write(g, b.toNearestInt(), "+", 34, juce::Colour(kQuiet));
                return;
            }
            g.setGradientFill({ink.withMultipliedBrightness(on ? 0.62f : 0.32f), b.getX(), b.getY(), ink.withMultipliedBrightness(on ? 0.38f : 0.2f), b.getX(), b.getBottom(), false});
            g.fillRoundedRectangle(b, 10);
            g.setColour(marked ? juce::Colour(kText) : ink.withAlpha(on ? 0.9f : 0.4f));
            g.drawRoundedRectangle(b.reduced(0.7f), 10, marked ? 2.2f : 1.4f);
            const juce::Rectangle<float> plate(b.getX() + 10, b.getY() + 12, b.getWidth() - 20, 34);
            g.setColour(juce::Colour(kBack).withAlpha(0.55f)), g.fillRoundedRectangle(plate, 5);
            write(g, plate.toNearestInt(), look.name, 17, juce::Colour(kText).withAlpha(on ? 1.f : 0.6f), juce::Justification::centred, true);
            const auto lamp = juce::Rectangle<float>(11, 11).withCentre({b.getCentreX(), b.getY() + 66});
            g.setColour(on ? juce::Colour(0xffff6a5a).withAlpha(0.55f + 0.45f * std::clamp(light, 0.f, 1.f)) : juce::Colour(0xff301a1a)), g.fillEllipse(lamp);
            if (on) g.setColour(juce::Colour(0xffff6a5a).withAlpha(0.22f)), g.fillEllipse(lamp.expanded(5));
            const auto button = juce::Rectangle<float>(46, 46).withCentre({b.getCentreX(), b.getBottom() - 38});
            g.setGradientFill({juce::Colour(0xffd4dde1), button.getX(), button.getY(), juce::Colour(0xff5d6a72), button.getRight(), button.getBottom(), false});
            g.fillEllipse(button);
            g.setColour(juce::Colour(kBack).withAlpha(0.6f)), g.drawEllipse(button.reduced(6), 1.5f);
        }
        void mouseDown(const juce::MouseEvent& e) override {
            carried = at(e.position.x), over = -1;
            foot = known[size_t(carried)] != empty && pedalButton(carried).contains(e.position);
            if (!foot) return;
            auto& p = *editor.find(id(carried, "On"));
            editor.edit(p, 1 - p.get());
            carried = -1;
        }
        void mouseDrag(const juce::MouseEvent& e) override {
            if (carried < 0 || known[size_t(carried)] == empty || (over < 0 && e.getDistanceFromDragStart() < 8)) return;
            where = e.position, over = at(e.position.x);
            repaint();
        }
        void mouseUp(const juce::MouseEvent& e) override {
            const int from = carried, to = over;
            carried = over = -1;
            if (from >= 0 && to >= 0) move(from, to);
            else if (from >= 0 && !foot && e.getDistanceFromDragStart() < 8) menu(from);
        }
    };
    Design design() const override {
        return {1000, 556, {
            {"Board", {16, 64, 968, 340}, kCyan, {}},
            {"Input", {16, 416, 478, 104}, kBlue, {}},
            {"Output", {506, 416, 478, 104}, kAmber, {}},
        }, {}};
    }
    void displays(Editor& e) override {
        std::array<std::array<Field*, 3>, kSlots> fields;
        const int wide = 944 / kSlots;
        for (int i = 0; i < kSlots; ++i) {
            constexpr std::array<const char*, 3> names{"A", "B", "C"};
            for (int k = 0; k < 3; ++k) fields[size_t(i)][size_t(k)] = &e.field("slot" + juce::String(i + 1) + names[size_t(k)], kCyan, {28 + i * wide + 2 + k * 51, 312, 50, 84});
        }
        e.show(std::make_unique<Board>(e, *this, fields), {28, 92, 6 * wide, 214});
        e.field("input", kBlue, {80, 436, 130, 80}), e.field("trim", kBlue, {290, 436, 130, 80});
        e.field("mix", kAmber, {570, 436, 130, 80}), e.field("level", kAmber, {780, 436, 130, 80});
    }
    struct On { int pedal; double a, b, c; };
    static Values board(std::initializer_list<On> list, Values more = {}) {
        int i = 0;
        for (const auto& p : list) {
            const auto id = "slot" + juce::String(++i);
            more.insert(more.end(), {{id + "Pedal", p.pedal}, {id + "A", p.a}, {id + "B", p.b}, {id + "C", p.c}});
        }
        for (; i < kSlots;) more.emplace_back("slot" + juce::String(++i) + "Pedal", empty);
        return more;
    }
    std::vector<Preset> presets() const override {
        return {
            {"Clean/Chorus and Spring", {}},
            {"Clean/Country Snap", board({{squeeze, 0.6, 0.4, 0.5}, {echo, 0.35, 0.15, 0.3}, {spring, 0.3, 0.6, 0.2}})},
            {"Clean/Wide Ballad", board({{squeeze, 0.45, 0.3, 0.5}, {chorus, 0.35, 0.6, 0.6}, {echo, 0.8, 0.45, 0.35}, {spring, 0.6, 0.5, 0.3}})},
            {"Drive/Blues Corner", board({{overdrive, 0.4, 0.45, 0.5}, {spring, 0.4, 0.45, 0.25}})},
            {"Drive/Two in a Row", board({{gate, 0.3, 0.3, 1}, {overdrive, 0.35, 0.6, 0.6}, {distortion, 0.45, 0.45, 0.5}, {echo, 0.72, 0.3, 0.2}})},
            {"Bass/Octave Bass", board({{squeeze, 0.5, 0.35, 0.5}, {octaver, 0.6, 0, 0.8}, {overdrive, 0.25, 0.35, 0.5}})},
            {"Funk/Touch Wah", board({{squeeze, 0.45, 0.2, 0.55}, {wah, 0.15, 0.6, 0.75}, {spring, 0.25, 0.5, 0.15}})},
            {"Funk/Wah on the Wheel", routed(board({{wah, 0.05, 0.6, 0}, {overdrive, 0.3, 0.55, 0.5}}), {{Motion::wheel, "slot1A", 0.9}})},
            {"Vintage/Fuzz 67", board({{fuzz, 0.75, 0.4, 0.5}, {phaser, 0.25, 0.75, 0.35}, {echo, 0.75, 0.4, 0.3}})},
            {"Vintage/Surf Night", board({{tremolo, 0.86, 0.6, 0.15}, {spring, 0.8, 0.65, 0.55}})},
            {"Vintage/Swirling Keys", board({{overdrive, 0.2, 0.45, 0.5}, {phaser, 0.35, 0.8, 0.55}, {chorus, 0.5, 0.4, 0.4}})},
            {"Modern/Tight Metal", board({{gate, 0.55, 0.12, 1}, {overdrive, 0.15, 0.7, 0.65}, {distortion, 0.75, 0.55, 0.48}})},
            {"Modern/Cloud Lead", board({{squeeze, 0.6, 0.3, 0.5}, {distortion, 0.5, 0.45, 0.45}, {chorus, 0.3, 0.7, 0.5}, {echo, 0.82, 0.6, 0.45}, {spring, 0.8, 0.5, 0.35}})},
            {"Modern/Stutter Synth", routed(board({{fuzz, 0.4, 0.6, 0.58}, {tremolo, 0.95, 0.9, 0.9}, {echo, 0.6, 0.5, 0.45}}), {{Motion::curve1, "slot2A", -0.25}})},
        };
    }
public:
    Stompboxes() : Effect(JucePlugin_Name, {.effect = true, .midi = true}) {
        juce::StringArray names;
        for (const auto& p : kPedals) names.add(p.name);
        constexpr std::array<int, kSlots> first{squeeze, chorus, spring, empty, empty, empty};
        for (int i = 0; i < kSlots; ++i) {
            const auto id = "slot" + juce::String(i + 1), name = "Pedal " + juce::String(i + 1);
            auto& s = slots_[size_t(i)];
            const auto& look = kPedals[size_t(first[size_t(i)])];
            s.pedal = &knob(id + "Pedal", name, 0, pedals - 1, float(first[size_t(i)]), {.help = "Which pedal stands here.", .choices = names});
            s.on = &knob(id + "On", name + " On", 0, 1, 1, {.help = "Turns the pedal on or off.", .choices = kOffOn});
            constexpr std::array<const char*, 3> dials{"A", "B", "C"};
            constexpr std::array<const char*, 3> which{"First dial of the pedal above it.", "Second dial of the pedal above it.", "Third dial of the pedal above it."};
            for (size_t k = 0; k < 3; ++k) s.dial[k] = &knob(id + dials[k], name + " Dial " + dials[k], 0, 1, look.start[k], {.label = dials[k], .help = which[k]});
        }
        namePreset("Chorus and Spring");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::Stompboxes(); }

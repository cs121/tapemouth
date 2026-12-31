// Multiplies the sound with a tone or moves all its frequencies by the same distance: bells, robots, endless stairs.
#include "mixing.h"
#include "pitch.h"

namespace tapemouth {
namespace {
enum Mode { ring, upward, downward, apart };

class RingShifter final : public Effect {
    const float& mode = knob("mode", "Mode", 0, 3, ring, {.help = "Ring gives sum and difference with the tone. Up and Down move every frequency by the same distance. Up + Down goes both ways, one per side.",
                                                          .choices = {"Ring", "Up", "Down", "Up + Down"}});
    const float& frequency = knob("tone", "Frequency", 0.1f, 5000, 220, {.step = 0.01f, .skew = 0.25f, .unit = "Hz", .help = "The tone or the distance. Below 20 Hz it beats, above it changes the sound."});
    const float& fine = knob("fine", "Fine", -10, 10, 0, {.step = 0.01f, .unit = "Hz", .help = "Small steps, for slow beating.", .text = [](float v) { return juce::String(v, 2) + " Hz"; }});
    const float& follow_ = knob("follow", "Follow", 0, 1, 0, {.help = "The tone goes along with the melody of a single voice, so that the character stays the same on every note."});
    const float& carrier = knob("carrier", "Carrier", 0, 1, 0, {.help = "Ring multiplies with the built-in tone or with the side chain.", .choices = {"Tone", "Side Chain"}});
    const float& edge = knob("edge", "Edge", 0, 1, 0, {.help = "Turns the tone from a sine into a square. Only for Ring."});
    const float& spread = knob("spread", "Spread", -1, 1, 0, {.help = "Moves left and right differently. The sound wanders between them."});
    const float& feedback = knob("feedback", "Feedback", 0, 0.95f, 0, {.help = "Sends the result through again. With Up or Down it climbs or falls in stairs."});
    const float& wait_ = knob("time", "Time", 1, 1000, 120, {.step = 0.1f, .skew = 0.4f, .unit = "ms", .help = "The way of the feedback: short is a resonance, long are echoes."});
    const float& dull = knob("dull", "High Cut", 500, 20000, 14000, {.step = 1, .skew = 0.4f, .unit = "Hz", .help = "Makes the result darker, with feedback more every time."});
    static constexpr std::array<float, 4> kOne{0.6923878f, 0.9360654322959f, 0.9882295226860f, 0.9987488452737f}, kTwo{0.4021921162426f, 0.8561710882420f, 0.9722909545651f, 0.9952884791278f};
    struct Quarter {  // two copies a quarter turn apart
        float x[8][2]{}, y[8][2]{}, last = 0;
        Stereo tick(float in) {
            const auto chain = [&](float v, const std::array<float, 4>& k, int from) {
                for (int i = 0; i < 4; ++i) {
                    auto *p = x[from + i], *q = y[from + i];
                    const float a = k[size_t(i)] * k[size_t(i)], out = a * (v + q[1]) - p[1];
                    p[1] = p[0], p[0] = v, q[1] = q[0], q[0] = out, v = out;
                }
                return v;
            };
            const float one = last, two = chain(in, kTwo, 4);
            last = chain(in, kOne, 0);
            return {one, two};
        }
    } quarters[2];
    std::vector<Stereo> line;
    size_t at = 0;
    double phase[2]{};
    float dark[2]{}, still[2]{}, late = 0, heard = 220, sure = 220, keyLoud = 0;
    PitchFinder finder;
    Tap tap;
    std::atomic<float> shown{220};

    void prepare() override { line.assign(size_t(juce::nextPowerOfTwo(int(1.02f * rate) + 16)), {}); finder.prepare(rate); tap.prepare(rate); }
    void silence() override {
        for (auto& q : quarters) q = {};
        std::fill(line.begin(), line.end(), Stereo{});
        at = 0, phase[0] = phase[1] = 0, dark[0] = dark[1] = still[0] = still[1] = 0, late = wait_ * 0.001f * rate, heard = sure = 220, keyLoud = 0;
        finder.reset(), tap.clear();
    }
    void render(float* l, float* r, int n) override {
        const int kind = int(mode);
        const bool other = carrier > 0.5f && kind == ring;
        const float top = 1 - std::exp(-tau * std::min(float(dull), 0.45f * rate) / rate), dc = 1 - std::exp(-tau * 12 / rate), glide = 1 - std::exp(-1 / (0.015f * rate));
        const float shape = 1 + 12 * edge * edge, scale = 1 / std::tanh(shape), goal = wait_ * 0.001f * rate;
        const float rise = 1 - std::exp(-1 / (0.004f * rate)), fall = 1 - std::exp(-1 / (0.3f * rate));
        const size_t mask = line.size() - 1;
        float now = frequency;
        for (int i = 0; i < n; ++i) {
            tap.put(Tap::before, i, l[i], r[i]);
            if (finder.push(0.5f * (l[i] + r[i])) && finder.clarity > 0.75f && finder.level > 0.002f) sure = finder.hertz;
            heard += glide * (sure - heard);
            now = std::clamp(frequency * (follow_ > 0 ? std::pow(heard / 220, float(follow_)) : 1.f) + fine, -10.f, 0.4f * rate);
            late += 0.0006f * (goal - late);
            const auto whole_ = size_t(late);
            const float t = late - float(whole_);
            const auto &p = line[(at - whole_) & mask], &q = line[(at - whole_ - 1) & mask];
            const float back[2]{p.left + t * (q.left - p.left), p.right + t * (q.right - p.right)}, in[2]{l[i], r[i]};
            if (other && key[0]) {  // the other track counts as a tone, not by its loudness
                const float a = std::max(std::abs(key[0][blockOffset + i]), std::abs(key[1][blockOffset + i]));
                keyLoud += (a > keyLoud ? rise : fall) * (a - keyLoud);
            }
            float out[2];
            for (int c = 0; c < 2; ++c) {
                const float hz = now * (1 + (c ? 0.5f : -0.5f) * spread * 0.1f) + (c ? 0.5f : -0.5f) * spread * 1.5f;
                phase[c] += hz / rate, phase[c] -= std::floor(phase[c]);
                const float angle = tau * float(phase[c]), x = in[c] + feedback * back[c];
                float y;
                if (kind == ring) {
                    const float tone_ = other ? (key[0] ? 1.5f * key[c][blockOffset + i] / std::max(0.01f, keyLoud) : 0.f) : 1.35f * (edge > 0 ? scale * std::tanh(shape * std::sin(angle)) * (1 - 0.25f * edge) : std::sin(angle));
                    y = x * tone_;
                } else {
                    const auto h = quarters[c].tick(x);
                    const float cosine = std::cos(angle) * h.left, sine_ = std::sin(angle) * h.right;
                    const bool rising = kind == upward || (kind == apart && c == 1);
                    y = rising ? cosine + sine_ : cosine - sine_;
                }
                dark[c] += top * (y - dark[c]), y = dark[c];
                still[c] += dc * (y - still[c]), y -= still[c];
                out[c] = std::abs(y) < 1.5f ? y : std::copysign(1.5f + std::tanh(std::abs(y) - 1.5f), y);
            }
            at = (at + 1) & mask;
            line[at] = {out[0], out[1]};
            l[i] = out[0], r[i] = out[1];
            tap.put(Tap::after, i, l[i], r[i]);
        }
        tap.done(n);
        shown.store(now, std::memory_order_relaxed);
    }
    double getTailLengthSeconds() const override { return 5; }

    class Picture final : public Pane {
        RingShifter& owner;
        Scan scan;
        Scan::Row in{}, out{};
    public:
        Picture(Editor& e, RingShifter& o) : Pane(e), owner(o) {
            help = "Grey is the input, violet the result.";
            in.fill(-120), out.fill(-120);
        }
        void refresh() override {
            scan.read(owner.tap, Tap::before, Tap::after);
            scan.show(in, owner.tap.rate, false), scan.show(out, owner.tap.rate, true);
            repaint();
        }
        void paint(juce::Graphics& g) override { grid(g), level(g, out, kViolet, true), level(g, in, kQuiet, false); }
    };
    // The whole reach of the tone in one line, from a slow swell to a bell.
    class Ruler final : public Pane {
        RingShifter& owner;
        static constexpr float kLow = 0.1f, kHigh = 5000;
        float across(float hz) const override { return std::log(std::max(hz, kLow) / kLow) / std::log(kHigh / kLow) * float(getWidth()); }
        float along(float pixel) const override { return kLow * std::pow(kHigh / kLow, std::clamp(pixel / float(getWidth()), 0.f, 1.f)); }
        float moving = 220;
    public:
        Ruler(Editor& e, RingShifter& o) : Pane(e), owner(o) {
            help = "Drag to set the frequency. The thin line shows where curves, the level or the melody take it at the moment.";
            handles.push_back({.x = "tone", .y = {}, .colour = kText, .name = {}, .wheel = "tone", .toggle = {}});
        }
        void refresh() override { moving = std::max(kLow, std::abs(owner.shown.load())); repaint(); }
        void paint(juce::Graphics& g) override {
            field(g);
            const std::array<float, 5> edges{0.1f, 6, 30, 200, 5000};
            constexpr std::array<const char*, 4> names{"Swell", "Tremolo", "Rough", "Bell"};
            constexpr std::array<uint32_t, 4> ink{kBlue, kMint, kAmber, kViolet};
            for (size_t i = 0; i < 4; ++i) {
                const float a = across(edges[i]), b = across(edges[i + 1]);
                g.setColour(juce::Colour(ink[i]).withAlpha(0.18f));
                g.fillRect(a + 1, 2.f, b - a - 2, float(getHeight()) - 4);
                write(g, {int(a), 6, int(b - a), 18}, names[i], 13, juce::Colour(ink[i]), juce::Justification::centred, true);
            }
            for (const float hz : {1.f, 10.f, 100.f, 1000.f}) write(g, {int(across(hz)) - 30, getHeight() - 18, 60, 15}, hz < 1000 ? juce::String(int(hz)) + " Hz" : juce::String("1 kHz"), 11, juce::Colour(kQuiet));
            g.setColour(juce::Colour(kText).withAlpha(0.5f));
            g.fillRect(across(moving) - 0.5f, 2.f, 1.f, float(getHeight()) - 4);
            points(g);
        }
        void mouseDown(const juce::MouseEvent& e) override {
            Pane::mouseDown(e);
            if (held >= 0) return;
            held = 0;  // a click anywhere takes the line there
            editor.remember();
            editor.find("tone")->beginChangeGesture();
            mouseDrag(e);
        }
    };
    Design design() const override {
        return {1000, 588, {
            {"Before and after", {16, 64, 968, 260}, kViolet, {}},
            {"Frequency", {16, 336, 968, 100}, kViolet, {}},
            {"Tone", {16, 448, 520, 108}, kViolet, {}},
            {"Echo", {548, 448, 262, 108}, kBlue, {}},
            {"Output", {822, 448, 162, 108}, kAmber, {}},
        }, {}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<Picture>(e, *this), {28, 90, 944, 224});
        e.show(std::make_unique<Ruler>(e, *this), {28, 362, 944, 66});
        const auto row = [&](std::initializer_list<const char*> ids, int x, int wide, uint32_t colour) { for (const auto* id : ids) e.field(id, colour, {x, 472, wide, 82}), x += wide; };
        row({"mode", "tone", "fine", "follow", "edge", "spread", "carrier"}, 20, 73, kViolet);
        row({"feedback", "time", "dull"}, 554, 83, kBlue);
        row({"mix", "level"}, 828, 75, kAmber);
    }
    std::vector<Preset> presets() const override {
        return {
            {"Ring/Clear Bell", {}},
            {"Ring/Robot", {{"tone", 55}, {"edge", 0.6f}, {"mix", 0.8f}}},
            {"Ring/In Tune", {{"tone", 330}, {"follow", 1}, {"mix", 0.55f}}},
            {"Ring/Through Another Track", {{"carrier", 1}, {"mix", 0.7f}}},
            {"Shift/Slow Beating", {{"mode", upward}, {"tone", 0.7f}, {"mix", 0.5f}}},
            {"Shift/Metal Drums", {{"mode", upward}, {"tone", 140}, {"mix", 0.6f}}},
            {"Shift/Deep and Odd", {{"mode", downward}, {"tone", 60}, {"mix", 0.8f}}},
            {"Vintage/Radio Tuning", routed({{"mode", upward}, {"tone", 45}, {"mix", 1}, {"dull", 3200}, {"curve1Length", 7}}, {{Motion::curve1, "tone", 0.18}})},
            {"Vintage/Science Fiction", routed({{"tone", 30}, {"edge", 0.2f}, {"mix", 0.9f}, {"dull", 5000}, {"curve1Length", 4}}, {{Motion::curve1, "tone", 0.12}})},
            {"Modern/Endless Stairs", {{"mode", upward}, {"tone", 38}, {"feedback", 0.75f}, {"time", 130}, {"mix", 0.4f}, {"dull", 9000}}},
            {"Modern/Falling Well", {{"mode", downward}, {"tone", 24}, {"feedback", 0.8f}, {"time", 260}, {"mix", 0.4f}, {"dull", 7000}}},
            {"Modern/Wide Drift", {{"mode", apart}, {"tone", 1.2f}, {"mix", 0.6f}, {"spread", 0.3f}}},
            {"Modern/Louder is Higher", routed({{"mode", upward}, {"tone", 20}, {"mix", 0.6f}}, {{Motion::velocity, "tone", 0.45}})},
        };
    }
public:
    RingShifter() : Effect(JucePlugin_Name, {.effect = true, .key = true, .midi = false, .mix = 0.5f}) {
        namePreset("Clear Bell");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::RingShifter(); }

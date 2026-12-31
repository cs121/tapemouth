// Adds what a recording lacks at both ends: a sub below its lowest note and fresh overtones above its highest ones.
#include "mixing.h"
#include "pitch.h"

namespace tapemouth {
namespace {
enum Mode { follows, divides, tuned };

class LowAndAir final : public Effect {
    const float& sub = knob("sub", "Sub", 0, 1, 0.4f, {.help = "How much deep sound is added. Drag the left point in the picture up or down."});
    const float& mode = knob("mode", "Mode", 0, 2, follows, {.help = "Follow plays a clean tone under single notes. Divide halves whatever is low, at once, for drums and chords. Tuned opens one fixed tone, for kicks.",
                                                             .choices = {"Follow", "Divide", "Tuned"}});
    const float& octave = knob("octave", "Octave", 0, 1, 0, {.help = "Where Follow plays: one octave below the note or the note itself.", .choices = {"-1 Octave", "Same Note"}});
    const float& tune = knob("tune", "Tune", 25, 120, 50, {.step = 0.1f, .skew = 0.6f, .unit = "Hz", .help = "The tone of the mode Tuned."});
    const float& reach = knob("reach", "Listens To", 60, 400, 160, {.step = 0.1f, .skew = 0.6f, .unit = "Hz", .help = "Only what lies below opens the sub. Drag the left point sideways."});
    const float& length = knob("length", "Length", 0.02f, 1, 0.16f, {.skew = 0.5f, .unit = "s", .help = "How long the sub rings after the sound that opened it."});
    const float& air = knob("air", "Air", 0, 1, 0.3f, {.help = "How many new overtones are added. Drag the right point in the picture up or down."});
    const float& from = knob("from", "Air From", 1500, 14000, 6000, {.step = 1, .skew = 0.5f, .unit = "Hz", .help = "Overtones are added above this frequency. Drag the right point sideways.", .smooth = false});
    const float& crisp = knob("crisp", "Crisp", 0, 1, 0.35f, {.help = "0 % is silky, 100 % sharp."});
    const float& listen = knob("listen", "Listen", 0, 1, 0, {.help = "Plays only what is added.", .choices = kOffOn});
    PitchFinder finder;
    float lows[4]{}, halves[2]{}, envelope = 0, sign = 1, phase = 0, hz = 55, aim = 55, sure = 0, smooth = 0, pull = 0;
    bool above = false, same = false;
    struct Air {
        float low[4]{}, high[4]{}, loud = 0;
    } airs[2];
    Tap tap;
    std::atomic<float> shownNote{0};

    void prepare() override { finder.prepare(rate, 2), tap.prepare(rate); }
    void silence() override {
        finder.reset(), tap.clear();
        for (auto& x : lows) x = 0;
        halves[0] = halves[1] = 0, envelope = 0, sign = 1, phase = 0, hz = aim = 55, sure = smooth = pull = 0, above = same = false;
        airs[0] = airs[1] = {};
        shownNote.store(0);
    }
    static float pole(float hz, float rate) { return 1 - std::exp(-tau * std::min(hz, 0.4f * rate) / rate); }
    void render(float* l, float* r, int n) override {
        const float below = pole(reach, rate), half = pole(0.55f * reach, rate), rise = 1 - std::exp(-1 / (0.004f * rate)), fall = std::exp(-1 / (length * rate));
        const float glide = 1 - std::exp(-1 / (0.012f * rate)), open = 1 - std::exp(-1 / (0.015f * rate));
        const float start = pole(0.5f * from, rate), stop = pole(7000, rate), edge = pole(from, rate), calm = 1 - std::exp(-1 / (0.003f * rate)), loose = 1 - std::exp(-1 / (0.03f * rate));
        const float deep = 2.6f * sub * sub, bright = 16 * air * air;
        const int kind = int(mode);
        for (int i = 0; i < n; ++i) {
            tap.put(Tap::before, i, l[i], r[i]);
            const float mono = 0.5f * (l[i] + r[i]);
            float x = mono;
            for (auto& s : lows) x = s += below * (x - s);
            const float a = std::abs(x);
            envelope = a > envelope ? envelope + rise * (a - envelope) : envelope * fall + (1 - fall) * a;
            if (finder.push(mono)) {
                const bool clear = finder.clarity > 0.75f && finder.level > 0.002f;
                sure = clear ? 1.f : 0.f;
                if (clear) {
                    float f = octave > 0.5f ? finder.hertz : finder.hertz / 2;
                    while (f > 140) f /= 2;
                    while (f < 24) f *= 2;
                    if (smooth < 0.05f) hz = f;  // nobody hears the jump
                    aim = f, same = f == finder.hertz;
                }
            }
            hz += glide * (aim - hz);
            float y;
            if (kind == divides) {
                // Every second wave upside down: half the frequency, without a jump because it turns at zero.
                const float edge_ = 0.02f * envelope;
                if (!above && x > edge_) above = true, sign = -sign;
                else if (above && x < -edge_) above = false;
                halves[0] += half * (sign * x - halves[0]), halves[1] += half * (halves[0] - halves[1]);
                y = 2.4f * halves[1];
            } else {
                // The same note only adds up when it swings along: every rising zero of the bass pulls the tone into step.
                if (!above && x > 0) {
                    above = true;
                    if (kind == follows && same) pull = 4 * std::atan(hz / reach) / tau - phase, pull -= std::round(pull);
                } else if (above && x < 0) above = false;
                const float part = pull * open;
                phase += part, pull -= part;
                smooth += open * ((kind == follows ? sure : 1.f) - smooth);
                phase += (kind == follows ? hz : tune) / rate;
                phase -= std::floor(phase);
                y = envelope * smooth * std::sin(tau * phase);
            }
            y *= deep;
            float out[2]{l[i] + y, r[i] + y};
            const float in[2]{l[i], r[i]};
            for (int c = 0; c < 2; ++c) {
                auto& s = airs[c];
                // The octave below the new overtones, brought to full height, bent by polynomials that make exactly the second and third.
                s.low[0] += start * (in[c] - s.low[0]);
                const float top = in[c] - s.low[0];
                s.low[1] += start * (top - s.low[1]);
                const float cut = top - s.low[1];
                s.low[2] += stop * (cut - s.low[2]), s.low[3] += stop * (s.low[2] - s.low[3]);
                const float u = s.low[3], loud = std::abs(u);
                s.loud += (loud > s.loud ? calm : loose) * (loud - s.loud);
                const float v = std::clamp(u / (1.7f * s.loud + 1.e-5f), -1.f, 1.f);
                float made = s.loud * ((1 - crisp) * (2 * v * v - 1) + crisp * (4 * v * v * v - 3 * v));
                for (auto& h : s.high) h += edge * (made - h), made -= h;
                out[c] += bright * made;
            }
            l[i] = out[0], r[i] = out[1];
            tap.put(Tap::after, i, l[i], r[i]);
        }
        tap.done(n);
        shownNote.store(kind == follows && smooth > 0.5f ? hz : 0.f, std::memory_order_relaxed);
    }

    class Picture final : public Pane {
        LowAndAir& owner;
        Scan scan;
        Scan::Row in{}, out{};
    public:
        Picture(Editor& e, LowAndAir& o) : Pane(e), owner(o) {
            help = "Grey is the input, the coloured parts are added. Drag the points: up and down for more or less, sideways for the place.";
            in.fill(-120), out.fill(-120);
            handles.push_back({.x = "reach", .y = "sub", .top = 1, .bottom = 0, .colour = kAmber, .name = "S", .wheel = "length", .toggle = {}});
            handles.push_back({.x = "from", .y = "air", .top = 1, .bottom = 0, .colour = kCyan, .name = "A", .wheel = "crisp", .toggle = {}});
        }
        void refresh() override {
            scan.read(owner.tap, Tap::before, Tap::after);
            scan.show(in, owner.tap.rate, false), scan.show(out, owner.tap.rate, true);
            repaint();
        }
        void paint(juce::Graphics& g) override {
            grid(g);
            const float w = float(getWidth()), h = float(getHeight()), dx = w / float(Scan::count - 1);
            const float middle = Scan::place(700) * w;
            for (const bool deep : {true, false}) {
                juce::Path p;
                const int first = deep ? 0 : int(middle / dx), last = deep ? int(middle / dx) : Scan::count - 1;
                const auto y = [&](float db) { return std::clamp(-db / 84, 0.f, 1.f) * h; };
                p.startNewSubPath(float(first) * dx, y(out[size_t(first)]));
                for (int i = first + 1; i <= last; ++i) p.lineTo(float(i) * dx, y(std::max(in[size_t(i)], out[size_t(i)])));
                for (int i = last; i >= first; --i) p.lineTo(float(i) * dx, y(in[size_t(i)]));
                p.closeSubPath();
                g.setColour(juce::Colour(deep ? kAmber : kCyan).withAlpha(0.6f));
                g.fillPath(p);
            }
            level(g, in, kQuiet, true);
            g.setColour(juce::Colour(kAmber).withAlpha(0.35f));
            const auto low = spot(0), top = spot(1);
            g.drawLine(2, low.y, low.x, low.y, 2);
            g.setColour(juce::Colour(kCyan).withAlpha(0.35f));
            g.drawLine(top.x, top.y, w - 2, top.y, 2);
            points(g);
            if (const float hz = owner.shownNote.load(); hz > 0) write(g, {12, 8, 220, 18}, "Sub plays " + noteName(float(juce::roundToInt(midiOf(hz)))), 13, juce::Colour(kAmber), juce::Justification::centredLeft, true);
        }
    };
    Design design() const override {
        return {1000, 560, {
            {"What is added", {16, 64, 968, 316}, kCyan, {}},
            {"Low", {16, 392, 474, 132}, kAmber, {"sub", "mode", "octave", "tune", "reach", "length"}, 6},
            {"Air", {502, 392, 238, 132}, kCyan, {"air", "from", "crisp"}, 3},
            {"Output", {752, 392, 232, 132}, kMint, {"listen", "mix", "level"}, 3},
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Picture>(e, *this), {28, 90, 944, 280}); }
    std::vector<Preset> presets() const override {
        return {
            {"Mix/Both Ends", {}},
            {"Mix/Only Air", {{"sub", 0}, {"air", 0.4f}, {"from", 8000}, {"crisp", 0.2f}}},
            {"Voice/Silk", {{"sub", 0}, {"air", 0.5f}, {"from", 7000}, {"crisp", 0.1f}}},
            {"Voice/Deep Speaker", {{"sub", 0.35f}, {"octave", 1}, {"reach", 220}, {"air", 0.3f}, {"from", 6000}}},
            {"Bass/Octave Below", {{"sub", 0.6f}, {"reach", 200}, {"air", 0}, {"length", 0.1f}}},
            {"Bass/Solid Root", {{"sub", 0.55f}, {"octave", 1}, {"reach", 180}, {"air", 0.2f}, {"from", 2500}, {"crisp", 0.5f}}},
            {"Drums/Kick Below", {{"mode", tuned}, {"tune", 48}, {"sub", 0.65f}, {"reach", 100}, {"length", 0.18f}, {"air", 0.2f}}},
            {"Drums/Open Cymbals", {{"sub", 0}, {"air", 0.5f}, {"from", 9000}, {"crisp", 0.5f}}},
            {"Vintage/Disco Low", {{"mode", divides}, {"sub", 0.5f}, {"reach", 130}, {"air", 0.25f}, {"crisp", 0.1f}}},
            {"Vintage/Film Rumble", {{"mode", divides}, {"sub", 0.7f}, {"reach", 90}, {"length", 0.6f}, {"air", 0}}},
            {"Modern/Long Low", {{"mode", tuned}, {"tune", 41.2f}, {"sub", 0.7f}, {"reach", 110}, {"length", 0.7f}, {"air", 0.3f}, {"from", 9000}}},
            {"Modern/Glass Top", {{"sub", 0.2f}, {"air", 0.65f}, {"from", 10000}, {"crisp", 0.6f}}},
        };
    }
public:
    LowAndAir() : Effect(JucePlugin_Name, {.effect = true, .midi = false}) {
        onlyDifference = &listen;
        namePreset("Both Ends");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::LowAndAir(); }

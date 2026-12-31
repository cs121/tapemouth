// Six kinds of distortion for a whole sound or for one region of it. The loudness stays, only the colour changes.
#include "mixing.h"

namespace tapemouth {
namespace {
enum Kind_ { tube, tape, transistor, clip, fold, phase };

class ColourDrive final : public Effect {
    const float& kind = knob("type", "Type", 0, 5, tube, {.help = "Tube is round, Tape softens the top first, Transistor bites, Clip is hard, Fold turns peaks around, Phase lets the sound bend itself.",
                                                    .choices = {"Tube", "Tape", "Transistor", "Clip", "Fold", "Phase"}});
    const float& drive = knob("drive", "Drive", 0, 1, 0.35f, {.help = "How far the sound is pushed."});
    const float& bias = knob("bias", "Bias", 0, 1, 0.2f, {.help = "Bends one half of the wave more than the other: even overtones, warmer and fuller."});
    const float& tone = knob("tone", "Tone", -1, 1, 0, {.help = "Tilts the distorted part: down darker, up brighter."});
    const float& low = knob("low", "Low edge", 20, 20000, 20, {.step = 0.1f, .skew = 0.3f, .label = "From", .unit = "Hz", .help = "What lies below stays clean. Drag the edge in the picture."});
    const float& high = knob("high", "High edge", 20, 20000, 20000, {.step = 0.1f, .skew = 0.3f, .label = "To", .unit = "Hz", .help = "What lies above stays clean. Drag the edge in the picture."});
    const float& match = knob("match", "Keep Loudness", 0, 1, 1, {.label = "Same level", .help = "Keeps the loudness, so that you hear the colour and not the volume.", .choices = kOffOn});
    Oversampler over{4};
    static constexpr int kWait = 20;  // of the oversampling
    Between region;
    std::array<Stereo, 64> clean{};
    std::vector<Stereo> line;         // for Phase
    int64_t at = 0;
    float emphasis[2]{}, relief[2]{}, dark[2]{}, still[2]{}, bent[2]{}, soft[2]{};
    float push = 1, before = 1, powerIn = 0, powerOut = 0, makeup = 1;
    Tap tap;
    std::atomic<float> peak{0};

    static float gainFor(float drive) { return gainOf(48 * drive - 6); }
    // One straight line through zero for quiet sounds, whatever the kind.
    static float bend(int kind, float v, float bias) {
        const float b = 0.6f * bias;
        switch (kind) {
            case tube: { const float t = std::tanh(b), once = (std::tanh(0.7f * v + b) - t) / (0.7f * (1 - t * t)); return 1.3f * std::tanh(once / 1.3f); }
            case tape: { const float t = std::tanh(0.4f * b); return (std::tanh(v + 0.4f * b) - t) / (1 - t * t); }
            case transistor: { const float x = v + b, a = std::abs(x), z = b * b * b * b; return x / std::sqrt(std::sqrt(1 + a * a * a * a)) - b / std::sqrt(std::sqrt(1 + z)); }
            case clip: return std::clamp(v, -1.f, 1 - 0.7f * bias);
            case fold: return std::sin(v + b) - std::sin(b);
            default: return v;
        }
    }
    void prepare() override { line.assign(size_t(juce::nextPowerOfTwo(int(0.008f * rate) + 64)), {}); tap.prepare(rate); setLatencySamples(kWait); }
    void silence() override {
        std::fill(over.up.begin(), over.up.end(), 0.f), std::fill(over.down.begin(), over.down.end(), 0.f), over.at = 0;
        region.reset(), clean.fill({});
        std::fill(line.begin(), line.end(), Stereo{});
        for (auto* s : {emphasis, relief, dark, still, bent, soft}) s[0] = s[1] = 0;
        at = 0, powerIn = powerOut = 0, makeup = 1;
        push = before = gainFor(drive);
        tap.clear(), peak.store(0);
    }
    void control() override { before = push, push = gainFor(drive), region.tune(std::min(low, high), std::max(low, high), rate); }
    void render(float* l, float* r, int n) override {
        const int style = int(kind);
        const bool all = low <= 20.5f && high >= 19900;
        const float shelf = 1 - std::exp(-tau * 2200 / rate), middle = 1 - std::exp(-tau * 900 / rate), dc = 1 - std::exp(-tau * 8 / rate), swing = 1 - std::exp(-tau * 900 / rate);
        const float up = gainOf(7 * tone), down = gainOf(-7 * tone), slow = 1 - std::exp(-1 / (0.25f * rate)), glide = 1 - std::exp(-1 / (0.01f * rate));
        constexpr float lift = 1.6f;
        std::array<float, 2 * kTick> x, part;
        float most = 0;
        for (int i = 0; i < n; ++i) {
            const float g = before + (push - before) * float(i + 1) / float(n);
            const float in[2]{l[i], r[i]};
            Stereo rest;
            for (int c = 0; c < 2; ++c) {
                const float mine = all ? in[c] : region.tick(c, in[c]);
                (c ? rest.right : rest.left) = in[c] - mine;
                part[size_t(2 * i + c)] = mine;
                float v = mine * g;
                if (style == tape) emphasis[c] += shelf * (v - emphasis[c]), v += lift * (v - emphasis[c]);
                x[size_t(2 * i + c)] = v;
                most = std::max(most, std::abs(v));
            }
            clean[size_t((at + i) & 63)] = rest;
            tap.put(Tap::before, i, in[0], in[1]);
        }
        peak.store(std::max(most, peak.load(std::memory_order_relaxed) * 0.995f), std::memory_order_relaxed);
        if (style != phase) over.run(x.data(), n, [&](double v, int) { return bend(style, float(v), bias); });
        const auto mask = int64_t(line.size()) - 1;
        const float reach = 0.0035f * drive * drive * rate;
        for (int i = 0; i < n; ++i, ++at) {
            const float g = before + (push - before) * float(i + 1) / float(n);
            line[size_t(at & mask)] = {part[size_t(2 * i)], part[size_t(2 * i + 1)]};
            const auto& waited = clean[size_t((at - kWait) & 63)];
            const float hop[2]{line[size_t((at - kWait) & mask)].left, line[size_t((at - kWait) & mask)].right};
            float out[2];
            for (int c = 0; c < 2; ++c) {
                float y = x[size_t(2 * i + c)];
                if (style == phase) {  // the slow part of the sound moves the place from which it is read
                    soft[c] += swing * (part[size_t(2 * i + c)] - soft[c]), bent[c] += swing * (soft[c] - bent[c]);
                    const float move = std::tanh(3 * bent[c]) * (1 - 0.5f * bias) + 0.5f * bias * std::tanh(9 * bent[c] * bent[c]);
                    const float place = kWait + reach * (1 + move);
                    const auto whole_ = int64_t(place);
                    const float t = place - float(whole_);
                    const auto read = [&](int64_t back) { const auto& s = line[size_t((at - back) & mask)]; return c ? s.right : s.left; };
                    const float p = read(whole_ - 1), q = read(whole_), s = read(whole_ + 1), u = read(whole_ + 2);
                    const float slope = 0.5f * (s - p), curve = p - 2.5f * q + 2 * s - 0.5f * u, cube = 0.5f * (u - p) + 1.5f * (q - s);
                    y = ((cube * t + curve) * t + slope) * t + q;
                } else {
                    y /= g;
                    if (style == tape) {  // the exact opposite of the emphasis
                        const float v = (y + lift * (1 - shelf) * relief[c]) / (1 + lift - lift * shelf);
                        relief[c] += shelf * (v - relief[c]), y = v;
                    }
                }
                still[c] += dc * (y - still[c]), y -= still[c];
                dark[c] += middle * (y - dark[c]);
                out[c] = down * dark[c] + up * (y - dark[c]);
            }
            powerIn += slow * (hop[0] * hop[0] + hop[1] * hop[1] - powerIn), powerOut += slow * (out[0] * out[0] + out[1] * out[1] - powerOut);
            const float wanted = match < 0.5f ? std::sqrt(std::max(1.f, g)) : powerOut > 1.e-10f ? std::clamp(std::sqrt(powerIn / powerOut), 0.2f, 60.f) : makeup;
            makeup += glide * (wanted - makeup);
            l[i] = waited.left + makeup * out[0], r[i] = waited.right + makeup * out[1];
            tap.put(Tap::after, i, l[i], r[i]);
        }
        before = push;
        tap.done(n);
    }

    class Picture final : public Pane {
        ColourDrive& owner;
        Scan scan;
        Scan::Row in{}, out{};
    public:
        Picture(Editor& e, ColourDrive& o) : Pane(e), owner(o) {
            help = "Grey is the input, orange the output: what sticks out are the new overtones. Drag the edges to distort only one region. The curve shows how the wave is bent.";
            in.fill(-120), out.fill(-120);
            handles.push_back({.x = "low", .y = {}, .colour = kText, .name = {}, .wheel = {}, .toggle = {}});
            handles.push_back({.x = "high", .y = {}, .colour = kText, .name = {}, .wheel = {}, .toggle = {}});
        }
        void refresh() override {
            scan.read(owner.tap, Tap::before, Tap::after);
            scan.show(in, owner.tap.rate, false), scan.show(out, owner.tap.rate, true);
            repaint();
        }
        void paint(juce::Graphics& g) override {
            grid(g);
            level(g, out, kAmber, true), level(g, in, kQuiet, false);
            const float a = across(value("low")), b = across(value("high")), w = float(getWidth()), h = float(getHeight());
            g.setColour(juce::Colour(kBack).withAlpha(0.6f));
            g.fillRect(1.f, 1.f, std::max(0.f, std::min(a, b) - 1), h - 2), g.fillRect(std::max(a, b), 1.f, std::max(0.f, w - std::max(a, b) - 1), h - 2);
            points(g);
            const juce::Rectangle<float> box(w - 142, 12, 130, 130);
            g.setColour(juce::Colour(kBack).withAlpha(0.88f)), g.fillRoundedRectangle(box, 6);
            g.setColour(juce::Colour(kLine)), g.drawRoundedRectangle(box, 6, 1);
            g.drawHorizontalLine(int(box.getCentreY()), box.getX() + 4, box.getRight() - 4), g.drawVerticalLine(int(box.getCentreX()), box.getY() + 4, box.getBottom() - 4);
            const int style = int(value("type"));
            const float push = std::clamp(gainFor(value("drive")) * 0.5f, 0.5f, 14.f), most = std::min(1.f, owner.peak.load() / (2 * push));
            const auto point = [&](float x) {
                const float y = style == phase ? x + 0.35f * value("drive") * std::sin(tau / 2 * x) : bend(style, x * push * 2, value("bias"));
                return juce::Point<float>(box.getCentreX() + x * 58, box.getCentreY() - 50 * std::clamp(style == phase ? y : y / 1.35f, -1.15f, 1.15f));
            };
            juce::Path line, used;
            bool started = false;
            for (int i = -58; i <= 58; ++i) {
                const float x = float(i) / 58;
                if (i > -58) line.lineTo(point(x)); else line.startNewSubPath(point(x));
                if (std::abs(x) <= most) { if (started) used.lineTo(point(x)); else used.startNewSubPath(point(x)), started = true; }
            }
            g.setColour(juce::Colour(kQuiet)), g.strokePath(line, juce::PathStrokeType(1.4f));
            g.setColour(juce::Colour(kAmber)), g.strokePath(used, juce::PathStrokeType(2.4f));
        }
    };
    Design design() const override {
        return {1000, 560, {
            {"New overtones", {16, 64, 968, 316}, kAmber, {}},
            {"Colour", {16, 392, 432, 132}, kAmber, {"type", "drive", "bias", "tone"}, 4},
            {"Range", {460, 392, 200, 132}, kBlue, {"low", "high"}, 2},
            {"Output", {672, 392, 312, 132}, kMint, {"match", "mix", "level"}, 3},
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Picture>(e, *this), {28, 90, 944, 280}); }
    std::vector<Preset> presets() const override {
        return {
            {"Mix/A Little Warmth", {}},
            {"Mix/Tape Glue", {{"type", tape}, {"drive", 0.32f}, {"bias", 0.1f}, {"tone", -0.05f}}},
            {"Mix/Present Middle", {{"type", transistor}, {"drive", 0.3f}, {"low", 600}, {"high", 4000}, {"mix", 0.6f}}},
            {"Bass/Audible on Phones", {{"type", tube}, {"drive", 0.6f}, {"low", 180}, {"high", 3000}, {"bias", 0.5f}}},
            {"Bass/Growl", {{"type", transistor}, {"drive", 0.62f}, {"low", 120}, {"tone", -0.2f}}},
            {"Drums/Crushed Parallel", {{"type", clip}, {"drive", 0.65f}, {"mix", 0.4f}, {"tone", 0.1f}}},
            {"Voice/Radio Host", {{"type", tube}, {"drive", 0.42f}, {"bias", 0.6f}, {"low", 200}, {"high", 7000}}},
            {"Vintage/Valve Preamp", {{"type", tube}, {"drive", 0.5f}, {"bias", 0.7f}, {"tone", -0.15f}}},
            {"Vintage/Worn Reel", {{"type", tape}, {"drive", 0.58f}, {"bias", 0.3f}, {"tone", -0.35f}}},
            {"Vintage/Broken Radio", {{"type", clip}, {"drive", 0.7f}, {"low", 500}, {"high", 3500}, {"tone", 0.2f}}},
            {"Modern/Folded Steel", {{"type", fold}, {"drive", 0.5f}, {"bias", 0.3f}, {"tone", 0.1f}, {"mix", 0.7f}}},
            {"Modern/Liquid Phase", {{"type", phase}, {"drive", 0.55f}, {"bias", 0.3f}}},
            {"Modern/Hard Edge", {{"type", clip}, {"drive", 0.55f}, {"tone", 0.25f}}},
            {"Modern/Breathing Fold", routed({{"type", fold}, {"drive", 0.3f}, {"mix", 0.8f}}, {{Motion::velocity, "drive", 0.3}, {Motion::curve1, "tone", 0.2}})},
        };
    }
public:
    ColourDrive() : Effect(JucePlugin_Name, {.effect = true, .midi = false}) {
        namePreset("A Little Warmth");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::ColourDrive(); }

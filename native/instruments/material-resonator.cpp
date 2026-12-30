#include "editor.h"

using namespace tapemouth;

namespace {
juce::String materialName(float v) {
    static const char* names[] = {"Wood", "Stone", "Glass", "Metal"};
    const float place = v * 3;
    const int near = juce::roundToInt(place);
    return std::abs(place - float(near)) < 0.17f ? juce::String(names[near]) : juce::String(names[int(place)]) + "-" + names[int(place) + 1];
}
}

// The same six modal ratios and damping law as audio/resonator.py, evaluated recursively.
class MaterialResonator final : public Instrument {
    const float& excitation = knob("excitation", "Excitation", 0, 1, 0.2f, {.label = "Length", .help = "Length of the strike, from a click to a short brush."});
    const float& hardness = knob("hardness", "Hardness", 0, 1, 0.75f, {.help = "A soft mallet or a hard one. Velocity makes it harder too.", .legacy = 1});
    const float& strike = knob("strike", "Strike position", 0, 1, 0.3f, {.label = "Position", .help = "Where the body is struck. It decides which partials ring.", .legacy = 0});
    const float& bow = knob("bow", "Bow", 0, 1, 0, {.help = "Rubs the body for as long as the key is held."});
    const float& material = knob("material", "Material", 0, 1, 0.65f, {.help = "Wood, stone, glass, metal and everything between.", .text = materialName});
    const float& frequency = knob("frequency", "Frequency", 30, 2400, 261.6f, {.step = 0.1f, .skew = 0.4f, .label = "Tuning", .unit = "Hz", .help = "Pitch of key C4. 261.6 Hz is in tune with other instruments."});
    const float& size = knob("size", "Size", 0, 1, 0.5f, {.help = "Large bodies ring longer. With Keep pitch off they also sound lower."});
    const float& lock = knob("lock", "Keep pitch", 0, 1, 1, {.help = "Size leaves the tuning alone.", .legacy = 0, .choices = kOffOn});
    const float& beating = knob("beating", "Beating", 0, 1, 0.15f, {.help = "Every partial gets a slightly detuned twin.", .legacy = 0});
    const float& damping = knob("damping", "Damping", 0, 1, 0.35f, {.help = "How fast the body falls silent."});
    const float& ring = knob("ring", "Ring", 0, 1, 1, {.help = "100 % rings on after the key is released, less mutes it.", .legacy = 1});
    const float& duration = knob("duration", "Duration", 0.1f, 5, 2.5f, {.skew = 0.6f, .label = "Limit", .unit = "s", .help = "Longest time a strike may ring.", .smooth = false});
    const float& width = knob("width", "Width", 0, 1, 0.45f, {.help = "Spreads the partials between left and right.", .legacy = 0});
    const float& space = knob("space", "Space", 0, 1, 0.18f, {.label = "Reverb", .help = "Room around the body.", .legacy = 0});

    struct Mode {
        float x = 0, y = 0, cosine = 0, sine = 0, decay = 0;
        float tick(float hit) {
            x += hit;
            const float next = cosine * x - sine * y;
            y = cosine * y + sine * x;
            x = next;
            return y;
        }
    };
    struct Voice : VoiceBase {
        Mode modes[6], twins[6];
        float pitch = 0, velocity = 0, soft = 1, smooth = 0, rub = 0, sum = 0;
        int age = 0, left = 0;
        Random random;
    };
    std::array<Voice, 24> voices{};
    std::array<float, 6> weight{}, side{};
    juce::Reverb room;

    static float multiple(float material, int i) {
        constexpr float profiles[4][6] = {
            {1, 2.02f, 3.08f, 4.16f, 5.31f, 6.49f}, {1, 1.48f, 2.45f, 3.93f, 5.56f, 8.20f},
            {1, 2.36f, 4.37f, 6.63f, 9.22f, 12.2f}, {1, 2.61f, 4.14f, 6.79f, 8.49f, 11.09f}};
        const int low = std::min(2, int(material * 3));
        return std::lerp(profiles[low][i], profiles[low + 1][i], material * 3 - float(low));
    }
    static float fall(float material, float damping, float size, bool lock, int i) {  // decay per second
        const float tail = (0.07f + 1.5f * (1 - damping) * (1 - damping)) * (lock ? 0.4f + 1.2f * size : 1);
        return (5 + float(i) * (2.8f - 2.2f * material)) / tail;
    }
    void tune(Voice& voice) const {
        const float mute = voice.off ? 60 * (1 - ring) * (1 - ring) : 0;
        const float base = frequency * (lock ? 1 : 1.5f - size) * voice.pitch * bend;
        for (int i = 0; i < 6; ++i) {
            const auto set = [&](Mode& m, float hz) {
                m.decay = hz < 0.48f * rate ? std::exp(-(fall(material, damping, size, lock > 0, i) + mute) / rate) : 0;
                m.cosine = m.decay * std::cos(tau * hz / rate);
                m.sine = m.decay * std::sin(tau * hz / rate);
            };
            const float hz = multiple(material, i) * base;
            set(voice.modes[i], hz);
            set(voice.twins[i], hz * (1 + 0.006f * beating) + 0.7f * beating);
        }
        voice.soft = hardness > 0.995f ? 1 : 1 - std::exp(-tau * std::min(0.45f, 350 * std::exp2(5.6f * hardness + 1.6f * voice.velocity) / rate));
    }
    void prepare() override { room.setSampleRate(rate); }
    void silence() override { voices = {}; room.reset(); }
    int active() const override { int n = 0; for (auto& v : voices) n += v.key >= 0; return n; }
    void note(int key, float velocity) override {
        if (velocity == 0) {
            for (auto& v : voices) if (v.key == key && !v.off) { v.off = true; tune(v); }
            return;
        }
        auto& v = take(voices);
        v.key = key;
        v.velocity = velocity;
        v.pitch = ratio(float(key - 60));
        v.left = int(duration * rate);
        v.random.seed = 19871u + 7919u * v.order;
        tune(v);
        hits[0].fetch_add(1, std::memory_order_relaxed);
    }
    void control() override {
        for (int i = 0; i < 6; ++i) {
            const float comb = std::abs(std::sin(0.5f * tau * float(i + 1) * (0.08f + 0.42f * strike)));
            weight[size_t(i)] = (1 - strike + strike * 1.4f * comb) / (1 + 0.55f * float(i));
            side[size_t(i)] = width * (i == 0 ? 0.f : i % 2 ? 0.85f : -0.85f);
        }
        room.setParameters({0.35f + 0.5f * space, 0.5f, 0.45f * space, 0.5f - 0.15f * space, 1, 0});
        for (auto& v : voices) if (v.key >= 0) tune(v);
    }
    void render(float* l, float* r, int frames) override {
        for (int i = 0; i < frames; ++i) {
            const auto rest = stolen.next();
            l[i] += rest.left;
            r[i] += rest.right;
        }
        const float burst = (0.002f + 0.09f * excitation) * rate;
        const float gain = 0.42f / std::sqrt(burst) * (1 + 0.5f * (1 - hardness));
        const bool twins = beating > 0.001f;
        for (auto& v : voices) {
            if (v.key < 0) continue;
            float rubbing[6];
            for (int i = 0; i < 6; ++i) rubbing[i] = 0.2f * bow * std::sqrt(1 - v.modes[i].decay * v.modes[i].decay);
            for (int f = 0; f < frames; ++f, ++v.age) {
                const bool held = bow > 0.001f && !v.off;
                v.rub += ((held ? 1.f : 0.f) - v.rub) * 30 / rate;
                if (held) v.left = std::max(v.left, int(duration * rate));
                if (--v.left <= 0) { v.key = -1; break; }
                const float noise = v.random.bipolar();
                v.smooth += v.soft * (noise - v.smooth);
                const float hit = float(v.age) < burst ? v.smooth * (1 - float(v.age) / burst) * gain * (1 - 0.8f * bow) : 0;
                Stereo sum;
                for (int i = 0; i < 6; ++i) {
                    const float push = hit + v.smooth * v.rub * rubbing[i];
                    float y = v.modes[i].tick(push);
                    if (twins) y = 0.62f * y + 0.62f * v.twins[i].tick(push);
                    sum.add({y, y}, weight[size_t(i)], side[size_t(i)]);
                }
                const float level = v.velocity * std::min(1.f, float(v.left) / (rate * 0.01f));
                v.last = {sum.left * level, sum.right * level};
                l[f] += v.last.left;
                r[f] += v.last.right;
            }
        }
        if (space > 0) room.processStereo(l, r, frames);
    }

    // The partials as they will ring: position, level and decay.
    class Modes final : public Display {
        MaterialResonator& synth;
        int known = 0;
        float flash = 0;
    public:
        Modes(Editor& e, MaterialResonator& s) : Display(e), synth(s) {
            help = "The partials of the body: pitch, level and how long each one rings. Click to strike it.";
        }
        void mouseDown(const juce::MouseEvent&) override { synth.press(60, 0.85f); }
        void mouseUp(const juce::MouseEvent&) override { synth.press(60, -1); }
        void refresh() override {
            if (const int now = synth.hits[0].load(); now != known) known = now, flash = 1;
            flash *= 0.88f;
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const auto value = [&](const char* id) { return synth.find(id)->get(); };
            const float body = value("material"), wide = value("size"), struck = value("strike");
            const bool keep = value("lock") > 0;
            const float base = value("frequency") * (keep ? 1 : 1.5f - wide);
            const auto area = getLocalBounds().toFloat().reduced(14, 12);
            const auto across = [&](float hz) { return area.getX() + area.getWidth() * std::clamp(std::log2(hz / 30) / 9.4f, 0.f, 1.f); };
            g.setFont(juce::FontOptions(12.f));
            for (float hz : {100.f, 1000.f, 10000.f}) {
                g.setColour(juce::Colour(kLine));
                g.drawVerticalLine(int(across(hz)), area.getY(), area.getBottom() - 14);
                g.setColour(juce::Colour(kQuiet));
                g.drawText(hz < 1000 ? "100 Hz" : hz < 5000 ? "1 kHz" : "10 kHz", int(across(hz)) - 30, int(area.getBottom()) - 13, 60, 14, juce::Justification::centred);
            }
            const float floor = area.getBottom() - 18, high = floor - area.getY() - 20;
            for (int i = 5; i >= 0; --i) {
                const float hz = multiple(body, i) * base;
                if (hz > 20000) continue;
                const float comb = std::abs(std::sin(0.5f * tau * float(i + 1) * (0.08f + 0.42f * struck)));
                const float level = std::clamp((1 - struck + struck * 1.4f * comb) / (1 + 0.55f * float(i)), 0.03f, 1.2f) / 1.2f;
                const float seconds = std::min(value("duration"), 4 / fall(body, value("damping"), wide, keep, i));
                const float x = across(hz), top = floor - high * level, spread = 6 + 34 * std::sqrt(std::min(1.f, seconds / 2));
                juce::Path bell;
                bell.startNewSubPath(x - spread, floor);
                bell.quadraticTo(x - spread * 0.15f, floor, x, top);
                bell.quadraticTo(x + spread * 0.15f, floor, x + spread, floor);
                bell.closeSubPath();
                const auto colour = juce::Colour(kCyan).interpolatedWith(juce::Colour(kAmber), float(i) / 5);
                g.setColour(colour.withAlpha(0.16f + 0.4f * flash));
                g.fillPath(bell);
                g.setColour(colour.withAlpha(0.85f));
                g.strokePath(bell, juce::PathStrokeType(1.4f));
                g.fillEllipse(x - 3, top - 3, 6, 6);
            }
            g.setColour(juce::Colour(kText));
            g.setFont(juce::FontOptions(14.f, juce::Font::bold));
            g.drawText(materialName(body) + "   /   C4 sounds as " + noteName(69 + 12 * std::log2(base / 440)), getLocalBounds().reduced(16, 9),
                       juce::Justification::topRight);
        }
    };

    Design design() const override {
        return {900, 560, {
            {"Strike", {16, 226, 428, 124}, kAmber, {"excitation", "hardness", "strike", "bow"}, 4},
            {"Body", {456, 226, 428, 124}, kCyan, {"material", "frequency", "size", "lock", "beating"}, 5},
            {"Decay", {16, 362, 428, 124}, kMint, {"damping", "ring", "duration"}, 3},
            {"Output", {456, 362, 428, 124}, kBlue, {"width", "space", "level"}, 3},
        }, {16, 496, 868, 34}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Modes>(e, *this), {16, 64, 868, 150}); }
    std::vector<Preset> presets() const override {
        return {
            {"Mallets/Glass Marimba", {}},
            {"Mallets/Rosewood Bars", {{"material", 0}, {"hardness", 0.45f}, {"damping", 0.42f}, {"size", 0.6f}, {"strike", 0.4f}, {"excitation", 0.05f}, {"beating", 0}}},
            {"Mallets/Vibraphone Haze", {{"material", 0.9f}, {"hardness", 0.35f}, {"damping", 0.05f}, {"size", 0.85f}, {"strike", 0.55f}, {"beating", 0.5f}, {"ring", 0.7f}, {"duration", 5}, {"space", 0.35f}}},
            {"Mallets/Music Box", {{"material", 1}, {"frequency", 1046.5f}, {"hardness", 0.95f}, {"excitation", 0}, {"damping", 0.3f}, {"size", 0.5f}, {"beating", 0.2f}, {"space", 0.25f}}},
            {"Bells/Temple Bowl", {{"material", 0.95f}, {"frequency", 130.8f}, {"hardness", 0.3f}, {"damping", 0}, {"size", 1}, {"beating", 0.8f}, {"duration", 5}, {"strike", 0.2f}, {"space", 0.4f}}},
            {"Bells/Crystal Drops", {{"material", 0.68f}, {"frequency", 1046.5f}, {"hardness", 1}, {"excitation", 0}, {"damping", 0.2f}, {"width", 0.9f}, {"space", 0.5f}}},
            {"Bowed/Glass Harmonica", {{"bow", 1}, {"material", 0.66f}, {"hardness", 0.5f}, {"damping", 0.05f}, {"ring", 0.75f}, {"strike", 0.1f}, {"beating", 0.5f}, {"space", 0.45f}}},
            {"Bowed/Iron Breath", {{"bow", 1}, {"material", 1}, {"frequency", 130.8f}, {"hardness", 0.9f}, {"damping", 0.35f}, {"ring", 0.8f}, {"beating", 0.7f}, {"width", 0.9f}, {"space", 0.55f}}},
            {"Bowed/Hollow Log", {{"bow", 0.8f}, {"material", 0.05f}, {"frequency", 130.8f}, {"hardness", 0.4f}, {"damping", 0.5f}, {"ring", 0.6f}, {"space", 0.3f}}},
            {"Percussion/Stone Clicks", {{"material", 0.33f}, {"frequency", 523.3f}, {"damping", 0.72f}, {"excitation", 0.04f}, {"hardness", 1}, {"duration", 0.6f}, {"beating", 0}, {"space", 0.1f}}},
            {"Percussion/Pipe Hits", {{"material", 0.85f}, {"frequency", 98}, {"damping", 0.45f}, {"excitation", 0.35f}, {"hardness", 0.8f}, {"strike", 0.7f}, {"space", 0.3f}}},
            {"Percussion/Brushed Sheet", {{"material", 1}, {"excitation", 1}, {"hardness", 1}, {"damping", 0.4f}, {"strike", 0.9f}, {"width", 1}, {"beating", 1}, {"space", 0.25f}}},
        };
    }
public:
    MaterialResonator() : Instrument(JucePlugin_Name) { namePreset("Glass Marimba"); }
    double getTailLengthSeconds() const override { return 8; }
};

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new MaterialResonator; }

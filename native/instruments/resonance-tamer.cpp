// Finds what sticks out of the sound by itself, whistles, rings and harshness, and turns only that down.
#include "spectrum-view.h"

namespace tapemouth {
namespace {
constexpr std::array<float, 5> kPlaces{90, 320, 1100, 3600, 11000};

class ResonanceTamer final : public Effect {
    const float& depth = knob("depth", "Depth", 0, 1, 0.5f, {.help = "How strongly a resonance is turned down. 100 % takes away up to 24 dB."});
    const float& sense = knob("sense", "Sensitivity", 0, 1, 0.5f, {.help = "Low: only what sticks out clearly. High: every small peak."});
    const float& sharp = knob("sharp", "Sharpness", 0, 1, 0.6f, {.help = "High cuts narrow notches, low turns whole regions down gently."});
    const float& attack = knob("attack", "Attack", 1, 200, 12, {.step = 0.1f, .skew = 0.5f, .unit = "ms", .help = "Time until a resonance is caught."});
    const float& release = knob("release", "Release", 10, 1000, 120, {.step = 0.1f, .skew = 0.5f, .unit = "ms", .help = "Time until the sound is left alone again."});
    const float& low = knob("low", "Low edge", 40, 20000, 90, {.step = 0.1f, .skew = 0.3f, .label = "From", .unit = "Hz", .help = "Nothing below is touched. Drag the edge in the picture."});
    const float& high = knob("high", "High edge", 40, 20000, 18000, {.step = 0.1f, .skew = 0.3f, .label = "To", .unit = "Hz", .help = "Nothing above is touched. Drag the edge in the picture."});
    const float& listen = knob("listen", "Listen", 0, 1, 0, {.help = "Plays only what is taken away.", .choices = kOffOn});
    std::array<const float*, 5> weights{};
    Spectral spectral;
    Bands bands;
    using Row = std::array<float, Bands::count>;
    Row power{}, cut{}, gains{};
    Shown shown;

    void prepare() override {
        int size = 2048;
        while (float(size) < rate * 0.03f) size *= 2;
        spectral.prepare(size);
        bands.prepare(rate, size);
        setLatencySamples(size);
    }
    void silence() override {
        if (spectral.size) spectral.reset();
        power.fill(0), cut.fill(0);
    }
    float weight(float band) const {  // the drawn curve
        const float x = band;
        std::array<float, 5> at;
        for (size_t i = 0; i < 5; ++i) at[i] = Bands::band(kPlaces[i]);
        if (x <= at[0]) return *weights[0];
        for (size_t i = 1; i < 5; ++i) if (x < at[i]) return *weights[i - 1] + (*weights[i] - *weights[i - 1]) * (x - at[i - 1]) / (at[i] - at[i - 1]);
        return *weights[4];
    }
    void change(Spectral::Bin* z) {
        const float time = float(spectral.hop) / rate;
        Row now, level;
        bands.measure(spectral, z, now);
        const float calm = 1 - std::exp(-time / 0.035f);  // a single frame of noise is full of peaks
        for (size_t b = 0; b < now.size(); ++b) {
            power[b] += calm * (std::pow(10.f, now[b] / 10) - power[b]);
            level[b] = 10 * std::log10(power[b] + 1.e-12f);
        }
        Row wanted{};
        const float threshold = 9 - 9 * sense;
        const int first = int(std::ceil(Bands::band(std::min(low, high)))), last = int(Bands::band(std::max(low, high)));
        for (int b = std::max(0, first); b <= std::min(last, Bands::count - 1); ++b) {
            if (level[size_t(b)] < -84) continue;
            // The strongest neighbour on both sides. An overtone among overtones is no resonance, a whistle has none beside it.
            const auto side = [&](int way) {
                float most = -96;
                for (int i = 3; i <= 14; ++i) if (const int k = b + way * i; k >= 0 && k < Bands::count) most = std::max(most, level[size_t(k)]);
                return most;
            };
            const float below = side(-1), above = side(1), around = std::max((below + above) / 2, std::max(below, above) - 3);
            const float excess = level[size_t(b)] - around - threshold + 9 * weight(float(b));
            const float knee = excess < -2 ? 0 : excess > 2 ? excess : (excess + 2) * (excess + 2) / 8;
            wanted[size_t(b)] = std::min(24 * depth, 1.6f * depth * knee);
        }
        const float spread = 0.4f + 3.6f * (1 - sharp) * (1 - sharp);
        const int reach = int(std::ceil(2 * spread));
        const float rise = 1 - std::exp(-time / (attack / 1000)), fall = 1 - std::exp(-time / (release / 1000));
        for (int b = 0; b < Bands::count; ++b) {
            float sum = 0, all = 0;
            for (int i = -reach; i <= reach; ++i) {
                const float w = std::exp(-0.5f * float(i * i) / (spread * spread));
                sum += w * wanted[size_t(std::clamp(b + i, 0, Bands::count - 1))], all += w;
            }
            const float target = std::max(sum / all, sharp * wanted[size_t(b)]);
            auto& c = cut[size_t(b)];
            c += (target > c ? rise : fall) * (target - c);
            gains[size_t(b)] = std::pow(10.f, -c / 20);
        }
        for (int k = 0; k <= bands.bins; ++k) {
            const float g = bands.gain(gains, k);
            spectral.scale(z, k, g, g);
        }
        Shown::put(shown.level, now);
        Shown::put(shown.cut, cut);
    }
    void render(float* l, float* r, int n) override {
        for (int i = 0; i < n; ++i) {
            const auto y = spectral.push({l[i], r[i]}, {}, false, [this](auto* z, auto*) { change(z); });
            l[i] = y.left, r[i] = y.right;
        }
    }
    Design design() const override {
        return {1000, 560, {
            {"What is turned down", {16, 64, 968, 316}, kCyan, {}},
            {"Search", {16, 392, 316, 132}, kCyan, {"depth", "sense", "sharp"}, 3},
            {"Time", {344, 392, 212, 132}, kMint, {"attack", "release"}, 2},
            {"Range", {568, 392, 212, 132}, kBlue, {"low", "high"}, 2},
            {"Output", {792, 392, 192, 132}, kAmber, {"listen", "mix", "level"}, 3},
        }, {}};
    }
    void displays(Editor& e) override {
        std::vector<std::pair<float, juce::String>> dots;
        for (size_t i = 0; i < 5; ++i) dots.emplace_back(kPlaces[i], "weight" + juce::String(int(i) + 1));
        e.show(std::make_unique<SpectrumView>(e, shown, std::move(dots), "Blue is the sound, the part from the top is turned down. Drag a dot up to search harder there, down to leave it alone. Drag the edges to set the range."), {28, 90, 944, 280});
    }
    std::vector<Preset> presets() const override {
        return {
            {"Voice/Gentle Voice", {}},
            {"Voice/Harsh Singer", {{"depth", 0.7f}, {"sense", 0.6f}, {"low", 1200}, {"high", 9000}, {"attack", 5}, {"release", 80}, {"weight4", 0.4f}}},
            {"Voice/Nasal", {{"depth", 0.65f}, {"sense", 0.6f}, {"sharp", 0.45f}, {"low", 500}, {"high", 2800}, {"weight3", 0.4f}}},
            {"Voice/Boomy Room", {{"depth", 0.7f}, {"sense", 0.55f}, {"sharp", 0.7f}, {"low", 80}, {"high", 600}, {"attack", 30}, {"release", 260}}},
            {"Instruments/Acoustic Guitar Body", {{"depth", 0.6f}, {"sense", 0.5f}, {"sharp", 0.75f}, {"low", 80}, {"high", 900}, {"attack", 20}, {"release", 220}}},
            {"Instruments/Fizzy Amp", {{"depth", 0.75f}, {"sense", 0.65f}, {"sharp", 0.5f}, {"low", 2000}, {"high", 14000}, {"weight4", 0.35f}, {"attack", 8}}},
            {"Instruments/Whistling Resonator", {{"depth", 1}, {"sense", 0.55f}, {"sharp", 0.95f}, {"attack", 20}, {"release", 400}}},
            {"Drums/Ringing Snare", {{"depth", 0.8f}, {"sense", 0.55f}, {"sharp", 0.9f}, {"low", 250}, {"high", 6000}, {"attack", 25}, {"release", 180}}},
            {"Drums/Soft Cymbals", {{"depth", 0.6f}, {"sense", 0.7f}, {"sharp", 0.35f}, {"low", 3500}, {"attack", 3}, {"release", 60}, {"weight5", 0.3f}}},
            {"Mix/Polish", {{"depth", 0.3f}, {"sense", 0.55f}, {"sharp", 0.4f}, {"attack", 25}, {"release", 200}, {"weight1", -0.5f}}},
            {"Mix/Feedback Hunter", {{"depth", 1}, {"sense", 0.35f}, {"sharp", 1}, {"attack", 40}, {"release", 900}}},
        };
    }
public:
    ResonanceTamer() : Effect(JucePlugin_Name, {.effect = true, .midi = false}) {
        static const char* const names[] = {"Low", "Low mid", "Middle", "High mid", "High"};
        for (int i = 0; i < 5; ++i)
            weights[size_t(i)] = &knob("weight" + juce::String(i + 1), juce::String(names[i]) + " weight", -1, 1, 0, {.label = names[i], .help = "How hard to search in this region."});
        onlyDifference = &listen;
        namePreset("Gentle Voice");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::ResonanceTamer(); }

// Makes room for another track, only where and only while both get in each other's way.
#include "spectrum-view.h"

namespace tapemouth {
namespace {
class TrackUnmasker final : public Effect {
    const float& depth = knob("depth", "Depth", 0, 24, 9, {.step = 0.1f, .unit = "dB", .help = "The most that is taken away from this track."});
    const float& room = knob("room", "Headroom", 0, 18, 6, {.step = 0.1f, .label = "Room", .unit = "dB", .help = "How far the important track shall stand above this one."});
    const float& focus = knob("focus", "Focus", 0, 1, 0.5f, {.help = "High: only the strongest frequencies of the important track. Low: all of them."});
    const float& mode = knob("mode", "Mode", 0, 1, 0, {.help = "Unmask cuts only what covers the important track. Duck cuts wherever it sounds.", .choices = {"Unmask", "Duck"}});
    const float& sides = knob("sides", "Sides", 0, 1, 0.3f, {.help = "0 % leaves the stereo sides alone, so that the track stays wide."});
    const float& attack = knob("attack", "Attack", 1, 200, 8, {.step = 0.1f, .skew = 0.5f, .unit = "ms", .help = "Time until room is made."});
    const float& release = knob("release", "Release", 10, 1000, 140, {.step = 0.1f, .skew = 0.5f, .unit = "ms", .help = "Time until the track comes back."});
    const float& low = knob("low", "Low edge", 40, 20000, 120, {.step = 0.1f, .skew = 0.3f, .label = "From", .unit = "Hz", .help = "Nothing below is touched. Drag the edge in the picture."});
    const float& high = knob("high", "High edge", 40, 20000, 16000, {.step = 0.1f, .skew = 0.3f, .label = "To", .unit = "Hz", .help = "Nothing above is touched. Drag the edge in the picture."});
    const float& listen = knob("listen", "Listen", 0, 1, 0, {.help = "Plays only what is taken away.", .choices = kOffOn});
    Spectral spectral;
    Bands bands;
    using Row = std::array<float, Bands::count>;
    Row cut{}, middle{}, side{}, voice{};
    Shown shown;

    void prepare() override {
        int size = 1024;
        while (float(size) < rate * 0.015f) size *= 2;
        spectral.prepare(size);
        bands.prepare(rate, size);
        setLatencySamples(size);
    }
    void silence() override {
        if (spectral.size) spectral.reset();
        cut.fill(0), voice.fill(-120);
    }
    void change(Spectral::Bin* z, const Spectral::Bin* k) {
        const float time = float(spectral.hop) / rate;
        Row own, other;
        other.fill(-120);
        bands.measure(spectral, z, own);
        if (k) bands.measure(spectral, k, other);
        float loudest = -120;
        for (size_t b = 0; b < other.size(); ++b) {
            voice[b] = std::max(other[b], voice[b] + (1 - std::exp(-time / 0.05f)) * (other[b] - voice[b]));  // no gaps between the periods of a deep voice
            loudest = std::max(loudest, voice[b]);
        }
        Row wanted{};
        const float reach = 48 - 34 * focus;
        const int first = int(std::ceil(Bands::band(std::min(low, high)))), last = int(Bands::band(std::max(low, high)));
        if (loudest > -66)
            for (int b = std::max(0, first); b <= std::min(last, Bands::count - 1); ++b) {
                const float v = voice[size_t(b)];
                const float matters = std::clamp((v - (loudest - reach)) / 9, 0.f, 1.f);
                const float covered = mode > 0.5f ? depth : std::clamp(own[size_t(b)] + room - v, 0.f, depth);
                wanted[size_t(b)] = own[size_t(b)] < -90 ? 0.f : matters * covered;
            }
        const float rise = 1 - std::exp(-time / (attack / 1000)), fall = 1 - std::exp(-time / (release / 1000));
        for (int b = 0; b < Bands::count; ++b) {
            float sum = 0;
            constexpr float shape[] = {0.3f, 0.22f, 0.13f};
            for (int i = -2; i <= 2; ++i) sum += shape[std::abs(i)] * wanted[size_t(std::clamp(b + i, 0, Bands::count - 1))];
            auto& c = cut[size_t(b)];
            c += (sum > c ? rise : fall) * (sum - c);
            middle[size_t(b)] = std::pow(10.f, -c / 20);
            side[size_t(b)] = std::pow(10.f, -c * sides / 20);
        }
        for (int bin = 0; bin <= bands.bins; ++bin) spectral.scale(z, bin, bands.gain(middle, bin), bands.gain(side, bin));
        Shown::put(shown.level, own);
        Shown::put(shown.key, other);
        Shown::put(shown.cut, cut);
        shown.keyed.store(loudest > -90, std::memory_order_relaxed);
    }
    void render(float* l, float* r, int n) override {
        for (int i = 0; i < n; ++i) {
            const Stereo x = key[0] ? Stereo{key[0][blockOffset + i], key[1][blockOffset + i]} : Stereo{};
            const auto y = spectral.push({l[i], r[i]}, x, key[0] != nullptr, [this](auto* z, auto* k) { change(z, k); });
            l[i] = y.left, r[i] = y.right;
        }
    }
    Design design() const override {
        return {1000, 560, {
            {"This track and the one that needs room", {16, 64, 968, 316}, kCyan, {}},
            {"Making room", {16, 392, 408, 132}, kCyan, {"mode", "depth", "room", "focus", "sides"}, 5},
            {"Time", {436, 392, 168, 132}, kMint, {"attack", "release"}, 2},
            {"Range", {616, 392, 168, 132}, kBlue, {"low", "high"}, 2},
            {"Output", {796, 392, 188, 132}, kAmber, {"listen", "mix", "level"}, 3},
        }, {}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<SpectrumView>(e, shown, std::vector<std::pair<float, juce::String>>{}, "Blue is this track, amber the side chain. The part from the top is taken away. Drag the edges to set the range.",
                                              "Choose the important track as side chain of this plug-in"), {28, 90, 944, 280});
    }
    std::vector<Preset> presets() const override {
        return {
            {"Voice/Room for the Voice", {}},
            {"Voice/Podcast Bed", {{"depth", 16}, {"room", 12}, {"focus", 0.25f}, {"sides", 0.6f}, {"attack", 15}, {"release", 420}}},
            {"Voice/Words Only", {{"depth", 10}, {"room", 8}, {"focus", 0.4f}, {"low", 1200}, {"high", 7000}, {"sides", 0.2f}, {"release", 100}}},
            {"Voice/Wide Backing", {{"depth", 12}, {"sides", 0}, {"focus", 0.35f}, {"release", 200}}},
            {"Drums/Kick and Bass", {{"mode", 1}, {"depth", 10}, {"low", 40}, {"high", 160}, {"focus", 0.6f}, {"attack", 1}, {"release", 90}, {"sides", 1}}},
            {"Drums/Snare Through Guitars", {{"depth", 8}, {"room", 6}, {"low", 150}, {"high", 6000}, {"focus", 0.6f}, {"attack", 1}, {"release", 70}}},
            {"Instruments/Lead over Pads", {{"depth", 8}, {"room", 5}, {"focus", 0.6f}, {"release", 260}, {"sides", 0.4f}}},
            {"Effects/Pumping Spectrum", {{"mode", 1}, {"depth", 15}, {"focus", 0}, {"sides", 1}, {"attack", 1}, {"release", 220}, {"low", 40}, {"high", 20000}}},
            {"Effects/Carved Out", {{"mode", 1}, {"depth", 24}, {"focus", 0.9f}, {"sides", 1}, {"attack", 3}, {"release", 60}, {"low", 40}, {"high", 20000}}},
        };
    }
public:
    TrackUnmasker() : Effect(JucePlugin_Name, {.effect = true, .key = true, .midi = false}) {
        onlyDifference = &listen;
        namePreset("Room for the Voice");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::TrackUnmasker(); }

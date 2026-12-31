// Puts a voice in tune while it is sung. Pieces two periods long are laid closer together or further apart (PSOLA),
// so that the pitch moves and the character of the voice stays. Two more voices sing along inside the key.
#include "editor.h"
#include "pitch.h"

namespace tapemouth {
namespace {
constexpr float kLowest = 70;  // Hz
struct Trail {  // sung and corrected pitch for the window
    static constexpr int size = 256;
    std::array<std::atomic<float>, size> sung{}, tuned{};
    std::atomic<int> at{0};
    std::array<std::atomic<float>, 12> notes{};  // how long every note was sung
};

class VoiceTuner final : public Effect {
    const float& key = knob("key", "Key", 0, 11, 0, {.help = "Root of the key. The voice is drawn to its notes.", .choices = kKeys});
    const float& scale = knob("scale", "Scale", 0, 8, 0, {.help = "Notes that are allowed. Held MIDI notes replace them.", .choices = kScales});
    const float& amount = knob("amount", "Amount", 0, 1, 1, {.help = "How much of the error is corrected."});
    const float& speed = knob("speed", "Glide", 0, 400, 40, {.step = 0.1f, .skew = 0.45f, .unit = "ms", .help = "Time to reach the note. 0 ms is the hard effect, more keeps slides and vibrato."});
    const float& human = knob("human", "Humanize", 0, 1, 0.3f, {.help = "Holds back on long notes, so that they stay alive."});
    const float& shift = knob("shift", "Shift", -12, 12, 0, {.step = 0.1f, .unit = "st", .help = "Moves the whole voice."});
    const float& formant = knob("formant", "Formant", -12, 12, 0, {.step = 0.1f, .unit = "st", .help = "Makes the throat smaller or larger. The pitch stays."});
    const float& level1 = knob("voice1Level", "Voice 1 level", 0, 1, 0, {.label = "Voice 1", .help = "Loudness of the first voice that sings along."});
    const float& steps1 = knob("voice1Steps", "Voice 1 steps", -8, 8, 2, {.step = 1, .label = "Steps", .help = "Distance in notes of the scale: 2 is a third, 4 a fifth, 7 an octave."});
    const float& level2 = knob("voice2Level", "Voice 2 level", 0, 1, 0, {.label = "Voice 2", .help = "Loudness of the second voice that sings along."});
    const float& steps2 = knob("voice2Steps", "Voice 2 steps", -8, 8, 4, {.step = 1, .label = "Steps", .help = "Distance in notes of the scale: 2 is a third, 4 a fifth, 7 an octave."});
    const float& width = knob("width", "Width", 0, 1, 0.6f, {.help = "Places the two voices left and right."});

    struct Grain { double centre = 0, from = 0; float half = 0, speed = 1, gain = 0; bool on = false; };
    struct Singer {
        std::array<Grain, 24> grains{};
        double next = 0;  // centre of the next piece
        float semitones = 0, gain = 0;
    };
    std::array<Singer, 3> singers;
    std::vector<Stereo> past;
    std::vector<float> low;  // where the pulses of the voice are looked for
    size_t mask = 0;
    int64_t now = 0;
    double pulse = 0;
    PitchFinder finder;
    float period = 0, smoothLow = 0, slowLow = 0, correction = 0, target = 0, vowel = 0, sung = 60, steady = 0;
    bool voiced = false, held = false;
    int unsure = 0, leaps = 0, trailDue = 0;
    std::bitset<128> notes;
    Trail trail;

    void prepare() override {
        past.assign(size_t(juce::nextPowerOfTwo(int(rate * 0.25f))), {});
        low.assign(past.size(), 0);
        mask = past.size() - 1;
        finder.prepare(rate);
        setLatencySamples(int(rate * 0.017f));
    }
    void silence() override {
        std::fill(past.begin(), past.end(), Stereo{});
        std::fill(low.begin(), low.end(), 0.f);
        now = 0, pulse = 0;
        finder.reset();
        period = rate * 0.008f;
        correction = target = vowel = steady = smoothLow = slowLow = 0;
        voiced = held = false;
        unsure = leaps = 0;
        notes.reset();
        for (auto& s : singers) s = {};
    }
    void note(int k, float velocity) override { notes.set(size_t(k), velocity > 0); }

    Scale chosen() const { return Scale::of(int(key), int(scale)); }
    void listen() {  // a new measurement
        const bool sure = finder.clarity > (voiced ? 0.72f : 0.86f) && finder.hertz >= kLowest;
        if (sure) unsure = 0; else ++unsure;
        const float before = sung;
        if (sure) {
            const float midi = midiOf(finder.hertz);
            if (voiced && std::abs(midi - sung) > 9 && ++leaps < 4) return;  // most likely the wrong octave, unless it stays
            leaps = 0;
            sung = midi;
            period = rate / finder.hertz;
        }
        const bool was = voiced;
        voiced = sure || (voiced && unsure < 3);
        if (!voiced) { period = rate * 0.008f; steady = 0; held = false; }
        else {
            // Where the last pulse lies: the strongest point of the smoothed signal, close to where it is expected.
            const int length = int(period);
            const auto strength = [&](double t) { return std::abs(low[size_t(int64_t(t)) & mask]); };
            double best = double(now - 1);
            for (int i = 1; i < length; ++i) if (strength(double(now - 1 - i)) > strength(best)) best = double(now - 1 - i);
            const double expected = pulse + std::round((best - pulse) / period) * period;
            double close = expected;
            for (double t = expected - 0.18 * period; t <= std::min(double(now - 1), expected + 0.18 * period); ++t) if (strength(t) > strength(close)) close = t;
            pulse = was && expected < double(now) && strength(close) > 0.75f * strength(best) ? expected + 0.5 * (close - expected) : best;
            // The note it belongs to. It must be clearly left before another one is chosen.
            float wanted = 0;
            const auto s = chosen();
            if (notes.any()) {
                float distance = 999;
                for (int k = 0; k < 128; ++k) if (notes.test(size_t(k))) for (int o = -24; o <= 24; o += 12)
                    if (std::abs(float(k + o) - sung) < distance) distance = std::abs(float(k + o) - sung), wanted = float(k + o);
            } else wanted = float(s.note(s.nearest(sung)));
            if (!held || std::abs(wanted - sung) + 0.15f < std::abs(target - sung) || (!notes.any() && !s.holds(int(target)))) {
                if (held && wanted != target) steady = 0;
                target = wanted;
                if (!held) correction = speed < 5 ? amount * (target - sung) : 0;
                held = true;
            }
            steady = std::abs(sung - before) < 0.6f ? steady + 0.005f : 0;
            const float calm = 1 + 5 * human * std::clamp((steady - 0.15f) / 0.4f, 0.f, 1.f);
            const float step = 1 - std::exp(-5 / std::max(0.4f, speed * calm));
            correction += step * (amount * (target - sung) - correction);
            auto& n = trail.notes[size_t(((juce::roundToInt(sung) % 12) + 12) % 12)];
            n.store(n.load(std::memory_order_relaxed) + 1, std::memory_order_relaxed);
        }
        if (++trailDue >= 6) {
            trailDue = 0;
            const int i = trail.at.load(std::memory_order_relaxed);
            trail.sung[size_t(i)].store(voiced ? sung : 0, std::memory_order_relaxed);
            trail.tuned[size_t(i)].store(voiced ? sung + correction + shift : 0, std::memory_order_relaxed);
            trail.at.store((i + 1) % Trail::size, std::memory_order_release);
        }
    }
    void control() override {
        vowel += (voiced ? 1.f : -1.f) * float(kTick) / (0.012f * rate);
        vowel = std::clamp(vowel, 0.f, 1.f);
        const auto s = chosen();
        const float along[2] = {steps1, steps2}, loud[2] = {level1, level2};
        singers[0].semitones = correction + shift;
        singers[0].gain = 1;
        for (int i = 0; i < 2; ++i) {
            auto& v = singers[size_t(i + 1)];
            const float interval = float(s.note(s.nearest(target) + int(along[i])) - s.note(s.nearest(target)));
            v.semitones = correction + shift + interval;
            v.gain = loud[i];
        }
    }
    // One piece of the voice around the pulse that lies about the latency back.
    void launch(Singer& v, double centre, bool plain) {
        Grain* free = nullptr;
        for (auto& g : v.grains) if (!g.on) { free = &g; break; }
        if (!free) return;
        const double delay = getLatencySamples();
        const bool moved = !plain || formant != 0 || std::abs(v.semitones) > 0.01f;
        free->on = true;
        free->centre = centre;
        free->half = period;
        free->gain = 1;
        free->speed = 1;
        free->from = centre - delay;
        if (!voiced || !moved) return;
        // Faster pieces run ahead of their centre. They must not overtake the input.
        free->speed = std::clamp(ratio(formant), 0.5f, 1 + std::max(0.f, float(delay) - 0.5f * period) / period);
        free->from = pulse + std::round((centre - delay - pulse) / period) * period;
    }
    Stereo read(double t) const {
        const auto i = int64_t(std::floor(t));
        const float x = float(t - double(i));
        const auto &a = past[size_t(i - 1) & mask], &b = past[size_t(i) & mask], &c = past[size_t(i + 1) & mask], &d = past[size_t(i + 2) & mask];
        const auto one = [x](float p, float q, float r, float s) {
            const float slope = 0.5f * (r - p), curve = p - 2.5f * q + 2 * r - 0.5f * s, cube = 0.5f * (s - p) + 1.5f * (q - r);
            return ((cube * x + curve) * x + slope) * x + q;
        };
        return {one(a.left, b.left, c.left, d.left), one(a.right, b.right, c.right, d.right)};
    }
    void render(float* l, float* r, int n) override {
        for (int i = 0; i < n; ++i) {
            const auto here = size_t(now) & mask;
            past[here] = {l[i], r[i]};
            const float mono = 0.5f * (l[i] + r[i]);
            smoothLow += std::min(1.f, 900 * tau / rate) * (mono - smoothLow);
            slowLow += std::min(1.f, 50 * tau / rate) * (smoothLow - slowLow);
            low[here] = smoothLow - slowLow;
            ++now;
            if (finder.push(mono)) listen();
            Stereo out;
            for (size_t k = 0; k < singers.size(); ++k) {
                auto& v = singers[k];
                // The next piece begins one half before its centre.
                if (v.next < double(now) - 1) v.next = double(now) + period;
                while (v.next - period <= double(now)) {
                    launch(v, v.next, k == 0);
                    v.next += voiced ? std::max(0.12f * period, period / ratio(v.semitones)) : period;
                }
                Stereo sum;
                float weight = 0;
                for (auto& g : v.grains) {
                    if (!g.on) continue;
                    const double t = double(now) - 1 - g.centre;
                    if (t >= g.half) { g.on = false; continue; }
                    const float x = float(t) / g.half;
                    if (x <= -1) continue;
                    const float w = 0.5f + 0.5f * std::cos(0.5f * tau * x);
                    sum.add(g.speed == 1 && g.from == std::floor(g.from) && g.centre == std::floor(g.centre) ? past[size_t(int64_t(g.from + t)) & mask] : read(g.from + t * double(g.speed)), w);
                    weight += w;
                }
                const float level = v.gain * (k ? vowel : 1.f) / std::max(0.7f, weight);
                if (k == 0) out.add(sum, level);
                else {
                    const float side = (k == 1 ? -0.8f : 0.8f) * width;
                    out.add(sum, level * 0.8f, side);
                }
            }
            l[i] = out.left, r[i] = out.right;
        }
    }
    Design design() const override {
        return {1000, 576, {
            {"Sung and tuned", {16, 64, 968, 216}, kCyan, {}},
            {"Tuning", {16, 292, 716, 118}, kCyan, {"key", "scale", "amount", "speed", "human"}, 5},
            {"Output", {744, 292, 240, 118}, kAmber, {"mix", "level"}, 2},
            {"Voice", {744, 422, 240, 118}, kViolet, {"shift", "formant"}, 2},
            {"Voices that sing along", {16, 422, 716, 118}, kMint, {"voice1Level", "voice1Steps", "voice2Level", "voice2Steps", "width"}, 5},
        }, {}};
    }
    // Notes from low to high, time from left to right. Finds out the key from what was sung.
    class View final : public Display {
        VoiceTuner& tuner;
        juce::TextButton use{"Use"};
        int seen = -1, root = 0, kind = 1;
        float middle = 60;
        juce::String guess;
        void think() {
            static constexpr float major[] = {6.35f, 2.23f, 3.48f, 2.33f, 4.38f, 4.09f, 2.52f, 5.19f, 2.39f, 3.66f, 2.29f, 2.88f},
                                   minor[] = {6.33f, 2.68f, 3.52f, 5.38f, 2.60f, 3.53f, 2.54f, 4.75f, 3.98f, 2.69f, 3.34f, 3.17f};  // Krumhansl and Kessler
            std::array<float, 12> n;
            float sum = 0;
            for (size_t i = 0; i < 12; ++i) sum += n[i] = tuner.trail.notes[i].load();
            juce::String now;
            if (sum > 600) {  // three seconds of singing
                float best = -1.e9f;
                for (int k = 0; k < 24; ++k) {
                    const float* p = k < 12 ? major : minor;
                    const float mean = k < 12 ? 3.483f : 3.709f, size = k < 12 ? 4.37f : 3.95f;
                    float fit = 0;
                    for (int i = 0; i < 12; ++i) fit += (p[(i - k % 12 + 12) % 12] - mean) / size * n[size_t(i)];
                    if (fit > best) best = fit, root = k % 12, kind = k < 12 ? 1 : 2;
                }
                now = "Sounds like " + kKeys[root] + (kind == 1 ? " major" : " minor");
            }
            const bool same = int(tuner.key) == root && int(tuner.scale) == kind;
            use.setVisible(now.isNotEmpty() && !same);
            if (now != guess) guess = now, repaint();
        }
    public:
        View(Editor& e, VoiceTuner& t) : Display(e), tuner(t) {
            help = "Grey is what was sung, the bright line what comes out. The lines are the notes of the key.";
            use.setHelpText("Takes over the key that fits to what was sung");
            use.onClick = [this] {
                editor.edit(*editor.find("key"), float(root));
                editor.edit(*editor.find("scale"), float(kind));
            };
            addChildComponent(use);
        }
        void resized() override { use.setBounds(getWidth() - 62, 8, 52, 22); }
        void refresh() override {
            const int now = tuner.trail.at.load(std::memory_order_acquire);
            think();
            if (now == seen) return;
            seen = now;
            float sum = 0;
            int n = 0;
            for (int i = 0; i < 100; ++i) if (const float v = tuner.trail.tuned[size_t((now - 1 - i + 2 * Trail::size) % Trail::size)].load(); v > 0) sum += v, ++n;
            if (n > 5) middle += 0.08f * (sum / float(n) - middle);
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const float h = float(getHeight()), w = float(getWidth()) - 40, unit = h / 16;
            const auto y = [&](float midi) { return h / 2 - (midi - middle) * unit; };
            const auto s = tuner.chosen();
            for (int m = int(middle) - 8; m <= int(middle) + 9; ++m) {
                const float at = y(float(m));
                if (at < 6 || at > h - 6) continue;
                const bool in = s.holds(m), home = in && ((m - s.root) % 12 + 12) % 12 == 0;
                if (!in) continue;
                g.setColour(juce::Colour(home ? kCyan : kLine).withAlpha(home ? 0.45f : 1.f));
                g.drawHorizontalLine(juce::roundToInt(at), 38, float(getWidth()) - 2);
                write(g, {4, juce::roundToInt(at) - 7, 32, 14}, noteName(float(m)), 11, juce::Colour(home ? kCyan : kQuiet), juce::Justification::centredRight);
            }
            const auto draw = [&](const std::array<std::atomic<float>, Trail::size>& row, juce::Colour c, float thick) {
                juce::Path p;
                bool open = false;
                float last = 0;
                for (int i = 0; i < Trail::size; ++i) {
                    const float v = row[size_t((std::max(0, seen) + i) % Trail::size)].load();
                    if (v <= 0 || std::abs(v - last) > 7) open = false;
                    last = v;
                    if (v <= 0) continue;
                    const juce::Point<float> at(40 + w * float(i) / Trail::size, std::clamp(y(v), 2.f, h - 2));
                    if (open) p.lineTo(at); else p.startNewSubPath(at), p.lineTo(at.translated(0.5f, 0));
                    open = true;
                }
                g.setColour(c);
                g.strokePath(p, juce::PathStrokeType(thick, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
            };
            draw(tuner.trail.sung, juce::Colour(kQuiet).withAlpha(0.7f), 1.6f);
            draw(tuner.trail.tuned, juce::Colour(kCyan), 2.6f);
            if (guess.isNotEmpty()) write(g, {getWidth() - 290, 9, use.isVisible() ? 220 : 278, 20}, guess, 13, juce::Colour(kAmber), juce::Justification::centredRight, true);
        }
    };
    void displays(Editor& e) override { e.show(std::make_unique<View>(e, *this), {28, 90, 944, 180}); }
    std::vector<Preset> presets() const override {
        return {
            {"Natural/Gentle Tuning", {}},
            {"Natural/Barely There", {{"amount", 0.6f}, {"speed", 110}, {"human", 0.6f}}},
            {"Natural/Steady Lead", {{"speed", 18}, {"human", 0.15f}}},
            {"Effect/Hard Tune", {{"speed", 0}, {"human", 0}}},
            {"Effect/Robot Child", {{"speed", 0}, {"human", 0}, {"shift", 7}, {"formant", 5}}},
            {"Effect/Deep Stranger", {{"speed", 30}, {"shift", -7}, {"formant", -5}}},
            {"Voices/Third and Fifth", {{"scale", 1}, {"voice1Level", 0.6f}, {"voice2Level", 0.5f}, {"speed", 25}}},
            {"Voices/Minor Choir", {{"scale", 2}, {"voice1Level", 0.7f}, {"voice1Steps", 2}, {"voice2Level", 0.7f}, {"voice2Steps", -3}, {"width", 1}, {"speed", 30}}},
            {"Voices/Octave Doubles", {{"voice1Level", 0.6f}, {"voice1Steps", -7}, {"voice2Level", 0.35f}, {"voice2Steps", 7}, {"scale", 1}, {"width", 0.4f}}},
            {"Voices/Living Backing", routed({{"scale", 1}, {"voice1Level", 0.5f}, {"voice2Level", 0.5f}, {"voice2Steps", -3}, {"width", 0.9f}, {"curve1Length", 7}}, {{Motion::curve1, "voice1Level", 0.3}, {Motion::velocity, "voice2Level", 0.25}})},
        };
    }
public:
    VoiceTuner() : Effect(JucePlugin_Name, {.effect = true}) {
        namePreset("Gentle Tuning");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::VoiceTuner(); }

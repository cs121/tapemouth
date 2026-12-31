// Lets a voice, or any other sound, speak through chords. The chords come from held notes, from the melody
// that is sung or from another track. No delay: the bands are plain filters.
#include "editor.h"
#include "pitch.h"

namespace tapemouth {
namespace {
constexpr int kMost = 32;  // bands
constexpr float kBottom = 90, kTop = 11000;

// A row of band-passes of fourth order, laid out so that the compiler can work on several at once.
struct Filters {
    std::array<float, kMost> a1{}, a2{}, a3{}, k{};
    struct State { std::array<float, kMost> s1{}, s2{}, t1{}, t2{}; };
    void tune(int count, float shift, float rate) {
        const float step = std::log(kTop / kBottom) / float(count - 1);
        for (int i = 0; i < kMost; ++i) {
            const float hz = std::clamp(kBottom * std::exp(step * float(std::min(i, count - 1))) * shift, 30.f, 0.45f * rate);
            const float g = std::tan(std::numbers::pi_v<float> * hz / rate), damping = std::clamp(1.55f * step, 0.12f, 1.2f);
            k[size_t(i)] = damping;
            a1[size_t(i)] = 1 / (1 + g * (g + damping));
            a2[size_t(i)] = g * a1[size_t(i)];
            a3[size_t(i)] = g * a2[size_t(i)];
        }
    }
    void run(State& s, float x, std::array<float, kMost>& out, int count) const {
        for (int i = 0; i < count; ++i) {
            const auto n = size_t(i);
            const auto pass = [&](float in, float& p, float& q) {
                const float v3 = in - q, v1 = a1[n] * p + a2[n] * v3, v2 = q + a2[n] * p + a3[n] * v3;
                p = 2 * v1 - p, q = 2 * v2 - q;
                return v1 * k[n];
            };
            out[n] = pass(pass(x, s.s1[n], s.s2[n]), s.t1[n], s.t2[n]);
        }
    }
};

class ChordVocoder final : public Effect {
    const float& carrier = knob("carrier", "Carrier", 0, 1, 0, {.help = "What the voice speaks through: the built-in synthesizer or the side chain, for example a pad on another track.", .choices = {"Synth", "Side Chain"}});
    const float& follow = knob("follow", "Follow", 0, 1, 1, {.help = "On: the chord follows the sung melody. Off: it stays on the root. Held MIDI notes always win.", .choices = kOffOn});
    const float& key = knob("key", "Key", 0, 11, 0, {.help = "Root of the key for the automatic chords.", .choices = kKeys});
    const float& scale = knob("scale", "Scale", 0, 8, 1, {.help = "Notes of the automatic chords.", .choices = kScales});
    const float& chord = knob("chord", "Chord", 0, 5, 2, {.help = "How many notes sound together. Held MIDI notes make their own chord.", .choices = {"Unison", "Fifth", "Triad", "Seventh", "Open", "Cluster"}});
    const float& octave = knob("octave", "Octave", -2, 2, -1, {.step = 1, .help = "Height of the automatic chords.", .smooth = false});
    const float& glide = knob("glide", "Glide", 0, 1, 0.03f, {.skew = 0.4f, .unit = "s", .help = "Time to slide to the next chord."});
    const float& shape = knob("shape", "Wave", 0, 1, 0.15f, {.help = "From a bright saw to a hollow pulse."});
    const float& detune = knob("detune", "Detune", 0, 1, 0.3f, {.help = "Two waves per note drift apart. Makes the chord wide and warm."});
    const float& air = knob("air", "Air", 0, 1, 0.08f, {.help = "Noise in the carrier, for whispering."});
    const float& bandCount = knob("bands", "Bands", 8, kMost, 24, {.step = 1, .help = "Few bands sound like an old machine, many are easy to understand.", .smooth = false});
    const float& shift = knob("shift", "Formant", -12, 12, 0, {.step = 0.1f, .unit = "st", .help = "Makes the throat smaller or larger. The chord stays."});
    const float& attack = knob("attack", "Attack", 1, 100, 3, {.step = 0.1f, .skew = 0.5f, .unit = "ms", .help = "How fast the bands open."});
    const float& release = knob("release", "Release", 5, 2000, 45, {.step = 0.1f, .skew = 0.35f, .unit = "ms", .help = "How fast the bands close. Long values smear words into pads."});
    const float& consonants = knob("consonants", "Consonants", 0, 1, 0.4f, {.label = "S and T", .help = "Lets the hiss of consonants through, so that words stay clear."});
    const float& freeze = knob("freeze", "Freeze", 0, 1, 0, {.help = "Holds the vowel of this moment.", .choices = kOffOn});
    const float& width = knob("width", "Width", 0, 1, 0.5f, {.help = "Spreads neighbouring bands to the left and right."});

    using Row = std::array<float, kMost>;
    struct Tone { float note = 60, target = 60, level = 0; bool on = false; std::array<float, 2> phase{}, step{}; };
    std::array<Tone, 8> tones;
    Filters ear, mouth;
    Filters::State heard, spokenLeft, spokenRight;
    Row voice{}, drive{}, target{}, gain{};  // loudness per band of the voice and of the carrier, and what follows from it
    std::array<std::atomic<float>, kMost> shown{};
    std::array<std::atomic<float>, 8> shownNotes{};
    std::bitset<128> notes;
    PitchFinder finder;
    float knownCount = 0, knownShift = 99, highState = 0, highState2 = 0, sung = 60;
    int root = 60, wait = 0, tuned = 0;  // the root is a note, so that it stays when the scale changes
    bool started = false;

    double getTailLengthSeconds() const override { return 2; }
    void prepare() override { finder.prepare(rate); knownCount = 0; }
    void silence() override {
        heard = spokenLeft = spokenRight = {};
        voice.fill(0), drive.fill(0), target.fill(0), gain.fill(0);
        for (auto& t : tones) t = {};
        notes.reset();
        finder.reset();
        highState = highState2 = 0;
        sung = 60, root = 60, wait = 0;
        started = false;
    }
    void note(int k, float velocity) override { notes.set(size_t(k), velocity > 0); }

    void choose() {  // the notes of the chord
        std::array<float, 8> wanted{};
        int n = 0;
        if (notes.any()) {
            for (int k = 0; k < 128 && n < 8; ++k) if (notes.test(size_t(k))) wanted[size_t(n++)] = float(k);
        } else {
            static constexpr int steps[6][5] = {{0}, {0, 4}, {0, 2, 4}, {0, 2, 4, 6}, {0, 4, 9, 11}, {0, 1, 2, 4, 6}}, counts[6] = {1, 2, 3, 4, 4, 5};
            const auto s = Scale::of(int(key), int(scale));
            const int at = s.nearest(follow > 0.5f ? float(root) : 60 + float(int(key)));
            for (; n < counts[int(chord)]; ++n) wanted[size_t(n)] = float(s.note(at + steps[int(chord)][n]) + 12 * int(octave));
        }
        for (size_t i = 0; i < tones.size(); ++i) {
            auto& t = tones[i];
            const bool on = int(i) < n;
            if (on) t.target = std::clamp(wanted[i], 12.f, 108.f);
            if (on && t.level < 0.001f) t.note = t.target;  // a new note does not slide in from somewhere
            t.on = on;
            shownNotes[i].store(on ? t.target : -1, std::memory_order_relaxed);
        }
    }
    void control() override {
        const int count = int(bandCount);
        if (knownCount != bandCount || knownShift != shift) {
            if (knownCount != bandCount) heard = spokenLeft = spokenRight = {};
            knownCount = bandCount, knownShift = shift;
            ear.tune(count, 1, rate);
            mouth.tune(count, ratio(shift), rate);
        }
        // Every band of the carrier is brought to the loudness of the voice there. That keeps words clear with any carrier.
        float strongest = 0;
        for (int b = 0; b < count; ++b) strongest = std::max(strongest, drive[size_t(b)]);
        for (int b = 0; b < count; ++b) target[size_t(b)] = drive[size_t(b)] > 1.e-6f ? std::min(24.f, voice[size_t(b)] / std::max(drive[size_t(b)], 0.05f * strongest + 1.e-5f)) : 0.f;
        choose();
        const float slide = glide < 0.002f ? 1.f : 1 - std::exp(-float(kTick) / (glide * 0.4f * rate));
        for (size_t i = 0; i < tones.size(); ++i) {
            auto& t = tones[i];
            t.note += slide * (t.target - t.note);
            const float hz = hertzOf(t.note) * bend, apart = 0.18f * detune;
            t.step[0] = hz * ratio(-apart) / rate;
            t.step[1] = hz * ratio(apart * 0.9f) / rate;
        }
        for (int b = 0; b < kMost; ++b) shown[size_t(b)].store(b < count ? voice[size_t(b)] : 0, std::memory_order_relaxed);
    }
    void sing() {  // a new measurement of the pitch: the chord changes only when a note is held for a moment
        if (finder.clarity < 0.8f || finder.hertz < 60) { wait = 0; return; }
        sung = midiOf(finder.hertz);
        const auto s = Scale::of(int(key), int(scale));
        const int now = s.note(s.nearest(sung));
        if (!started || !s.holds(root)) { root = now, started = true; return; }
        if (now == root || std::abs(sung - float(now)) + 0.2f > std::abs(sung - float(root))) { wait = 0; return; }
        if (++wait >= 5) root = now, wait = 0;
    }
    static float edge(float t, float dt) {  // rounds the corner of a saw
        if (t < dt) { t /= dt; return t + t - t * t - 1; }
        if (t > 1 - dt) { t = (t - 1) / dt; return t * t + t + t + 1; }
        return 0;
    }
    Stereo play() {
        Stereo out;
        const float fade = 1 / (0.008f * rate);
        int sounding = 0;
        for (auto& t : tones) {
            t.level += std::clamp((t.on ? 1.f : 0.f) - t.level, -fade, fade);
            if (t.level <= 0) continue;
            ++sounding;
            for (size_t v = 0; v < 2; ++v) {
                float &p = t.phase[v];
                const float d = t.step[v];
                p += d;
                if (p >= 1) p -= 1;
                const float saw = 2 * p - 1 - edge(p, d);
                float q = p + 0.5f + 0.08f * float(v);
                if (q >= 1) q -= 1;
                const float other = 2 * q - 1 - edge(q, d);
                out.add({(saw - shape * other) * t.level, (saw - shape * other) * t.level}, 0.35f, v ? 0.5f * detune : -0.5f * detune);
            }
        }
        const float quiet = 1 / std::sqrt(float(std::max(1, sounding))), n = air * 0.9f;
        const float hiss = random.bipolar() * n;
        return {out.left * quiet * (1 - 0.6f * air) + hiss, out.right * quiet * (1 - 0.6f * air) + hiss};
    }
    void render(float* l, float* r, int n) override {
        const int count = int(bandCount);
        const float rise = 1 - std::exp(-1 / (attack * 0.001f * rate)), fall = 1 - std::exp(-1 / (release * 0.001f * rate));
        const float quick = 1 - std::exp(-1 / (0.002f * rate)), rest = 1 - std::exp(-1 / (0.05f * rate)), ease = 1 - std::exp(-1 / (0.001f * rate)), bright = std::min(1.f, tau * 5200 / rate);
        const bool hold = freeze > 0.5f, outside = carrier > 0.5f;
        Row in, left, right;
        for (int i = 0; i < n; ++i) {
            const float mono = 0.5f * (l[i] + r[i]);
            if (finder.push(mono)) sing();
            const Stereo c = !outside ? play() : this->Instrument::key[0] ? Stereo{this->Instrument::key[0][blockOffset + i], this->Instrument::key[1][blockOffset + i]} : Stereo{};
            ear.run(heard, mono, in, count);
            mouth.run(spokenLeft, c.left, left, count);
            mouth.run(spokenRight, c.right, right, count);
            Stereo out;
            for (int b = 0; b < count; ++b) {
                const auto k = size_t(b);
                const float x = std::abs(in[k]) * 1.57f, y = (std::abs(left[k]) + std::abs(right[k])) * 0.785f;
                if (!hold) voice[k] += (x > voice[k] ? rise : fall) * (x - voice[k]);
                drive[k] += (y > drive[k] ? quick : rest) * (y - drive[k]);
                gain[k] += ease * (target[k] - gain[k]);
            }
            for (int b = 0; b < count; ++b) {
                const auto k = size_t(b);
                const float side = b & 1 ? width * 0.7f : -width * 0.7f;
                out.left += left[k] * gain[k] * (1 - std::max(0.f, side));
                out.right += right[k] * gain[k] * (1 + std::min(0.f, side));
            }
            highState += bright * (mono - highState);
            highState2 += bright * (mono - highState - highState2);
            const float hiss = hold ? 0.f : (mono - highState - highState2) * consonants * 1.2f;
            const auto limit = [](float x) {  // bends towards 1 where several bands meet
                const float a = std::abs(x);
                return a <= 0.7f ? x : std::copysign(0.7f + 0.3f * (a - 0.7f) / (a - 0.4f), x);
            };
            l[i] = limit(1.5f * out.left + hiss), r[i] = limit(1.5f * out.right + hiss);
        }
    }

    // Bands of the voice and the notes of the chord on a small keyboard.
    class View final : public Display {
        const ChordVocoder& owner;
        Row level{};
        std::array<float, 8> chord{};
    public:
        View(Editor& e, const ChordVocoder& o) : Display(e), owner(o) { help = "Bars: how loud the voice is in every band. Keys below: the chord that sounds now."; }
        void refresh() override {
            for (size_t i = 0; i < level.size(); ++i) {
                const float now = std::clamp(1 + juce::Decibels::gainToDecibels(owner.shown[i].load(), -100.f) / 66, 0.f, 1.f);
                level[i] = std::max(now, level[i] * 0.86f);
            }
            for (size_t i = 0; i < chord.size(); ++i) chord[i] = owner.shownNotes[i].load();
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            auto area = getLocalBounds().toFloat().reduced(10);
            auto keys = area.removeFromBottom(46);
            area.removeFromBottom(10);
            const int count = int(owner.bandCount);
            const float dx = area.getWidth() / float(count);
            for (int i = 0; i < count; ++i) {
                const juce::Rectangle<float> slot(area.getX() + float(i) * dx + 2, area.getY(), dx - 4, area.getHeight());
                g.setColour(juce::Colour(kLine).withAlpha(0.5f));
                g.fillRoundedRectangle(slot, 3);
                g.setColour(juce::Colour(kCyan).interpolatedWith(juce::Colour(kViolet), float(i) / float(count)));
                g.fillRoundedRectangle(slot.withTop(slot.getBottom() - std::max(2.f, level[size_t(i)] * slot.getHeight())), 3);
            }
            constexpr int first = 24, whites = 42;  // C1 to B6
            static constexpr bool black[] = {false, true, false, true, false, false, true, false, true, false, true, false};
            const float w = keys.getWidth() / whites;
            const auto lit = [&](int midi) { for (float c : chord) if (juce::roundToInt(c) == midi) return true; return false; };
            for (int pass = 0; pass < 2; ++pass) {
                int white = 0;
                for (int midi = first; white < whites; ++midi) {
                    const bool dark = black[midi % 12];
                    if (dark == (pass == 1)) {
                        const auto box = dark ? juce::Rectangle<float>(keys.getX() + float(white) * w - w * 0.3f, keys.getY(), w * 0.6f, 28)
                                              : juce::Rectangle<float>(keys.getX() + float(white) * w + 0.7f, keys.getY(), w - 1.4f, keys.getHeight());
                        g.setColour(lit(midi) ? juce::Colour(kAmber) : juce::Colour(dark ? 0xff0a1015 : 0xff3a4b55));
                        g.fillRoundedRectangle(box, 2);
                    }
                    if (!dark) ++white;
                }
            }
            if (owner.carrier > 0.5f && !owner.sideChain()) write(g, area.toNearestInt(), "Choose a track as side chain of this plug-in", 16, juce::Colour(kAmber), juce::Justification::centred, true);
        }
    };
    bool sideChain() const { return getChannelCountOfBus(true, 1) > 0; }
    Design design() const override {
        return {1000, 578, {
            {"Voice and chord", {16, 64, 968, 220}, kCyan, {}},
            {"Chord", {16, 296, 544, 116}, kAmber, {"carrier", "follow", "key", "scale", "chord", "octave", "glide"}, 7},
            {"Sound of the synth", {572, 296, 224, 116}, kViolet, {"shape", "detune", "air"}, 3},
            {"Output", {808, 296, 176, 116}, kAmber, {"mix", "level"}, 2},
            {"Speech", {16, 424, 968, 118}, kMint, {"bands", "shift", "attack", "release", "consonants", "width", "freeze"}, 7},
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<View>(e, *this), {28, 90, 944, 184}); }
    std::vector<Preset> presets() const override {
        return {
            {"Follow/Singing Chords", {}},
            {"Follow/Minor Shadow", {{"scale", 2}, {"chord", 3}, {"detune", 0.5f}, {"glide", 0.12f}, {"width", 0.8f}}},
            {"Follow/One Voice Robot", {{"scale", 0}, {"chord", 0}, {"octave", 0}, {"glide", 0}, {"detune", 0}, {"shape", 0.6f}, {"width", 0}, {"bands", 18}}},
            {"Follow/Open Choir", {{"chord", 4}, {"detune", 0.6f}, {"release", 140}, {"width", 1}, {"glide", 0.08f}, {"air", 0.15f}}},
            {"Machine/Radio Android", {{"follow", 0}, {"chord", 1}, {"bands", 10}, {"detune", 0.05f}, {"shape", 0.8f}, {"width", 0}, {"consonants", 0.2f}}},
            {"Machine/Giant", {{"follow", 0}, {"chord", 1}, {"octave", -2}, {"shift", -7}, {"bands", 28}, {"release", 90}}},
            {"Machine/Whisper", {{"follow", 0}, {"air", 1}, {"bands", 32}, {"consonants", 0.6f}, {"width", 0.7f}}},
            {"Pads/Words to Clouds", {{"chord", 3}, {"attack", 60}, {"release", 1400}, {"detune", 0.7f}, {"consonants", 0.05f}, {"width", 1}, {"glide", 0.3f}}},
            {"Pads/Moving Throat", routed({{"follow", 0}, {"chord", 3}, {"scale", 2}, {"release", 220}, {"detune", 0.5f}, {"width", 0.8f}, {"curve1Length", 6}}, {{Motion::curve1, "shift", 0.3}, {Motion::velocity, "air", 0.2}})},
            {"Drums/Talking Beat", {{"follow", 0}, {"chord", 2}, {"scale", 2}, {"octave", -1}, {"attack", 1}, {"release", 25}, {"bands", 20}, {"consonants", 0.7f}, {"mix", 0.7f}}},
            {"Side Chain/Play Another Track (Side Chain)", {{"carrier", 1}, {"bands", 28}, {"release", 60}}},
        };
    }
public:
    ChordVocoder() : Effect(JucePlugin_Name, {.effect = true, .key = true}) {
        namePreset("Singing Chords");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::ChordVocoder(); }

// Sixteen drums that are computed while they play. Every part of each one has a dial: tone, noise, metal and click.
#include "drum-machines.h"
#include "editor.h"

namespace tapemouth {
namespace {
constexpr int kPads = 16, kStart = 1;  // the kit a new track begins with
constexpr std::array<const char*, kPads> kNames{"Kick", "Rim", "Snare", "Clap", "Snare 2", "Low Tom", "Closed Hat", "Floor Tom",
                                               "Pedal Hat", "Mid Tom", "Open Hat", "Perc 1", "High Tom", "Crash", "Perc 2", "Ride"};
// Measured once: brings every drum of the recipes to the same loudness as in the Slice Sampler.
constexpr std::array<std::array<float, kPads>, 8> kLevels{{
    {0.91f, 0.43f, 0.57f, 0.99f, 0.56f, 0.73f, 0.82f, 0.72f, 0.91f, 0.72f, 0.67f, 0.59f, 0.73f, 0.44f, 0.65f, 0.36f},
    {0.95f, 0.61f, 0.46f, 1.17f, 0.39f, 0.84f, 0.73f, 0.84f, 0.66f, 0.84f, 0.73f, 0.55f, 0.84f, 0.58f, 0.70f, 0.99f},
    {0.91f, 0.64f, 0.58f, 0.88f, 0.53f, 0.81f, 0.64f, 0.81f, 0.58f, 0.81f, 0.56f, 0.58f, 0.79f, 0.48f, 0.79f, 0.52f},
    {0.99f, 0.62f, 0.50f, 1.31f, 0.83f, 0.84f, 1.53f, 0.84f, 0.65f, 0.84f, 1.56f, 1.24f, 0.84f, 1.10f, 0.71f, 1.04f},
    {0.87f, 0.61f, 0.55f, 0.68f, 0.63f, 0.77f, 0.52f, 0.78f, 0.41f, 0.76f, 0.41f, 0.52f, 0.79f, 0.34f, 0.68f, 0.36f},
    {0.95f, 0.60f, 0.52f, 0.72f, 0.56f, 0.83f, 0.63f, 0.84f, 0.48f, 0.83f, 0.52f, 0.71f, 0.83f, 0.36f, 0.48f, 0.75f},
    {0.84f, 0.69f, 0.63f, 0.74f, 0.71f, 0.83f, 0.44f, 0.83f, 0.41f, 0.83f, 0.46f, 0.61f, 0.83f, 0.45f, 0.69f, 0.45f},
    {0.93f, 0.48f, 0.69f, 1.01f, 0.61f, 0.83f, 0.89f, 0.83f, 0.76f, 0.83f, 0.62f, 0.62f, 0.83f, 0.56f, 0.69f, 0.45f}}};

enum Dial { freq, tone, sweep, bendTime, hold, decay, ratio2, second, noise, hush, lowCut, highCut, claps, metal, ring, edge, bell, click, drive, loud, pan, choke, dials };
using Recipe = std::array<float, dials>;
Recipe recipe(int machine, int pad) {
    const auto& h = machines::all[size_t(machine)].hits[size_t(pad)];
    return {h.hz > 0 ? h.hz : 200, h.hz > 0 ? 1.f : 0.f, h.sweep, 1000 * h.bend, h.hold, h.decay, h.ratio > 0 ? h.ratio : 1.5f, h.second,
            h.noise, h.hush, h.low, h.high, h.claps ? 1.f : 0.f, h.metal, h.ring, h.edge, h.bell ? 1.f : 0.f, h.click, h.drive,
            kLevels[size_t(machine)][size_t(pad)], 0, pad == 6 || pad == 8 || pad == 10 ? 1.f : 0.f};
}

// One drum. The window draws with the same code that plays.
struct Strike {
    struct Pass {
        float a = 0, b = 0, high = 0;
        float low(float x, float g) {
            constexpr float damping = 1.414f;
            const float band = (a + g * (x - b)) / (1 + g * (g + damping)), deep = b + g * band;
            a = 2 * band - a, b = 2 * deep - b;
            high = x - deep - damping * band;
            return deep;
        }
    };
    struct Rates { float fall, pitch, second, hush, ring, snap, low, high, edge, hold; std::array<float, 6> square; };
    float age = 0, tone_ = 1, bend_ = 1, second_ = 1, hush_ = 1, ring_ = 1, snap_ = 1, phase = 0, phase2 = 0, tick = 0;
    std::array<float, 6> squares{};
    Pass floor, ceiling, edge1, edge2;
    Random random;

    static Rates rates(const Recipe& r, float rate, float tune, float metalTune) {
        constexpr std::array<float, 6> places{205.3f, 304.4f, 369.6f, 522.7f, 540, 800};
        const auto down = [&](float seconds) { return std::exp(-1 / (std::max(seconds, 0.0005f) * rate)); };
        const auto g = [&](float hz) { return std::tan(tau * 0.5f * std::min(hz, 0.44f * rate) / rate); };
        Rates x{down(r[decay]), down(r[bendTime] / 1000), down(2 * r[decay]), down(r[hush]), down(r[ring]), down(1 / 1500.f), g(r[lowCut]), g(r[highCut]), g(r[edge]), r[hold] * rate, {}};
        for (size_t k = 0; k < 6; ++k) x.square[k] = std::min(0.45f, places[k] * metalTune * (0.5f + 0.5f * tune) / rate);
        return x;
    }
    float next(const Recipe& r, const Rates& q, float rate, float tune) {
        const auto turn = [](float& at, float step) { at += step; at -= std::floor(at); return std::sin(tau * at); };
        float x = 0;
        if (snap_ > 1.e-4f) x += r[click] * snap_ * std::cos(tau * tick), tick += 1200 / rate, snap_ *= q.snap;
        if (r[tone] > 0) {
            const float step = std::min(0.45f, r[freq] * tune * (1 + r[sweep] * bend_) / rate);
            x += r[tone] * turn(phase, step) * tone_;
            if (r[second] > 0) x += r[tone] * r[second] * turn(phase2, std::min(0.45f, step * r[ratio2])) * tone_ * second_;
        }
        if (r[noise] > 0) {
            floor.low(random.bipolar(), q.low);
            float env = hush_;
            if (r[claps] > 0.5f) {
                const float t = age / rate;
                env = t >= 0.03f ? hush_ : 0;
                for (const float at : {0.f, 0.011f, 0.021f}) if (t >= at && t < at + 0.05f) env += std::exp(-(t - at) * 260);
            }
            x += 1.3f * r[noise] * ceiling.low(floor.high, q.high) * env;
        }
        if (r[metal] > 0 && ring_ > 1.e-5f) {
            float sum = 0;
            for (size_t k = r[bell] > 0.5f ? 4 : 0; k < 6; ++k) {
                auto& p = squares[k];
                const float d = q.square[k];
                p += d;
                p -= std::floor(p);
                const auto corner = [d](float t) { if (t < d) { t /= d; return t + t - t * t - 1; } if (t > 1 - d) { t = (t - 1) / d; return t * t + t + t + 1; } return 0.f; };
                const float half = p + 0.5f - std::floor(p + 0.5f);
                sum += (p < 0.5f ? 1.f : -1.f) + corner(p) - corner(half);
            }
            edge1.low(sum, q.edge), edge2.low(edge1.high, q.edge);
            x += (r[bell] > 0.5f ? 0.5f : 0.45f) * r[metal] * edge2.high * ring_;
        }
        if (age >= q.hold) tone_ *= q.fall;
        bend_ *= q.pitch, second_ *= q.second, ring_ *= q.ring;
        if (r[claps] < 0.5f || age >= 0.03f * rate) hush_ *= q.hush;
        ++age;
        return x * (1 + r[drive]) / (1 + r[drive] * std::abs(x));
    }
    bool over(const Recipe& r, float rate) const {
        return age > 0.06f * rate && (r[tone] <= 0 || tone_ < 3.e-5f) && (r[noise] <= 0 || hush_ < 3.e-5f) && (r[metal] <= 0 || ring_ < 3.e-5f);
    }
};

juce::String sideText(float v) {
    const int n = juce::roundToInt(100 * v);
    return n == 0 ? juce::String("Center") : juce::String(std::abs(n)) + (n < 0 ? " L" : " R");
}
juce::String factorText(float v) { return "x " + juce::String(v, 2); }
juce::String levelsText(float v) { return v < 7.5f ? juce::String("Off") : juce::String(juce::roundToInt(v)); }

class DrumSynth final : public Instrument {
    const float& tuning = knob("pitch", "Pitch", -24, 24, 0, {.step = 0.1f, .unit = "st", .help = "Transposes the tones of all pads."});
    const float& alloy = knob("metalTune", "Metal Tune", 0.4f, 2.5f, 1, {.label = "Metal", .help = "Pitch of everything metallic: hats, cymbals and bells.", .text = factorText});
    const float& steps = knob("bits", "Converter Steps", 0, 256, 0, {.step = 1, .skew = 0.5f, .label = "Steps", .help = "Few steps of loudness sound like an early sampling machine. Below 8 it is off.", .text = levelsText, .smooth = false});
    const float& clock_ = knob("clock", "Converter Rate", 4000, 48000, 48000, {.step = 1, .skew = 0.5f, .label = "Rate", .unit = "Hz", .help = "A low sample rate makes the sound dusty."});
    const float& roof = knob("roof", "Top", 800, 20000, 16000, {.step = 1, .skew = 0.4f, .unit = "Hz", .help = "Takes the treble off the whole kit."});
    const float& melodic = knob("keys", "Keys play", 0, kPads, 0, {.label = "Keys", .help = "The keys from E3 (MIDI 52) upwards play this pad in tune, at C4 (MIDI 60) as it is. Makes a bass out of a kick.",
                                .choices = {"Off", "Pad 1", "Pad 2", "Pad 3", "Pad 4", "Pad 5", "Pad 6", "Pad 7", "Pad 8", "Pad 9", "Pad 10", "Pad 11", "Pad 12", "Pad 13", "Pad 14", "Pad 15", "Pad 16"}});
    std::array<std::array<const float*, dials>, kPads> knobs{};
    struct Voice : VoiceBase {
        int pad = 0;
        float velocity = 0, fade = 1, fading = 0, tune = 1;
        Strike sound;
        Strike::Rates rates{};
        Recipe recipe{};
    };
    std::array<Voice, 24> voices{};
    struct Output { float *left = nullptr, *right = nullptr; Declick fade; Strike::Pass top[2]; float due = 1; Stereo held; int rest = 0; };
    std::array<Output, kPads> outputs;

    void prepare() override { for (auto& o : outputs) o.fade.fall = stolen.fall; }
    void beginBlock(juce::AudioBuffer<float>& audio) override {
        int c = 2;
        for (int i = 0; i < kPads; ++i) {
            auto& out = outputs[size_t(i)];
            out.left = out.right = nullptr;
            if (getChannelCountOfBus(false, i + 1) != 2) continue;
            if (c + 1 < audio.getNumChannels()) out.left = audio.getWritePointer(c), out.right = audio.getWritePointer(c + 1);
            c += 2;
        }
    }
    void retire(const VoiceBase& v) override { outputs[size_t(static_cast<const Voice&>(v).pad)].fade.add(v.last); }
    void silence() override {
        voices = {};
        for (auto& o : outputs) o.fade.rest = {}, o.top[0] = o.top[1] = {}, o.due = 1, o.held = {}, o.rest = 0;
    }
    int active() const override { int n = 0; for (auto& v : voices) n += v.key >= 0; return n; }
    void shape(Voice& v) {
        for (size_t d = 0; d < dials; ++d) v.recipe[d] = *knobs[size_t(v.pad)][d];
        v.rates = Strike::rates(v.recipe, rate, v.tune * ratio(tuning) * bend, alloy);
    }
    void note(int key, float velocity) override {
        int pad = key - 36;
        float tune = 1;
        const bool played = melodic > 0 && key >= 52;
        if (played) pad = int(melodic) - 1, tune = ratio(float(key - 60));
        if (velocity == 0 || pad < 0 || pad >= kPads) return;
        const int group = int(*knobs[size_t(pad)][choke]);
        for (auto& v : voices)
            if (v.key >= 0 && ((group > 0 && int(*knobs[size_t(v.pad)][choke]) == group) || (played && v.pad == pad))) v.fading = 1 / (0.004f * rate), v.off = true;
        auto& v = take(voices);
        v.key = key, v.pad = pad, v.velocity = velocity, v.tune = tune;
        v.sound.random.seed = 7919u + 31u * uint32_t(pad) + 6661u * v.order;
        shape(v);
        hits[size_t(pad)].fetch_add(1, std::memory_order_relaxed);
    }
    void control() override { for (auto& v : voices) if (v.key >= 0) shape(v); }
    void render(float* l, float* r, int n) override {
        std::array<std::array<Stereo, kTick>, kPads> mix{};
        std::array<int, kPads> sounding{};
        for (auto& v : voices) {
            if (v.key < 0) continue;
            auto& to = mix[size_t(v.pad)];
            auto& until = sounding[size_t(v.pad)];
            const float tune = v.tune * ratio(tuning) * bend, gain = 0.6f * v.velocity * v.recipe[loud];
            for (int i = 0; i < n; ++i) {
                until = std::max(until, i + 1);
                const float x = v.sound.next(v.recipe, v.rates, rate, tune) * gain * v.fade;
                v.last = {};
                v.last.add({x, x}, 1, v.recipe[pan]);
                to[size_t(i)].add(v.last, 1);
                v.fade -= v.fading;
                if (v.fade <= 0) { v.key = -1; break; }
                if (v.sound.over(v.recipe, rate)) { v.key = -1; break; }
            }
        }
        const float g = std::tan(tau * 0.5f * std::min(float(roof), 0.44f * rate) / rate), pace = clock_ / rate;
        for (size_t p = 0; p < kPads; ++p) {
            auto& o = outputs[p];
            for (int i = 0; i < n; ++i) {
                Stereo x;
                if (i < sounding[p] || o.fade.rest.left != 0 || o.fade.rest.right != 0) o.rest = int(0.05f * rate);
                if (o.rest > 0) {
                    if (--o.rest == 0) o.top[0] = o.top[1] = {}, o.due = 1, o.held = {};
                    x = mix[p][size_t(i)];
                    x.add(o.fade.next(), 1);
                    if (pace < 0.99f || steps >= 7.5f) {
                        if ((o.due += std::min(1.f, pace)) >= 1) {
                            o.due -= 1;
                            const float s = steps >= 7.5f ? 1.7f * steps : 0;
                            o.held = s > 0 ? Stereo{std::round(x.left * s) / s, std::round(x.right * s) / s} : x;
                        }
                        x = o.held;
                    }
                    x = {o.top[0].low(x.left, g), o.top[1].low(x.right, g)};
                }
                if (o.left) o.left[blockOffset + i] = x.left, o.right[blockOffset + i] = x.right;
                l[i] += x.left, r[i] += x.right;
            }
        }
    }

    // ------------------------------------------------------------------ window
    static juce::String id(int pad, const char* what) { return "pad" + juce::String(pad + 1) + what; }
    struct Grid final : Display {
        std::array<int, kPads> known{};
        std::array<float, kPads> flash{};
        int down = -1;
        explicit Grid(Editor& e) : Display(e) {
            help = "Click a pad to play and edit it. MIDI notes 36 to 51. Right-click copies a drum to another pad.";
            for (size_t i = 0; i < kPads; ++i) known[i] = editor.synth.hits[i].load();
        }
        juce::Rectangle<int> cell(int pad) const { const int w = getWidth() / 4, h = getHeight() / 4; return {pad % 4 * w, getHeight() - (pad / 4 + 1) * h, w, h}; }
        void padChanged() override { repaint(); }
        void refresh() override {
            bool changed = false;
            for (size_t i = 0; i < kPads; ++i) {
                if (const int now = editor.synth.hits[i].load(); now != known[i]) known[i] = now, flash[i] = 1;
                changed |= flash[i] > 0;
                flash[i] = flash[i] < 0.04f ? 0 : flash[i] * 0.8f;
            }
            if (changed) repaint();
        }
        void paint(juce::Graphics& g) override {
            for (int i = 0; i < kPads; ++i) {
                const auto box = cell(i).reduced(4).toFloat();
                const bool chosen = editor.pad == i;
                g.setColour(juce::Colour(kPanel).interpolatedWith(juce::Colour(kCyan), 0.65f * flash[size_t(i)] + (chosen ? 0.16f : 0.f)));
                g.fillRoundedRectangle(box, 8);
                g.setColour(chosen ? juce::Colour(kCyan) : juce::Colour(kLine).brighter(0.15f));
                g.drawRoundedRectangle(box.reduced(0.7f), 8, chosen ? 2.f : 1.f);
                const auto inner = box.toNearestInt().reduced(9, 7);
                write(g, inner, juce::String(i + 1), 12, juce::Colour(kQuiet), juce::Justification::topLeft, true);
                const int group = int(editor.find(id(i, "Choke"))->get());
                write(g, inner, group ? "Choke " + juce::String(group) : noteName(float(36 + i)), 11, juce::Colour(group ? kAmber : kQuiet), juce::Justification::topRight);
                write(g, inner.translated(0, 6), kNames[size_t(i)], 14, juce::Colour(kText), juce::Justification::centred, true);
            }
        }
        void mouseDown(const juce::MouseEvent& e) override {
            int pad = -1;
            for (int i = 0; i < kPads; ++i) if (cell(i).contains(e.getPosition())) pad = i;
            if (pad < 0) return;
            editor.choose(pad);
            if (e.mods.isPopupMenu()) {
                juce::PopupMenu menu;
                menu.addSectionHeader("Copy this drum to");
                for (int i = 0; i < kPads; ++i) if (i != pad) menu.addItem(i + 1, "Pad " + juce::String(i + 1) + "  " + kNames[size_t(i)]);
                menu.showMenuAsync(juce::PopupMenu::Options().withMousePosition(), [safe = juce::Component::SafePointer<Grid>(this), pad](int to) { if (safe && to) safe->copy(pad, to - 1); });
                return;
            }
            down = pad;
            editor.synth.press(36 + pad, 0.85f);
        }
        void copy(int from, int to) {
            editor.remember();
            for (auto& c : editor.synth.controls) {
                const auto start = "pad" + juce::String(from + 1);
                const auto& name = c.parameter->paramID;
                if (!name.startsWith(start) || juce::CharacterFunctions::isDigit(name[start.length()]) || name.endsWith("Choke")) continue;
                auto& p = *editor.synth.find("pad" + juce::String(to + 1) + name.substring(start.length()));
                p.beginChangeGesture(), p.setValueNotifyingHost(p.convertTo0to1(c.parameter->get())), p.endChangeGesture();
            }
            editor.choose(to);
            editor.tell("Copied to pad " + juce::String(to + 1));
        }
        void mouseUp(const juce::MouseEvent&) override { if (down >= 0) editor.synth.press(36 + down, -1); down = -1; }
    };
    struct Picture final : Display {  // the drum as it will sound
        Recipe drawn{};
        float alloy = 0;
        std::vector<std::pair<float, float>> shape;
        float seconds = 0.5f;
        explicit Picture(Editor& e) : Display(e) { help = "The chosen drum from its start to its end. Click to hear it."; }
        void refresh() override {
            static constexpr std::array<const char*, dials> names{"Freq", "Tone", "Sweep", "Bend", "Hold", "Decay", "Ratio", "Second", "Noise", "Hush", "Low", "High", "Claps", "Metal", "Ring", "Edge", "Bell", "Click", "Drive", "Level", "Pan", "Choke"};
            Recipe now;
            for (size_t d = 0; d < dials; ++d) now[d] = editor.find(id(editor.pad, names[d]))->get();
            const float tuned = editor.find("metalTune")->get();
            if (now == drawn && tuned == alloy) return;
            drawn = now, alloy = tuned;
            constexpr float rate = 24000;
            const auto rates = Strike::rates(now, rate, 1, tuned);
            seconds = std::clamp(4.5f * std::max({now[tone] > 0 ? now[hold] + now[decay] : 0, now[noise] > 0 ? now[hush] : 0, now[metal] > 0 ? now[ring] : 0}), 0.08f, 2.f);
            Strike s;
            s.random.seed = 99;
            shape.assign(size_t(std::max(1, getWidth())), {0.f, 0.f});
            const int all = int(seconds * rate);
            for (int i = 0; i < all; ++i) {
                const float x = s.next(now, rates, rate, 1);
                auto& column = shape[size_t(int64_t(i) * int64_t(shape.size()) / all)];
                column = {std::min(column.first, x), std::max(column.second, x)};
            }
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const float h = float(getHeight()) - 24, middle = 22 + h / 2;  // the name stands above
            float most = 0.05f;
            for (const auto& [a, b] : shape) most = std::max({most, -a, b});
            g.setColour(juce::Colour(kCyan));
            for (size_t x = 2; x + 2 < shape.size(); ++x) g.drawVerticalLine(int(x), middle - shape[x].second / most * (middle - 6) - 0.5f, middle - shape[x].first / most * (middle - 6) + 0.5f);
            write(g, getLocalBounds().reduced(10, 6), juce::String(kNames[size_t(editor.pad)]), 14, juce::Colour(kText), juce::Justification::topLeft, true);
            write(g, getLocalBounds().reduced(10, 6), juce::String(juce::roundToInt(1000 * seconds)) + " ms", 12, juce::Colour(kQuiet), juce::Justification::topRight);
        }
        void mouseDown(const juce::MouseEvent&) override { editor.synth.press(36 + editor.pad, 0.85f); }
    };
    Design design() const override {
        return {1000, 592, {
            {"Tone", {428, 190, 556, 114}, kCyan, {"pad#Freq", "pad#Tone", "pad#Sweep", "pad#Bend", "pad#Hold", "pad#Decay", "pad#Ratio", "pad#Second"}, 8},
            {"Noise", {428, 316, 306, 114}, kBlue, {"pad#Noise", "pad#Hush", "pad#Low", "pad#High", "pad#Claps"}, 5},
            {"Metal", {746, 316, 238, 114}, kViolet, {"pad#Metal", "pad#Ring", "pad#Edge", "pad#Bell"}, 4},
            {"Selected pad", {428, 442, 306, 114}, kAmber, {"pad#Click", "pad#Drive", "pad#Level", "pad#Pan", "pad#Choke"}, 5},
            {"Old converter", {746, 442, 238, 114}, kMint, {"bits", "clock", "roof"}, 3},
            {"Whole kit", {16, 442, 400, 114}, kMint, {"pitch", "metalTune", "keys", "level"}, 4},
        }, {}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<Grid>(e), {16, 64, 400, 366});
        e.show(std::make_unique<Picture>(e), {428, 64, 556, 114});
    }
    static constexpr std::array<const char*, dials> kIds{"Freq", "Tone", "Sweep", "Bend", "Hold", "Decay", "Ratio", "Second", "Noise", "Hush", "Low", "High", "Claps", "Metal", "Ring", "Edge", "Bell", "Click", "Drive", "Level", "Pan", "Choke"};
    static Values kit(int machine, Values more = {}) {
        const auto& m = machines::all[size_t(machine)];
        Values all{{"metalTune", m.metal}, {"bits", m.steps}, {"clock", m.clock > 0 ? m.clock : 48000}, {"roof", m.roof}};
        for (int p = 0; p < kPads; ++p) {
            const auto r = recipe(machine, p);
            for (size_t d = 0; d < dials; ++d) all.emplace_back(id(p, kIds[d]), r[d]);
        }
        all.insert(all.end(), more.begin(), more.end());
        return all;
    }
    std::vector<Preset> presets() const override {
        return {
            {"Vintage/Long Boom", kit(1)},
            {"Vintage/Sampled Eighties", kit(0)},
            {"Vintage/First Warehouse", kit(2)},
            {"Vintage/Rhythm Box", kit(3)},
            {"Modern/Pop and Breaks", kit(4)},
            {"Modern/Bass Kick", kit(5)},
            {"Modern/Hard Techno", kit(6)},
            {"Modern/Dusty Tape", kit(7)},
            {"Keys/Kick as a Bass", kit(5, {{"keys", 1}, {"pad1Freq", 65.41}, {"pad1Hold", 0.25}, {"pad1Decay", 0.6}, {"pad1Sweep", 1.2}, {"pad1Drive", 1.6}})},
            {"Keys/Tom Melody", kit(1, {{"keys", 10}, {"pad10Freq", 130.81}, {"pad10Decay", 0.35}, {"pad10Second", 0.25}, {"pad10Ratio", 2.76}})},
            {"Keys/Little Bells", kit(7, {{"keys", 12}, {"roof", 12000}, {"bits", 0}, {"clock", 48000}, {"pad12Decay", 0.5}, {"pad12Second", 0.35}, {"pad12Ratio", 3.9}})},
            {"Play/Kick under the Fingers", routed(kit(4), {{Motion::velocity, "pad1Click", 0.4}, {Motion::velocity, "pad1Sweep", 0.25}, {Motion::velocity, "pad3Noise", 0.25}, {Motion::velocity, "pad7Hush", 0.1}, {Motion::wheel, "pad11Hush", 0.3}})},
            {"Play/Never the Same Hat", routed(kit(2), {{Motion::chance, "pad7Hush", 0.05}, {Motion::chance, "pad7Edge", 0.15}, {Motion::chance, "pad3Freq", 0.01}, {Motion::chance, "pad11Edge", 0.12}, {Motion::velocity, "pad7Noise", 0.2}})},
        };
    }
public:
    DrumSynth() : Instrument(JucePlugin_Name, 0, 0, kPads) {
        for (int i = 0; i < kPads; ++i) {
            const auto name = "Pad " + juce::String(i + 1) + " ";
            const auto start = recipe(kStart, i);
            auto& k = knobs[size_t(i)];
            const auto add = [&](Dial d, const char* label, float low, float high, Look look) {
                look.label = label;
                k[d] = &knob(id(i, kIds[d]), name + kIds[d], low, high, start[d], std::move(look));
            };
            add(freq, "Pitch", 20, 6000, {.step = 0.1f, .skew = 0.25f, .unit = "Hz", .help = "Frequency of the tone once it has settled."});
            add(tone, "Tone", 0, 1, {.help = "Loudness of the tone."});
            add(sweep, "Sweep", -0.9f, 12, {.skew = 0.45f, .help = "How much higher the tone begins. The punch of a kick, the zap of a laser.", .text = [](float v) { return (v > 0 ? "+" : "") + juce::String(12 * std::log2(1 + v), 1) + " st"; }});
            add(bendTime, "Fall", 1, 200, {.step = 0.1f, .skew = 0.4f, .unit = "ms", .help = "How quickly the tone falls to its pitch."});
            add(hold, "Hold", 0, 1, {.step = 0.001f, .skew = 0.5f, .unit = "s", .help = "Keeps the tone at full level before it fades."});
            add(decay, "Decay", 0.005f, 3, {.step = 0.001f, .skew = 0.35f, .unit = "s", .help = "How long the tone rings."});
            add(ratio2, "Interval", 0.2f, 8, {.skew = 0.5f, .help = "Pitch of the second tone against the first.", .text = factorText});
            add(second, "Second", 0, 1.5f, {.help = "Loudness of the second tone, like the second mode of a drumhead."});
            add(noise, "Noise", 0, 1.5f, {.help = "Loudness of the noise: snares, breath and air."});
            add(hush, "Decay", 0.003f, 2, {.step = 0.001f, .skew = 0.35f, .unit = "s", .help = "How long the noise lasts."});
            add(lowCut, "From", 20, 12000, {.step = 1, .skew = 0.3f, .unit = "Hz", .help = "The noise has nothing below."});
            add(highCut, "To", 80, 20000, {.step = 1, .skew = 0.35f, .unit = "Hz", .help = "The noise has nothing above."});
            add(claps, "Hands", 0, 1, {.help = "Three quick bursts before the noise, like many hands.", .choices = kOffOn});
            add(metal, "Metal", 0, 1.5f, {.help = "Loudness of six tones that do not fit together: hats and cymbals."});
            add(ring, "Ring", 0.003f, 3, {.step = 0.001f, .skew = 0.35f, .unit = "s", .help = "How long the metal rings."});
            add(edge, "Edge", 200, 14000, {.step = 1, .skew = 0.4f, .unit = "Hz", .help = "The metal has nothing below. High is thin and fine."});
            add(bell, "Cowbell", 0, 1, {.help = "Only two of the six tones, as in a cowbell.", .choices = kOffOn});
            add(click, "Click", 0, 1, {.help = "The stick at the very beginning."});
            add(drive, "Drive", 0, 12, {.skew = 0.5f, .help = "Overdrives this drum alone.", .text = [](float v) { return juce::String(v, 1); }});
            add(loud, "Level", 0, 3, {.skew = 0.6f, .help = "Loudness of this pad."});
            add(pan, "Pan", -1, 1, {.help = "Stereo position of this pad.", .text = sideText});
            add(choke, "Choke", 0, 4, {.help = "Pads of the same group cut each other off, like open and closed hi-hats.", .choices = {"Off", "1", "2", "3", "4"}});
        }
        namePreset("Long Boom");
        addMotion();
    }
    double getTailLengthSeconds() const override { return 8; }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::DrumSynth(); }

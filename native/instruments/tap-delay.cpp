// Sixteen echoes, each with its own loudness, place, filter and pitch. Draw them or tap them.
#include "mixing.h"

namespace tapemouth {
namespace {
constexpr int kTaps = 16;
constexpr float kOpen = 19900;

class TapDelay final : public Effect {
    struct Tap_ { const float *level, *pan, *pitch, *cut; };
    std::array<Tap_, kTaps> taps{};
    const float& grid = knob("grid", "Step", 0, 6, 3, {.help = "Distance of the echoes in the tempo of the song. Free uses Time.", .choices = {"Free", "1/32", "1/16 T", "1/16", "1/8 T", "1/8", "1/4"}});
    const float& time = knob("time", "Time", 10, 1000, 125, {.step = 0.1f, .skew = 0.5f, .unit = "ms", .help = "Distance of the echoes while Step is Free.", .smooth = false});
    const float& swing = knob("swing", "Swing", 0, 0.7f, 0, {.help = "Every second echo comes later.", .smooth = false});
    const float& feedback = knob("feedback", "Repeat", 0, 0.95f, 0.25f, {.help = "The whole pattern comes again, quieter each time."});
    const float& loop = knob("loop", "Length", 1, kTaps, 8, {.step = 1, .help = "After how many steps the pattern comes again.", .smooth = false});
    const float& lowCut = knob("lowCut", "Low Cut", 20, 2000, 120, {.step = 0.1f, .skew = 0.4f, .unit = "Hz", .help = "Removes bass from the echoes, a little more with every repeat."});
    const float& highCut = knob("highCut", "High Cut", 500, 20000, 12000, {.step = 0.1f, .skew = 0.4f, .unit = "Hz", .help = "Removes treble from the echoes, a little more with every repeat."});
    const float& width = knob("width", "Width", 0, 1, 1, {.help = "How far the places left and right lie apart."});
    const float& duck = knob("duck", "Duck", 0, 1, 0, {.help = "Turns the echoes down while the input is loud. They come forward in the pauses."});
    std::vector<Stereo> line;
    size_t at = 0;
    struct Head {
        double now = 0, before = 0;
        float blend = 1, level = 0, pan = 0, turn = 0, a = 1;
        float low[2][2]{};
    } heads[kTaps];
    double again = 0, againBefore = 0;
    float againBlend = 1, env = 0, dark[2]{}, thin[2]{};
    int calm = 0;
    std::atomic<float> stepSeconds{0.125f};
    std::array<std::atomic<float>, kTaps> heard{};

    double stepLength() const {
        static constexpr double beats[] = {0, 0.125, 1. / 6, 0.25, 1. / 3, 0.5, 1};
        const int g = int(grid);
        double seconds = g ? beats[g] * 60 / (transport.bpm > 0 ? transport.bpm : 120.) : time / 1000;
        while (seconds * (kTaps + 1) > 11.5) seconds /= 2;  // a slow song: the memory ends there
        return seconds;
    }
    double place(int i) const {  // of tap 0 to 15 in samples
        const double s = stepLength() * rate;
        return std::max(4., s * (i + 1) + (i % 2 == 0 ? s * swing : 0.));
    }
    void prepare() override { line.assign(size_t(juce::nextPowerOfTwo(int(11.6f * rate))), {}); }
    void silence() override {
        std::fill(line.begin(), line.end(), Stereo{});
        at = 0, env = 0;
        for (auto* s : {dark, thin}) s[0] = s[1] = 0;
        for (int i = 0; i < kTaps; ++i) {
            auto& h = heads[i];
            h = {};
            h.now = h.before = place(i), h.level = *taps[size_t(i)].level, h.pan = *taps[size_t(i)].pan;
            heard[size_t(i)].store(0);
        }
        again = againBefore = stepLength() * int(loop) * rate, againBlend = 1;
    }
    Stereo read(double back) const {
        const size_t mask = line.size() - 1;
        const auto whole_ = size_t(back);
        const float t = float(back - double(whole_));
        const auto one = [&](size_t k) -> const Stereo& { return line[(at - k) & mask]; };
        const auto& p = one(whole_);
        if (t == 0) return p;
        const auto &o = one(whole_ - 1), &q = one(whole_ + 1), &r = one(whole_ + 2);
        const auto cubic = [t](float x, float y, float z, float w) {
            const float slope = 0.5f * (z - x), curve = x - 2.5f * y + 2 * z - 0.5f * w, cube = 0.5f * (w - x) + 1.5f * (y - z);
            return ((cube * t + curve) * t + slope) * t + y;
        };
        return {cubic(o.left, p.left, q.left, r.left), cubic(o.right, p.right, q.right, r.right)};
    }
    static float pole(float hz, float rate) { return 1 - std::exp(-tau * std::min(hz, 0.45f * rate) / rate); }
    void control() override {
        if (line.empty() || !taps[0].level) return;
        stepSeconds.store(float(stepLength()), std::memory_order_relaxed);
        for (int i = 0; i < kTaps; ++i) {
            auto& h = heads[i];
            const double to = place(i);
            if (h.blend >= 1 && std::abs(to - h.now) > 0.5) h.before = h.now, h.now = to, h.blend = 0;
            h.a = *taps[size_t(i)].cut >= kOpen ? 1.f : pole(*taps[size_t(i)].cut, rate);
        }
        const double to = stepLength() * int(loop) * rate;
        if (againBlend >= 1 && std::abs(to - again) > 0.5) againBefore = again, again = to, againBlend = 0;
    }
    void render(float* l, float* r, int n) override {
        const float slide = 1 - std::exp(-1 / (0.008f * rate)), fade = 1 / (0.03f * rate), bottom = pole(lowCut, rate), top = highCut >= kOpen ? 1.f : pole(highCut, rate);
        const float up = 1 - std::exp(-1 / (0.005f * rate)), down = 1 - std::exp(-1 / (0.25f * rate)), grain = 0.055f * rate;
        std::array<Stereo, kTick> wet{};
        std::array<float, kTaps> most{};
        const size_t start = at;
        // First the pattern itself: input plus the filtered repeat.
        for (int i = 0; i < n; ++i) {
            Stereo back = read(std::max(1., again - 1));
            if (againBlend < 1) {
                const auto old = read(std::max(1., againBefore - 1));
                back = {old.left + againBlend * (back.left - old.left), old.right + againBlend * (back.right - old.right)};
                againBlend = std::min(1.f, againBlend + fade);
            }
            float b[2]{back.left, back.right};
            for (int c = 0; c < 2; ++c) {
                dark[c] += top * (b[c] - dark[c]);
                thin[c] += bottom * (dark[c] - thin[c]);
                b[c] = feedback * (dark[c] - thin[c]);
                b[c] = std::abs(b[c]) < 1 ? b[c] : std::copysign(2 - 1 / std::abs(b[c]), b[c]);  // many loud repeats stay in hand
            }
            at = (at + 1) & (line.size() - 1);
            line[at] = {l[i] + b[0], r[i] + b[1]};
        }
        for (int k = 0; k < kTaps; ++k) {
            const auto& t = taps[size_t(k)];
            auto& h = heads[k];
            if (*t.level <= 0 && h.level < 1.e-4f) { h.level = 0; continue; }
            const float shift = ratio(*t.pitch);
            const bool plain = std::abs(*t.pitch) < 0.01f;
            at = start;
            for (int i = 0; i < n; ++i) {
                at = (at + 1) & (line.size() - 1);
                h.level += slide * (*t.level - h.level), h.pan += slide * (width * *t.pan - h.pan);
                const auto listen = [&](double back) {
                    if (plain) return read(back);
                    // Two readers that run faster or slower than the sound and take turns. Very early echoes come a little later.
                    back = std::max(back, 0.5 * grain + 2);
                    Stereo sum;
                    for (int g = 0; g < 2; ++g) {
                        float x = h.turn + 0.5f * float(g);
                        x -= float(int(x));
                        const float w = 0.5f - 0.5f * std::cos(tau * x);
                        const auto s = read(std::max(2., back + (shift > 1 ? 1 - x : x) * grain - 0.5 * grain));
                        sum.left += w * s.left, sum.right += w * s.right;
                    }
                    return sum;
                };
                auto x = listen(h.now);
                if (h.blend < 1) {
                    const auto old = listen(h.before);
                    x = {old.left + h.blend * (x.left - old.left), old.right + h.blend * (x.right - old.right)};
                    h.blend = std::min(1.f, h.blend + fade);
                }
                if (!plain) h.turn += std::abs(shift - 1) / grain, h.turn -= float(int(h.turn));
                float v[2]{x.left, x.right};
                if (h.a < 1) for (int c = 0; c < 2; ++c) for (auto& s : h.low[c]) v[c] = s += h.a * (v[c] - s);
                // Moving to one side takes the other channel along, nothing gets lost.
                const float right = std::max(0.f, h.pan), left = std::max(0.f, -h.pan);
                const Stereo out{h.level * ((1 - right) * v[0] + 0.7f * left * v[1]), h.level * ((1 - left) * v[1] + 0.7f * right * v[0])};
                wet[size_t(i)].left += out.left, wet[size_t(i)].right += out.right;
                most[size_t(k)] = std::max({most[size_t(k)], std::abs(out.left), std::abs(out.right)});
            }
        }
        at = (start + size_t(n)) & (line.size() - 1);
        for (int i = 0; i < n; ++i) {
            const float x = std::max(std::abs(l[i]), std::abs(r[i]));
            env += (x > env ? up : down) * (x - env);
            const float g = 1 - duck * std::min(1.f, 5 * env);
            l[i] = g * wet[size_t(i)].left, r[i] = g * wet[size_t(i)].right;
        }
        for (size_t k = 0; k < kTaps; ++k) heard[k].store(std::max(most[k], heard[k].load(std::memory_order_relaxed) * 0.995f), std::memory_order_relaxed);
    }
    double getTailLengthSeconds() const override { return 12; }

    // Four rows over sixteen steps: loudness, place, filter, pitch. Draw across them.
    class Grid final : public Display {
        TapDelay& owner;
        juce::TextButton tap{"Tap"}, clear{"Clear"};
        static constexpr int kNames = 96;
        static constexpr std::array<int, 5> kEdge{0, 148, 196, 244, 292};
        static constexpr std::array<const char*, 4> kIds{"Level", "Pan", "Cut", "Pitch"};
        static constexpr std::array<uint32_t, 4> kInks{kCyan, kMint, kAmber, kViolet};
        int row = -1;
        double began = 0, last = 0;
        std::array<float, kTaps> glow{};
        float wide() const { return float(getWidth() - kNames) / kTaps; }
        static juce::String id(int step, int r) { return "tap" + juce::String(step + 1) + kIds[size_t(r)]; }
        void put(const juce::String& name, float v) const {
            auto& p = *editor.find(name);
            p.setValueNotifyingHost(p.convertTo0to1(std::clamp(v, p.range.start, p.range.end)));
        }
        void draw(const juce::MouseEvent& e) {
            const int step = std::clamp(int((e.position.x - kNames) / wide()), 0, kTaps - 1);
            const float top = float(kEdge[size_t(row)]) + 5, bottom = float(kEdge[size_t(row) + 1]) - 5, v = std::clamp((bottom - e.position.y) / (bottom - top), 0.f, 1.f);
            const float x = 2 * v - 1;
            if (row == 0) put(id(step, 0), v < 0.03f ? 0 : v);
            else if (row == 1) put(id(step, 1), std::abs(x) < 0.12f ? 0 : x);
            else if (row == 2) put(id(step, 2), 200 * std::pow(100.f, v));
            else put(id(step, 3), std::round(12 * x));
        }
        // The first press is the sound itself, every other one an echo.
        void press() {
            const double now = juce::Time::getMillisecondCounterHiRes() / 1000, step = owner.stepSeconds.load();
            if (now - last > std::max(2., 4 * step)) {
                editor.remember();
                for (int i = 0; i < kTaps; ++i) put(id(i, 0), 0);
                began = last = now;
                editor.tell("Tap the echoes now");
                return;
            }
            last = now;
            const int n = juce::roundToInt((now - began) / step) - 1;
            if (n >= kTaps) { editor.tell("The pattern ends after 16 steps"); return; }
            if (n < 0) return;
            put(id(n, 0), 0.75f);
            put("loop", float(std::max(int(editor.find("loop")->get()), n + 1)));
        }
    public:
        Grid(Editor& e, TapDelay& o) : Display(e), owner(o) {
            help = "Draw the echoes: loudness on top, below it place, filter and pitch. A right-click resets a step. Tap: the first press is the sound, every other one an echo.";
            addAndMakeVisible(tap), addAndMakeVisible(clear);
            tap.setTriggeredOnMouseDown(true);
            tap.setHelpText(help);
            tap.onClick = [this] { press(); };
            clear.setHelpText("Removes all echoes");
            clear.onClick = [this] { editor.remember(); for (int i = 0; i < kTaps; ++i) put(id(i, 0), 0); };
        }
        void resized() override { tap.setBounds(8, 66, kNames - 22, 34), clear.setBounds(8, 106, kNames - 22, 26); }
        void refresh() override {
            for (size_t i = 0; i < kTaps; ++i) glow[i] = std::max(glow[i] * 0.85f, std::min(1.f, 4 * owner.heard[i].exchange(0)));
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            constexpr std::array<const char*, 4> names{"Loudness", "Place", "Filter", "Pitch"};
            const int length = int(editor.find("loop")->get());
            for (int r = 0; r < 4; ++r) write(g, {12, kEdge[size_t(r)] + (r ? 0 : 8), kNames - 16, r ? kEdge[size_t(r) + 1] - kEdge[size_t(r)] : 22}, names[size_t(r)], 13, juce::Colour(kInks[size_t(r)]), juce::Justification::centredLeft, true);
            for (int i = 0; i < kTaps; ++i) {
                const float x = float(kNames) + float(i) * wide() + 2, w = wide() - 4, on = editor.find(id(i, 0))->get();
                for (int r = 0; r < 4; ++r) {
                    const juce::Rectangle<float> cell(x, float(kEdge[size_t(r)]) + 4, w, float(kEdge[size_t(r) + 1] - kEdge[size_t(r)]) - 8);
                    const auto ink = juce::Colour(kInks[size_t(r)]);
                    g.setColour(juce::Colour(kLine).withAlpha(i % 4 == 3 ? 0.6f : 0.35f));
                    g.fillRoundedRectangle(cell, 3);
                    const float v = editor.find(id(i, r))->get(), show = on > 0 ? 0.9f : 0.25f;
                    g.setColour(ink.withAlpha(show));
                    if (r == 0) {
                        g.setColour(ink.interpolatedWith(juce::Colour(kText), 0.6f * glow[size_t(i)]).withAlpha(0.9f));
                        g.fillRoundedRectangle(cell.withTop(cell.getBottom() - v * cell.getHeight()), 3);
                    } else if (r == 2) {
                        const float part = std::log(v / 200) / std::log(100.f);
                        g.fillRoundedRectangle(cell.withTop(cell.getBottom() - std::max(0.05f, part) * cell.getHeight()), 3);
                    } else {
                        const float part = r == 1 ? v : v / 12, middle = cell.getCentreY(), to = middle - part * cell.getHeight() / 2;
                        g.fillRoundedRectangle(cell.getX(), std::min(middle, to) - 1.5f, w, std::abs(to - middle) + 3, 2);
                        const auto text = r == 1 ? (std::abs(v) < 0.01f ? juce::String() : (v > 0 ? "R" : "L") + juce::String(juce::roundToInt(100 * std::abs(v)))) : v == 0 ? juce::String() : (v > 0 ? "+" : "") + juce::String(int(v));
                        if (on > 0 && text.isNotEmpty()) write(g, cell.toNearestInt(), text, 12, juce::Colour(kText), juce::Justification::centred, true);
                    }
                }
                write(g, {int(x), kEdge[4], int(w), 16}, juce::String(i + 1), 11, juce::Colour(i < length ? kText : kQuiet).withAlpha(i < length ? 1.f : 0.5f));
            }
            const float end = float(kNames) + float(length) * wide();
            g.setColour(juce::Colour(kText).withAlpha(0.5f));
            g.fillRect(end - 1, 4.f, 2.f, float(kEdge[4]) - 6);
        }
        void mouseDown(const juce::MouseEvent& e) override {
            row = -1;
            if (e.position.x < kNames || e.position.y >= float(kEdge[4])) return;
            for (int r = 0; r < 4; ++r) if (e.position.y >= float(kEdge[size_t(r)])) row = r;
            editor.remember();
            if (e.mods.isPopupMenu()) {
                const int step = std::clamp(int((e.position.x - kNames) / wide()), 0, kTaps - 1);
                for (int r = 0; r < 4; ++r) put(id(step, r), r == 2 ? 20000.f : 0.f);
                row = -1;
                return;
            }
            for (int i = 0; i < kTaps; ++i) editor.find(id(i, row))->beginChangeGesture();
            draw(e);
        }
        void mouseDrag(const juce::MouseEvent& e) override { if (row >= 0) draw(e); }
        void mouseUp(const juce::MouseEvent&) override {
            if (row >= 0) for (int i = 0; i < kTaps; ++i) editor.find(id(i, row))->endChangeGesture();
            row = -1;
        }
    };
    Design design() const override {
        return {1000, 588, {
            {"Echoes", {16, 64, 968, 344}, kCyan, {}},
            {"Clock", {16, 420, 316, 132}, kBlue, {"grid", "time", "swing"}, 3},
            {"Repeat", {344, 420, 316, 132}, kCyan, {"loop", "feedback", "lowCut", "highCut"}, 4},
            {"Output", {672, 420, 312, 132}, kAmber, {"width", "duck", "mix", "level"}, 4},
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Grid>(e, *this), {28, 90, 944, 310}); }
    struct Echo { int step; double level, pan = 0, pitch = 0, cut = 20000; };
    static Values echoes(std::initializer_list<Echo> list, Values more = {}) {
        std::array<Echo, kTaps> all{};
        for (const auto& e : list) all[size_t(e.step - 1)] = e;
        for (int i = 0; i < kTaps; ++i) {
            const auto& e = all[size_t(i)];
            const auto id = "tap" + juce::String(i + 1);
            more.insert(more.end(), {{id + "Level", e.level}, {id + "Pan", e.pan}, {id + "Pitch", e.pitch}, {id + "Cut", e.step ? e.cut : 20000}});
        }
        return more;
    }
    std::vector<Preset> presets() const override {
        return {
            {"Rhythm/Dotted Pair", {}},
            {"Rhythm/Ping and Pong", echoes({{2, 0.7, -0.9}, {4, 0.55, 0.9}, {6, 0.42, -0.9}, {8, 0.32, 0.9}}, {{"loop", 8}, {"feedback", 0.35}})},
            {"Rhythm/Rolling Sixteenths", echoes({{1, 0.5, -0.4}, {2, 0.35, 0.4}, {3, 0.6, -0.7}, {4, 0.25, 0.2}, {6, 0.5, 0.7}, {7, 0.3, -0.3}, {8, 0.4, 0.5}}, {{"loop", 8}, {"swing", 0.2}})},
            {"Rhythm/Late Answer", echoes({{5, 0.35, -0.5}, {6, 0.5, 0}, {8, 0.7, 0.5}, {11, 0.45, -0.7}, {12, 0.6, 0.7}}, {{"grid", 5}, {"loop", 12}, {"feedback", 0.15}})},
            {"Voice/Slap", echoes({{1, 0.8, 0}}, {{"grid", 0}, {"time", 110}, {"loop", 1}, {"feedback", 0.05}, {"highCut", 5000}, {"mix", 0.25}})},
            {"Voice/Throw Behind", echoes({{4, 0.6, -0.6, 0, 6000}, {8, 0.6, 0.6, 0, 4000}, {12, 0.5, -0.8, 0, 2600}, {16, 0.4, 0.8, 0, 1600}}, {{"loop", 16}, {"duck", 0.8}, {"feedback", 0.3}})},
            {"Vintage/Tape Heads", echoes({{2, 0.6, -0.3, 0, 4500}, {3, 0.5, 0.3, 0, 3600}, {5, 0.4, 0, 0, 2800}}, {{"grid", 0}, {"time", 92}, {"loop", 5}, {"feedback", 0.4}, {"highCut", 4200}, {"lowCut", 180}})},
            {"Vintage/Dub Station", echoes({{3, 0.8, 0.3, 0, 3000}, {6, 0.5, -0.4, 0, 1800}}, {{"grid", 4}, {"loop", 3}, {"feedback", 0.72}, {"highCut", 2600}, {"lowCut", 320}})},
            {"Modern/Rising Fifths", echoes({{2, 0.6, -0.4, 0}, {4, 0.55, 0.4, 7}, {6, 0.5, -0.6, 12}, {8, 0.4, 0.6, 12, 6000}}, {{"loop", 8}, {"feedback", 0.4}})},
            {"Modern/Falling Glass", echoes({{1, 0.5, 0.8, 12}, {3, 0.5, -0.8, 7}, {5, 0.5, 0.6, 5}, {7, 0.5, -0.6, 0}, {9, 0.45, 0.3, -5}, {12, 0.45, 0, -12}}, {{"loop", 12}, {"feedback", 0.2}, {"mix", 0.4}})},
            {"Modern/Opening Filter", echoes({{1, 0.5, -0.2, 0, 400}, {2, 0.5, 0.2, 0, 700}, {3, 0.5, -0.4, 0, 1200}, {4, 0.5, 0.4, 0, 2200}, {5, 0.5, -0.6, 0, 4000}, {6, 0.5, 0.6, 0, 8000}, {7, 0.45, 0}}, {{"loop", 8}})},
            {"Modern/Blur", echoes({{1, 0.4, -0.9}, {2, 0.4, 0.8}, {3, 0.38, -0.6}, {4, 0.36, 0.5}, {5, 0.34, -0.8}, {6, 0.32, 0.9}, {7, 0.3, -0.4}, {8, 0.28, 0.6}, {9, 0.26, -0.7}, {10, 0.24, 0.7}}, {{"grid", 0}, {"time", 23}, {"loop", 9}, {"feedback", 0.6}, {"highCut", 7000}})},
        };
    }
public:
    TapDelay() : Effect(JucePlugin_Name, {.effect = true, .midi = false, .mix = 0.35f}) {
        for (int i = 0; i < kTaps; ++i) {
            const auto id = "tap" + juce::String(i + 1), name = "Echo " + juce::String(i + 1);
            const float level = i == 2 ? 0.75f : i == 5 ? 0.55f : 0, pan = i == 2 ? -0.5f : i == 5 ? 0.5f : 0;
            auto& t = taps[size_t(i)];
            t.level = &knob(id + "Level", name + " Loudness", 0, 1, level, {.help = "Loudness of this echo.", .smooth = false});
            t.pan = &knob(id + "Pan", name + " Place", -1, 1, pan, {.help = "Left or right.", .smooth = false});
            t.pitch = &knob(id + "Pitch", name + " Pitch", -12, 12, 0, {.step = 1, .unit = "st", .help = "Moves the pitch of this echo.", .smooth = false});
            t.cut = &knob(id + "Cut", name + " Filter", 200, 20000, 20000, {.step = 1, .skew = 0.35f, .unit = "Hz", .help = "Makes this echo darker.", .smooth = false});
        }
        namePreset("Dotted Pair");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::TapDelay(); }

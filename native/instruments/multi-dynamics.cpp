// Compressor and expander in one to four bands. Above the upper line a band is turned down, below the lower line it is
// turned further down or lifted.
#include "mixing.h"

namespace tapemouth {
namespace {
constexpr int kBands = 4;
constexpr std::array<uint32_t, kBands> kInk{kAmber, kMint, kCyan, kViolet};

// Up to four bands whose sum is as loud as the input at every frequency. Double precision keeps deep splits quiet.
struct Tree {
    Split splits[3];
    Biquad turns[3];           // phase of a split for the bands that do not pass through it
    BiquadState states[2][2];
    void reset() {
        for (auto& s : splits) for (auto* p : {&s.lows[0], &s.lows[1], &s.highs[0], &s.highs[1]}) *p = {};
        for (auto& row : states) for (auto& s : row) s = {};
    }
    void tune(const std::array<float, 3>& hz, float rate) {
        for (size_t i = 0; i < 3; ++i) splits[i].tune(hz[i], rate), turns[i] = Biquad::design(Shape::Allpass, std::min<double>(hz[i], rate * 0.45), rate, std::sqrt(0.5));
    }
    void tick(int count, int c, double x, double* out) {
        if (count == 1) { out[0] = x; return; }
        if (count == 2) { splits[1].tick(c, x, out[0], out[1]); return; }
        if (count == 3) {
            double above;
            splits[0].tick(c, x, out[0], above);
            out[0] = states[0][0].tick(turns[2], c, out[0]);
            splits[2].tick(c, above, out[1], out[2]);
            return;
        }
        double below, above;
        splits[1].tick(c, x, below, above);
        splits[0].tick(c, states[0][0].tick(turns[2], c, below), out[0], out[1]);
        splits[2].tick(c, states[1][0].tick(turns[0], c, above), out[2], out[3]);
    }
};

class MultiDynamics final : public Effect {
    struct Band { const float *top, *ratio, *floor, *below, *attack, *release, *gain, *solo; };
    std::array<Band, kBands> bands{};
    const float& count = knob("bands", "Bands", 0, 3, 3, {.help = "Into how many bands the sound is split. With one it is a plain compressor and expander.", .choices = {"1", "2", "3", "4"}});
    std::array<const float*, 3> cross{};
    const float& amount = knob("amount", "Amount", 0, 2, 1, {.help = "Scales everything the bands do. 100 % is as set, 0 % leaves only their gains."});
    const float& knee = knob("knee", "Knee", 0, 24, 6, {.step = 0.1f, .unit = "dB", .help = "How softly the compression begins around the upper line."});
    const float& source = knob("source", "Detector", 0, 1, 0, {.help = "What decides: this track or the side chain. Without a side chain it is always this track.", .choices = {"Input", "Side Chain"}});
    Tree tree, keyTree;
    Tap tap;
    int used = 4, step = 0;
    std::array<float, 3> places{};
    struct Work { double heard = 0, held = 0, crest = 0, press = 0, floor = 0, before = 0, after = 0; } work[kBands];
    std::array<std::atomic<float>, kBands> shownLevel{}, shownGain{};

    void prepare() override { places = {}; tap.prepare(rate); }
    void silence() override {
        tree.reset(), keyTree.reset();
        for (auto& w : work) w = {};
        step = 0;
        places = {};
        tap.clear();
        control();
        for (int b = 0; b < kBands; ++b) work[b].before = work[b].after = *bands[size_t(b)].gain, shownLevel[size_t(b)].store(-120), shownGain[size_t(b)].store(0);
    }
    void control() override {
        if (!cross[0]) return;
        const std::array<float, 3> now{*cross[0], std::max(*cross[1], 1.2f * *cross[0]), std::max(*cross[2], 1.2f * std::max(*cross[1], 1.2f * *cross[0]))};
        if (int(count) + 1 != used) used = int(count) + 1, tree.reset(), keyTree.reset();
        if (now != places) places = now, tree.tune(now, rate), keyTree.tune(now, rate);
    }
    // Below the floor: 0.5 halves the distance to it, 3 makes it three times as large.
    static double under(double db, double floor, double ratio) {
        const double less = floor - db;
        if (less <= 0) return 0;
        if (ratio >= 1) return std::max(-60., -less * (ratio - 1));
        return std::min(18., less * (1 - ratio)) * std::clamp((db + 80) / 15, 0., 1.);  // silence is not lifted
    }
    void decide(int b) {
        auto& w = work[b];
        const auto& k = bands[size_t(b)];
        const double time = kStep / double(rate), db = to_db(w.heard);
        w.held = std::max(w.heard, w.held * std::exp(-time / 0.03));  // rides over the waves of low notes
        w.crest = std::max(w.heard, w.crest * std::exp(-time / std::clamp(0.0002 * *k.release, 0.004, 0.03)));
        const auto pole = [&](float ms) { return std::exp(-1000 * time / ms); };
        const double fall = pole(*k.attack), rise = pole(*k.release);
        const double pressed = squeeze(to_db(w.crest), *k.top, *k.ratio, knee), low = under(to_db(w.held), *k.floor, *k.below);
        w.press = ::follow(w.press, pressed, fall, rise);
        // An expander opens with Attack and closes with Release. A lift follows Attack when it has to get out of the way.
        w.floor = *k.below >= 1 ? ::follow(w.floor, low, rise, fall) : ::follow(w.floor, low, fall, rise);
        const double change = amount * (w.press + w.floor);
        w.before = w.after, w.after = change + *k.gain;
        shownLevel[size_t(b)].store(float(db), std::memory_order_relaxed), shownGain[size_t(b)].store(float(change), std::memory_order_relaxed);
        w.heard = 0;
    }
    void render(float* l, float* r, int n) override {
        const bool other = source > 0.5f && key[0];
        bool alone = false;
        for (int b = 0; b < used; ++b) alone |= *bands[size_t(b)].solo > 0.5f;
        for (int i = 0; i < n; ++i) {
            double part[2][kBands]{}, heard[2][kBands]{};
            tap.put(Tap::before, i, l[i], r[i]);
            tree.tick(used, 0, l[i], part[0]), tree.tick(used, 1, r[i], part[1]);
            if (other) keyTree.tick(used, 0, key[0][blockOffset + i], heard[0]), keyTree.tick(used, 1, key[1][blockOffset + i], heard[1]);
            const auto& listen = other ? heard : part;
            double sum[2]{};
            for (int b = 0; b < used; ++b) {
                auto& w = work[b];
                w.heard = std::max({w.heard, std::abs(listen[0][b]), std::abs(listen[1][b])});
                if (alone && *bands[size_t(b)].solo < 0.5f) continue;
                const double g = from_db(w.before + (w.after - w.before) * step / kStep);
                sum[0] += part[0][b] * g, sum[1] += part[1][b] * g;
            }
            l[i] = float(sum[0]), r[i] = float(sum[1]);
            tap.put(Tap::after, i, l[i], r[i]);
            if (++step == kStep) { step = 0; for (int b = 0; b < used; ++b) decide(b); }
        }
        tap.done(n);
    }

    // One field per band with its two lines. The edges between the bands can be dragged as well.
    class Picture final : public Pane {
        MultiDynamics& owner;
        Scan scan;
        Scan::Row in{}, out{};
        std::array<float, kBands> level_{}, gain_{};
        static constexpr float kTop = 0, kBottom = -72;
        juce::String line;
        int count() const { return int(value("bands")) + 1; }
        bool shown(int i) const override { const int n = count(); return n == 4 || (n == 2 && i == 1) || (n == 3 && i != 1); }
        std::array<float, kBands + 1> edges() const {
            std::array<float, kBands + 1> e{};
            size_t k = 1;
            for (int i = 0; i < 3; ++i) if (shown(i)) e[k++] = across(value("cross" + juce::String(i + 1)));
            for (; k < e.size(); ++k) e[k] = float(getWidth());
            return e;
        }
        int under(float x) const { const auto e = edges(); int b = 0; while (b + 1 < count() && x >= e[size_t(b) + 1]) ++b; return b; }
        juce::String lineAt(juce::Point<float> at) const {
            const auto id = "band" + juce::String(under(at.x) + 1);
            const float h = float(getHeight()), top = std::abs(slide(value(id + "Top"), kTop, kBottom, h) - at.y), low = std::abs(slide(value(id + "Floor"), kTop, kBottom, h) - at.y);
            return std::min(top, low) > 10 ? juce::String() : id + (top <= low ? "Top" : "Floor");
        }
    public:
        Picture(Editor& e, MultiDynamics& o) : Pane(e), owner(o) {
            help = "Click a band to edit it. Drag its solid line for the compressor, the dashed one for quiet parts, and the edges between the bands.";
            in.fill(-120), out.fill(-120), level_.fill(-120);
            for (int i = 0; i < 3; ++i) handles.push_back({.x = "cross" + juce::String(i + 1), .y = {}, .colour = kText, .name = {}, .wheel = {}, .toggle = {}});
        }
        void refresh() override {
            scan.read(owner.tap, Tap::before, Tap::after);
            scan.show(in, owner.tap.rate, false), scan.show(out, owner.tap.rate, true);
            for (size_t b = 0; b < kBands; ++b) {
                level_[b] = std::max(owner.shownLevel[b].load(), level_[b] - 2);
                gain_[b] += 0.4f * (owner.shownGain[b].load() - gain_[b]);
            }
            repaint();
        }
        void paint(juce::Graphics& g) override {
            grid(g);
            level(g, in, kQuiet, false, 78), level(g, out, kBlue, true, 78);
            const auto e = edges();
            const float h = float(getHeight());
            for (int b = 0; b < count(); ++b) {
                const auto id = "band" + juce::String(b + 1);
                const juce::Rectangle<float> box(e[size_t(b)] + 2, 2, e[size_t(b) + 1] - e[size_t(b)] - 4, h - 4);
                const auto ink = juce::Colour(kInk[size_t(b)]);
                const bool mine = editor.pad == b;
                g.setColour(ink.withAlpha(mine ? 0.10f : 0.03f));
                g.fillRect(box);
                const float top = slide(value(id + "Top"), kTop, kBottom, h), low = slide(value(id + "Floor"), kTop, kBottom, h);
                g.setColour(ink.withAlpha(value(id + "Ratio") > 1.01f ? 1.f : 0.35f));
                g.fillRect(box.getX(), top - 1, box.getWidth(), 2.f);
                g.setColour(ink.withAlpha(std::abs(value(id + "Below") - 1) > 0.01f ? 1.f : 0.35f));
                for (float x = box.getX(); x < box.getRight(); x += 9) g.fillRect(x, low - 1, std::min(5.f, box.getRight() - x), 2.f);
                if (box.getWidth() < 24) continue;
                const float x = box.getRight() - 14, zero = slide(-12, kTop, kBottom, h), change = std::clamp(gain_[size_t(b)], -36.f, 18.f);
                g.setColour(juce::Colour(kLine));
                g.fillRoundedRectangle(x, 10, 7, h - 34, 3);
                g.setColour(ink.withAlpha(0.45f));
                const float y = std::clamp(slide(level_[size_t(b)], kTop, kBottom, h), 10.f, h - 24);
                g.fillRoundedRectangle(x, y, 7, h - 24 - y, 3);
                g.setColour(juce::Colour(kText));
                const float to = zero - change * 3;
                g.fillRoundedRectangle(x, std::min(zero, to), 7, std::max(2.f, std::abs(to - zero)), 2);
                if (box.getWidth() > 90) {
                    write(g, {int(box.getX()) + 9, 6, 90, 17}, "Band " + juce::String(b + 1), 13, ink, juce::Justification::centredLeft, mine);
                    write(g, {int(x) - 62, 6, 56, 17}, (change > 0.05f ? "+" : "") + juce::String(change, 1) + " dB", 12, juce::Colour(kText), juce::Justification::centredRight);
                }
            }
            points(g);
        }
        void mouseMove(const juce::MouseEvent& e) override {
            Pane::mouseMove(e);
            if (nearest(e.position) < 0) setMouseCursor(lineAt(e.position).isEmpty() ? juce::MouseCursor::PointingHandCursor : juce::MouseCursor::UpDownResizeCursor);
        }
        void mouseDown(const juce::MouseEvent& e) override {
            Pane::mouseDown(e);
            line.clear();
            if (held >= 0) return;
            editor.choose(under(e.position.x));
            line = lineAt(e.position);
            if (line.isEmpty()) return;
            editor.remember();
            editor.find(line)->beginChangeGesture();
        }
        void mouseDrag(const juce::MouseEvent& e) override {
            if (line.isEmpty()) { Pane::mouseDrag(e); return; }
            set(line, kTop - (e.position.y - 10) / (float(getHeight()) - 20) * (kTop - kBottom));
        }
        void mouseUp(const juce::MouseEvent& e) override {
            Pane::mouseUp(e);
            if (line.isNotEmpty()) editor.find(line)->endChangeGesture();
            line.clear();
        }
    };
    Design design() const override {
        return {1000, 660, {
            {"Bands", {16, 64, 968, 316}, kCyan, {}},
            {"Band #", {16, 392, 968, 124}, kCyan, {"band#Top", "band#Ratio", "band#Floor", "band#Below", "band#Attack", "band#Release", "band#Gain", "band#Solo"}, 8},
            {"Split", {16, 528, 396, 100}, kBlue, {}},
            {"All bands", {424, 528, 396, 100}, kMint, {}},
            {"Output", {832, 528, 152, 100}, kAmber, {}},
        }, {}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<Picture>(e, *this), {28, 90, 944, 280});
        const auto row = [&](std::initializer_list<const char*> ids, int x, int wide, uint32_t colour) { for (const auto* id : ids) e.field(id, colour, {x, 552, wide, 74}), x += wide; };
        row({"bands", "cross1", "cross2", "cross3"}, 22, 96, kBlue);
        row({"amount", "knee", "source"}, 430, 128, kMint);
        row({"mix", "level"}, 838, 70, kAmber);
    }
    struct Set { double top, ratio, floor, below, attack, release, gain; };
    static Values made(int count, std::initializer_list<double> cross, std::initializer_list<Set> sets, Values more = {}) {
        more.emplace_back("bands", count - 1);
        int i = 0;
        for (const double hz : cross) more.emplace_back("cross" + juce::String(++i), hz);
        i = 0;
        for (const auto& s : sets) {
            const auto id = "band" + juce::String(++i);
            more.insert(more.end(), {{id + "Top", s.top}, {id + "Ratio", s.ratio}, {id + "Floor", s.floor}, {id + "Below", s.below}, {id + "Attack", s.attack}, {id + "Release", s.release}, {id + "Gain", s.gain}});
        }
        return more;
    }
    std::vector<Preset> presets() const override {
        return {
            {"Mix/Gentle Four", {}},
            {"Mix/Glue", made(3, {140, 900, 4500}, {{-24, 2, -60, 1, 30, 220, 4}, {-26, 1.8, -60, 1, 25, 180, 4}, {-30, 1.8, -60, 1, 12, 120, 4.5}})},
            {"Mix/Tight Low End", made(2, {120, 180, 5000}, {{-26, 4, -60, 1, 12, 110, 2}, {-10, 1, -60, 1, 10, 120, 0}})},
            {"Voice/Even Voice", made(3, {180, 900, 4800}, {{-30, 2.5, -55, 1.4, 12, 160, 5}, {-28, 2.5, -52, 1.3, 8, 140, 8}, {-34, 3.5, -56, 1.3, 2, 70, 7}})},
            {"Voice/Quiet Room", made(1, {120, 900, 5000}, {{-20, 1.5, -42, 2.5, 3, 260, 0}})},
            {"Drums/Less Room", made(3, {120, 900, 4000}, {{-18, 1.5, -30, 2, 2, 130, 1}, {-18, 1.5, -30, 3, 1, 90, 0}, {-20, 1.5, -38, 2, 1, 110, 0}})},
            {"Drums/Parallel Weight", made(4, {110, 600, 4500}, {{-34, 6, -60, 1, 8, 90, 12}, {-34, 6, -60, 1, 4, 80, 11}, {-36, 6, -60, 1, 2, 70, 12}, {-40, 6, -60, 1, 1, 60, 12}}, {{"mix", 0.45}})},
            {"Side Chain/Bass under Kick", made(2, {120, 160, 5000}, {{-34, 6, -60, 1, 2, 120, 0}, {-34, 1.5, -60, 1, 4, 100, 0}}, {{"source", 1}, {"knee", 3}})},
            {"Vintage/Radio Station", made(4, {150, 800, 4000}, {{-32, 3, -52, 0.7, 40, 500, 8}, {-32, 3, -52, 0.7, 25, 380, 7}, {-36, 3.5, -56, 0.7, 12, 260, 9}, {-42, 4, -62, 0.7, 6, 180, 10}})},
            {"Vintage/Slow Leveller", made(1, {120, 900, 5000}, {{-30, 3, -60, 1, 60, 900, 9}}, {{"knee", 18}})},
            {"Modern/Lifted Detail", made(4, {110, 900, 4500}, {{-24, 3, -40, 0.6, 10, 110, 5}, {-26, 3, -44, 0.55, 6, 90, 5}, {-30, 3, -48, 0.5, 3, 70, 5}, {-36, 3, -54, 0.5, 2, 60, 5}})},
            {"Modern/Bright and Dense", made(3, {90, 900, 2500}, {{-32, 8, -46, 0.5, 14, 100, 2}, {-34, 8, -50, 0.45, 8, 80, 1}, {-40, 8, -56, 0.45, 2, 60, 3}}, {{"mix", 0.6}})},
        };
    }
public:
    MultiDynamics() : Effect(JucePlugin_Name, {.effect = true, .key = true, .midi = false}) {
        static const char* const between[] = {"Low split", "Middle split", "High split"};
        constexpr std::array<float, 3> hz{120, 900, 5000}, low{30, 100, 800}, high{1000, 6000, 16000};
        for (size_t i = 0; i < 3; ++i)
            cross[i] = &knob("cross" + juce::String(int(i) + 1), between[i], low[i], high[i], hz[i], {.step = 0.1f, .skew = 0.35f, .unit = "Hz", .help = i == 1 ? "Edge between the two halves. Not used with three bands." : "Edge between two bands. Used with three and four bands."});
        constexpr std::array<float, kBands> tops{-18, -20, -24, -30}, attacks{25, 15, 8, 4}, releases{180, 140, 110, 80};
        for (int i = 0; i < kBands; ++i) {
            const auto id = "band" + juce::String(i + 1), name = "Band " + juce::String(i + 1);
            auto& b = bands[size_t(i)];
            const auto k = size_t(i);
            b.top = &knob(id + "Top", name + " Threshold", -72, 0, tops[k], {.step = 0.1f, .label = "Threshold", .unit = "dB", .help = "Above this level the band is compressed. The solid line in the picture."});
            b.ratio = &knob(id + "Ratio", name + " Ratio", 1, 20, 1.7f, {.skew = 0.4f, .label = "Ratio", .help = "How firmly loud parts are held. 1 does nothing.", .text = [](float v) { return juce::String(v, 1) + " : 1"; }});
            b.floor = &knob(id + "Floor", name + " Floor", -72, 0, -60, {.step = 0.1f, .label = "Floor", .unit = "dB", .help = "Below this level the band is expanded. The dashed line in the picture."});
            b.below = &knob(id + "Below", name + " Quiet Parts", 0.3f, 10, 1, {.skew = 0.35f, .label = "Quiet parts", .help = "Above 1 quiet parts get quieter, up to a gate. Below 1 they are lifted.", .text = [](float v) { return juce::String(v, 2); }});
            b.attack = &knob(id + "Attack", name + " Attack", 0.2f, 200, attacks[k], {.step = 0.1f, .skew = 0.35f, .label = "Attack", .unit = "ms", .help = "Time until the band reacts to a loud sound."});
            b.release = &knob(id + "Release", name + " Release", 10, 2000, releases[k], {.step = 0.1f, .skew = 0.35f, .label = "Release", .unit = "ms", .help = "Time until the band is back."});
            b.gain = &knob(id + "Gain", name + " Gain", -18, 18, 0, {.step = 0.1f, .label = "Gain", .unit = "dB", .help = "Loudness of the band after everything else."});
            b.solo = &knob(id + "Solo", name + " Solo", 0, 1, 0, {.label = "Solo", .help = "Plays only the bands with Solo.", .choices = kOffOn});
        }
        namePreset("Gentle Four");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::MultiDynamics(); }

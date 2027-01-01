// The last plug-in of a master: brings it to a loudness and lets no peak through, not even between the samples.
#include "limiter.h"

namespace tapemouth {
namespace {
enum Character { clean, punch, warm, loud };

class MasterLimiter final : public Effect {
    const float& gain = knob("gain", "Gain", -12, 24, 0, {.step = 0.1f, .unit = "dB", .help = "Loudness before the limiter. Set Gain finds the value for the target."});
    const float& ceiling = knob("ceiling", "Ceiling", -12, 0, -1, {.step = 0.1f, .unit = "dB", .help = "No peak gets higher, measured between the samples as well. Streaming services ask for -1 dB."});
    const float& character = knob("character", "Character", 0, 3, clean, {.help = "Clean changes nothing but the level. Punch cuts the tips of drums, Warm rounds like tape, Loud does both.", .choices = {"Clean", "Punch", "Warm", "Loud"}});
    const float& edge = knob("edge", "Edge", 0, 1, 0.5f, {.help = "How much of the character is heard. Clean has none."});
    const float& release = knob("release", "Release", 10, 1000, 160, {.step = 0.1f, .skew = 0.4f, .unit = "ms", .help = "How slowly the level comes back after a dense passage. Single peaks always recover faster."});
    const float& link = knob("link", "Link", 0, 1, 1, {.help = "100 % turns both sides down together, so that the picture stays. Less is louder."});
    const float& target = knob("target", "Target", -30, -5, -14, {.step = 0.1f, .unit = "LUFS", .help = "The loudness that Set Gain aims for: -14 for streaming, -16 for podcasts, -23 for broadcasts.", .smooth = false});
    const float& listen = knob("listen", "Listen", 0, 1, 0, {.help = "Plays only what the limiter changes.", .choices = kOffOn});
    Oversampler over{4};
    std::array<Stereo, 64> straight{};         // past the oversampling, as late as it
    TruePeak control_;
    PeakStop stop;
    Loudness meter_;
    int64_t count = 0;
    float drive = 1, before = 1, top = 1, topBefore = 1;
    // For the picture: the highest level and the lowest gain of every sixtieth of a second.
    static constexpr int kPast = 512;
    struct Moment_ { std::atomic<float> level{0}, gain{1}; };
    std::array<Moment_, kPast> past;
    std::atomic<int> pastHead{0};
    int gathered = 0;
    float highest = 0, lowest = 1;

    void prepare() override {
        stop.prepare(rate);
        meter_.prepare(rate);
        control_.prepare(rate);
        setLatencySamples(Oversampler::delay(4) + stop.latency());
    }
    void silence() override {
        if (stop.line.empty()) return;
        std::fill(over.up.begin(), over.up.end(), 0.f), std::fill(over.down.begin(), over.down.end(), 0.f), over.at = 0;
        straight.fill({});
        stop.reset(), control_.reset();
        count = 0;
        drive = before = gainOf(gain), top = topBefore = gainOf(ceiling - 0.18f);
        meter_.reset();
        for (auto& p : past) p.level.store(0), p.gain.store(1);
        gathered = 0, highest = 0, lowest = 1;
    }
    void control() override { before = drive, topBefore = top, drive = gainOf(gain), top = gainOf(ceiling - 0.18f); }
    static float round(float x, float from, float height) {  // straight up to `from`, then towards `height`
        const float a = std::abs(x);
        if (a <= from) return x;
        const float room = height - from;
        return std::copysign(from + room * std::tanh((a - from) / room), x);
    }
    void render(float* l, float* r, int n) override {
        const int style = int(character);
        std::array<float, 2 * kTick> x;
        for (int i = 0; i < n; ++i) {
            const float g = before + (drive - before) * float(i + 1) / float(n);
            x[size_t(2 * i)] = l[i] * g, x[size_t(2 * i + 1)] = r[i] * g;
        }
        const float c = top;
        for (int i = 0; i < n; ++i) straight[size_t((count + i) & 63)] = {x[size_t(2 * i)], x[size_t(2 * i + 1)]};
        if (style != clean) over.run(x.data(), n, [&](double in, int) {
            const float v = float(in);
            const float e = edge;
            if (style == punch) return round(v, (1.2f - 0.6f * e) * c, (1.7f - 0.7f * e) * c);
            if (style == warm) return round(v, (0.7f - 0.5f * e) * c, (1.9f - 0.8f * e) * c);
            return round(v, (0.9f - 0.6f * e) * c, (1.5f - 0.6f * e) * c);
        });
        const PeakStop::Times times(release, rate);
        for (int i = 0; i < n; ++i, ++count) {
            const Stereo in = style == clean ? straight[size_t((count - Oversampler::delay(4)) & 63)] : Stereo{x[size_t(2 * i)], x[size_t(2 * i + 1)]};
            const auto y = stop.push(in, topBefore + (top - topBefore) * float(i + 1) / float(n), link, times);
            l[i] = y.left, r[i] = y.right;
            meter_.push(l[i], r[i]);
            const auto out = control_.push(l[i], r[i]);
            const float peak = std::max(out[0], out[1]);
            if (peak > meter_.peak.load(std::memory_order_relaxed)) meter_.peak.store(peak, std::memory_order_relaxed);
            highest = std::max(highest, peak), lowest = std::min({lowest, stop.gain[0], stop.gain[1]});
            if (++gathered >= int(rate / 60)) {
                const int h = pastHead.load(std::memory_order_relaxed);
                past[size_t(h)].level.store(highest, std::memory_order_relaxed), past[size_t(h)].gain.store(lowest, std::memory_order_relaxed);
                pastHead.store((h + 1) % kPast, std::memory_order_release);
                gathered = 0, highest = 0, lowest = 1;
            }
        }
        topBefore = top, before = drive;
    }

    class Picture final : public Display {
        MasterLimiter& owner;
        juce::TextButton gain_{"Set Gain"}, again{"Restart"};
        bool dragging = false;
        static constexpr float kFloor = -30;
        static constexpr int kSide = 214;
        float y(float db) const { return 12 + std::clamp(-db / -kFloor, 0.f, 1.f) * float(getHeight() - 24); }
        int wide() const { return getWidth() - kSide; }
    public:
        Picture(Editor& e, MasterLimiter& o) : Display(e), owner(o) {
            help = "Blue is the output of the last seconds, the part from the top is what the limiter takes away. Drag the amber line to set the ceiling.";
            gain_.setHelpText("Moves Gain so that what was measured so far reaches the target. Play the loudest part first, press again for a finer result.");
            again.setHelpText("Starts the measurement again");
            addAndMakeVisible(gain_), addAndMakeVisible(again);
            gain_.onClick = [this] {
                const float is = owner.meter_.integrated();
                if (is < -65) { editor.tell("Play the loudest part first"); return; }
                auto& p = *editor.find("gain");
                editor.edit(p, std::clamp(p.get() + editor.find("target")->get() - is, p.range.start, p.range.end));
                owner.meter_.restart.store(true);
            };
            again.onClick = [this] { owner.meter_.restart.store(true); };
        }
        void resized() override {
            auto row = getLocalBounds().removeFromRight(kSide).reduced(14, 12).removeFromBottom(30);
            again.setBounds(row.removeFromRight(80));
            gain_.setBounds(row.withTrimmedRight(6));
        }
        void refresh() override { repaint(); }
        void paint(juce::Graphics& g) override {
            field(g);
            const float w = float(wide()), h = float(getHeight());
            for (const int db : {0, -6, -12, -18, -24}) {
                g.setColour(juce::Colour(kLine).withAlpha(0.7f));
                g.drawHorizontalLine(juce::roundToInt(y(float(db))), 2, w);
                write(g, {8, juce::roundToInt(y(float(db))) + 1, 40, 13}, juce::String(db), 11, juce::Colour(kQuiet), juce::Justification::centredLeft);
            }
            const int head = owner.pastHead.load(std::memory_order_acquire), n = 420;
            juce::Path level, less;
            level.startNewSubPath(0, h - 2), less.startNewSubPath(0, 2);
            for (int i = 0; i < n; ++i) {
                const auto& p = owner.past[size_t((head - n + i + kPast) % kPast)];
                const float x = w * float(i) / float(n - 1);
                level.lineTo(x, y(decibels(p.level.load(std::memory_order_relaxed))));
                less.lineTo(x, 2 + std::min(h - 4, -decibels(p.gain.load(std::memory_order_relaxed)) / 18 * (h - 24)));
            }
            level.lineTo(w, h - 2), level.closeSubPath(), less.lineTo(w, 2), less.closeSubPath();
            g.setColour(juce::Colour(kBlue).withAlpha(0.35f)), g.fillPath(level);
            g.setColour(juce::Colour(kBlue)), g.strokePath(level, juce::PathStrokeType(1.2f));
            g.setColour(juce::Colour(kCyan).withAlpha(0.4f)), g.fillPath(less);
            g.setColour(juce::Colour(kCyan)), g.strokePath(less, juce::PathStrokeType(1.2f));
            g.setColour(juce::Colour(kAmber));
            g.fillRect(2.f, y(editor.find("ceiling")->get()) - 1, w - 2, 2.f);
            const int left = wide() + 14;
            const float all = owner.meter_.integrated(), goal = editor.find("target")->get(), peak = decibels(owner.meter_.peak.load());
            const auto row = [&](int k, const char* name, float v, uint32_t colour, bool big = false) {
                const int top_ = big ? 10 : 66 + 30 * k;
                write(g, {left, top_, 120, big ? 18 : 24}, name, 13, juce::Colour(kQuiet), juce::Justification::centredLeft);
                const auto text = v < -99 ? juce::String("-") : juce::String(v, 1);
                if (big) write(g, {left, top_ + 16, kSide - 28, 36}, text + " LUFS", 26, juce::Colour(colour), juce::Justification::centredLeft, true);
                else write(g, {left + 100, top_, kSide - 128, 24}, text, 15, juce::Colour(colour), juce::Justification::centredRight, true);
            };
            row(0, "Whole piece", all, all > -99 && std::abs(all - goal) < 0.6f ? kMint : kText, true);
            row(0, "Last 3 s", owner.meter_.shortTerm.load(), kText);
            row(1, "Now", owner.meter_.momentary.load(), kText);
            row(2, "True peak dB", peak, peak > editor.find("ceiling")->get() + 0.1f ? kAmber : kText);
            float reduced = 1;
            for (int i = 1; i <= 30; ++i) reduced = std::min(reduced, owner.past[size_t((head - i + kPast) % kPast)].gain.load(std::memory_order_relaxed));
            row(3, "Reduction dB", decibels(reduced), kCyan);
        }
        void mouseMove(const juce::MouseEvent& e) override { setMouseCursor(onLine(e) ? juce::MouseCursor::UpDownResizeCursor : juce::MouseCursor::NormalCursor); }
        bool onLine(const juce::MouseEvent& e) const { return e.position.x < float(wide()) && std::abs(e.position.y - y(editor.find("ceiling")->get())) < 9; }
        void mouseDown(const juce::MouseEvent& e) override {
            if (!(dragging = onLine(e))) return;
            editor.remember();
            editor.find("ceiling")->beginChangeGesture();
        }
        void mouseDrag(const juce::MouseEvent& e) override {
            if (!dragging) return;
            auto& p = *editor.find("ceiling");
            p.setValueNotifyingHost(p.convertTo0to1(std::clamp((e.position.y - 12) / float(getHeight() - 24) * kFloor, p.range.start, p.range.end)));
        }
        void mouseUp(const juce::MouseEvent&) override { if (dragging) editor.find("ceiling")->endChangeGesture(); dragging = false; }
    };
    Design design() const override {
        return {1000, 560, {
            {"Output and reduction", {16, 64, 968, 316}, kCyan, {}},
            {"Loudness", {16, 392, 400, 132}, kCyan, {"gain", "target", "ceiling"}, 3},
            {"Character", {428, 392, 400, 132}, kMint, {"character", "edge", "release", "link"}, 4},
            {"Monitor", {840, 392, 144, 132}, kAmber, {"listen"}, 1},  // no Mix and Output: they would undo the ceiling
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Picture>(e, *this), {28, 90, 944, 280}); }
    std::vector<Preset> presets() const override {
        return {
            {"Master/Clean Ceiling", {}},
            {"Master/Streaming", {{"gain", 4}, {"target", -14}, {"release", 220}}},
            {"Master/Podcast", {{"gain", 5}, {"target", -16}, {"ceiling", -1.5}, {"release", 320}}},
            {"Master/Broadcast", {{"gain", 1}, {"target", -23}, {"ceiling", -2}, {"release", 400}}},
            {"Tracks/Peak Catcher", {{"ceiling", -3}, {"release", 40}, {"link", 0.5f}}},
            {"Tracks/Steady Bass", {{"gain", 5}, {"ceiling", -4}, {"release", 500}, {"character", warm}}},
            {"Tracks/Drum Bus", {{"gain", 5}, {"ceiling", -2}, {"character", punch}, {"release", 60}}},
            {"Vintage/Soft Tape", {{"gain", 4}, {"character", warm}, {"edge", 0.6f}, {"ceiling", -1.5}, {"release", 350}}},
            {"Vintage/Pressed to Disc", {{"gain", 3}, {"character", warm}, {"edge", 0.9f}, {"ceiling", -3}, {"release", 700}}},
            {"Modern/Club Loud", {{"gain", 6}, {"character", loud}, {"ceiling", -0.8}, {"release", 90}, {"target", -8}, {"link", 0.7f}}},
            {"Modern/Trap Edge", {{"gain", 6}, {"character", punch}, {"ceiling", -0.8}, {"release", 45}, {"target", -9}, {"link", 0.6f}}},
            {"Modern/Front Pop", {{"gain", 5}, {"character", punch}, {"release", 130}, {"target", -10}, {"link", 0.8f}}},
        };
    }
public:
    MasterLimiter() : Effect(JucePlugin_Name, {.effect = true, .midi = false}) {
        onlyDifference = &listen;
        namePreset("Clean Ceiling");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::MasterLimiter(); }

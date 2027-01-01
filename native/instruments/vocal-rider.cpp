// A hand on the fader: keeps a voice at one loudness, lets breaths and sharp S sounds pass more quietly, and adds no delay.
#include "mixing.h"

namespace tapemouth {
namespace {
struct Smooth { float a = 0; float tick(float x, float k) { return a += k * (x - a); } };
float rise(float x, float from, float to) { const float t = std::clamp((x - from) / (to - from), 0.f, 1.f); return t * t * (3 - 2 * t); }
float powerDb(float p) { return 10 * std::log10(p + 1.e-12f); }

class VocalRider final : public Effect {
    const float& target = knob("target", "Target", -40, -6, -22, {.step = 0.1f, .unit = "dB", .help = "The loudness the voice is held at. Drag the amber line, or play the voice and press Set Target."});
    const float& up = knob("lift", "Lift", 0, 18, 6, {.step = 0.1f, .unit = "dB", .help = "How far quiet words may be raised."});
    const float& down = knob("lower", "Lower", 0, 18, 8, {.step = 0.1f, .unit = "dB", .help = "How far loud words may be turned down."});
    const float& speed = knob("speed", "Speed", 0.05f, 3, 0.35f, {.skew = 0.4f, .unit = "s", .help = "Short follows every syllable, long only whole lines."});
    const float& quiet = knob("quiet", "Pause below", -70, -20, -45, {.step = 0.1f, .unit = "dB", .help = "Anything quieter is a pause: the fader waits and never lifts the noise of the room."});
    const float& breath = knob("breath", "Breaths", 0, 18, 4, {.step = 0.1f, .unit = "dB", .help = "How much quieter breaths get."});
    const float& ess = knob("ess", "S Sounds", 0, 18, 3, {.step = 0.1f, .unit = "dB", .help = "How much quieter sharp S and T sounds get."});
    const float& follow = knob("follow", "Follow the Mix", 0, 1, 0.5f, {.label = "Follow", .help = "With the music as side chain the voice gets louder where the music does. 100 %: as much as the music."});
    const float& listen = knob("listen", "Listen", 0, 1, 0, {.help = "Plays only what the fader takes away or adds.", .choices = kOffOn});
    Smooth high1, high2, top1, top2, body;
    float fast = 0, airy = 0, full = 0, slow = 0, music = 0, musicMean = 0, musicTime = 0, ride = 0, extra = 0, now = 1, step = 0;
    bool listening = false, started = false;
    int count = 0, pause = 0;
    std::atomic<float> meanPower{0};
    std::atomic<int> heard{0};
    std::atomic<bool> restart{false};
    double sum = 0;
    static constexpr int kPast = 512;
    struct Point { std::atomic<float> in{-90}, out{-90}, gain{0}; };
    std::array<Point, kPast> past;
    std::atomic<int> head{0};
    int gathered = 0;
    float inSum = 0, outSum = 0;

    void prepare() override {}
    void silence() override {
        high1 = high2 = top1 = top2 = body = {};
        fast = airy = full = slow = music = musicMean = musicTime = ride = extra = step = inSum = outSum = 0;
        now = 1, listening = started = false, count = pause = gathered = 0;
        sum = 0, heard = 0, meanPower = 0;
        for (auto& p : past) p.in = -90.f, p.out = -90.f, p.gain = 0.f;
    }
    float keep(float seconds) const { return 1 - std::exp(-1 / (seconds * rate)); }
    void decide() {
        const float level_ = powerDb(fast), tone = powerDb(airy) - powerDb(full), sharp = level_ > quiet ? rise(tone, 0, 8) : 0;
        listening = level_ > quiet && sharp < 0.5f;
        pause = listening ? 0 : pause + 1;
        if (listening) slow = started ? slow + (1 - std::exp(-16 / (speed * rate))) * (level_ - slow) : level_, started = true;  // in dB: falls as fast as it rises
        float goal = target;
        if (key[0] && music > 1.e-7f) {
            // Louder than usual: against the average of the last fifteen seconds, which has to begin somewhere.
            musicTime = std::min(musicTime + 16, 15 * rate);
            musicMean += (musicTime < rate ? 1.f : 16 / musicTime) * (powerDb(music) - musicMean);
            goal += std::clamp(follow * (powerDb(music) - musicMean), -9.f, 9.f);
        }
        const float own = started ? slow : goal;
        float wanted = std::clamp(goal - own, -down, up);
        if (float(pause) * 16 > 0.4f * rate) wanted = std::min(wanted, 0.f);
        ride += (1 - std::exp(-16 / (0.5f * speed * rate))) * (wanted - ride);
        // An S is about as loud as the voice, a breath far below it.
        const float loud = rise(level_ - own, -16, -8), less = -sharp * (ess * loud + breath * (1 - loud));
        extra += (1 - std::exp(-16 / ((less < extra ? 0.003f : 0.03f) * rate))) * (less - extra);
        step = (gainOf(ride + extra) - now) / 16;
        if (restart.exchange(false)) sum = 0, heard = 0;
        if (listening) {
            sum += double(fast);
            const int n = heard.load(std::memory_order_relaxed) + 1;
            meanPower.store(float(sum / n), std::memory_order_relaxed), heard.store(n, std::memory_order_relaxed);
        }
    }
    void render(float* l, float* r, int n) override {
        const float cut = keep(1 / (tau * 90)), edge = keep(1 / (tau * 3500)), low = keep(1 / (tau * 1500)), quick = keep(0.03f), short_ = keep(0.008f), long_ = keep(0.4f);
        for (int i = 0; i < n; ++i) {
            const float in = 0.5f * (l[i] + r[i]), a = in - high1.tick(in, cut), x = a - high2.tick(a, cut);
            const float t = x - top1.tick(x, edge), sharp = t - top2.tick(t, edge), deep = body.tick(x, low);
            fast += quick * (x * x - fast), airy += short_ * (4 * sharp * sharp - airy), full += short_ * (deep * deep - full);
            if (key[0]) { const float m = 0.5f * (key[0][blockOffset + i] + key[1][blockOffset + i]); music += long_ * (m * m - music); }
            if (count % 16 == 0) decide();
            ++count;
            now += step;
            l[i] *= now, r[i] *= now;
            inSum += x * x, outSum += x * x * now * now;
            if (++gathered >= int(rate / 30)) {
                const int h = head.load(std::memory_order_relaxed);
                auto& p = past[size_t(h)];
                p.in.store(powerDb(inSum / float(gathered)), std::memory_order_relaxed), p.out.store(powerDb(outSum / float(gathered)), std::memory_order_relaxed), p.gain.store(ride + extra, std::memory_order_relaxed);
                head.store((h + 1) % kPast, std::memory_order_release);
                gathered = 0, inSum = outSum = 0;
            }
        }
    }

    class Picture final : public Display {
        VocalRider& owner;
        juce::TextButton set{"Set Target"};
        bool dragging = false;
        static constexpr float kTop = -3, kFloor = -57;
        int line() const { return getHeight() * 2 / 3; }  // below it: the fader
        float y(float db) const { return 8 + std::clamp((kTop - db) / (kTop - kFloor), 0.f, 1.f) * float(line() - 16); }
        float fader(float db) const { const float h = float(getHeight() - line()); return float(line()) + h * (0.5f - std::clamp(db / 18, -1.f, 1.f) * 0.42f); }
    public:
        Picture(Editor& e, VocalRider& o) : Display(e), owner(o) {
            help = "Grey is the voice as it comes, blue as it leaves. Below is the fader. Drag the amber line to set the target.";
            set.setHelpText("Sets the target to the average of what was played so far, so that the voice keeps its loudness");
            addAndMakeVisible(set);
            set.onClick = [this] {
                if (owner.heard.load() * 16 < int(owner.rate)) { editor.tell("Play the voice for a few seconds first"); return; }
                editor.remember();
                editor.edit(*editor.find("target"), std::clamp(powerDb(owner.meanPower.load()), -40.f, -6.f));
                owner.restart = true;
                editor.tell("The target is now the average of the voice");
            };
        }
        void resized() override { set.setBounds(getWidth() - 122, 10, 110, 28); }
        void refresh() override { repaint(); }
        void paint(juce::Graphics& g) override {
            field(g);
            const float w = float(getWidth());
            for (const int db : {-12, -24, -36, -48}) {
                g.setColour(juce::Colour(kLine).withAlpha(0.7f)), g.drawHorizontalLine(juce::roundToInt(y(float(db))), 2, w - 2);
                write(g, {8, juce::roundToInt(y(float(db))), 40, 13}, juce::String(db), 11, juce::Colour(kQuiet), juce::Justification::centredLeft);
            }
            g.setColour(juce::Colour(kLine)), g.drawHorizontalLine(line(), 1, w - 1), g.drawHorizontalLine(juce::roundToInt(fader(0)), 2, w - 2);
            const int from = owner.head.load(std::memory_order_acquire), n = 450;
            juce::Path in, out, hand;
            in.startNewSubPath(0, float(line()));
            for (int i = 0; i < n; ++i) {
                const auto& p = owner.past[size_t((from - n + i + kPast) % kPast)];
                const float x = w * float(i) / float(n - 1), b = y(p.out.load(std::memory_order_relaxed)), f = fader(p.gain.load(std::memory_order_relaxed));
                in.lineTo(x, y(p.in.load(std::memory_order_relaxed)));
                if (i) out.lineTo(x, b), hand.lineTo(x, f); else out.startNewSubPath(x, b), hand.startNewSubPath(x, f);
            }
            in.lineTo(w, float(line())), in.closeSubPath();
            g.setColour(juce::Colour(kQuiet).withAlpha(0.3f)), g.fillPath(in);
            g.setColour(juce::Colour(kBlue)), g.strokePath(out, juce::PathStrokeType(1.6f));
            g.setColour(juce::Colour(kMint)), g.strokePath(hand, juce::PathStrokeType(2.f));
            const float goal = y(editor.find("target")->get());
            g.setColour(juce::Colour(kAmber)), g.fillRect(2.f, goal - 1, w - 4, 2.f);
            const float ride_ = owner.past[size_t((from - 1 + kPast) % kPast)].gain.load(std::memory_order_relaxed);
            write(g, {8, line() + 4, 200, 16}, "Fader  " + juce::String(ride_ > 0.05f ? "+" : "") + juce::String(ride_, 1) + " dB", 13, juce::Colour(kMint), juce::Justification::centredLeft, true);
        }
        bool near(const juce::MouseEvent& e) const { return std::abs(e.position.y - y(editor.find("target")->get())) < 9; }
        void mouseMove(const juce::MouseEvent& e) override { setMouseCursor(near(e) ? juce::MouseCursor::UpDownResizeCursor : juce::MouseCursor::NormalCursor); }
        void mouseDown(const juce::MouseEvent& e) override { if ((dragging = near(e))) editor.remember(), editor.find("target")->beginChangeGesture(); }
        void mouseDrag(const juce::MouseEvent& e) override {
            if (!dragging) return;
            auto& p = *editor.find("target");
            p.setValueNotifyingHost(p.convertTo0to1(std::clamp(kTop - (e.position.y - 8) / float(line() - 16) * (kTop - kFloor), -40.f, -6.f)));
        }
        void mouseUp(const juce::MouseEvent&) override { if (dragging) editor.find("target")->endChangeGesture(); dragging = false; }
    };
    Design design() const override {
        return {1000, 560, {
            {"The voice and the fader", {16, 64, 968, 316}, kCyan, {}},
            {"Riding", {16, 392, 408, 132}, kCyan, {"target", "lift", "lower", "speed", "quiet"}, 5},
            {"Softer", {436, 392, 168, 132}, kViolet, {"breath", "ess"}, 2},
            {"Side chain", {616, 392, 100, 132}, kAmber, {"follow"}, 1},
            {"Output", {728, 392, 256, 132}, kMint, {"listen", "mix", "level"}, 3},
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Picture>(e, *this), {28, 90, 944, 280}); }
    std::vector<Preset> presets() const override {
        return {
            {"Voice/Steady Hand", {}},
            {"Voice/Every Syllable", {{"speed", 0.1}, {"target", -24}, {"lift", 8}, {"lower", 10}, {"ess", 5}}},
            {"Voice/Whole Lines", {{"speed", 1.4}, {"lift", 6}, {"lower", 6}, {"breath", 2}, {"ess", 0}}},
            {"Voice/Podcast", {{"target", -20}, {"speed", 0.5}, {"lift", 12}, {"lower", 9}, {"breath", 8}, {"ess", 4}, {"quiet", -42}, {"follow", 0}}},
            {"Voice/Voice over Music", {{"speed", 0.6}, {"follow", 0.9}}},
            {"Voice/Backing Vocals", {{"speed", 0.25}, {"breath", 14}, {"ess", 9}, {"target", -25}}},
            {"Voice/Rap", {{"speed", 0.09}, {"lift", 6}, {"lower", 9}, {"target", -19}, {"breath", 3}, {"ess", 5}}},
            {"Instruments/Bass", {{"speed", 0.3}, {"target", -20}, {"breath", 0}, {"ess", 0}, {"quiet", -50}}},
            {"Instruments/Acoustic Guitar", {{"speed", 0.8}, {"target", -23}, {"lift", 5}, {"lower", 5}, {"breath", 0}, {"ess", 0}, {"quiet", -52}}},
        };
    }
public:
    VocalRider() : Effect(JucePlugin_Name, {.effect = true, .key = true, .midi = false}) {
        onlyDifference = &listen;
        namePreset("Steady Hand");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::VocalRider(); }

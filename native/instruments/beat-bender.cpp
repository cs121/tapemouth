// Repeats, reverses, slows down and cuts up what comes in, in step with the song. Works only with what was already
// heard, so nothing is delayed, and steps that play pass through untouched.
#include "editor.h"

namespace tapemouth {
namespace {
constexpr int kSteps = 16;
enum Action { play, repeat, roll, reverse, stop, slow, back, gate, mute, actions };
const juce::StringArray kActions{"Play", "Repeat", "Roll", "Reverse", "Tape Stop", "Half Speed", "Beat Back", "Gate", "Mute"};
constexpr std::array<uint32_t, actions> kInk{kLine, kCyan, kMint, kViolet, kAmber, kBlue, 0xffd9e07a, 0xffff9d8a, kQuiet};
constexpr std::array<int, 7> kCuts{1, 2, 3, 4, 6, 8, 16};
constexpr int kFirstKey = 36;

class BeatBender final : public Effect {
    const float& grid = knob("grid", "Step", 0, 4, 1, {.help = "Length of a step in the tempo of the song.", .choices = {"1/32", "1/16", "1/8", "1/8 T", "1/4"}});
    const float& length = knob("length", "Length", 1, kSteps, kSteps, {.step = 1, .help = "Steps until the pattern begins again.", .smooth = false});
    const float& chance = knob("chance", "Chance", 0, 1, 1, {.help = "How likely a step does what is drawn. Otherwise it plays on."});
    const float& wild = knob("wild", "Surprise", 0, 1, 0, {.help = "How likely a step does something that is not drawn."});
    const float& seed = knob("seed", "Dice", 1, 999, 1, {.step = 1, .help = "Another number, other surprises. The same number always plays the same.", .smooth = false});
    const float& fade = knob("fade", "Fade", 0, 1, 0.15f, {.help = "Every repeat gets quieter."});
    const float& bendBy = knob("rise", "Rise", -12, 12, 0, {.step = 0.1f, .unit = "st", .help = "Every repeat moves its pitch by this much."});
    const float& open = knob("open", "Gate", 0.05f, 1, 0.5f, {.help = "How long the gate stays open in every cut."});
    const float& soft = knob("soft", "Soft", 0, 1, 0.2f, {.help = "Rounds the cuts. 0 % is hard, 100 % smooth."});
    std::array<const float*, kSteps> steps{}, cuts{};

    std::vector<Stereo> past;
    size_t mask = 0;
    int64_t now = 0, start = 0;  // sample that is written next, first sample of this step
    struct Head { double at = 0, speed = 1; };
    Head head, old;
    float blend = 1, level = 1;
    Stereo last, rest;  // what was heard last, and what a blend that was cut short leaves over
    double piece = 6000;  // how long it stays before the next cut
    double beat = 0, span = 6000;
    int64_t step = std::numeric_limits<int64_t>::min();
    int action = play, cut = 4, segment = 0;
    std::array<int, actions> held{};
    int forced = -1;
    std::atomic<int> shownStep{-1}, shownAction{0};

    void prepare() override {
        past.assign(size_t(juce::nextPowerOfTwo(int(rate * 8))), {});
        mask = past.size() - 1;
    }
    void silence() override {
        std::fill(past.begin(), past.end(), Stereo{});
        now = start = 0;
        head = old = {};
        blend = level = 1;
        last = rest = {};
        beat = 0;
        step = std::numeric_limits<int64_t>::min();
        action = play, segment = 0, forced = -1;
        held.fill(0);
        shownStep.store(-1);
    }
    void note(int k, float velocity) override {  // from C1 on a key for every action
        const int which = k - kFirstKey;
        if (which < 0 || which >= actions) return;
        held[size_t(which)] = velocity > 0;
        int wanted = -1;
        for (int i = 0; i < actions; ++i) if (held[size_t(i)]) wanted = i;
        if (wanted == forced) return;
        forced = wanted;
        if (forced < 0) { step = std::numeric_limits<int64_t>::min(); return; }  // back into the pattern
        start = now;
        begin(forced, action == play ? 4 : cut);
    }
    static float dice(uint32_t a, uint32_t b) {
        uint32_t h = a * 0x9e3779b1u ^ b * 0x85ebca77u;
        h = (h ^ (h >> 15)) * 0x2c1b3c6du;
        h = (h ^ (h >> 12)) * 0x297a2d39u;
        return float((h ^ (h >> 15)) >> 8) / 16777216.f;
    }
    void jump(double at, double speed, double length) {
        const auto x = read(head.at);
        rest = blend < 1 ? Stereo{last.left - x.left, last.right - x.right} : Stereo{};
        piece = length;
        old = head;
        blend = 0;
        head = {at, speed};
    }
    void begin(int what, int pieces) {
        action = what, cut = pieces, segment = 0;
        shownAction.store(what, std::memory_order_relaxed);
        const double from = double(start), here = double(now);
        switch (what) {
            case reverse: jump(from - 1 - (here - from), -1, span); break;
            case back: jump(here - std::min(double(mask) * 0.45, beats()), 1, span); break;
            case slow: jump(from + 0.5 * (here - from), 0.5, span); break;
            default: if (head.at != here || head.speed != 1) jump(here, 1, what == repeat || what == roll ? span / pieces : span);
        }
    }
    double beats() const { return 60 * double(rate) / (transport.bpm > 0 ? transport.bpm : 120.); }
    void nextStep(int64_t which, double part) {
        step = which;
        const int n = int(length), i = int(((which % n) + n) % n);
        shownStep.store(i, std::memory_order_relaxed);
        if (forced >= 0) {  // a held repeat goes on with the same piece
            if (forced == repeat || forced == roll || forced == play || forced == mute) return;
            start = now;
            begin(forced, cut);
            return;
        }
        start = now - int64_t(part * span);
        const auto number = uint32_t(which), salt = uint32_t(int(seed));
        int what = int(*steps[size_t(i)]), pieces = kCuts[size_t(int(*cuts[size_t(i)]))];
        if (what != play && dice(number, salt) >= chance) what = play;
        if (dice(number, salt + 5000) < wild) {
            what = 1 + int(dice(number, salt + 9000) * float(actions - 1));
            pieces = kCuts[size_t(1 + int(dice(number, salt + 13000) * 5))];
        }
        begin(what, pieces);
    }
    Stereo read(double at) const {
        at = std::clamp(at, double(now) - double(mask) + 8, double(now));
        const auto i = int64_t(std::floor(at));
        const float x = float(at - double(i));
        if (x == 0) return past[size_t(i) & mask];
        const auto &a = past[size_t(i - 1) & mask], &b = past[size_t(i) & mask], &c = past[size_t(std::min(i + 1, now)) & mask], &d = past[size_t(std::min(i + 2, now)) & mask];
        const auto one = [x](float p, float q, float r, float s) {
            const float slope = 0.5f * (r - p), curve = p - 2.5f * q + 2 * r - 0.5f * s, cube = 0.5f * (s - p) + 1.5f * (q - r);
            return ((cube * x + curve) * x + slope) * x + q;
        };
        return {one(a.left, b.left, c.left, d.left), one(a.right, b.right, c.right, d.right)};
    }
    void render(float* l, float* r, int n) override {
        static constexpr double sizes[] = {0.125, 0.25, 0.5, 1. / 3, 1};
        const double unit = sizes[int(grid)], perSample = 1 / beats();
        const float smooth = 1 / ((0.0015f + 0.02f * soft * soft) * rate);
        span = unit / perSample;
        if (transport.playing) beat = transport.ppq;
        for (int i = 0; i < n; ++i) {
            past[size_t(now) & mask] = {l[i], r[i]};
            const double place = beat / unit + 1.e-7;
            const auto which = int64_t(std::floor(place));
            if (which != step) nextStep(which, place - double(which));
            beat += perSample;

            double t = double(now - start);
            if (t > double(mask) * 0.45) start = now, t = 0, segment = 0;  // a piece held for longer than the memory
            float wanted = 1;
            switch (action) {
                case repeat: case roll: {
                    double piece = span / cut;
                    int number = int(t / piece);
                    double in = t - number * piece;
                    if (action == roll && forced < 0 && t >= span / 2) {  // twice as fast in the second half
                        const int before = int(std::ceil(0.5 * cut));
                        const double rest = t - span / 2;
                        piece /= 2;
                        in = std::fmod(rest, piece);
                        number = before + int(rest / piece);
                    }
                    if (number != segment) {
                        segment = number;
                        const int turn = forced >= 0 ? number % cut : number;
                        const double speed = std::min(double(ratio(bendBy * float(turn))), 1. + number);
                        jump(double(start) + in * speed, speed, piece);
                    }
                    wanted = std::pow(1 - 0.7f * fade, float(forced >= 0 ? number % cut : number));
                    break;
                }
                case stop: {
                    const float x = float(std::min(1., t / span));
                    head.speed = (1 - x) * (1 - x);
                    wanted = std::min(1.f, 8 * (1 - x));
                    break;
                }
                case gate: {
                    const double piece = span / cut;
                    wanted = std::fmod(t, piece) < piece * open ? 1.f : 0.f;
                    break;
                }
                case mute: wanted = 0; break;
                default: break;
            }
            level += std::clamp(wanted - level, -smooth, smooth);
            Stereo out = read(head.at);
            if (blend < 1) {
                const auto before = read(old.at);
                const float a = 0.5f - 0.5f * std::cos(0.5f * tau * blend);
                out = {before.left + rest.left + a * (out.left - before.left - rest.left), before.right + rest.right + a * (out.right - before.right - rest.right)};
                blend = std::min(1.f, blend + std::max(smooth, 2 / float(std::max(8., this->piece))));
                old.at += old.speed;
            }
            last = out;
            head.at += head.speed;
            l[i] = out.left * level, r[i] = out.right * level;
            ++now;
        }
    }

    // One column per step, one row per action. The lowest row holds the number of cuts.
    class Grid final : public Display {
        BeatBender& owner;
        static constexpr int kNames = 104, kFoot = 34;
        std::array<int, 2 * kSteps + 3> known{};
        int down = -1, column = -1;
        bool cutting = false;
        float row() const { return float(getHeight() - kFoot) / float(actions); }
        float wide() const { return float(getWidth() - kNames) / float(kSteps); }
        void draw(const juce::MouseEvent& e) {
            const int x = int((e.position.x - float(kNames)) / wide()), y = std::clamp(int(e.position.y / row()), 0, actions - 1);
            if (e.position.x < float(kNames) || x < 0 || x >= kSteps) return;
            if (cutting) {
                if (x != column) return;
                auto& p = *editor.find("cuts" + juce::String(x + 1));
                p.setValueNotifyingHost(p.convertTo0to1(std::clamp(float(from) - float(e.getDistanceFromDragStartY()) / 14, 0.f, float(kCuts.size() - 1))));
                return;
            }
            auto& p = *editor.find("step" + juce::String(x + 1));
            if (int(p.get()) != y) p.setValueNotifyingHost(p.convertTo0to1(float(y)));
        }
        int from = 0;
    public:
        Grid(Editor& e, BeatBender& o) : Display(e), owner(o) {
            help = "Click what a step shall do. Drag the numbers below up or down for more or fewer cuts. Hold a name on the left to play it live, or use the keys from C1.";
            known.fill(-9);
        }
        void refresh() override {
            decltype(known) now{};
            for (int i = 0; i < kSteps; ++i) now[size_t(i)] = int(editor.find("step" + juce::String(i + 1))->get()), now[size_t(kSteps + i)] = int(editor.find("cuts" + juce::String(i + 1))->get());
            now[2 * kSteps] = int(editor.find("length")->get());
            now[2 * kSteps + 1] = owner.shownStep.load();
            now[2 * kSteps + 2] = owner.shownAction.load();
            if (now != known) known = now, repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const float h = row(), w = wide();
            for (int a = 0; a < actions; ++a) {
                const juce::Rectangle<float> name(4, float(a) * h + 2, float(kNames) - 10, h - 4);
                const bool live = known[2 * kSteps + 2] == a && known[2 * kSteps + 1] >= 0;
                g.setColour(juce::Colour(live ? kInk[size_t(a)] : kPanel).withAlpha(live ? 0.45f : 1.f));
                g.fillRoundedRectangle(name, 4);
                write(g, name.toNearestInt().reduced(8, 0), kActions[a], 13, juce::Colour(kText), juce::Justification::centredLeft, live);
            }
            write(g, {12, getHeight() - kFoot, kNames - 16, kFoot}, "Cuts", 13, juce::Colour(kQuiet), juce::Justification::centredLeft);
            for (int i = 0; i < kSteps; ++i) {
                const float x = float(kNames) + float(i) * w;
                const bool off = i >= known[2 * kSteps];
                if (i == known[2 * kSteps + 1]) {
                    g.setColour(juce::Colour(kText).withAlpha(0.10f));
                    g.fillRect(x, 1.f, w, float(getHeight()) - 2);
                }
                for (int a = 0; a < actions; ++a) {
                    const juce::Rectangle<float> cell(x + 2, float(a) * h + 2, w - 4, h - 4);
                    const bool on = known[size_t(i)] == a;
                    g.setColour(on ? juce::Colour(a == play ? kQuiet : kInk[size_t(a)]).withAlpha(off ? 0.25f : a == play ? 0.55f : 0.95f) : juce::Colour(kLine).withAlpha(off ? 0.2f : i / 4 % 2 ? 0.45f : 0.65f));
                    g.fillRoundedRectangle(cell, 3);
                }
                const int a = known[size_t(i)];
                const bool counts = a == repeat || a == roll || a == gate;
                write(g, {int(x), getHeight() - kFoot, int(w), kFoot}, juce::String(kCuts[size_t(std::clamp(known[size_t(kSteps + i)], 0, int(kCuts.size()) - 1))]), 14, juce::Colour(counts && !off ? kText : kLine), juce::Justification::centred, counts);
            }
        }
        void mouseDown(const juce::MouseEvent& e) override {
            if (e.position.x < float(kNames)) {
                if (e.position.y < float(getHeight() - kFoot)) editor.synth.press(kFirstKey + (down = int(e.position.y / row())), 0.8f);
                return;
            }
            cutting = e.position.y >= float(getHeight() - kFoot);
            column = std::clamp(int((e.position.x - float(kNames)) / wide()), 0, kSteps - 1);
            from = int(editor.find("cuts" + juce::String(column + 1))->get());
            editor.remember();
            for (int i = 1; i <= kSteps; ++i) editor.find((cutting ? "cuts" : "step") + juce::String(i))->beginChangeGesture();
            gesture = true;
            draw(e);
        }
        void mouseDrag(const juce::MouseEvent& e) override { if (gesture) draw(e); }
        void mouseUp(const juce::MouseEvent&) override {
            if (down >= 0) editor.synth.press(kFirstKey + down, -1);
            down = -1;
            if (gesture) for (int i = 1; i <= kSteps; ++i) editor.find((cutting ? "cuts" : "step") + juce::String(i))->endChangeGesture();
            gesture = false;
        }
        ~Grid() override { if (down >= 0) editor.synth.press(kFirstKey + down, -1); }
        bool gesture = false;
    };
    Design design() const override {
        return {1000, 616, {
            {"Pattern", {16, 64, 968, 368}, kCyan, {}},
            {"Clock", {16, 444, 168, 136}, kBlue, {"grid", "length"}, 2},
            {"Chance", {196, 444, 244, 136}, kViolet, {"chance", "wild", "seed"}, 3},
            {"Cuts", {452, 444, 340, 136}, kMint, {"fade", "rise", "open", "soft"}, 4},
            {"Output", {804, 444, 180, 136}, kAmber, {"mix", "level"}, 2},
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Grid>(e, *this), {28, 92, 944, 330}); }
    // Letters: . play, r repeat, o roll, v reverse, s stop, h half speed, b back, g gate, m mute
    static Values pattern(const char* letters, std::initializer_list<int> pieces, Values rest) {
        static const juce::String all(".rovshbgm");
        for (int i = 0; i < kSteps; ++i) {
            rest.emplace_back("step" + juce::String(i + 1), all.indexOfChar(juce::juce_wchar(letters[i])));
            rest.emplace_back("cuts" + juce::String(i + 1), pieces.begin()[size_t(i) % pieces.size()]);
        }
        return rest;
    }
    std::vector<Preset> presets() const override {
        return {
            {"Fills/End of the Bar", {}},
            {"Fills/Roll Up", pattern("............r.oo", {1, 1, 3, 3}, {{"rise", 1}, {"fade", 0}})},
            {"Fills/Tape Stop", pattern(".......s.......s", {3}, {{"grid", 4}, {"length", 8}, {"soft", 0.4f}})},
            {"Groove/Broken Beat", pattern("..r..b..v..r.b.g", {1, 2, 3, 2}, {{"fade", 0.1f}})},
            {"Groove/Half and Half", pattern("....hhhh....vvrr", {1}, {})},
            {"Groove/Triplet Talk", pattern("..r...g...r..og.", {2, 4}, {{"open", 0.4f}, {"fade", 0.2f}})},
            {"Gate/Pulse", pattern("gggggggggggggggg", {1}, {{"grid", 2}, {"open", 0.5f}, {"soft", 0.35f}})},
            {"Gate/Trance Steps", pattern("g.gmg.mgg.gmgmg.", {0, 1, 0, 1}, {{"open", 0.6f}, {"soft", 0.3f}})},
            {"Chance/Now and Then", pattern("...r..v...b..r.o", {1, 3, 2, 3}, {{"chance", 0.45f}})},
            {"Chance/Out of Control", pattern("................", {1}, {{"wild", 0.55f}, {"rise", 0.5f}, {"seed", 23}})},
            {"Melody/Falling Echoes", pattern("...r...r...r...o", {3, 3, 3, 3}, {{"grid", 2}, {"rise", -2}, {"fade", 0.35f}, {"soft", 0.3f}})},
            {"Live/Keys Only", pattern("................", {3}, {{"grid", 2}})},
        };
    }
public:
    BeatBender() : Effect(JucePlugin_Name, {.effect = true}) {
        static constexpr int start_[] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, repeat, repeat, reverse, roll};
        for (int i = 0; i < kSteps; ++i) {
            steps[size_t(i)] = &knob("step" + juce::String(i + 1), "Step " + juce::String(i + 1), 0, actions - 1, float(start_[i]), {.help = "What happens in this step.", .choices = kActions});
            cuts[size_t(i)] = &knob("cuts" + juce::String(i + 1), "Cuts " + juce::String(i + 1), 0, float(kCuts.size() - 1), i > 11 ? 3.f : 1.f, {.help = "Into how many pieces this step is cut.", .choices = {"1", "2", "3", "4", "6", "8", "16"}});
        }
        namePreset("End of the Bar");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::BeatBender(); }

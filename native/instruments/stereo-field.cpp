// Everything about left and right: width per region, a middle for the bass, rotation, offsets and a picture of it all.
#include "mixing.h"

namespace tapemouth {
namespace {
enum Source { stereo, swapped, onlyLeft, onlyRight, fromMiddleSides, toMiddleSides };

class StereoField final : public Effect {
    const float& source = knob("source", "Input", 0, 5, stereo, {.help = "Which channels come in. M/S recordings become stereo, Stereo to M/S prepares middle and sides for other plug-ins.",
                                                           .choices = {"Stereo", "Swapped", "Left", "Right", "M/S to Stereo", "Stereo to M/S"}});
    const float& flipLeft = knob("flipLeft", "Flip Left", 0, 1, 0, {.help = "Turns the left channel upside down.", .choices = kOffOn});
    const float& flipRight = knob("flipRight", "Flip Right", 0, 1, 0, {.help = "Turns the right channel upside down. Helps when two microphones cancel each other.", .choices = kOffOn});
    const float& width = knob("width", "Width", 0, 2, 1, {.help = "0 % is mono, 100 % as recorded, 200 % twice as wide."});
    const float& lows = knob("lows", "Low Width", 0, 2, 1, {.label = "Low", .help = "Width below the first edge. Drag the point in the picture."});
    const float& mids = knob("mids", "Middle Width", 0, 2, 1, {.label = "Middle", .help = "Width between the edges. Drag the point in the picture."});
    const float& highs = knob("highs", "High Width", 0, 2, 1, {.label = "High", .help = "Width above the second edge. Drag the point in the picture."});
    const float& first = knob("first", "First Edge", 60, 2000, 250, {.step = 0.1f, .skew = 0.35f, .label = "Low to", .unit = "Hz", .help = "Where the low region ends."});
    const float& second = knob("second", "Second Edge", 1000, 16000, 4000, {.step = 0.1f, .skew = 0.35f, .label = "High from", .unit = "Hz", .help = "Where the high region begins."});
    const float& mono = knob("mono", "Mono Below", 20, 500, 20, {.step = 0.1f, .skew = 0.4f, .label = "Mono below", .unit = "Hz", .help = "Puts the bass into the middle. 20 Hz is off."});
    const float& spread = knob("spread", "Spread", 0, 1, 0, {.help = "Gives a mono sound width. Played in mono again, it is the old sound."});
    const float& rotate = knob("rotate", "Rotate", -45, 45, 0, {.step = 0.1f, .unit = "deg", .help = "Turns the whole picture to one side without losing the other."});
    const float& balance = knob("balance", "Balance", -1, 1, 0, {.help = "Turns down the opposite side."});
    const float& offset = knob("offset", "Offset", -30, 30, 0, {.step = 0.01f, .unit = "ms", .help = "Delays one channel, the right one above zero. Aligns microphones or shifts a sound without a change of level.",
                                                          .text = [](float v) { return juce::String(v, 2) + " ms"; }});
    // Gentle halves of the sides that add up to the input.
    struct Low {
        float s = 0;
        float tick(float a, float x) { return s += a * (x - s); }
    } split[2], bass[2];
    std::array<float, 6> chain{};           // decorrelation
    std::vector<float> wait[6];
    int waitAt[6]{};
    std::vector<Stereo> line;
    size_t at = 0;
    struct Now { float wide[3], deep, a, b, m, cosine, sine, left, right, spread, late[2]; } now{}, then{};
    static constexpr int kDots = 1024;
    std::array<std::atomic<float>, kDots> x{}, y{};
    std::atomic<int> dot{0};
    std::atomic<float> related{1}, tilted{0};
    int skip = 0;
    float both = 0, leftPower = 0, rightPower = 0;

    void prepare() override {
        line.assign(size_t(juce::nextPowerOfTwo(int(0.031f * rate) + 8)), {});
        constexpr std::array<float, 6> ms{1.13f, 2.27f, 3.71f, 5.03f, 7.9f, 11.3f};
        for (size_t i = 0; i < 6; ++i) wait[i].assign(size_t(ms[i] * 0.001f * rate) + 1, 0);
    }
    void silence() override {
        std::fill(line.begin(), line.end(), Stereo{});
        for (auto& w : wait) std::fill(w.begin(), w.end(), 0.f);
        for (auto& i : waitAt) i = 0;
        for (auto* s : {&split[0], &split[1], &bass[0], &bass[1]}) *s = {};
        for (auto& v : x) v.store(0);
        for (auto& v : y) v.store(0);
        at = 0, skip = 0, both = leftPower = rightPower = 0;
        related.store(1), tilted.store(0);
        control();
        then = now;
    }
    void control() override {
        then = now;
        const auto pole = [&](float hz) { return 1 - std::exp(-tau * std::min(hz, 0.45f * rate) / rate); };
        now.wide[0] = width * lows, now.wide[1] = width * mids, now.wide[2] = width * highs;
        now.a = pole(first), now.b = pole(std::max(float(second), 1.5f * first));
        now.deep = std::clamp((mono - 20) / 10, 0.f, 1.f), now.m = pole(mono);
        const float angle = rotate * tau / 360;
        now.cosine = std::cos(angle), now.sine = std::sin(angle);
        now.left = std::min(1.f, 1 - balance), now.right = std::min(1.f, 1 + balance);
        now.spread = spread;
        now.late[0] = std::max(0.f, -offset) * 0.001f * rate, now.late[1] = std::max(0.f, offset) * 0.001f * rate;
    }
    float read(float late, bool right) const {
        const auto mask = line.size() - 1;
        const auto whole_ = size_t(late);
        const float t = late - float(whole_);
        const auto one = [&](size_t back) { const auto& s = line[(at - back) & mask]; return right ? s.right : s.left; };
        return t == 0 ? one(whole_) : one(whole_) + t * (one(whole_ + 1) - one(whole_));
    }
    void render(float* l, float* r, int n) override {
        const int from = int(source);
        const float signLeft = flipLeft > 0.5f ? -1.f : 1.f, signRight = flipRight > 0.5f ? -1.f : 1.f, slow = 1 - std::exp(-1 / (0.15f * rate));
        const int every = std::max(1, int(rate / 24000));
        for (int i = 0; i < n; ++i) {
            const float t = float(i + 1) / float(n);
            const auto mixed = [t](float a, float b) { return a + t * (b - a); };
            float a = l[i] * signLeft, b = r[i] * signRight;
            if (from == swapped) std::swap(a, b);
            else if (from == onlyLeft) b = a;
            else if (from == onlyRight) a = b;
            else if (from == fromMiddleSides) { const float m = a, s = b; a = m + s, b = m - s; }
            line[at] = {a, b};
            a = read(mixed(then.late[0], now.late[0]), false), b = read(mixed(then.late[1], now.late[1]), true);
            at = (at + 1) & (line.size() - 1);
            float m = 0.5f * (a + b), s = 0.5f * (a - b);
            // Width of the three regions. Everything at 100 % gives back the sides exactly.
            const float below = split[0].tick(now.a, s), above = s - split[1].tick(now.b, s), between = s - below - above;
            s = mixed(then.wide[0], now.wide[0]) * below + mixed(then.wide[1], now.wide[1]) * between + mixed(then.wide[2], now.wide[2]) * above;
            const float more = mixed(then.spread, now.spread);
            float v = m;  // the same sound with its phases mixed up is heard beside the middle
            for (size_t k = 0; k < 6; ++k) {
                auto& w = wait[k];
                auto& p = waitAt[k];
                const float g = k % 2 ? -0.62f : 0.62f, out = w[size_t(p)] - g * v;
                w[size_t(p)] = v + g * out;
                p = p + 1 < int(w.size()) ? p + 1 : 0;
                v = out;
            }
            s += 0.85f * more * v;
            const float once = bass[0].tick(now.m, s), twice = bass[1].tick(now.m, once);
            s -= mixed(then.deep, now.deep) * (2 * once - twice);
            a = m + s, b = m - s;
            const float c = mixed(then.cosine, now.cosine), d = mixed(then.sine, now.sine), left = a * c - b * d, right = a * d + b * c;
            a = left * mixed(then.left, now.left), b = right * mixed(then.right, now.right);
            both += slow * (a * b - both), leftPower += slow * (a * a - leftPower), rightPower += slow * (b * b - rightPower);
            if (++skip >= every) {
                skip = 0;
                const int k = dot.load(std::memory_order_relaxed);
                x[size_t(k)].store(a, std::memory_order_relaxed), y[size_t(k)].store(b, std::memory_order_relaxed);
                dot.store((k + 1) % kDots, std::memory_order_release);
            }
            if (from == toMiddleSides) l[i] = 0.5f * (a + b), r[i] = 0.5f * (a - b);
            else l[i] = a, r[i] = b;
        }
        then = now;
        const float power = leftPower * rightPower;
        related.store(power > 1.e-14f ? both / std::sqrt(power) : 1.f, std::memory_order_relaxed);
        tilted.store(leftPower + rightPower > 1.e-9f ? (rightPower - leftPower) / (leftPower + rightPower) : 0.f, std::memory_order_relaxed);
    }

    // The sound as a cloud: upright is the middle, lying flat are the sides.
    class Cloud_ final : public Display {
        StereoField& owner;
        float related = 1, tilted = 0;
        std::array<float, 90> reach{};  // how far the sound went in every direction
    public:
        Cloud_(Editor& e, StereoField& o) : Display(e), owner(o) { help = "The stereo picture. Upright is mono, wide is stereo, flat is out of phase. The bar below warns when mono playback would lose something."; }
        void refresh() override {
            related += 0.25f * (owner.related.load() - related), tilted += 0.2f * (owner.tilted.load() - tilted);
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const float w = float(getWidth()), h = float(getHeight()) - 46, cx = w / 2, base = h - 4, radius = std::min(w / 2 - 22, h - 26);
            g.setColour(juce::Colour(kLine));
            for (const float part : {0.5f, 1.f}) { juce::Path p; p.addCentredArc(cx, base, part * radius, part * radius, 0, -tau / 4, tau / 4, true); g.strokePath(p, juce::PathStrokeType(1)); }
            for (const float a : {-tau / 4, -tau / 8, 0.f, tau / 8, tau / 4}) g.drawLine(cx, base, cx + radius * std::sin(a), base - radius * std::cos(a), 1);
            write(g, {int(cx) - 30, 3, 60, 16}, "Middle", 12, juce::Colour(kQuiet));
            write(g, {int(cx - radius * 0.72f) - 34, int(base - radius * 0.76f) - 14, 34, 16}, "L", 13, juce::Colour(kQuiet), juce::Justification::centredRight);
            write(g, {int(cx + radius * 0.72f), int(base - radius * 0.76f) - 14, 34, 16}, "R", 13, juce::Colour(kQuiet), juce::Justification::centredLeft);
            float most = 1.e-4f;
            for (int i = 0; i < kDots; ++i) most = std::max({most, std::abs(owner.x[size_t(i)].load(std::memory_order_relaxed)), std::abs(owner.y[size_t(i)].load(std::memory_order_relaxed))});
            const float scale = radius * std::min(0.95f, 0.35f + 0.6f * std::sqrt(most)) / (1.42f * most);
            for (auto& v : reach) v *= 0.86f;
            for (int i = 0; i < kDots; ++i) {
                const float l = owner.x[size_t(i)].load(std::memory_order_relaxed), r = owner.y[size_t(i)].load(std::memory_order_relaxed);
                float across = r - l, up = l + r;
                if (up < 0) up = -up, across = -across;
                const float length = std::hypot(across, up) * scale;
                auto& far_ = reach[size_t(std::clamp(int((std::atan2(across, up) / (tau / 2) + 0.5f) * float(reach.size())), 0, int(reach.size()) - 1))];
                far_ = std::max(far_, length);
                if (i % 2) continue;
                g.setColour(juce::Colour(kCyan).withAlpha(0.5f));
                g.fillEllipse(cx + across * scale - 1, base - up * scale - 1, 2, 2);
            }
            juce::Path cloud;
            cloud.startNewSubPath(cx, base);
            for (size_t i = 0; i < reach.size(); ++i) {
                const float a = ((float(i) + 0.5f) / float(reach.size()) - 0.5f) * tau / 2, d = (reach[i ? i - 1 : 0] + reach[i] + reach[std::min(i + 1, reach.size() - 1)]) / 3;
                cloud.lineTo(cx + d * std::sin(a), base - d * std::cos(a));
            }
            cloud.closeSubPath();
            g.setColour(juce::Colour(kCyan).withAlpha(0.22f)), g.fillPath(cloud);
            g.setColour(juce::Colour(kCyan)), g.strokePath(cloud, juce::PathStrokeType(1.4f));
            const juce::Rectangle<float> bar(22, float(getHeight()) - 32, w - 44, 7);
            g.setColour(juce::Colour(kLine)), g.fillRoundedRectangle(bar, 3);
            const float zero = bar.getCentreX(), to = zero + related * bar.getWidth() / 2;
            g.setColour(juce::Colour(related < 0 ? 0xffff9d8a : related < 0.25f ? kAmber : kMint));
            g.fillRoundedRectangle(std::min(zero, to), bar.getY(), std::max(3.f, std::abs(to - zero)), 7, 3);
            write(g, {20, getHeight() - 21, 130, 16}, "Cancels in mono", 11, juce::Colour(kQuiet), juce::Justification::centredLeft);
            write(g, {getWidth() - 150, getHeight() - 21, 130, 16}, "Safe in mono", 11, juce::Colour(kQuiet), juce::Justification::centredRight);
        }
    };
    // Width over frequency.
    class Regions final : public Pane {
        float centre(int i) const {
            const float a = across(value("first")), b = across(value("second")), w = float(getWidth());
            return i == 0 ? a / 2 : i == 1 ? (a + b) / 2 : (b + w) / 2;
        }
        juce::String held_;
    public:
        explicit Regions(Editor& e) : Pane(e) {
            help = "Drag a region up to make it wider, down to bring it to the middle. The edges can be dragged too. The hatched part is always mono.";
            handles.push_back({.x = "first", .y = {}, .colour = kText, .name = {}, .wheel = {}, .toggle = {}});
            handles.push_back({.x = "second", .y = {}, .colour = kText, .name = {}, .wheel = {}, .toggle = {}});
        }
        void refresh() override { repaint(); }
        void paint(juce::Graphics& g) override {
            grid(g);
            const float w = float(getWidth()), h = float(getHeight()), a = across(value("first")), b = across(value("second"));
            const std::array<float, 4> e{0, a, b, w};
            const std::array<const char*, 3> ids{"lows", "mids", "highs"};
            constexpr std::array<uint32_t, 3> ink{kAmber, kMint, kViolet};
            const float one = slide(1, 2, 0, h);
            g.setColour(juce::Colour(kQuiet).withAlpha(0.6f));
            g.drawHorizontalLine(juce::roundToInt(one), 2, w - 2);
            for (size_t i = 0; i < 3; ++i) {
                const float v = std::min(4.f, value(ids[i]) * value("width")), y = std::max(8.f, slide(v, 2, 0, h));
                g.setColour(juce::Colour(ink[i]).withAlpha(0.2f));
                g.fillRect(e[i] + 2, y, std::max(0.f, e[i + 1] - e[i] - 4), h - y - 2);
                g.setColour(juce::Colour(ink[i]));
                g.fillRect(e[i] + 2, y - 1, std::max(0.f, e[i + 1] - e[i] - 4), 2.5f);
                write(g, {int(centre(int(i))) - 32, int(y) + (y > h - 40 ? -20 : 5), 64, 16}, juce::String(juce::roundToInt(100 * v)) + " %", 13, juce::Colour(kText), juce::Justification::centred, true);
            }
            if (value("mono") > 20.5f) {
                const float to = across(value("mono"));
                g.setColour(juce::Colour(kBack).withAlpha(0.75f));
                g.fillRect(1.f, 1.f, to, h - 2);
                g.setColour(juce::Colour(kQuiet).withAlpha(0.5f));
                const juce::Graphics::ScopedSaveState state(g);
                g.reduceClipRegion({1, 1, juce::roundToInt(to), getHeight() - 2});
                for (float x_ = -h; x_ < to; x_ += 11) g.drawLine(x_, h, x_ + h, 0, 1);
            }
            points(g);
        }
        void mouseDown(const juce::MouseEvent& e) override {
            Pane::mouseDown(e);
            held_.clear();
            if (held >= 0) return;
            held_ = e.position.x < across(value("first")) ? "lows" : e.position.x < across(value("second")) ? "mids" : "highs";
            editor.remember();
            editor.find(held_)->beginChangeGesture();
            start = value(held_);
        }
        void mouseDrag(const juce::MouseEvent& e) override {
            if (held_.isEmpty()) { Pane::mouseDrag(e); return; }
            set(held_, start - 2 * float(e.getDistanceFromDragStartY()) / (float(getHeight()) - 20) / std::max(0.25f, value("width")));
        }
        void mouseUp(const juce::MouseEvent& e) override {
            Pane::mouseUp(e);
            if (held_.isNotEmpty()) editor.find(held_)->endChangeGesture();
            held_.clear();
        }
        void mouseDoubleClick(const juce::MouseEvent& e) override {
            if (nearest(e.position) >= 0) { Pane::mouseDoubleClick(e); return; }
            editor.edit(*editor.find(e.position.x < across(value("first")) ? "lows" : e.position.x < across(value("second")) ? "mids" : "highs"), 1);
        }
        float start = 1;
    };
    Design design() const override {
        return {1000, 672, {
            {"Stereo picture", {16, 64, 478, 316}, kCyan, {}},
            {"Width over frequency", {506, 64, 478, 316}, kMint, {}},
            {"Input", {16, 392, 318, 116}, kBlue, {"source", "flipLeft", "flipRight"}, 3},
            {"Width", {346, 392, 638, 116}, kMint, {"width", "lows", "mids", "highs", "first", "second", "mono"}, 7},
            {"Position", {16, 520, 478, 118}, kCyan, {"spread", "rotate", "balance", "offset"}, 4},
            {"Output", {506, 520, 478, 118}, kAmber, {"mix", "level"}, 4},
        }, {}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<Cloud_>(e, *this), {28, 90, 454, 280});
        e.show(std::make_unique<Regions>(e), {518, 90, 454, 280});
    }
    std::vector<Preset> presets() const override {
        return {
            {"Mix/As It Is", {}},
            {"Mix/Bass in the Middle", {{"mono", 120}}},
            {"Mix/Wider Top", {{"mono", 100}, {"highs", 1.5f}, {"second", 3500}}},
            {"Master/Careful Width", {{"mono", 90}, {"lows", 0.8f}, {"mids", 1.1f}, {"highs", 1.3f}}},
            {"Instruments/Mono to Stereo", {{"spread", 0.55f}, {"mono", 150}}},
            {"Instruments/Tamed Synth", {{"width", 0.6f}, {"mono", 180}}},
            {"Instruments/Piano Turned", {{"rotate", -14}, {"width", 0.85f}}},
            {"Drums/Overheads", {{"mono", 200}, {"mids", 1.1f}, {"highs", 1.35f}, {"second", 5000}}},
            {"Vintage/Early Stereo", {{"width", 0.45f}, {"balance", -0.15f}, {"highs", 0.7f}}},
            {"Vintage/Small Radio", {{"width", 0}}},
            {"Modern/Wide Pad", {{"width", 1.25f}, {"spread", 0.3f}, {"mono", 160}, {"highs", 1.2f}}},
            {"Modern/Club Safe", {{"mono", 180}, {"lows", 0.7f}, {"highs", 1.4f}}},
            {"Modern/Swaying", routed({{"mono", 120}, {"curve1Length", 6}}, {{Motion::curve1, "rotate", 0.3}})},
            {"Tools/Decode M and S", {{"source", fromMiddleSides}}},
        };
    }
public:
    StereoField() : Effect(JucePlugin_Name, {.effect = true, .midi = false}) {
        namePreset("As It Is");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::StereoField(); }

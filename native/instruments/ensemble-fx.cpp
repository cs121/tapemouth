// Makes one sound many: free voices, the swirl of old string machines, the vibrato of organs and a fine width.
#include "mixing.h"

namespace tapemouth {
namespace {
constexpr int kVoices = 8;
enum Mode { voices_, strings, vibrato, micro };

class Ensemble final : public Effect {
    const float& mode = knob("mode", "Mode", 0, 3, voices_, {.help = "Voices adds players that stray freely. Strings swirls like an old string machine. Vibrato is the scanner of an organ: Mix at 50 % is its chorus. Micro is a fine, still width.",
                                                             .choices = {"Voices", "Strings", "Vibrato", "Micro"}});
    const float& voices = knob("voices", "Voices", 2, kVoices, 4, {.step = 1, .help = "How many players join in with the mode Voices.", .smooth = false});
    const float& depth = knob("depth", "Depth", 0, 1, 0.4f, {.help = "How far the pitch strays."});
    const float& speed = knob("rate", "Rate", 0.05f, 10, 0.6f, {.step = 0.001f, .skew = 0.4f, .unit = "Hz", .help = "How fast it moves. Organs turn at about 7 Hz."});
    const float& drift = knob("drift", "Drift", 0, 1, 0.3f, {.help = "0 % moves like a machine, 100 % like people."});
    const float& late = knob("delay", "Delay", 1, 50, 12, {.step = 0.1f, .skew = 0.5f, .unit = "ms", .help = "How far the voices lie behind the sound. Short is a chorus, long are doubled recordings."});
    const float& width = knob("width", "Width", 0, 1, 0.8f, {.help = "How far the voices stand apart."});
    const float& bass = knob("bass", "Bass Stays", 20, 1000, 120, {.step = 0.1f, .skew = 0.4f, .unit = "Hz", .help = "What lies below is left out of the voices, so that the low end stays firm. 20 Hz is off."});
    const float& tone = knob("tone", "Tone", 1000, 20000, 9000, {.step = 1, .skew = 0.4f, .unit = "Hz", .help = "How bright the voices are."});
    std::vector<Stereo> line;
    size_t at = 0;
    struct Voice { float phase = 0, wander = 0, aim = 0, turn = 0, place = 0; int due = 0; } players[kVoices];
    float deep[2][2]{}, dark[2][2]{}, slow = 0, quick = 0;
    Random dice{4711};
    std::array<std::atomic<float>, kVoices> shownPitch{}, shownPan{};

    void prepare() override { line.assign(size_t(juce::nextPowerOfTwo(int(0.16f * rate) + 64)), {}); }
    void silence() override {
        std::fill(line.begin(), line.end(), Stereo{});
        at = 0, slow = quick = 0;
        for (auto& row : deep) row[0] = row[1] = 0;
        for (auto& row : dark) row[0] = row[1] = 0;
        dice = {4711};
        for (int i = 0; i < kVoices; ++i) players[i] = {.phase = std::fmod(0.618034f * float(i), 1.f), .turn = 0.37f * float(i) - std::floor(0.37f * float(i))};
        for (auto& p : shownPitch) p.store(0);
    }
    static float side(int i, int n) {  // alternating, the first ones widest
        const float x = 1 - float(i / 2) / float(std::max(1, (n + 1) / 2));
        return i % 2 ? x : -x;
    }
    Stereo read(float back) const {
        const size_t mask = line.size() - 1;
        const auto whole_ = size_t(back);
        const float t = back - float(whole_);
        const auto &o = line[(at - whole_ + 1) & mask], &p = line[(at - whole_) & mask], &q = line[(at - whole_ - 1) & mask], &r = line[(at - whole_ - 2) & mask];
        const auto cubic = [t](float x, float y, float z, float w) {
            const float slope = 0.5f * (z - x), curve = x - 2.5f * y + 2 * z - 0.5f * w, cube = 0.5f * (w - x) + 1.5f * (y - z);
            return ((cube * t + curve) * t + slope) * t + y;
        };
        return {cubic(o.left, p.left, q.left, r.left), cubic(o.right, p.right, q.right, r.right)};
    }
    static void place(Stereo& sum, Stereo x, float gain, float pan) {
        gain /= std::sqrt(1 + pan * pan);  // as loud at the side as in the middle
        const float right = std::max(0.f, pan), left = std::max(0.f, -pan);
        sum.left += gain * ((1 - right) * x.left + left * x.right), sum.right += gain * ((1 - left) * x.right + right * x.left);
    }
    void render(float* l, float* r, int n) override {
        const int kind = int(mode), count = int(voices);
        const auto pole = [&](float hz) { return 1 - std::exp(-tau * std::min(hz, 0.45f * rate) / rate); };
        const float low = pole(bass), top = pole(tone), step = speed / rate;
        const bool cut = bass > 20.5f;
        // A swing of this many samples moves the pitch by the wanted part at this speed.
        const float cents = 45 * depth * depth, swing = std::min(0.45f * late * 0.001f * rate, (std::exp2(cents / 1200) - 1) / (tau * std::max(step, 1.e-7f)));
        std::array<float, kVoices> stray{};
        for (int i = 0; i < n; ++i) {
            float x[2]{l[i], r[i]};
            if (cut) for (int c = 0; c < 2; ++c) for (auto& s : deep[c]) s += low * (x[c] - s), x[c] -= s;
            at = (at + 1) & (line.size() - 1);
            line[at] = {x[0], x[1]};
            Stereo wet;
            const float base = late * 0.001f * rate + 2;
            if (kind == voices_) {
                const float g = 1.1f / std::sqrt(float(count));
                for (int v = 0; v < count; ++v) {
                    auto& p = players[v];
                    if (--p.due <= 0) p.due = int(rate * (0.12f + 0.25f * dice.unit()) / std::max(0.3f, std::sqrt(speed))), p.aim = dice.bipolar();
                    p.wander += (p.aim - p.wander) * std::min(0.5f, 9 * std::max(0.2f, float(speed)) / rate);
                    p.phase += step * (1 + 0.23f * float(v) / kVoices), p.phase -= float(int(p.phase));
                    const float move = (1 - drift) * std::sin(tau * p.phase) + 1.6f * drift * p.wander;
                    if (i + 1 == n) stray[size_t(v)] = (1 - drift) * std::cos(tau * p.phase) + 2 * drift * (p.aim - p.wander);
                    place(wet, read(std::max(2.f, base * (1 + 0.13f * float(v)) + swing * move)), g, width * side(v, count));
                }
            } else if (kind == strings) {
                // Three lines, a third of a turn apart, moved by a slow and a quick swing at once.
                slow += step, slow -= float(int(slow)), quick += step * 9.7f * (1 + 0.15f * drift * players[0].wander), quick -= float(int(quick));
                players[0].wander += 1.e-4f * (players[0].aim - players[0].wander);
                if (--players[0].due <= 0) players[0].due = int(0.3f * rate), players[0].aim = dice.bipolar();
                const float wide = 0.0052f * depth * rate, fine = 0.00055f * depth * rate, middle = std::max(base * 0.5f, wide + fine + 3);
                for (int v = 0; v < 3; ++v) {
                    const float a = tau * (slow + float(v) / 3), b = tau * (quick + float(v) / 3);
                    if (i + 1 == n) stray[size_t(v)] = 0.7f * std::cos(a) + 0.5f * std::cos(b);
                    place(wet, read(middle + wide * std::sin(a) + fine * std::sin(b)), 0.64f, width * float(v - 1));
                }
            } else if (kind == vibrato) {
                // The scanner runs along a short line and back. The line swallows a little of the top.
                slow += step * (1 + 0.04f * drift * std::sin(tau * quick)), slow -= float(int(slow)), quick += 0.31f / rate, quick -= float(int(quick));
                const float ramp = 0.5f - 0.5f * std::cos(tau * slow), other = 0.5f - 0.5f * std::cos(tau * (slow + 0.12f * width));
                const float reach = 0.0011f * rate * (0.15f + 0.85f * depth);
                const auto a = read(2 + reach * ramp), b = read(2 + reach * other);
                stray[0] = std::sin(tau * slow), stray[1] = std::sin(tau * (slow + 0.12f * width));
                wet = {a.left, b.right};
            } else {
                // Two still copies, one a little too high and one a little too low.
                const float shift = std::exp2((2 + 22 * depth) / 1200) - 1, grain = 0.05f * rate;
                slow += shift / grain, slow -= float(int(slow));
                for (int v = 0; v < 2; ++v) for (int g = 0; g < 2; ++g) {
                    float t = slow + 0.5f * float(g);
                    t -= float(int(t));
                    const float w = 0.5f - 0.5f * std::cos(tau * t);
                    place(wet, read(base * (v ? 1.35f : 0.8f) + (v ? t : 1 - t) * grain * 0.4f + 2), 1.05f * w, width * (v ? 1.f : -1.f));
                }
                stray[0] = 1, stray[1] = -1;
            }
            float y[2]{wet.left, wet.right};
            for (int c = 0; c < 2; ++c) {
                for (auto& s : dark[c]) y[c] = s += top * (y[c] - s);
                if (cut) y[c] += (c ? r[i] : l[i]) - x[c];  // the bass goes past the voices
            }
            l[i] = y[0], r[i] = y[1];
        }
        const int shown = kind == voices_ ? count : kind == strings ? 3 : 2;
        for (int v = 0; v < kVoices; ++v) {
            shownPitch[size_t(v)].store(v < shown ? stray[size_t(v)] * (kind == voices_ || kind == strings ? 0.3f + 0.7f * depth : depth) : 0.f, std::memory_order_relaxed);
            shownPan[size_t(v)].store(v >= shown ? 9.f : kind == voices_ ? width * side(v, count) : kind == strings ? width * float(v - 1) : width * (v ? 1.f : -1.f), std::memory_order_relaxed);
        }
    }

    // Every voice as a dot: where it stands and whether it is too high or too low at the moment.
    class Stage final : public Display {
        Ensemble& owner;
        struct Dot { float x = 0, y = 0; bool on = false; std::array<float, 40> trail{}; } dots[kVoices];
        int head = 0;
        bool dragging = false;
        float startWidth = 0, startDepth = 0;
    public:
        Stage(Editor& e, Ensemble& o) : Display(e), owner(o) { help = "Every dot is a voice: sideways its place, up and down its pitch. Drag sideways for the width, up and down for the depth."; }
        void refresh() override {
            head = (head + 1) % 40;
            for (size_t i = 0; i < kVoices; ++i) {
                auto& d = dots[i];
                const float pan = owner.shownPan[i].load();
                d.on = pan < 2;
                if (!d.on) continue;
                d.x += 0.3f * (pan - d.x), d.y += 0.5f * (std::clamp(owner.shownPitch[i].load(), -1.2f, 1.2f) - d.y);
                d.trail[size_t(head)] = d.y;
            }
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const float w = float(getWidth()), h = float(getHeight()), cx = w / 2, cy = h / 2;
            g.setColour(juce::Colour(kLine));
            g.drawHorizontalLine(int(cy), 10, w - 10);
            g.drawVerticalLine(int(cx), 10, h - 10);
            write(g, {12, int(cy) - 20, 60, 16}, "Left", 12, juce::Colour(kQuiet), juce::Justification::centredLeft);
            write(g, {getWidth() - 72, int(cy) - 20, 60, 16}, "Right", 12, juce::Colour(kQuiet), juce::Justification::centredRight);
            write(g, {int(cx) + 8, 8, 80, 16}, "Higher", 12, juce::Colour(kQuiet), juce::Justification::centredLeft);
            write(g, {int(cx) + 8, getHeight() - 24, 80, 16}, "Lower", 12, juce::Colour(kQuiet), juce::Justification::centredLeft);
            constexpr std::array<uint32_t, 4> inks{kCyan, kMint, kViolet, kBlue};
            const auto level = [&](float y) { return cy - y * (h / 2 - 26); };
            for (size_t i = 0; i < kVoices; ++i) {
                const auto& d = dots[i];
                if (!d.on) continue;
                const float x = cx + d.x * (w / 2 - 110), away = d.x < 0 ? -1.f : 1.f;
                const auto ink = juce::Colour(inks[i % inks.size()]);
                juce::Path p;
                p.startNewSubPath(x, level(d.y));
                for (int k = 1; k < 40; ++k) p.lineTo(x + away * float(k) * 2.2f, level(d.trail[size_t((head - k + 40) % 40)]));
                g.setColour(ink.withAlpha(0.35f)), g.strokePath(p, juce::PathStrokeType(1.6f));
                g.setColour(ink), g.fillEllipse(x - 8, level(d.y) - 8, 16, 16);
            }
            const float dry = 1 - editor.find("mix")->get();
            g.setColour(juce::Colour(kAmber).withAlpha(0.2f + 0.8f * std::min(1.f, 1.6f * dry)));
            g.fillEllipse(cx - 9, cy - 9, 18, 18);
        }
        void mouseDown(const juce::MouseEvent&) override {
            editor.remember();
            startWidth = editor.find("width")->get(), startDepth = editor.find("depth")->get();
            for (const auto* id : {"width", "depth"}) editor.find(id)->beginChangeGesture();
            dragging = true;
        }
        void mouseDrag(const juce::MouseEvent& e) override {
            if (!dragging) return;
            const float away = e.getMouseDownX() < getWidth() / 2 ? -1.f : 1.f;
            const auto put = [&](const char* id, float v) { auto& p = *editor.find(id); p.setValueNotifyingHost(p.convertTo0to1(std::clamp(v, 0.f, 1.f))); };
            put("width", startWidth + away * float(e.getDistanceFromDragStartX()) / 350), put("depth", startDepth - float(e.getDistanceFromDragStartY()) / 180);
        }
        void mouseUp(const juce::MouseEvent&) override {
            if (dragging) for (const auto* id : {"width", "depth"}) editor.find(id)->endChangeGesture();
            dragging = false;
        }
    };
    Design design() const override {
        return {1000, 560, {
            {"Voices", {16, 64, 968, 316}, kCyan, {}},
            {"Movement", {16, 392, 474, 132}, kCyan, {"mode", "voices", "depth", "rate", "drift"}, 5},
            {"Place", {502, 392, 336, 132}, kMint, {"delay", "width", "bass", "tone"}, 4},
            {"Output", {850, 392, 134, 132}, kAmber, {"mix", "level"}, 2},
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Stage>(e, *this), {28, 90, 944, 280}); }
    std::vector<Preset> presets() const override {
        return {
            {"Voices/Small Group", {}},
            {"Voices/Doubled Singer", {{"voices", 2}, {"depth", 0.35f}, {"drift", 1}, {"delay", 28}, {"width", 1}, {"mix", 0.35f}, {"bass", 200}}},
            {"Voices/Full Choir", {{"voices", 8}, {"depth", 0.55f}, {"drift", 0.9f}, {"delay", 22}, {"width", 1}, {"rate", 0.9f}, {"mix", 0.65f}}},
            {"Voices/Guitar Wall", {{"voices", 4}, {"depth", 0.25f}, {"drift", 1}, {"delay", 18}, {"width", 1}, {"mix", 0.5f}}},
            {"Vintage/String Machine", {{"mode", strings}, {"depth", 0.55f}, {"rate", 0.62f}, {"width", 0.9f}, {"mix", 1}, {"tone", 7000}, {"bass", 20}}},
            {"Vintage/Warm Strings", {{"mode", strings}, {"depth", 0.35f}, {"rate", 0.45f}, {"width", 0.7f}, {"mix", 0.7f}, {"tone", 5000}}},
            {"Vintage/Organ Chorus", {{"mode", vibrato}, {"depth", 1}, {"rate", 6.9f}, {"mix", 0.5f}, {"width", 0}, {"drift", 0.1f}, {"tone", 7500}, {"bass", 20}}},
            {"Vintage/Organ Vibrato", {{"mode", vibrato}, {"depth", 0.6f}, {"rate", 6.9f}, {"mix", 1}, {"width", 0}, {"drift", 0.1f}, {"tone", 8000}, {"bass", 20}}},
            {"Modern/Fine Width", {{"mode", micro}, {"depth", 0.25f}, {"delay", 12}, {"width", 1}, {"mix", 0.35f}, {"tone", 16000}, {"bass", 180}}},
            {"Modern/Wide Lead", {{"mode", micro}, {"depth", 0.5f}, {"delay", 20}, {"width", 1}, {"mix", 0.5f}, {"tone", 14000}, {"bass", 200}}},
            {"Modern/Glass Pad", {{"voices", 6}, {"depth", 0.3f}, {"drift", 0.4f}, {"rate", 0.25f}, {"delay", 35}, {"width", 1}, {"mix", 0.6f}, {"tone", 18000}, {"bass", 300}}},
            {"Modern/Seasick", {{"voices", 3}, {"depth", 1}, {"drift", 0.7f}, {"rate", 0.8f}, {"delay", 30}, {"mix", 1}, {"width", 0.5f}}},
        };
    }
public:
    Ensemble() : Effect(JucePlugin_Name, {.effect = true, .midi = false, .mix = 0.5f}) {
        namePreset("Small Group");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::Ensemble(); }

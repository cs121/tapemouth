// Effects under one finger: a pad with one effect for each direction, held by hand or led along a path in time with the song.
#include "mixing.h"

namespace tapemouth {
namespace {
enum Kind_ { none, lowPass, highPass, crush, chop, flange, echo, space, repeat, tape, ring, drive, kinds };
const juce::StringArray kNames{"Nothing", "Low Pass", "High Pass", "Crush", "Chop", "Flanger", "Echo", "Space", "Repeat", "Tape Stop", "Ring", "Drive"};
enum Path { still, circle, eight, sweep, zigzag, wander, paths };
constexpr std::array<double, 9> kBeats{0.25, 0.5, 1, 2, 4, 8, 16, 32, 64};
float mixed(float a, float b, float t) { return a + t * (b - a); }

// One direction of the pad. 0 is always the untouched sound.
struct Unit {
    struct Svf {
        float a = 0, b = 0;
        std::array<float, 2> tick(float x, float g, float k) {
            const float h = (x - (k + g) * a - b) / (1 + g * (g + k)), m = g * h + a, l = g * m + b;
            a = 2 * m - a, b = 2 * l - b;
            return {l, h};
        }
    };
    std::array<Svf, 4> filter{};
    std::vector<Stereo> line;
    std::array<std::vector<float>, 4> rooms;
    std::array<int, 4> roomAt{};
    std::array<float, 4> dull{};
    int64_t at = 0;
    Stereo held, damp;
    double phase = 0, play = 0;
    int catching = 0;
    float due = 1, shape = 0, echoed = 0, slice = 0, sliceNow = 0, engaged = 0;

    void prepare(float rate) {
        line.assign(size_t(juce::nextPowerOfTwo(int(4.2f * rate))), {});
        constexpr std::array<float, 4> sizes{0.0437f, 0.0531f, 0.0617f, 0.0713f};
        for (size_t i = 0; i < 4; ++i) rooms[i].assign(size_t(sizes[i] * rate), 0);
    }
    void reset() {
        auto l = std::move(line);
        auto r = std::move(rooms);
        *this = {};
        line = std::move(l), rooms = std::move(r);
        std::fill(line.begin(), line.end(), Stereo{});
        for (auto& x : rooms) std::fill(x.begin(), x.end(), 0.f);
    }
    Stereo read(double back) const {
        const double x = double(at) - back;
        const auto i = int64_t(std::floor(x));
        const float t = float(x - double(i));
        const auto mask = int64_t(line.size()) - 1;
        const auto &a = line[size_t(i & mask)], &b = line[size_t((i + 1) & mask)];
        return {mixed(a.left, b.left, t), mixed(a.right, b.right, t)};
    }
    // `beat` is a quarter note in samples, `place` the position in quarter notes.
    Stereo run(int kind, Stereo x, float v, float rate, double beat, double place) {
        const auto mask = int64_t(line.size()) - 1;
        const float wet = std::min(1.f, v * 12);  // fades in over the first bit of the way
        Stereo y = x;
        switch (kind) {
            case lowPass: case highPass: {
                const float hz = kind == lowPass ? 20000 * std::pow(0.004f, v) : 20 * std::pow(300.f, v), g = std::tan(tau / 2 * std::min(hz, 0.42f * rate) / rate), k = 1.3f - 0.95f * v * (1 - 0.5f * v);
                const size_t part = kind == lowPass ? 0 : 1;
                y.left = filter[2].tick(filter[0].tick(x.left, g, 1.4f)[part], g, k)[part], y.right = filter[3].tick(filter[1].tick(x.right, g, 1.4f)[part], g, k)[part];
                break;
            }
            case crush: {
                const float pace = std::min(1.f, 48000 / rate * std::pow(0.03f, v)), steps = std::exp2(11 - 8.5f * v);
                if ((due += pace) >= 1) due -= 1, held = {std::round(x.left * steps) / steps, std::round(x.right * steps) / steps};
                y = held;
                break;
            }
            case chop: {  // sixteenths, later thirty-seconds
                const double step = place * (v > 0.66f ? 8 : 4), t = step - std::floor(step);
                const float open = t < mixed(0.92f, 0.42f, v) ? 1.f : 0.f;
                shape += (open - shape) * (1 - std::exp(-1 / (0.0015f * rate)));
                const float deep = std::min(1.f, 2 * v);
                y = {x.left * (1 - deep + deep * shape), x.right * (1 - deep + deep * shape)};
                break;
            }
            case flange: {
                phase += 0.22 / double(rate);
                const float w = 0.5f - 0.5f * std::cos(tau * float(phase - std::floor(phase)));
                line[size_t(at & mask)] = {x.left + 0.75f * v * damp.left, x.right + 0.75f * v * damp.right};
                damp = read(double(rate) * (0.0004 + 0.006 * double(w)) + 1);
                y = {0.6f * (x.left + damp.left), 0.6f * (x.right + damp.right)};
                break;
            }
            case echo: {  // what is played while the finger is there goes on sounding
                const double back = std::clamp(0.75 * beat, 64., double(mask) - 8);
                const Stereo old = read(back);
                const float send = std::min(1.f, 2 * v), feed = v > 0.02f ? 0.35f + 0.5f * v : 0.3f;
                damp.left += 0.35f * (old.left - damp.left), damp.right += 0.35f * (old.right - damp.right);
                line[size_t(at & mask)] = {std::tanh(send * x.left + feed * damp.right), std::tanh(send * x.right + feed * damp.left)};
                ++at;
                return {x.left + 0.8f * old.left, x.right + 0.8f * old.right};
            }
            case space: {
                std::array<float, 4> out;
                for (size_t i = 0; i < 4; ++i) { const float o = rooms[i][size_t(roomAt[i])]; dull[i] += 0.4f * (o - dull[i]), out[i] = dull[i]; }
                const float feed = 0.76f + 0.2f * v, send = 0.7f * v, half = 0.5f * (out[0] + out[1] + out[2] + out[3]);
                for (size_t i = 0; i < 4; ++i) {
                    rooms[i][size_t(roomAt[i])] = send * (i % 2 ? x.right : x.left) + feed * (out[i] - half);
                    if (++roomAt[i] == int(rooms[i].size())) roomAt[i] = 0;
                }
                const float keep = 1 - 0.55f * v, much = 1 - 0.6f * v;
                return {keep * x.left + much * (out[0] + 0.6f * out[2]), keep * x.right + much * (out[1] + 0.6f * out[3])};
            }
            case repeat: {  // catches what was just played and repeats it, shorter and shorter. Every four beats it listens anew.
                const int part = std::clamp(int(v * 5.999f), 0, 5);
                slice = float(std::min(beat / double(1 << part), double(mask) / 3));
                if (v <= 0.02f) { engaged = 0, line[size_t(at & mask)] = x; break; }
                const float round = 1 + float(int64_t(std::floor(place / 4)) & 0xffff);
                if (engaged == 0) sliceNow = slice, play = 0, catching = 0;
                else if (round != engaged) sliceNow = slice, play = 0, catching = int(sliceNow);
                engaged = round;
                if (catching > 0) { --catching, line[size_t(at & mask)] = x; break; }
                const float edge = std::min(0.003f * rate, sliceNow / 4);
                const double start = double(sliceNow) - play + 1;
                const Stereo one = read(start), before = read(std::min(double(mask) - 4, start + double(sliceNow)));
                const float in = std::min(1.f, float(play) / edge);
                y = {mixed(before.left, one.left, in), mixed(before.right, one.right, in)};
                if ((play += 1) >= double(sliceNow)) play = 0, sliceNow = slice;
                return {mixed(x.left, y.left, wet), mixed(x.right, y.right, wet)};  // the memory stands still meanwhile
            }
            case tape: {  // slower and slower, back with a jump that is faded
                line[size_t(at & mask)] = x;
                if (v <= 0.02f) { play += (0 - play) * 0.002; if (play < 1) play = 0; }
                else if ((play += double(v)) > double(mask) - 8) play = 0;  // the memory is full: from the present again
                const bool ending = play > double(mask) - 3000;
                shape = std::clamp(shape + (ending ? 1.f : -1.f) / 1000, 0.f, 1.f);
                y = read(play);
                const float quiet = (1 - shape) * (1 - std::max(0.f, v - 0.85f) / 0.15f);
                y = {y.left * quiet, y.right * quiet};
                break;
            }
            case ring: {
                phase += double(30 * std::pow(50.f, v) / rate);
                phase -= std::floor(phase);
                const float m = std::sin(tau * float(phase)), deep = std::min(1.f, 2.5f * v);
                y = {x.left * (1 - deep + 1.3f * deep * m), x.right * (1 - deep + 1.3f * deep * m)};
                break;
            }
            case drive: {
                const float push = std::exp(4 * v), down = std::pow(push, -0.62f);
                y = {down * std::tanh(push * x.left), down * std::tanh(push * x.right)};
                break;
            }
            default: break;
        }
        ++at;
        return {mixed(x.left, y.left, wet), mixed(x.right, y.right, wet)};
    }
};

class MotionFx final : public Effect {
    const float& x = knob("x", "X", 0, 1, 0, {.help = "Place of the finger from left to right. The left edge is the untouched sound. Record its movement in the host."});
    const float& y = knob("y", "Y", 0, 1, 0, {.help = "Place of the finger from bottom to top. The lower edge is the untouched sound."});
    const float& across = knob("across", "Across", 0, kinds - 1, lowPass, {.help = "What moving to the right does.", .choices = kNames});
    const float& upward = knob("upward", "Upward", 0, kinds - 1, echo, {.help = "What moving upwards does.", .choices = kNames});
    const float& touch = knob("touch", "Touch", 0, 1, 1, {.help = "The effects work while this is on. In Spring the mouse switches it, so that everything ends when the pad is released.", .choices = kOffOn});
    const float& spring = knob("spring", "Release", 0, 1, 0, {.help = "Stay: the finger leaves its place behind. Spring: the sound returns when the pad is released.", .choices = {"Stay", "Spring"}});
    const float& path = knob("path", "Path", 0, paths - 1, still, {.help = "Leads the point around the place of the finger, in time with the song.", .choices = {"Off", "Circle", "Eight", "Sweep", "Zigzag", "Wander"}});
    const float& length = knob("length", "Path Length", 0, 8, 4, {.label = "Length", .help = "Time for one round.", .choices = {"1/16", "1/8", "1/4", "1/2", "1 bar", "2 bars", "4 bars", "8 bars", "16 bars"}});
    const float& size = knob("size", "Path Size", 0, 1, 0.5f, {.label = "Size", .help = "How far the path leads away from the finger."});
    const float& glide = knob("glide", "Glide", 0.002f, 1, 0.03f, {.step = 0.001f, .skew = 0.4f, .unit = "s", .help = "How softly the sound follows the point."});
    const float& tempo = knob("bpm", "Tempo", 40, 240, 120, {.step = 0.1f, .unit = "BPM", .help = "Used while the host does not run."});
    std::array<Unit, 2> units;
    std::array<float, 2> now{}, aim{};
    std::array<int, 2> kind{};
    std::array<float, 2> change{1, 1};
    double beats = 0;
    std::atomic<float> shownX{0}, shownY{0};

    void prepare() override { for (auto& u : units) u.prepare(rate); }
    void silence() override {
        for (auto& u : units) if (!u.line.empty()) u.reset();
        now = aim = {}, change = {1, 1}, beats = 0, kind = {int(across), int(upward)};
        shownX = shownY = 0;
    }
    static std::array<float, 2> offset(int path, double turn) {
        const float t = tau * float(turn - std::floor(turn));
        const auto triangle = [](double p) { p -= std::floor(p); return float(1 - 4 * std::abs(p - 0.5)); };
        switch (path) {
            case circle: return {std::cos(t), std::sin(t)};
            case eight: return {std::sin(t), std::sin(2 * t)};
            case sweep: return {triangle(turn), 0};
            case zigzag: return {triangle(turn), triangle(4 * turn)};
            case wander: {  // smooth chance, the same in every round of 16
                const auto value = [](int64_t i, uint32_t salt) { Random r{uint32_t(i & 63) * 7919u + salt}; r.unit(); return r.bipolar(); };
                const double s = 4 * turn;
                const auto i = int64_t(std::floor(s));
                const float u = float(s - double(i)), w = u * u * (3 - 2 * u);
                return {mixed(value(i, 11), value(i + 1, 11), w), mixed(value(i, 977), value(i + 1, 977), w)};
            }
            default: return {0, 0};
        }
    }
    double perBeat() const { return 60 * double(rate) / (transport.bpm > 0 ? transport.bpm : double(tempo)); }
    void control() override {
        const double place = transport.playing ? transport.ppq : beats;
        const auto by = offset(int(path), place / (kBeats[size_t(length)] * (length >= 4 ? transport.bar / 4 : 1)));
        const bool on = touch > 0.5f;
        const float reach = 0.5f * size;
        aim = {on ? std::clamp(x + reach * by[0], 0.f, 1.f) : 0, on ? std::clamp(y + reach * by[1], 0.f, 1.f) : 0};
        if (path < 0.5f && on) aim = {x, y};
        shownX.store(std::clamp(x + (path > 0.5f ? reach * by[0] : 0), 0.f, 1.f), std::memory_order_relaxed), shownY.store(std::clamp(y + (path > 0.5f ? reach * by[1] : 0), 0.f, 1.f), std::memory_order_relaxed);
    }
    void render(float* l, float* r, int n) override {
        const float follow_ = 1 - std::exp(-1 / (glide * rate)), fade = 1 / (0.006f * rate);
        const double beat = perBeat();
        for (int i = 0; i < n; ++i) {
            const double place = transport.playing ? transport.ppq + i / beat : beats;
            beats += 1 / beat;
            Stereo s{l[i], r[i]};
            for (size_t k = 0; k < 2; ++k) {
                now[k] += follow_ * (aim[k] - now[k]);
                if (std::abs(aim[k] - now[k]) < 1.e-5f) now[k] = aim[k];
                if (const int want = int(k ? upward : across); want != kind[k] || change[k] < 1) {  // another effect: out, exchange, in
                    change[k] += want != kind[k] ? -fade : fade;
                    if (change[k] <= 0) change[k] = 0, kind[k] = want, restart[k] = true;
                    change[k] = std::min(change[k], 1.f);
                }
                if (restart[k]) clean(units[k], k);
                const auto wet = units[k].run(kind[k], s, now[k], rate, beat, place);
                s = {mixed(s.left, wet.left, change[k]), mixed(s.right, wet.right, change[k])};
            }
            l[i] = s.left, r[i] = s.right;
        }
    }
    std::array<bool, 2> restart{};
    std::array<size_t, 2> cleaned{};
    // The long memory is emptied in pieces, never at once.
    void clean(Unit& u, size_t k) {
        constexpr size_t piece = 512;
        const size_t end = std::min(u.line.size(), cleaned[k] + piece);
        std::fill(u.line.begin() + int64_t(cleaned[k]), u.line.begin() + int64_t(end), Stereo{});
        if (cleaned[k] == 0) {
            u.filter = {}, u.dull = {}, u.held = u.damp = {}, u.phase = u.play = 0, u.due = 1, u.shape = 0, u.engaged = 0;
            for (auto& x_ : u.rooms) std::fill(x_.begin(), x_.end(), 0.f);
        }
        cleaned[k] = end;
        change[k] = 0;
        if (end == u.line.size()) cleaned[k] = 0, restart[k] = false;
    }

    class Pad final : public Display {
        MotionFx& owner;
        std::array<juce::Point<float>, 40> trail{};
        int head = 0;
        bool down = false;
        juce::Rectangle<float> area() const { return getLocalBounds().toFloat().reduced(18, 18).withTrimmedBottom(10).withTrimmedLeft(10); }
        juce::Point<float> spot(float px, float py) const { const auto a = area(); return {a.getX() + px * a.getWidth(), a.getBottom() - py * a.getHeight()}; }
    public:
        Pad(Editor& e, MotionFx& o) : Display(e), owner(o) { help = "Drag across the pad. The lower left corner is the untouched sound. A double-click returns there."; }
        void refresh() override {
            trail[size_t(head)] = {owner.shownX.load(), owner.shownY.load()};
            head = (head + 1) % int(trail.size());
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const auto a = area();
            g.setGradientFill({juce::Colour(kCyan).withAlpha(0.02f), a.getBottomLeft(), juce::Colour(kViolet).withAlpha(0.28f), a.getTopRight(), false});
            g.fillRoundedRectangle(a, 6);
            g.setColour(juce::Colour(kLine));
            for (int i = 0; i <= 4; ++i) {
                g.drawVerticalLine(juce::roundToInt(a.getX() + a.getWidth() * float(i) / 4), a.getY(), a.getBottom());
                g.drawHorizontalLine(juce::roundToInt(a.getY() + a.getHeight() * float(i) / 4), a.getX(), a.getRight());
            }
            const bool on = editor.find("touch")->get() > 0.5f;
            const int p = int(editor.find("path")->get());
            if (p) {
                juce::Path way;
                const float reach = 0.5f * editor.find("size")->get(), px = editor.find("x")->get(), py = editor.find("y")->get();
                for (int i = 0; i <= 200; ++i) {
                    const auto o = offset(p, double(i) / 200);
                    const auto at_ = spot(std::clamp(px + reach * o[0], 0.f, 1.f), std::clamp(py + reach * o[1], 0.f, 1.f));
                    if (i) way.lineTo(at_); else way.startNewSubPath(at_);
                }
                g.setColour(juce::Colour(kViolet).withAlpha(0.5f)), g.strokePath(way, juce::PathStrokeType(1.4f));
            }
            for (int i = 0; i < int(trail.size()); ++i) {
                const auto t = trail[size_t((head + i) % int(trail.size()))];
                const float age = float(i) / float(trail.size()), s = 3 + 9 * age;
                g.setColour(juce::Colour(on ? kCyan : kQuiet).withAlpha(0.35f * age));
                g.fillEllipse(juce::Rectangle<float>(s, s).withCentre(spot(t.x, t.y)));
            }
            const auto at = spot(owner.shownX.load(), owner.shownY.load());
            g.setColour(juce::Colour(on ? kCyan : kQuiet)), g.fillEllipse(juce::Rectangle<float>(20, 20).withCentre(at));
            g.setColour(juce::Colour(kText)), g.drawEllipse(juce::Rectangle<float>(20, 20).withCentre(at), 2);
            write(g, {int(a.getX()), getHeight() - 24, int(a.getWidth()), 20}, kNames[int(editor.find("across")->get())] + "  " + juce::String::charToString(0x2192), 15, juce::Colour(kText), juce::Justification::centred, true);
            juce::Graphics::ScopedSaveState keep(g);
            g.addTransform(juce::AffineTransform::rotation(-tau / 4, 15, a.getCentreY()));
            write(g, {15 - 150, int(a.getCentreY()) - 10, 300, 20}, kNames[int(editor.find("upward")->get())] + "  " + juce::String::charToString(0x2192), 15, juce::Colour(kText), juce::Justification::centred, true);
        }
        void move(const juce::MouseEvent& e) {
            const auto a = area();
            for (const auto& [id, v] : {std::pair("x", (e.position.x - a.getX()) / a.getWidth()), std::pair("y", (a.getBottom() - e.position.y) / a.getHeight())}) {
                auto& p = *editor.find(id);
                p.setValueNotifyingHost(p.convertTo0to1(std::clamp(v, 0.f, 1.f)));
            }
        }
        void mouseDown(const juce::MouseEvent& e) override {
            editor.remember();
            down = true;
            for (const char* id : {"x", "y"}) editor.find(id)->beginChangeGesture();
            if (editor.find("spring")->get() > 0.5f) editor.edit(*editor.find("touch"), 1);
            move(e);
        }
        void mouseDrag(const juce::MouseEvent& e) override { if (down) move(e); }
        void mouseUp(const juce::MouseEvent&) override {
            if (!down) return;
            down = false;
            for (const char* id : {"x", "y"}) editor.find(id)->endChangeGesture();
            if (editor.find("spring")->get() > 0.5f) editor.edit(*editor.find("touch"), 0);
        }
        void mouseDoubleClick(const juce::MouseEvent&) override { for (const char* id : {"x", "y"}) editor.edit(*editor.find(id), 0); }
    };
    Design design() const override {
        return {1000, 624, {
            {"The pad", {16, 64, 572, 524}, kCyan, {}},
            {"Effects", {600, 64, 384, 122}, kCyan, {"across", "upward"}, 2},
            {"Finger", {600, 198, 384, 122}, kAmber, {"x", "y", "touch", "spring"}, 4},
            {"Path in time with the song", {600, 332, 384, 122}, kViolet, {"path", "length", "size", "glide"}, 4},
            {"Output", {600, 466, 384, 122}, kMint, {"bpm", "mix", "level"}, 3},
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Pad>(e, *this), {28, 90, 548, 488}); }
    std::vector<Preset> presets() const override {
        return {
            {"Finger/Filter and Echo", {{"x", 0.3}, {"y", 0.25}}},
            {"Finger/DJ Sweep", {{"across", highPass}, {"upward", space}, {"x", 0.35}, {"y", 0.2}}},
            {"Finger/Drop Builder", {{"across", repeat}, {"upward", highPass}, {"spring", 1}, {"x", 0.5}, {"y", 0.3}}},
            {"Finger/Power Off", {{"across", tape}, {"upward", crush}, {"spring", 1}, {"x", 0.3}, {"y", 0.2}, {"glide", 0.12}}},
            {"Finger/Broken Radio", {{"across", crush}, {"upward", ring}, {"x", 0.5}, {"y", 0.2}}},
            {"Path/Round and Round", {{"path", circle}, {"length", 4}, {"across", lowPass}, {"upward", flange}, {"x", 0.45}, {"y", 0.5}, {"size", 0.7}}},
            {"Path/Breathing Pad", {{"path", sweep}, {"length", 5}, {"across", lowPass}, {"upward", space}, {"x", 0.4}, {"y", 0.35}, {"size", 0.6}, {"glide", 0.1}}},
            {"Path/Nervous Chop", {{"path", zigzag}, {"length", 4}, {"across", chop}, {"upward", lowPass}, {"x", 0.5}, {"y", 0.35}, {"size", 0.7}}},
            {"Path/Lost Signal", {{"path", wander}, {"length", 5}, {"across", crush}, {"upward", echo}, {"x", 0.45}, {"y", 0.35}, {"size", 0.8}}},
            {"Path/Metal Eight", {{"path", eight}, {"length", 3}, {"across", ring}, {"upward", drive}, {"x", 0.4}, {"y", 0.4}, {"size", 0.6}}},
            {"Path/Random Stutter", {{"path", wander}, {"length", 4}, {"across", repeat}, {"upward", highPass}, {"x", 0.3}, {"y", 0.15}, {"size", 0.9}, {"glide", 0.005}}},
        };
    }
public:
    MotionFx() : Effect(JucePlugin_Name, {.effect = true, .midi = false}) {
        namePreset("Filter and Echo");
        addMotion();
    }
    double getTailLengthSeconds() const override { return 6; }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::MotionFx(); }

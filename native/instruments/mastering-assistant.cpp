// Listens to a mix, says what it notices and sets tone, glue, width and loudness. Everything stays a dial.
#include "limiter.h"

namespace tapemouth {
namespace {
constexpr int kThirds = 31;  // 20 Hz to 20 kHz
float thirdHz(int i) { return 20 * std::exp2(float(i) / 3); }
float thirdOf(float hz) { return 3 * std::log2(std::max(hz, 1.f) / 20); }

enum Style_ { balanced, pop, electronic, hiphop, rock, acoustic, orchestral, speech, styles };
// How the level usually falls towards the treble, in bands of equal width on the keyboard, and what each style does differently.
float wanted(int style, float hz) {
    constexpr std::array<float, 12> at{20, 32, 50, 80, 125, 250, 500, 1000, 2000, 5000, 10000, 20000}, usual{-17, -7, -1, 0, -1.5f, -4.5f, -6.5f, -8, -10, -14, -19, -33};
    constexpr std::array<std::array<float, 12>, styles> more{{
        {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0},
        {0, 1, 1, 1, 0, -1, -0.5f, 0, 0.5f, 1.5f, 2, 2},
        {3, 4, 3, 2, 0, -2, -1.5f, -1, 0, 1, 2, 2},
        {4, 5, 4, 2, 0, -1, -1, -1, 0, 0.5f, 0.5f, 0},
        {-5, -4, -2, 0, 0.5f, 0.5f, 0.5f, 1, 2, 1, 0, -1},
        {-8, -7, -4, -2, 0, 1, 1, 1, 0.5f, -0.5f, -1, -2},
        {-4, -4, -3, -2, 0, 1, 1, 0, -2, -4, -6, -8},
        {-20, -18, -12, -5, 0, 1.5f, 2, 1.5f, 1, 0, -1, -4}}};
    const float x = std::log(std::clamp(hz, 20.f, 20000.f));
    size_t i = 0;
    while (i + 2 < at.size() && x > std::log(at[i + 1])) ++i;
    const float t = std::clamp((x - std::log(at[i])) / (std::log(at[i + 1]) - std::log(at[i])), 0.f, 1.f);
    const auto& m = more[size_t(style)];
    return usual[i] + m[i] + t * (usual[i + 1] + m[i + 1] - usual[i] - m[i]);
}
using Thirds = std::array<float, kThirds>;
// Measured against wanted, both brought to the same height where the ear weighs most.
Thirds tooMuch(const Thirds& heard, int style) {
    Thirds d{};
    float sum = 0, all = 0;
    for (int i = 0; i < kThirds; ++i) {
        const float hz = thirdHz(i), w = hz > 90 && hz < 9000 ? 1.f : 0.f;
        d[size_t(i)] = std::max(heard[size_t(i)], -90.f) - wanted(style, hz);
        sum += w * d[size_t(i)], all += w;
    }
    for (auto& x : d) x -= sum / all;
    return d;
}
float between(const Thirds& t, float hz) {
    const float x = std::clamp(thirdOf(hz), 0.f, float(kThirds) - 1.001f);
    const int i = int(x);
    return t[size_t(i)] + (x - float(i)) * (t[size_t(i) + 1] - t[size_t(i)]);
}

class MasteringAssistant final : public Effect {
    const float& style = knob("style", "Style", 0, styles - 1, balanced, {.help = "What the sound is compared with. It can be changed after listening.", .choices = {"Balanced", "Pop", "Electronic", "Hip-Hop", "Rock", "Acoustic", "Orchestra", "Speech"}});
    const float& match = knob("match", "Match", 0, 1, 0.5f, {.help = "How far the tone is moved towards the style, at most 6 dB anywhere. Nothing happens before it has listened."});
    const float& bass = knob("bass", "Bass", -6, 6, 0, {.step = 0.1f, .unit = "dB", .help = "To taste, below about 150 Hz."});
    const float& treble = knob("treble", "Treble", -6, 6, 0, {.step = 0.1f, .unit = "dB", .help = "To taste, above about 5 kHz."});
    const float& glue = knob("glue", "Glue", 0, 1, 0.25f, {.help = "Draws the parts together whenever the music gets louder than it usually is."});
    const float& width = knob("width", "Width", 0, 2, 1, {.help = "100 % leaves the stereo picture as it is."});
    const float& mono = knob("mono", "Mono below", 20, 300, 20, {.step = 1, .skew = 0.5f, .label = "Mono", .unit = "Hz", .help = "Below this frequency both sides play the same. 20 Hz is off."});
    const float& gain = knob("gain", "Gain", -12, 24, 0, {.step = 0.1f, .unit = "dB", .help = "Loudness before the limiter. Listening sets it, Reach Target corrects it."});
    const float& target = knob("target", "Target", -30, -5, -14, {.step = 0.1f, .unit = "LUFS", .help = "The loudness to aim for: -14 for streaming, -9 for clubs, -16 for podcasts, -23 for broadcasts.", .smooth = false});
    const float& ceiling = knob("ceiling", "Ceiling", -6, 0, -1, {.step = 0.1f, .unit = "dB", .help = "No peak gets higher, measured between the samples as well."});
    const float& compare = knob("compare", "Original", 0, 1, 0, {.help = "Plays the mix as it came, but as loud as the result. So the ear judges the sound and not the level.", .choices = kOffOn, .automate = false});
    std::array<const float*, kThirds> heard{};
    const float& heardLoudness = knob("heardLoudness", "Heard Loudness", -70, 6, -70, {.step = 0.01f, .unit = "LUFS", .help = "Measured while listening.", .smooth = false, .automate = false});
    const float& heardPeak = knob("heardPeak", "Heard Peak", -70, 12, -70, {.step = 0.01f, .unit = "dB", .help = "Measured while listening.", .smooth = false, .automate = false});
    const float& heardSides = knob("heardSides", "Heard Sides", 0, 1, 0, {.step = 0.0001f, .help = "Measured while listening: share of the sides above 200 Hz.", .smooth = false, .automate = false});
    const float& heardDeep = knob("heardBassSides", "Heard Bass Sides", 0, 1, 0, {.step = 0.0001f, .help = "Measured while listening: share of the sides in the bass.", .smooth = false, .automate = false});

    Spectral spectral;
    Bands bands;
    PeakStop stop;
    Loudness before, after;
    TruePeak peaks;
    using Row = std::array<float, Bands::count>;
    Row tone{}, middle{}, side{};
    std::vector<Stereo> original;
    size_t at = 0;
    float low1 = 0, low2 = 0, fast = 0, slow = 0, pressed = 0, drive = 1, driveNow = 1, top = 1, topNow = 1, shown = 0, matched = 1;
    bool started = false;
    std::atomic<float> reduced{1}, limited{1};
    struct Ear {
        std::atomic<bool> on{false};
        std::atomic<int> count{0};
        std::array<std::atomic<float>, Bands::count> mean{};
        std::atomic<float> peak{0}, sides{0}, deep{0}, now{-120};
    } ear;
    std::array<double, Bands::count> sums{};
    double middles[2]{}, sideSums[2]{};
    bool earBefore = false;

    void prepare() override {
        int size = 2048;
        while (float(size) < rate * 0.03f) size *= 2;
        spectral.prepare(size), bands.prepare(rate, size);
        stop.prepare(rate), before.prepare(rate), after.prepare(rate), peaks.prepare(rate);
        const int late = size + stop.latency();
        original.assign(size_t(late), {});
        setLatencySamples(late);
    }
    void silence() override {
        if (!spectral.size) return;
        spectral.reset(), stop.reset(), before.reset(), after.reset(), peaks.reset();
        std::fill(original.begin(), original.end(), Stereo{});
        at = 0, low1 = low2 = fast = slow = pressed = shown = 0, matched = 1, started = false, reduced = limited = 1;
        drive = driveNow = gainOf(gain), top = topNow = gainOf(ceiling - 0.18f);
        shape();
    }
    Thirds measured() const { Thirds t; for (size_t i = 0; i < t.size(); ++i) t[i] = *heard[i]; return t; }
    // What the equaliser does, in dB.
    static float curve(const Thirds& d, float hz, float match, float bass, float treble, bool known) {
        const float edge = hz < 45 || hz > 14000 ? 1.5f : 6;  // nothing that is not there is pumped up at the ends
        const float own = known ? std::clamp(-between(d, hz), -6.f, edge) * match : 0;
        return own + bass / (1 + std::pow(hz / 150, 2.f)) + treble / (1 + std::pow(5000 / hz, 2.f));
    }
    void shape() {
        const auto d = tooMuch(measured(), int(style));
        const bool known = heardLoudness > -69;
        const float wide = mono > 20.5f ? mono : 0;
        for (int b = 0; b < Bands::count; ++b) {
            const float hz = Bands::hertz(float(b));
            tone[size_t(b)] = curve(d, hz, match, bass, treble, known);
            middle[size_t(b)] = gainOf(tone[size_t(b)]);
            const float stay = wide > 0 ? 1 - 1 / (1 + std::pow(hz / wide, 8.f)) : 1;
            side[size_t(b)] = middle[size_t(b)] * stay * (1 + (width - 1) * std::clamp((hz - 120) / 240, 0.f, 1.f));
        }
    }
    void control() override { drive = gainOf(gain), top = gainOf(ceiling - 0.18f); }
    void change(Spectral::Bin* z) {
        const bool on = ear.on.load();
        if (on && !earBefore) {
            sums.fill(0), middles[0] = middles[1] = sideSums[0] = sideSums[1] = 0, ear.count = 0, ear.peak = 0;
            before.restart = true;
        }
        earBefore = on;
        if (on && before.momentary.load(std::memory_order_relaxed) > -60) {
            Row own;
            bands.measure(spectral, z, own);
            const int n = ear.count.load(std::memory_order_relaxed) + 1;
            for (size_t b = 0; b < own.size(); ++b) sums[b] += std::pow(10., double(own[b]) / 10), ear.mean[b].store(float(10 * std::log10(sums[b] / n + 1.e-12)), std::memory_order_relaxed);
            const int from = int(200 * float(spectral.size) / rate) + 1, deep = int(120 * float(spectral.size) / rate) + 1;
            for (int k = 1; k < bands.bins; ++k) {
                if (k >= deep && k < from) continue;
                const auto a = z[k], b = std::conj(z[spectral.size - k]);  // both signals share one transform
                const int part = k < deep ? 1 : 0;
                middles[part] += double(std::norm(a + b)), sideSums[part] += double(std::norm(a - b));
            }
            ear.sides.store(float(sideSums[0] / (middles[0] + sideSums[0] + 1.e-12)), std::memory_order_relaxed), ear.deep.store(float(sideSums[1] / (middles[1] + sideSums[1] + 1.e-12)), std::memory_order_relaxed);
            ear.count.store(n, std::memory_order_relaxed);
        }
        shape();
        for (int k = 0; k <= bands.bins; ++k) spectral.scale(z, k, bands.gain(middle, k), bands.gain(side, k));
    }
    void render(float* l, float* r, int n) override {
        const PeakStop::Times times(180, rate);
        const float deep = 1 - std::exp(-tau * 110 / rate), quick = 1 - std::exp(-1 / (0.012f * rate)), long_ = 1 - std::exp(-1 / (4 * rate));
        const float bite = 1 - std::exp(-1 / (0.015f * rate)), free = 1 - std::exp(-1 / (0.18f * rate)), fade = 1 / (0.01f * rate), follow_ = 1 - std::exp(-1 / (0.5f * rate));
        const float ahead = before.shortTerm.load(std::memory_order_relaxed), behind = after.shortTerm.load(std::memory_order_relaxed);
        const float equal = ahead > -60 && behind > -60 ? gainOf(std::clamp(behind - ahead, -30.f, 30.f)) : gainOf(gain);
        for (int i = 0; i < n; ++i) {
            const Stereo in{l[i], r[i]};
            before.push(in.left, in.right);
            if (earBefore) { const auto p = peaks.push(in.left, in.right); if (const float m = std::max(p[0], p[1]); m > ear.peak.load(std::memory_order_relaxed)) ear.peak.store(m, std::memory_order_relaxed); }
            auto x = spectral.push(in, {}, false, [this](auto* z, auto*) { change(z); });
            // Glue: pulls where the music is louder than it was on average. The bass alone does not move it.
            low1 += deep * (x.left - low1), low2 += deep * (x.right - low2);
            const float a = x.left - low1, b = x.right - low2, power = a * a + b * b;
            fast += quick * (power - fast);
            if (fast > 1.e-7f) { if (!started) started = true, slow = fast; slow += long_ * (fast - slow); }
            const float over = started ? std::max(0.f, 10 * std::log10((fast + 1.e-12f) / (slow + 1.e-12f)) + 2) : 0, pull = std::min(9.f, glue * 0.62f * over);
            pressed += (pull > pressed ? bite : free) * (pull - pressed);
            driveNow += quick * (drive - driveNow), topNow += quick * (top - topNow);
            const float g = driveNow * gainOf(-pressed);
            const auto y = stop.push({x.left * g, x.right * g}, topNow, 1, times);
            after.push(y.left, y.right);
            auto& kept = original[at];
            const Stereo old = kept;
            kept = in;
            if (++at == original.size()) at = 0;
            matched += follow_ * (equal - matched);
            shown += std::clamp((compare > 0.5f ? 1.f : 0.f) - shown, -fade, fade);
            l[i] = y.left + shown * (std::clamp(old.left * matched, -1.f, 1.f) - y.left), r[i] = y.right + shown * (std::clamp(old.right * matched, -1.f, 1.f) - y.right);
        }
        reduced.store(gainOf(-pressed), std::memory_order_relaxed), limited.store(std::min(stop.gain[0], stop.gain[1]), std::memory_order_relaxed);
    }

    // ------------------------------------------------------------------ window
    class Panel final : public Display {
        MasteringAssistant& owner;
        juce::TextButton listen{"Listen"}, reach{"Reach Target"};
        static constexpr int kSide = 214, kNotes = 78;
        int wide() const { return getWidth() - kSide; }
        int tall() const { return getHeight() - kNotes; }
        float across(float hz) const { return float(wide()) * std::log(hz / 20) / std::log(1000.f); }
        float value(const char* id) const { return editor.find(id)->get(); }
        Thirds stored() const { Thirds t; for (int i = 0; i < kThirds; ++i) t[size_t(i)] = editor.find("heard" + juce::String(i + 1))->get(); return t; }
        Thirds live() const {
            Thirds t;
            for (int i = 0; i < kThirds; ++i) {
                const float b = std::clamp(Bands::band(thirdHz(i)), 2.f, float(Bands::count) - 3);
                float sum = 0;
                for (int k = -2; k <= 2; ++k) sum += std::pow(10.f, owner.ear.mean[size_t(int(b) + k)].load(std::memory_order_relaxed) / 10);
                t[size_t(i)] = 10 * std::log10(sum / 5 + 1.e-12f);
            }
            if (t[0] > t[1] - 3) t[0] = t[1] - 3;  // below the lowest band
            return t;
        }
        void finish() {
            owner.ear.on = false;
            listen.setButtonText("Listen");
            const float loud = owner.before.integrated();
            if (owner.ear.count.load() * owner.spectral.hop < 4 * int(owner.rate) || loud < -60) { editor.tell("Play at least five seconds of the loudest part"); return; }
            editor.remember();
            const auto t = live();
            for (int i = 0; i < kThirds; ++i) editor.edit(*editor.find("heard" + juce::String(i + 1)), std::clamp(t[size_t(i)], -120.f, 0.f));
            const float peak = decibels(owner.ear.peak.load()), sides = owner.ear.sides.load(), deep = owner.ear.deep.load(), lively = peak - loud;
            const auto set = [this](const char* id, float v) { auto& p = *editor.find(id); editor.edit(p, std::clamp(v, p.range.start, p.range.end)); };
            set("heardLoudness", loud), set("heardPeak", peak), set("heardSides", sides), set("heardBassSides", deep);
            set("glue", std::clamp((lively - 9) / 16, 0.f, 0.5f));
            set("width", sides < 0.002f ? 1 : sides < 0.06f ? 1.25f : sides > 0.45f ? 0.8f : 1);
            set("mono", deep > 0.05f ? 110 : 20);
            set("gain", value("target") - loud);
            owner.after.restart = true;
            editor.tell("Done. Play on, and press Reach Target after a while for the exact loudness.");
        }
    public:
        Panel(Editor& e, MasteringAssistant& o) : Display(e), owner(o) {
            help = "Blue is the mix, amber what the style usually sounds like, the mint line what the equaliser does.";
            addAndMakeVisible(listen), addAndMakeVisible(reach);
            listen.setHelpText("Play the loudest part of the song, press Listen, and press it again after ten seconds or more");
            reach.setHelpText("Corrects Gain by what the result still lacks. Play the loudest part first");
            listen.onClick = [this] {
                if (owner.ear.on.load()) { finish(); return; }
                owner.ear.count = 0, owner.ear.on = true;
                listen.setButtonText("Finish");
            };
            reach.onClick = [this] {
                const float is = owner.after.integrated();
                if (is < -60) { editor.tell("Play the loudest part first"); return; }
                auto& p = *editor.find("gain");
                editor.edit(p, std::clamp(p.get() + value("target") - is, p.range.start, p.range.end));
                owner.after.restart = true;
            };
        }
        ~Panel() override { owner.ear.on = false; }
        void resized() override {
            auto row = getLocalBounds().removeFromRight(kSide).reduced(14, 10).removeFromBottom(30);
            listen.setBounds(row.removeFromLeft(76)), row.removeFromLeft(6), reach.setBounds(row);
        }
        void refresh() override { repaint(); }
        juce::StringArray notes() const {
            const auto d = tooMuch(stored(), int(value("style")));
            juce::StringArray all;
            struct Part { float from, to; const char *name, *more, *less; };
            constexpr std::array<Part, 6> parts{{{25, 48, "Sub bass", "rumbles", "is missing"}, {50, 130, "Bass", "is heavy", "is thin"}, {180, 450, "Low mids", "sound muddy", "sound hollow"},
                                                 {500, 1800, "Mids", "push forward", "stand back"}, {2000, 5200, "Presence", "is harsh", "is dull"}, {7000, 15000, "Air", "hisses", "is missing"}}};
            for (const auto& p : parts) {
                float sum = 0, n = 0;
                for (int i = 0; i < kThirds; ++i) if (thirdHz(i) >= p.from && thirdHz(i) <= p.to) sum += d[size_t(i)], ++n;
                if (const float x = sum / std::max(1.f, n); std::abs(x) > 2.5f) all.add(juce::String(p.name) + " " + (x > 0 ? p.more : p.less) + " (" + (x > 0 ? "+" : "") + juce::String(x, 0) + " dB)");
            }
            const float lively = value("heardPeak") - value("heardLoudness"), sides = value("heardSides");
            if (value("heardPeak") > -0.1f) all.add("The mix itself reaches 0 dB and may be clipped");
            if (lively < 8) all.add("Already pressed flat, more loudness costs punch");
            if (value("heardBassSides") > 0.05f) all.add("The bass is wide, Mono keeps it in the middle");
            if (sides > 0.45f) all.add("Very wide, parts may vanish in mono");
            else if (sides < 0.002f) all.add("The mix is mono");
            else if (sides < 0.06f) all.add("Rather narrow");
            if (all.isEmpty()) all.add("Well balanced, only small corrections are needed");
            return all;
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const float w = float(wide()), h = float(tall());
            for (const float hz : {50.f, 100.f, 200.f, 500.f, 1000.f, 2000.f, 5000.f, 10000.f}) {
                g.setColour(juce::Colour(kLine).withAlpha(0.7f)), g.drawVerticalLine(juce::roundToInt(across(hz)), 2, h);
                write(g, {juce::roundToInt(across(hz)) + 3, tall() - 15, 46, 13}, hz < 1000 ? juce::String(int(hz)) : juce::String(int(hz / 1000)) + "k", 11, juce::Colour(kQuiet), juce::Justification::centredLeft);
            }
            g.setColour(juce::Colour(kLine)), g.drawHorizontalLine(tall(), 1, w), g.drawVerticalLine(wide(), 1, float(getHeight()) - 1);
            const bool on = owner.ear.on.load(), known = value("heardLoudness") > -69, draw = on ? owner.ear.count.load() > 8 : known;
            const int kind = int(value("style"));
            const auto heard_ = on ? live() : stored(), d = tooMuch(heard_, kind);
            const auto y = [&](float db) { return std::clamp(24 - db / 40 * (h - 40), 3.f, h - 2); };
            juce::Path goal, is, eq;
            const auto d0 = tooMuch(stored(), kind);
            for (int i = 0; i <= 150; ++i) {
                const float hz = 20 * std::pow(1000.f, float(i) / 150), x = across(hz), want = wanted(kind, hz);
                const float a = y(want), b = y(want + between(d, hz)), c = h / 2 - curve(d0, hz, value("match"), value("bass"), value("treble"), known) / 12 * h / 2;
                if (i) goal.lineTo(x, a), is.lineTo(x, b), eq.lineTo(x, c); else goal.startNewSubPath(x, a), is.startNewSubPath(x, b), eq.startNewSubPath(x, c);
            }
            if (draw) {
                auto body = is;
                body.lineTo(w, h), body.lineTo(0, h), body.closeSubPath();
                g.setColour(juce::Colour(kBlue).withAlpha(0.18f)), g.fillPath(body);
                g.setColour(juce::Colour(kBlue)), g.strokePath(is, juce::PathStrokeType(1.5f));
            }
            g.setColour(juce::Colour(kAmber).withAlpha(0.9f)), g.strokePath(goal, juce::PathStrokeType(1.5f));
            g.setColour(juce::Colour(kMint)), g.strokePath(eq, juce::PathStrokeType(2.2f));
            // What it noticed, in words.
            const juce::Rectangle<int> text(12, tall() + 6, wide() - 24, kNotes - 10);
            if (on) write(g, text, "Listening, " + juce::String(float(owner.ear.count.load()) * float(owner.spectral.hop) / owner.rate, 0) + " s. Play the loudest part and press Finish after ten seconds or more.", 15, juce::Colour(kAmber), juce::Justification::centredLeft);
            else if (!known) write(g, text, "Play the loudest part of the song and press Listen.", 15, juce::Colour(kAmber), juce::Justification::centredLeft);
            else {
                const auto all = notes();
                for (int i = 0; i < std::min(6, all.size()); ++i)
                    write(g, {text.getX() + (i % 2) * text.getWidth() / 2, text.getY() + i / 2 * 22, text.getWidth() / 2 - 6, 22}, juce::String::charToString(0x2022) + " " + all[i], 13, juce::Colour(kText), juce::Justification::centredLeft);
            }
            const int left = wide() + 14;
            const float all = owner.after.integrated(), aim = value("target");
            write(g, {left, 10, 180, 18}, "Result", 13, juce::Colour(kQuiet), juce::Justification::centredLeft);
            write(g, {left, 26, kSide - 28, 34}, all < -99 ? juce::String("-") : juce::String(all, 1) + " LUFS", 25, juce::Colour(all > -99 && std::abs(all - aim) < 0.6f ? kMint : kText), juce::Justification::centredLeft, true);
            const auto row = [&](int k, const char* name, float v, uint32_t colour) {
                write(g, {left, 70 + 27 * k, 130, 22}, name, 13, juce::Colour(kQuiet), juce::Justification::centredLeft);
                write(g, {left + 100, 70 + 27 * k, kSide - 128, 22}, v < -69 ? juce::String("-") : juce::String(v, 1), 15, juce::Colour(colour), juce::Justification::centredRight, true);
            };
            row(0, "Mix came with", value("heardLoudness"), kText);
            row(1, "Now", owner.after.momentary.load(), kText);
            row(2, "Glue dB", decibels(owner.reduced.load()), kCyan);
            row(3, "Limiter dB", decibels(owner.limited.load()), kCyan);
        }
    };
    Design design() const override {
        return {1000, 592, {
            {"The mix, the style and the correction", {16, 64, 968, 348}, kCyan, {}},
            {"Tone", {16, 424, 322, 132}, kAmber, {"style", "match", "bass", "treble"}, 4},
            {"Together", {350, 424, 246, 132}, kViolet, {"glue", "width", "mono"}, 3},
            {"Loudness", {608, 424, 246, 132}, kCyan, {"gain", "target", "ceiling"}, 3},
            {"Compare", {866, 424, 118, 132}, kMint, {"compare"}, 1},  // no Mix and Output: they would undo the ceiling
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Panel>(e, *this), {28, 90, 944, 312}); }
    std::vector<Preset> presets() const override {
        return {
            {"Target/Streaming", {}},
            {"Target/Pop Single", {{"style", pop}, {"target", -10}, {"match", 0.6}}},
            {"Target/Club", {{"style", electronic}, {"target", -8}, {"match", 0.6}, {"glue", 0.35}, {"mono", 110}, {"ceiling", -0.8}}},
            {"Target/Hip-Hop", {{"style", hiphop}, {"target", -9}, {"match", 0.6}, {"mono", 100}}},
            {"Target/Rock Band", {{"style", rock}, {"target", -10}, {"glue", 0.4}}},
            {"Target/Singer and Guitar", {{"style", acoustic}, {"target", -14}, {"match", 0.4}, {"glue", 0.15}}},
            {"Target/Concert Hall", {{"style", orchestral}, {"target", -18}, {"match", 0.3}, {"glue", 0}}},
            {"Target/Podcast", {{"style", speech}, {"target", -16}, {"match", 0.6}, {"glue", 0.5}, {"ceiling", -1.5}}},
            {"Target/Broadcast", {{"target", -23}, {"ceiling", -2}, {"match", 0.3}, {"glue", 0.1}}},
        };
    }
public:
    MasteringAssistant() : Effect(JucePlugin_Name, {.effect = true, .midi = false}) {
        for (int i = 0; i < kThirds; ++i)
            heard[size_t(i)] = &knob("heard" + juce::String(i + 1), "Heard " + juce::String(i + 1), -120, 0, -120, {.step = 0.01f, .unit = "dB", .help = "One part of the measured mix.", .smooth = false, .automate = false});
        namePreset("Streaming");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::MasteringAssistant(); }

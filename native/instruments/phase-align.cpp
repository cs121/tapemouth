// Brings two microphones of the same sound together: time, polarity and phase, found by comparing both tracks.
#include "mixing.h"
#include <numeric>

namespace tapemouth {
namespace {
constexpr float kLongest = 30;  // ms
enum Aim { timeOnly, timePhase };

// Turns the phase by up to half a circle around one frequency and leaves the level of all of them alone.
struct Turner {
    float x1 = 0, y1 = 0;
    float tick(float x, float c) { const float y = c * (x - y1) + x1; x1 = x, y1 = y; return y; }
};
constexpr float kNone = 20000;

class PhaseAlign final : public Effect {
    const float& delay = knob("delay", "Delay", 0, kLongest, 0, {.step = 0.001f, .skew = 0.5f, .unit = "ms", .help = "Holds this track back. The microphone that is nearer to the sound hears it first and has to wait.", .text = [](float v) { return juce::String(v, 2) + " ms"; }});
    const float& turn = knob("polarity", "Polarity", 0, 1, 0, {.help = "Turns the wave upside down.", .choices = {"Normal", "Inverted"}});
    const float& phase = knob("phase", "Phase", 30, kNone, kNone, {.step = 1, .skew = 0.3f, .label = "Turn at", .unit = "Hz", .help = "An all-pass for the last bit that time alone cannot bring together: lets everything around this frequency arrive turned. Fully up it is off and the sound untouched.", .text = [](float v) { return v > 19900 ? juce::String("Off") : juce::String(juce::roundToInt(v)) + " Hz"; }});
    const float& aim = knob("aim", "Find", 0, 1, timeOnly, {.help = "What Align may change. Polarity is always included.", .choices = {"Time", "Time + Phase"}, .smooth = false});
    const float& low = knob("low", "Listen from", 20, 2000, 60, {.step = 1, .skew = 0.4f, .label = "From", .unit = "Hz", .help = "Align and the meter only listen above. Raise it if something else rumbles in one microphone."});
    const float& high = knob("high", "Listen to", 200, 20000, 8000, {.step = 1, .skew = 0.4f, .label = "To", .unit = "Hz", .help = "Align and the meter only listen below."});

    std::array<std::vector<float>, 2> line;
    int64_t at = 0;
    int place = 0, goal = 0;
    float crossing = 1, sign = 1, rotated = 0;
    std::array<Turner, 2> turner{};
    struct Band { float h1 = 0, l1 = 0; float tick(float x, float hk, float lk) { h1 += hk * (x - h1); l1 += lk * (x - h1 - l1); return l1; } };
    std::array<Band, 3> band{};           // this track, the other one, this track before
    double own = 0, other = 0, both = 0, plain = 0, plainOwn = 0;
    std::atomic<float> together{0}, without{0}, sum{0};
    std::atomic<bool> hears{false};
    // Recorded for the window, which does the comparing.
    static constexpr int kSpan = 1 << 17;
    std::array<std::vector<float>, 2> take{std::vector<float>(kSpan), std::vector<float>(kSpan)};
    std::atomic<int> taken{kSpan};        // kSpan: complete
    std::atomic<bool> begin{false};
    // The last stretch of both for the picture.
    Tap tap;

    void prepare() override {
        const auto n = size_t(juce::nextPowerOfTwo(int(0.001f * kLongest * rate) + 8));
        for (auto& l : line) l.assign(n, 0);
        tap.prepare(rate);
    }
    void silence() override {
        for (auto& l : line) std::fill(l.begin(), l.end(), 0.f);
        at = 0, place = goal = samples(), crossing = 1, sign = turn > 0.5f ? -1.f : 1.f, rotated = phase < 19900 ? 1.f : 0.f;
        turner = {}, band = {}, own = other = both = plain = plainOwn = 0;
        together = without = sum = 0, hears = false;
        tap.clear();
    }
    int samples() const { return juce::roundToInt(0.001f * delay * rate); }  // whole samples: the treble stays untouched
    void render(float* l, float* r, int n) override {
        const int64_t mask = int64_t(line[0].size()) - 1;
        const float fade = 1 / (0.01f * rate), t = std::tan(tau / 2 * std::min(phase, 0.45f * rate) / rate), pole = (t - 1) / (t + 1);
        const float hk = 1 - std::exp(-tau * low / rate), lk = 1 - std::exp(-tau * std::min(high, 0.45f * rate) / rate);
        const double slow = 1 - std::exp(-1. / (0.4 * double(rate)));
        if (begin.exchange(false)) taken = 0;
        int got = taken.load(std::memory_order_relaxed);
        for (int i = 0; i < n; ++i, ++at) {
            const float in[2]{l[i], r[i]};
            if (crossing >= 1) if (const int want = samples(); want != goal) place = goal, goal = want, crossing = 0;
            crossing = std::min(1.f, crossing + fade);
            sign += std::clamp((turn > 0.5f ? -1.f : 1.f) - sign, -2 * fade, 2 * fade);
            rotated += std::clamp((phase < 19900 ? 1.f : 0.f) - rotated, -fade, fade);
            float out[2];
            for (int k = 0; k < 2; ++k) {
                auto& d = line[size_t(k)];
                d[size_t(at & mask)] = in[k];
                float x = d[size_t((at - goal) & mask)];
                if (crossing < 1) x = d[size_t((at - place) & mask)] * (1 - crossing) + x * crossing;
                x += rotated * (turner[size_t(k)].tick(x, pole) - x);
                out[k] = sign * x;
            }
            l[i] = out[0], r[i] = out[1];
            const float mine = 0.5f * (out[0] + out[1]), before = 0.5f * (in[0] + in[1]), theirs = key[0] ? 0.5f * (key[0][blockOffset + i] + key[1][blockOffset + i]) : 0;
            tap.put(Tap::after, i, out[0], out[1]), tap.put(Tap::chain, i, theirs, theirs);
            const double a = band[0].tick(mine, hk, lk), b = band[1].tick(theirs, hk, lk), d = band[2].tick(before, hk, lk);
            own += slow * (a * a - own), other += slow * (b * b - other), both += slow * (a * b - both), plain += slow * (d * b - plain), plainOwn += slow * (d * d - plainOwn);
            if (got < kSpan) take[0][size_t(got)] = before, take[1][size_t(got)] = theirs, ++got;
        }
        tap.done(n);
        taken.store(got, std::memory_order_release);
        const bool live = own > 1.e-9 && other > 1.e-9;
        hears.store(other > 1.e-9, std::memory_order_relaxed);
        together.store(live ? float(both / std::sqrt(own * other)) : 0, std::memory_order_relaxed);
        without.store(live && plainOwn > 1.e-9 ? float(plain / std::sqrt(plainOwn * other)) : 0, std::memory_order_relaxed);
        sum.store(live ? float(10 * std::log10(std::max(1.e-6, (own + other + 2 * both) / (own + other)))) : 0, std::memory_order_relaxed);
    }

    struct Result { float delay = 0, turn = kNone, match = 0; bool inverted = false, late = false, quiet = true; };
    // Correlation over all shifts at once, on request again for a row of all-passes.
    static Result compare(const std::array<std::vector<float>, 2>& take, float rate, float low, float high, bool rotate) {
        constexpr int n = 2 * kSpan;
        Fft fft;
        fft.prepare(n);
        std::vector<std::complex<float>> x(size_t(n), {0.f, 0.f});
        for (int i = 0; i < kSpan; ++i) x[size_t(i)] = {take[0][size_t(i)], take[1][size_t(i)]};
        fft.run(x.data(), false);
        std::vector<std::complex<float>> c(size_t(n), {0.f, 0.f});
        double power[2]{};
        std::vector<float> spread[2]{std::vector<float>(size_t(n / 2)), std::vector<float>(size_t(n / 2))};
        const auto split = [&](int k) {
            const auto a = x[size_t(k)], b = std::conj(x[size_t(n - k)]);
            return std::pair(0.5f * (a + b), std::complex<float>(0, -0.5f) * (a - b));
        };
        const float unit = rate / float(n);
        const int first = std::max(1, int(low / unit)), last = std::min(n / 2 - 1, int(high / unit));
        for (int k = first; k <= last; ++k) { const auto [a, b] = split(k); power[0] += double(std::norm(a)), power[1] += double(std::norm(b)); }
        Result result;
        if (power[0] < 1.e-3 || power[1] < 1.e-3) return result;
        result.quiet = false;
        // Loud notes must not outweigh everything else: half way to equal weight for every frequency.
        const int reach = std::max(2, int(30 / unit));
        double run[2]{};
        for (int k = first; k <= last; ++k) { const auto [a, b] = split(k); spread[0][size_t(k)] = std::norm(a), spread[1][size_t(k)] = std::norm(b); }
        double weights = 0;
        for (int k = first; k <= last; ++k) {
            if (k == first) for (int j = k; j < std::min(last, k + reach); ++j) for (int t = 0; t < 2; ++t) run[t] += double(spread[t][size_t(j)]);
            else for (int t = 0; t < 2; ++t) { if (k + reach - 1 <= last) run[t] += double(spread[t][size_t(k + reach - 1)]); if (k - reach >= first) run[t] -= double(spread[t][size_t(k - reach)]); }
            const double level = std::sqrt(std::max(run[0], 1.e-9) * std::max(run[1], 1.e-9)) / (2 * reach);
            const auto [a, b] = split(k);
            const auto w = float(1 / std::sqrt(level + 1.e-7 * std::sqrt(power[0] * power[1])));
            c[size_t(k)] = std::conj(a) * b * w;
            weights += double(w * std::sqrt(std::norm(a) * std::norm(b)));
        }
        const int most = int(0.001f * kLongest * rate);
        const auto cross = c;
        float best = -1, value = 0;
        int shift = 0;
        for (int step = 0; step <= (rotate ? 27 : 0); ++step) {
            const float corner = step ? 40 * std::exp2(float(step - 1) / 3.25f) : kNone;  // 40 Hz to 10 kHz
            c = cross;
            if (step) for (int k = first; k <= last; ++k) { const std::complex<float> j(0, float(k) * unit / corner); c[size_t(k)] *= std::conj((1.f - j) / (1.f + j)); }
            fft.run(c.data(), true);
            for (int d = -most; d <= most; ++d) {
                const float v = c[size_t(d < 0 ? n + d : d)].real();
                if (std::abs(v) > best * (step && result.turn == kNone ? 1.04f : 1.f)) best = std::abs(v), value = v, shift = d, result.turn = corner;  // only if it is worth it
            }
        }
        result.late = shift < 0;
        result.delay = 1000 * float(std::abs(shift)) / rate;
        result.inverted = value < 0;
        result.match = float(double(best) / std::max(1.e-12, weights));
        return result;
    }

    class Picture final : public Display {
        PhaseAlign& owner;
        juce::TextButton align{"Align"}, clear{"Reset"};
        bool working = false;
        juce::String text;
        static constexpr int kSide = 250;
    public:
        Picture(Editor& e, PhaseAlign& o) : Display(e), owner(o) {
            help = "Blue is this track, amber the side chain. Both should go up and down together.";
            for (auto* b : {&align, &clear}) addAndMakeVisible(*b);
            align.setHelpText("Listens to both tracks for about three seconds and sets delay and polarity. Play a part where both hear the same");
            clear.setHelpText("Back to the recording as it is");
            align.onClick = [this] {
                if (!owner.hears.load()) { editor.tell("Choose the other microphone as side chain of this plug-in and start the playback"); return; }
                owner.taken = 0, owner.begin = true, working = true;
                align.setEnabled(false), repaint();
            };
            clear.onClick = [this] { editor.remember(); for (const char* id : {"delay", "polarity", "phase"}) editor.edit(*editor.find(id), editor.find(id)->initial); text = {}; };
        }
        void resized() override { auto row = getLocalBounds().removeFromRight(kSide).reduced(14, 12).removeFromBottom(32); align.setBounds(row.removeFromLeft(140)), row.removeFromLeft(8), clear.setBounds(row); }
        void refresh() override {
            if (working && owner.taken.load(std::memory_order_acquire) >= kSpan) {
                working = false, align.setEnabled(true);
                const auto found = compare(owner.take, owner.rate, editor.find("low")->get(), std::max(editor.find("high")->get(), 2 * editor.find("low")->get()), editor.find("aim")->get() > 0.5f);
                if (found.quiet) text = "Nothing was heard. Play a part where both tracks sound.";
                else if (found.match < 0.06f) text = "The two tracks have too little in common.";
                else if (found.late && found.delay > 0.05f) text = "This track is already " + juce::String(found.delay, 2) + " ms late. Put the plug-in on the other track.";
                else {
                    editor.remember();
                    editor.edit(*editor.find("delay"), found.delay), editor.edit(*editor.find("polarity"), found.inverted ? 1.f : 0.f), editor.edit(*editor.find("phase"), found.turn);
                    text = "Found " + juce::String(found.delay, 2) + " ms, " + juce::String(found.delay * 0.343f, 2) + " m of way through the air" + (found.inverted ? ", polarity turned" : "") + ".";
                }
            }
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const float w = float(getWidth() - kSide), h = float(getHeight()) - 30;
            g.setColour(juce::Colour(kLine)), g.drawHorizontalLine(int(h / 2), 2, w), g.drawVerticalLine(int(w), 1, float(getHeight()) - 1);
            const int size = owner.tap.size.load(), head = owner.tap.head.load(std::memory_order_acquire), span = std::min(size - 64, int(0.03f * owner.tap.rate.load()));
            // Stands still on the steepest rise of the other track.
            const auto value = [&](Tap::Line line, int back) { return owner.tap.data[line][size_t((head - back + 2 * size) & (size - 1))].load(std::memory_order_relaxed); };
            int start = span + 32;
            float peaks[2]{1.e-4f, 1.e-4f}, steep = 0;
            for (int i = span + 32; i < size - 32; ++i) if (const float d = value(Tap::chain, i - 8) - value(Tap::chain, i + 8); d > steep) steep = d, start = i;
            start = std::min(size - 8, start + span / 4);
            for (int i = 0; i < span; ++i) peaks[0] = std::max(peaks[0], std::abs(value(Tap::after, start - i))), peaks[1] = std::max(peaks[1], std::abs(value(Tap::chain, start - i)));
            for (int t = 1; t >= 0; --t) {
                juce::Path p;
                const int step = std::max(1, span / int(w));
                for (int i = 0; i < span; i += step) {
                    const float x = w * float(i) / float(span), y = h / 2 - value(t ? Tap::chain : Tap::after, start - i) / peaks[t] * (h / 2 - 10);
                    if (i) p.lineTo(x, y); else p.startNewSubPath(x, y);
                }
                g.setColour(juce::Colour(t ? kAmber : kBlue).withAlpha(0.9f)), g.strokePath(p, juce::PathStrokeType(1.6f));
            }
            const auto message = working ? "Listening to both tracks, " + juce::String(100 * owner.taken.load() / kSpan) + " %" : !owner.hears.load() ? juce::String("Choose the other microphone as side chain of this plug-in") : text;
            write(g, {12, getHeight() - 26, int(w) - 24, 20}, message, 14, juce::Colour(kAmber), juce::Justification::centredLeft);
            const int left = int(w) + 14, wide = kSide - 28;
            const auto meter = [&](int y, const char* name, float v, uint32_t colour) {
                write(g, {left, y, wide, 18}, name, 13, juce::Colour(kQuiet), juce::Justification::centredLeft);
                write(g, {left, y, wide, 18}, juce::String(juce::roundToInt(100 * v)) + " %", 15, juce::Colour(colour), juce::Justification::centredRight, true);
                const juce::Rectangle<float> bar(float(left), float(y + 22), float(wide), 10);
                g.setColour(juce::Colour(kPanel)), g.fillRoundedRectangle(bar, 4);
                const float mid = bar.getCentreX(), x = mid + std::clamp(v, -1.f, 1.f) * bar.getWidth() / 2;
                g.setColour(juce::Colour(colour)), g.fillRect(std::min(mid, x), bar.getY(), std::abs(x - mid), bar.getHeight());
                g.setColour(juce::Colour(kLine)), g.drawRoundedRectangle(bar, 4, 1);
            };
            const float now = owner.together.load();
            meter(14, "Together now", now, now < 0 ? 0xffff9d8a : kMint);
            meter(62, "Without the plug-in", owner.without.load(), kQuiet);
            write(g, {left, 112, wide, 18}, "Level of the sum", 13, juce::Colour(kQuiet), juce::Justification::centredLeft);
            const float more = owner.sum.load();
            write(g, {left, 112, wide, 18}, (more > 0 ? "+" : "") + juce::String(more, 1) + " dB", 15, juce::Colour(kText), juce::Justification::centredRight, true);
            write(g, {left, 136, wide, 50}, "+3 dB: both are the same.\nBelow 0: they cancel each other.", 12, juce::Colour(kQuiet), juce::Justification::topLeft);
        }
    };
    Design design() const override {
        return {1000, 560, {
            {"Both microphones", {16, 64, 968, 316}, kCyan, {}},
            {"This track", {16, 392, 376, 132}, kCyan, {"delay", "polarity", "phase"}, 3},
            {"Align", {404, 392, 376, 132}, kMint, {"aim", "low", "high"}, 3},
            {"Output", {792, 392, 192, 132}, kAmber, {"level"}, 1},
        }, {}};
    }
    void displays(Editor& e) override { e.show(std::make_unique<Picture>(e, *this), {28, 90, 944, 280}); }
    std::vector<Preset> presets() const override {
        return {
            {"Start/As Recorded", {}},
            {"Start/Close and Room", {{"low", 80}, {"high", 6000}}},
            {"Start/Snare Top and Bottom", {{"polarity", 1}, {"low", 120}, {"high", 9000}}},
            {"Start/Kick In and Out", {{"low", 30}, {"high", 2500}, {"aim", timePhase}}},
            {"Start/Bass DI and Amp", {{"low", 30}, {"high", 1500}, {"aim", timePhase}}},
            {"Start/Guitar with Two Microphones", {{"low", 90}, {"high", 7000}}},
            {"Distance/One Metre", {{"delay", 2.915}}},
            {"Distance/Three Metres", {{"delay", 8.746}}},
        };
    }
public:
    PhaseAlign() : Effect(JucePlugin_Name, {.effect = true, .key = true, .midi = false}) {
        namePreset("As Recorded");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::PhaseAlign(); }

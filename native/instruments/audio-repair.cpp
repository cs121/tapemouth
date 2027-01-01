// Cleans recordings: hum of the mains, clicks, steady noise and the sound of the room. Each part works on its own.
#include "spectrum-view.h"
#include <numeric>

namespace tapemouth {
namespace {
constexpr int kProfile = 56;  // the learned noise, every second band

// Finds samples that do not follow from their neighbours and computes what should have been there.
// A linear prediction describes the sound around them. The gap is filled so that the prediction fits best.
struct Clicks {
    static constexpr int order = 32;
    int hop = 512, after = 512, window = 2048, longest = 120, size = 0;
    int64_t at = 0, done = 0;
    std::vector<float> line, sound, residual, backward, sorted;
    std::vector<double> a1, a2, right, answer;
    std::vector<float> shape;
    std::array<double, order + 1> model{};
    std::array<float, 16> peaks{};
    int latency() const { return hop + after; }

    void prepare(float rate) {
        const int scale = rate > 150000 ? 4 : rate > 80000 ? 2 : 1;
        hop = after = 512 * scale, window = 2048 * scale, longest = int(0.0025f * rate);
        size = 8192 * scale;
        line.assign(size_t(size), 0);
        for (auto* v : {&sound, &residual, &backward, &sorted, &shape}) v->assign(size_t(window), 0);
        for (auto* v : {&a1, &a2, &right, &answer}) v->assign(size_t(longest) + 8, 0);
        for (int i = 0; i < window; ++i) shape[size_t(i)] = 0.5f - 0.5f * std::cos(tau * (float(i) + 0.5f) / float(window));
        reset();
    }
    void reset() { std::fill(line.begin(), line.end(), 0.f), at = 0, done = 0; }
    float& sample(int64_t i) { return line[size_t(i & (size - 1))]; }
    float push(float x, float amount, float length, int shift, int& found) {
        sample(at) = x;
        ++at;
        if ((at + shift) % hop == 0) {
            if (amount > 0.001f && at >= window) search(amount, length, found);
        }
        return sample(at - 1 - latency());
    }
    bool describe() {
        std::array<double, order + 1> r{};
        auto& x = sorted;  // borrowed
        for (int i = 0; i < window; ++i) x[size_t(i)] = sound[size_t(i)] * shape[size_t(i)];
        for (int k = 0; k <= order; ++k) {
            std::array<float, 16> sums{};  // side by side, so that the processor can take many at once
            const float *a = x.data() + k, *b = x.data();
            int i = 0;
            for (; i + 16 <= window - k; i += 16) for (int j = 0; j < 16; ++j) sums[size_t(j)] += a[i + j] * b[i + j];
            for (; i < window - k; ++i) sums[0] += a[i] * b[i];
            r[size_t(k)] = double(std::accumulate(sums.begin(), sums.end(), 0.f));
        }
        if (r[0] < 1.e-9 * window) return false;
        r[0] *= 1 + 1.e-6;
        model = {};
        model[0] = 1;
        double error = r[0];
        for (int i = 1; i <= order; ++i) {
            double sum = r[size_t(i)];
            for (int j = 1; j < i; ++j) sum += model[size_t(j)] * r[size_t(i - j)];
            const double k = -sum / error;
            auto next = model;
            for (int j = 1; j < i; ++j) next[size_t(j)] += k * model[size_t(i - j)];
            next[size_t(i)] = k;
            model = next;
            error *= 1 - k * k;
            if (error <= 0) return false;
        }
        return true;
    }
    void search(float amount, float length, int& found) {
        const int64_t from = at - window, first = at - after - hop, end = at - after;
        for (int i = 0; i < window; ++i) sound[size_t(i)] = sample(from + i);
        if (!describe()) return;
        std::fill(residual.begin(), residual.end(), 0.f), std::fill(backward.begin(), backward.end(), 0.f);
        for (int from_ = 0; from_ < window - order; from_ += 32) {  // small pieces stay in the registers
            std::array<float, 32> f{}, b{};
            const int n = std::min(32, window - order - from_);
            const float* x = sound.data() + from_;
            for (int k = 0; k <= order; ++k) {
                const float a = float(model[size_t(k)]), *y = x + order - k, *z = x + k;
                if (n == 32) for (size_t i = 0; i < 32; ++i) f[i] += a * y[i], b[i] += a * z[i];
                else for (int i = 0; i < n; ++i) f[size_t(i)] += a * y[i], b[size_t(i)] += a * z[i];
            }
            std::copy_n(f.data(), n, residual.data() + order + from_), std::copy_n(b.data(), n, backward.data() + from_);
        }
        for (auto* v : {&residual, &backward}) for (auto& x : *v) x = std::abs(x);
        // What is normal here: the middle value, and the peaks that come again and again as in a voice.
        sorted = residual;
        std::nth_element(sorted.begin(), sorted.begin() + window / 2, sorted.end());
        const float normal = sorted[size_t(window / 2)];
        const int block = window / int(peaks.size());
        for (size_t p = 0; p < peaks.size(); ++p) peaks[p] = *std::max_element(residual.begin() + int(p) * block, residual.begin() + int(p + 1) * block);
        std::nth_element(peaks.begin(), peaks.begin() + 3, peaks.end(), std::greater<>());
        const float limit = std::max({normal * (34 - 27 * amount), peaks[3] * (3.2f - 1.9f * amount), 2.e-5f});
        const int most = std::clamp(int(length * float(longest)), 4, longest);
        for (int64_t i = std::max(first, done); i < end; ++i) {
            if (residual[size_t(i - from)] < limit) continue;
            int64_t last = i;
            for (int64_t k = i; k < std::min(i + most, at - order); ++k) if (backward[size_t(k - from)] > 0.5f * limit) last = k;
            const int64_t start = std::max(i - 2, first);
            const int count = int(std::min<int64_t>(last + 3 - start, longest));
            fill(start, count);
            ++found;
            done = start + count;
            i = done + order;  // the prediction is upset for this long
            if (i >= end) break;
        }
    }
    // Least squares: the normal equations are a symmetric Toeplitz system, solved in place by Levinson's recursion.
    void fill(int64_t start, int n) {
        std::array<double, order + 1> b{};
        for (int k = 0; k <= order; ++k) for (int i = 0; i + k <= order; ++i) b[size_t(k)] += model[size_t(i)] * model[size_t(i + k)];
        b[0] *= 1 + 1.e-9;
        const auto t = [&](int k) { k = std::abs(k); return k <= order ? b[size_t(k)] : 0.; };
        for (int i = 0; i < n; ++i) {
            double sum = 0;
            for (int k = i - order; k <= i + order; ++k) if (k < 0 || k >= n) sum -= t(i - k) * double(sample(start + k));
            right[size_t(i)] = sum;
        }
        auto &f = a1, &g = a2, &x = answer;  // f: the solution for the first unit vector
        f[0] = 1 / b[0], x[0] = right[0] / b[0];
        for (int m = 1; m < n; ++m) {
            double e = 0, d = right[size_t(m)];
            for (int i = std::max(0, m - order); i < m; ++i) e += t(m - i) * f[size_t(i)], d -= t(m - i) * x[size_t(i)];
            const double scale = 1 / (1 - e * e);
            f[size_t(m)] = 0;
            for (int i = 0; i <= m; ++i) g[size_t(i)] = scale * (f[size_t(i)] - e * (i ? f[size_t(m - i)] : 0.));
            for (int i = 0; i <= m; ++i) f[size_t(i)] = g[size_t(i)];
            x[size_t(m)] = 0;
            for (int i = 0; i <= m; ++i) x[size_t(i)] += d * f[size_t(m - i)];
        }
        for (int i = 0; i < n; ++i) if (!std::isfinite(x[size_t(i)]) || std::abs(x[size_t(i)]) > 8) return;
        for (int i = 0; i < n; ++i) sample(start + i) = float(x[size_t(i)]);
    }
};

class AudioRepair final : public Effect {
    const float& hum = knob("hum", "Hum", 0, 1, 0, {.label = "Remove", .help = "Takes away the hum of the mains and its overtones. 100 % leaves nothing of it."});
    const float& mains = knob("mains", "Mains", 0, 1, 0, {.help = "50 Hz in Europe, Africa and most of Asia, 60 Hz in the Americas.", .choices = {"50 Hz", "60 Hz"}});
    const float& harmonics = knob("harmonics", "Overtones", 1, 24, 10, {.step = 1, .help = "How many multiples are removed. More for a buzz, fewer for a soft hum.", .smooth = false});
    const float& clicks = knob("clicks", "Clicks", 0, 1, 0, {.label = "Remove", .help = "Finds clicks, pops and crackle and computes what should have been there. Higher finds weaker ones."});
    const float& longest = knob("clickLength", "Longest Click", 0.05f, 1, 0.5f, {.label = "Longest", .help = "Up to 2.5 ms. Long for scratches on a record, short for digital clicks.", .text = [](float v) { return juce::String(2.5f * v, 1) + " ms"; }, .smooth = false});
    const float& noise = knob("noise", "Noise", 0, 1, 0.45f, {.label = "Reduce", .help = "How far steady noise goes down, up to 36 dB. Half of it usually sounds more natural than all."});
    const float& source = knob("noiseFrom", "Noise Source", 0, 1, 0, {.label = "Listen to", .help = "Adaptive follows whatever stays the same, good for voices. Learned uses the noise you showed it and is better for music.", .choices = {"Adaptive", "Learned"}});
    const float& calm = knob("calm", "Calm", 0, 1, 0.6f, {.help = "Up: no twittering in the rest of the noise. Down: quicker and clearer beginnings."});
    const float& room = knob("room", "Room", 0, 1, 0, {.label = "Reduce", .help = "Turns down what the room adds after each sound."});
    const float& lengthOf = knob("roomLength", "Room Length", 0.15f, 3, 0.6f, {.skew = 0.5f, .label = "Length", .unit = "s", .help = "How long the room rings. Short for an office, long for a church."});
    const float& low = knob("low", "Low edge", 20, 20000, 20, {.step = 0.1f, .skew = 0.3f, .label = "From", .unit = "Hz", .help = "Noise and room are left alone below. Drag the edge in the picture."});
    const float& high = knob("high", "High edge", 20, 20000, 20000, {.step = 0.1f, .skew = 0.3f, .label = "To", .unit = "Hz", .help = "Noise and room are left alone above. Drag the edge in the picture."});
    const float& listen = knob("listen", "Listen", 0, 1, 0, {.help = "Plays only what is taken away. There should be no music in it.", .choices = kOffOn});
    std::array<const float*, kProfile> profile{};

    struct Tone { std::complex<double> z[2], turn; double gain = 0; };
    std::array<Tone, 24> tones{};
    std::array<Clicks, 2> click;
    Spectral spectral;
    Bands bands;
    static constexpr int kParts = 4, kPast = 8;
    std::vector<float> level, smooth, before, gain, late, echo;              // per bin
    std::array<std::vector<float>, kParts> lowest;
    std::array<std::vector<float>, kPast> past;
    int frames = 0, part = 0, tail = 4;
    bool started = false;
    std::atomic<int> repaired{0};
    Shown shown;
    struct Learning {
        std::atomic<bool> on{false};
        std::atomic<int> count{0};
        std::array<std::atomic<float>, kProfile> mean{};
    } learning;
    std::array<double, kProfile> sums{};
    bool learningBefore = false;

    void prepare() override {
        int size = 2048;
        while (float(size) < rate * 0.03f) size *= 2;
        spectral.prepare(size);
        bands.prepare(rate, size);
        const auto bins = size_t(size / 2 + 1);
        for (auto* v : {&level, &smooth, &before, &gain, &late, &echo}) v->assign(bins, 0);
        for (auto& v : lowest) v.assign(bins, 0);
        for (auto& v : past) v.assign(bins, 0);
        tail = std::clamp(juce::roundToInt(0.045f * rate / float(spectral.hop)), 2, kPast - 1);
        for (auto& c : click) c.prepare(rate);
        setLatencySamples(size + click[0].latency());
    }
    void silence() override {
        if (spectral.size) spectral.reset();
        for (auto& c : click) if (c.size) c.reset();
        for (auto& t : tones) t.z[0] = t.z[1] = 0;
        for (auto* v : {&level, &smooth, &before, &late, &echo}) std::fill(v->begin(), v->end(), 0.f);
        std::fill(gain.begin(), gain.end(), 1.f);
        for (auto& v : lowest) std::fill(v.begin(), v.end(), 1.e12f);
        for (auto& v : past) std::fill(v.begin(), v.end(), 0.f);
        frames = part = 0, started = false, repaired = 0;
    }
    void control() override {
        const double base = mains > 0.5f ? 60 : 50;
        for (size_t h = 0; h < tones.size(); ++h) {
            const double hz = base * double(h + 1), width = 0.6 + 0.08 * double(h);
            const bool on = float(h) < harmonics && hz < 0.45 * double(rate);
            tones[h].gain = on ? double(hum) : 0;
            tones[h].turn = std::polar(std::exp(-2 * std::numbers::pi * width / double(rate)), 2 * std::numbers::pi * hz / double(rate));
        }
    }
    // Noise as the level of white noise with the same density, whatever the rate and the size of a frame.
    float unit() const { return 2 * 48000 / (float(spectral.size) * rate); }
    void learn() {
        const bool now = learning.on.load();
        if (now && !learningBefore) sums.fill(0), learning.count = 0;
        learningBefore = now;
        if (!now) return;
        const int n = learning.count.load() + 1;
        for (int p = 0; p < kProfile; ++p) {
            const float width = rate / float(spectral.size);
            const int first = std::clamp(int(Bands::hertz(2 * float(p) - 1) / width + 0.5f), 1, bands.bins), last = std::clamp(int(Bands::hertz(2 * float(p) + 1) / width + 0.5f), first, bands.bins);
            double sum = 0;
            for (int k = first; k <= last; ++k) sum += double(level[size_t(k)]);
            sum /= last - first + 1;
            if (p == 0) sum = double(std::max({level[0], level[1], level[2]}));  // rumble
            sums[size_t(p)] += sum;
            learning.mean[size_t(p)].store(float(10 * std::log10(sums[size_t(p)] / n * double(unit()) + 1.e-14)), std::memory_order_relaxed);
        }
        learning.count = n;
    }
    void change(Spectral::Bin* z) {
        const int bins = bands.bins;
        const float time = float(spectral.hop) / rate;
        for (int k = 0; k <= bins; ++k) level[size_t(k)] = spectral.power(z, k) + 1.e-14f;
        learn();
        // The least level of the last two seconds is the noise, if it stays there.
        const bool first = !started;
        started = true;
        if (++frames >= int(0.55f / time)) frames = 0, part = (part + 1) % kParts, std::fill(lowest[size_t(part)].begin(), lowest[size_t(part)].end(), 1.e12f);
        for (int k = 0; k <= bins; ++k) {
            auto& s = smooth[size_t(k)];
            const auto near = [&](int by) { return level[size_t(std::clamp(k + by, 0, bins))]; };
            const float here = k < 4 ? near(0) : 0.2f * (near(-2) + near(-1) + near(0) + near(1) + near(2));  // rumble is steep down there
            s = first ? here : s + 0.4f * (here - s);
            lowest[size_t(part)][size_t(k)] = std::min(lowest[size_t(part)][size_t(k)], s);
        }
        // The room is fed by the dry sound of a moment ago and fades at its own pace.
        const float fade = std::exp(-13.8f * time / lengthOf), fed = (1 - fade) * 1.8f * room;
        const float over = noise > 0.001f ? 1.1f + 1.4f * noise : 0, least = std::pow(10.f, -36 * noise / 10), leastRoom = std::pow(10.f, -26 * room / 10);
        const float keep = 0.85f + 0.13f * calm, per = 1 / unit();
        std::array<float, Bands::count> line, cut{}, weight{}, input;
        for (int b = 0; b < Bands::count; ++b) {
            const float x = std::min(float(b) / 2, float(kProfile) - 1.001f);
            const int p = int(x);
            line[size_t(b)] = *profile[size_t(p)] + (x - float(p)) * (*profile[size_t(p) + 1] - *profile[size_t(p)]);
        }
        const bool learned = source > 0.5f;
        std::array<float, Bands::count> density;
        for (size_t b = 0; b < line.size(); ++b) density[b] = line[b] > -138 ? std::pow(10.f, line[b] / 10) * per : 0;
        const float width = rate / float(spectral.size), from = std::min(low, high) > 20.5f ? std::min(low, high) : 0, to = std::max(low, high) < 19900 ? std::max(low, high) : rate;  // at their ends: everything
        for (int k = 0; k <= bins; ++k) {
            const auto i = size_t(k);
            float quiet = 0;
            if (learned) quiet = bands.gain(density, k);
            else {
                quiet = 1.e12f;
                for (const auto& l : lowest) quiet = std::min(quiet, l[i]);
                quiet = quiet < 1.e11f ? 3.2f * quiet : 0;
            }
            late[i] = quiet;
            const float n = over * quiet, r = echo[i] = fade * echo[i] + fed * past[size_t(tail)][i], bad = n + r;
            float g = 1;
            const float hz = float(k) * width;
            if (bad > 1.e-13f && hz >= from && hz <= to) {
                const float hope = std::max(level[i] / bad - 1, 0.f), prior = keep * before[i] / bad + (1 - keep) * hope;
                g = prior / (1 + prior);
                const float floor = std::sqrt((n * least + r * leastRoom) / bad);
                before[i] = g * g * level[i];
                g = std::max(g, floor);
            } else before[i] = level[i];
            gain[i] = g;
            past[size_t(tail)][i] = before[i];
        }
        std::rotate(past.begin(), past.begin() + tail, past.begin() + tail + 1);  // swaps the buffers, the newest comes first
        float left = gain[0];
        for (int k = 0; k <= bins; ++k) {
            const auto i = size_t(k);
            const float mine = gain[i], g = std::max(mine, 0.25f * left + 0.5f * mine + 0.25f * gain[std::min(i + 1, size_t(bins))]);  // no lonely holes, and tones keep their peak
            left = mine;
            const auto b = size_t(std::clamp(bands.place[i] + 0.5f, 0.f, float(Bands::count - 1)));
            cut[b] += g, weight[b] += 1;
            spectral.scale(z, k, g, g);
        }
        // For the picture, in the same scale as the line of the noise.
        for (int b = 0; b < Bands::count; ++b) {
            const int first_ = std::clamp(int(bands.edge[size_t(b)] + 0.5f), 1, bins), last = std::clamp(int(bands.edge[size_t(b) + 1] + 0.5f), first_, bins);
            float a = 0, q = 0;
            for (int k = first_; k <= last; ++k) a += level[size_t(k)], q += late[size_t(k)];
            const float many = float(last - first_ + 1);
            input[size_t(b)] = 10 * std::log10(a / many * unit() + 1.e-12f) + 6;
            line[size_t(b)] = 10 * std::log10(q / many * unit() + 1.e-12f) + 6;
            cut[size_t(b)] = weight[size_t(b)] > 0 ? -20 * std::log10(std::max(1.e-4f, cut[size_t(b)] / weight[size_t(b)])) : b ? cut[size_t(b) - 1] : 0;
        }
        Shown::put(shown.level, input), Shown::put(shown.key, line), Shown::put(shown.cut, cut);
        shown.keyed = noise > 0.001f;
    }
    void render(float* l, float* r, int n) override {
        int found = 0;
        for (int i = 0; i < n; ++i) {
            float x[2]{l[i], r[i]};
            for (int c = 0; c < 2; ++c) {
                double y = double(x[c]);
                for (auto& t : tones) {
                    if (t.gain <= 0) { t.z[c] = 0; continue; }
                    const double slow = 1 - std::abs(t.turn);
                    t.z[c] = t.z[c] * t.turn + slow * y;
                    y -= t.gain * 2 * t.z[c].real();
                }
                x[c] = click[size_t(c)].push(float(y), clicks, longest, c * click[0].hop / 2, found);
            }
            const auto y = spectral.push({x[0], x[1]}, {}, false, [this](auto* z, auto*) { change(z); });
            l[i] = y.left, r[i] = y.right;
        }
        if (found) repaired.fetch_add(found, std::memory_order_relaxed);
    }

    // ------------------------------------------------------------------ window
    struct Teacher final : Display {
        AudioRepair& owner;
        juce::TextButton learn{"Learn Noise"}, forget{"Forget"};
        juce::String text;
        Teacher(Editor& e, AudioRepair& o) : Display(e), owner(o) {
            help = "Play a part with nothing but the noise, press Learn, wait a second or more and press it again.";
            for (auto* b : {&learn, &forget}) addAndMakeVisible(*b), b->setHelpText(help);
            learn.onClick = [this] {
                auto& l = owner.learning;
                if (!learn.getToggleState()) { l.count = 0, l.on = true, learn.setToggleState(true, juce::dontSendNotification); return; }
                l.on = false, learn.setToggleState(false, juce::dontSendNotification);
                if (l.count.load() < 8) { editor.tell("Heard too little. Start the playback first and let it learn for a second."); return; }
                editor.remember();
                for (int p = 0; p < kProfile; ++p) editor.edit(*editor.find("profile" + juce::String(p + 1)), std::clamp(l.mean[size_t(p)].load(), -140.f, 0.f));
                editor.edit(*editor.find("noiseFrom"), 1);
                editor.tell("Learned. The amber line is the noise that will be removed.");
            };
            forget.onClick = [this] {
                editor.remember();
                for (int p = 0; p < kProfile; ++p) editor.edit(*editor.find("profile" + juce::String(p + 1)), -140);
                editor.edit(*editor.find("noiseFrom"), 0);
            };
        }
        ~Teacher() override { owner.learning.on = false; }
        void resized() override { auto row = getLocalBounds(); learn.setBounds(row.removeFromLeft(124)), row.removeFromLeft(6), forget.setBounds(row.removeFromLeft(74)); }
        void refresh() override {
            const int found = owner.repaired.load();
            const bool empty = editor.find("noiseFrom")->get() > 0.5f && editor.find("profile20")->get() < -138;
            auto now = learn.getToggleState() ? "Listening to the noise, " + juce::String(float(owner.learning.count.load()) * float(owner.spectral.hop) / owner.rate, 1) + " s"
                     : empty ? juce::String("No noise learned yet. Press Learn while only the noise can be heard.") : juce::String();
            if (editor.find("clicks")->get() > 0.001f) now += (now.isEmpty() ? "" : "      ") + juce::String(found) + (found == 1 ? " click repaired" : " clicks repaired");
            if (now != text) text = now, repaint();
        }
        void paint(juce::Graphics& g) override { write(g, getLocalBounds().withTrimmedLeft(218), text, 14, juce::Colour(kAmber), juce::Justification::centredLeft); }
    };
    Design design() const override {
        return {1000, 640, {
            {"Blue: the sound. Amber: the noise in it. Green, from the top: what is taken away", {16, 64, 968, 288}, kCyan, {}},
            {"Hum", {16, 364, 346, 114}, kAmber, {"hum", "mains", "harmonics"}, 3},
            {"Clicks", {374, 364, 232, 114}, kViolet, {"clicks", "clickLength"}, 2},
            {"Noise", {618, 364, 366, 114}, kCyan, {"noise", "noiseFrom", "calm"}, 3},
            {"Room", {16, 490, 232, 114}, kMint, {"room", "roomLength"}, 2},
            {"Range for noise and room", {260, 490, 346, 114}, kBlue, {"low", "high"}, 2},
            {"Output", {618, 490, 366, 114}, kAmber, {"listen", "mix", "level"}, 3},
        }, {}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<SpectrumView>(e, shown, std::vector<std::pair<float, juce::String>>{}, "Drag the edges to leave low or high sounds alone."), {28, 90, 944, 218});
        e.show(std::make_unique<Teacher>(e, *this), {28, 316, 944, 28});
    }
    std::vector<Preset> presets() const override {
        return {
            {"Voice/Quiet Room", {}},
            {"Voice/Interview with Fan Noise", {{"noise", 0.6}, {"calm", 0.7}, {"room", 0.25}, {"low", 60}}},
            {"Voice/Echoing Kitchen", {{"noise", 0.3}, {"room", 0.65}, {"roomLength", 0.7}}},
            {"Voice/Church Hall", {{"noise", 0.25}, {"room", 0.8}, {"roomLength", 2.2}}},
            {"Instruments/Humming Amp", {{"hum", 1}, {"harmonics", 16}, {"noise", 0.3}, {"calm", 0.8}}},
            {"Instruments/Only the Hum", {{"hum", 1}, {"harmonics", 6}, {"noise", 0}}},
            {"Transfer/Old Record", {{"clicks", 0.6}, {"clickLength", 0.8}, {"noise", 0.35}, {"calm", 0.9}, {"hum", 0.8}, {"harmonics", 4}}},
            {"Transfer/Cassette", {{"clicks", 0}, {"noise", 0.4}, {"calm", 0.85}, {"low", 900}}},
            {"Transfer/Digital Clicks", {{"clicks", 0.7}, {"clickLength", 0.15}, {"noise", 0}}},
            {"Transfer/Old Record 60 Hz", {{"clicks", 0.6}, {"clickLength", 0.8}, {"noise", 0.35}, {"calm", 0.9}, {"hum", 0.8}, {"mains", 1}, {"harmonics", 4}}},
        };
    }
public:
    AudioRepair() : Effect(JucePlugin_Name, {.effect = true, .midi = false}) {
        for (int i = 0; i < kProfile; ++i)
            profile[size_t(i)] = &knob("profile" + juce::String(i + 1), "Noise Profile " + juce::String(i + 1), -140, 0, -140, {.step = 0.01f, .unit = "dB", .help = "One part of the learned noise.", .smooth = false, .automate = false});
        onlyDifference = &listen;
        namePreset("Quiet Room");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::AudioRepair(); }

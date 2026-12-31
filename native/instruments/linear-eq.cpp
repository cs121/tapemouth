// An equaliser that moves no phase: eight bands, each for the whole sound, the middle or the sides. It can also learn
// how another recording is balanced and bring the track there.
#include "mixing.h"

namespace tapemouth {
namespace {
constexpr int kBands = 8, kThirds = 31, kParts = 16;
enum Form { bell, lowShelf, highShelf, lowCut, highCut, forms };
enum Place { all, middle, sides };
constexpr std::array<uint32_t, kBands> kInk{0xffff9d8a, kAmber, 0xffd9e07a, kMint, kCyan, kBlue, kViolet, 0xfff0a0d8};
constexpr float kReach = 18;  // decibels up and down

// Power of one band at a frequency, from the formula of the analogue filter: nothing is squeezed near the top.
float power(int form, float hz, float db, float q, float at) {
    const float w = at / hz, w2 = w * w;
    if (form == lowCut || form == highCut) {  // Q sets the steepness: 0.71 is 12 dB per octave
        const float x = std::pow(form == lowCut ? 1 / std::max(w, 1.e-6f) : w, 5.6568542f * q);
        return 1 / (1 + x);
    }
    if (std::abs(db) < 0.001f) return 1;
    const float a = std::exp(db * 0.0575646273f);  // the root of the gain
    if (form == bell) {
        const float r = (1 - w2) * (1 - w2), n = w * a / q, d = w / (a * q);
        return (r + n * n) / (r + d * d);
    }
    const float slope = a * w2 / (q * q), low = a - w2, high = 1 - a * w2;
    const float shelf = (low * low + slope) / (high * high + slope);  // lifts what lies below
    return form == lowShelf ? a * a * shelf : a * a / shelf;
}
float third(int i) { return 20 * std::exp2(float(i) / 3); }
float thirds(const std::array<const float*, kThirds>& curve, float hz) {
    const float x = std::clamp(3 * std::log2(std::max(hz, 1.f) / 20), 0.f, float(kThirds - 1));
    const int i = std::min(int(x), kThirds - 2);
    const float t = x - float(i), s = t * t * (3 - 2 * t);
    return *curve[size_t(i)] + s * (*curve[size_t(i) + 1] - *curve[size_t(i)]);
}

class LinearEq final : public Effect {
    using Bin = std::complex<float>;
    struct Band { const float *on, *form, *hz, *db, *q, *place; };
    std::array<Band, kBands> bands{};
    std::array<const float*, kThirds> curve{};
    const float& match = knob("match", "Match", 0, 1, 0.7f, {.label = "Match", .help = "How far the track moves towards the balance of the reference."});
    Tap tap;

    // The filter is a symmetric answer of 16 parts. A part of silence before its middle is the delay.
    int part = 0, length = 0, at = 0, line = 0;
    Fft small, large;
    struct Parts { std::vector<float> are, aim, bre, bim; bool cross = false; };  // on the packed spectrum and on its mirror
    Parts filter[2];
    int playing = 0, stage = -1;
    bool ready = false;
    std::vector<Bin> input, frame, answer, kernel;
    std::vector<float> xre, xim, mre, mim;  // spectra of the last blocks and their mirrors
    std::vector<Stereo> output;
    std::vector<int> grid;                  // bins whose gain is calculated, the others lie between them
    std::vector<float> magnitude[2];
    std::array<float, kBands * 6 + kThirds + 1> wanted{}, made{};

    void snapshot(decltype(wanted)& to) const {
        size_t n = 0;
        for (const auto& b : bands) for (const float* p : {b.on, b.form, b.hz, b.db, b.q, b.place}) to[n++] = *p;
        for (const float* p : curve) to[n++] = *p;
        to[n] = match;
    }
    void prepare() override {
        length = 4096;
        while (float(length) < 0.08f * rate) length *= 2;
        part = length / kParts;
        small.prepare(2 * part), large.prepare(length);
        input.assign(size_t(2 * part), {}), frame = input, kernel = input;
        answer.assign(size_t(length), {});
        output.assign(size_t(part), {});
        const auto all_ = size_t(kParts * 2 * part);
        for (auto* v : {&xre, &xim, &mre, &mim}) v->assign(all_, 0);
        for (auto& f : filter) for (auto* v : {&f.are, &f.aim, &f.bre, &f.bim}) v->assign(all_, 0);
        for (auto& m : magnitude) m.assign(size_t(length / 2 + 1), 1);
        grid.clear();
        for (int k = 0; k < length / 2; k += std::max(1, k / 128)) grid.push_back(k);
        grid.push_back(length / 2);
        tap.prepare(rate);
        setLatencySamples(length / 2 + part);
    }
    void silence() override {
        if (!part) return;
        std::fill(input.begin(), input.end(), Bin{});
        std::fill(output.begin(), output.end(), Stereo{});
        for (auto* v : {&xre, &xim}) std::fill(v->begin(), v->end(), 0.f);
        for (auto* v : {&mre, &mim}) std::fill(v->begin(), v->end(), 0.f);
        at = line = 0, ready = false;
        snapshot(made);
        for (stage = 0; stage >= 0;) design(filter[playing]);
        ready = false;
        tap.clear();
    }
    void control() override {
        if (!part) return;
        if (stage < 0 && !ready) {
            snapshot(wanted);
            if (wanted != made) made = wanted, stage = 0;
        }
        if (stage >= 0) design(filter[1 - playing]);  // a little at a time: a short block must not carry all of it
    }
    void design(Parts& f) {
        if (stage < 2) {
            const bool side = stage == 1;
            auto& m = magnitude[stage];
            const float unit = rate / float(length);
            int before = 0;
            for (const int k : grid) {
                const float hz = float(k) * unit;
                float p = 1;
                for (int b = 0; b < kBands; ++b) {
                    const float* v = &made[size_t(6 * b)];
                    if (v[0] > 0.5f && (v[5] < 0.5f || (v[5] > 1.5f) == side)) p *= power(int(v[1]), v[2], v[3], v[4], hz);
                }
                p = std::sqrt(p) * gainOf(made.back() * thirds(curve, hz));
                m[size_t(k)] = p;
                for (int i = before + 1; i < k; ++i) m[size_t(i)] = m[size_t(before)] + (p - m[size_t(before)]) * float(i - before) / float(k - before);
                before = k;
            }
        } else if (stage == 2) {
            for (int k = 0; k < length; ++k) {
                const auto i = size_t(std::min(k, length - k));
                answer[size_t(k)] = {magnitude[0][i], magnitude[1][i]};
            }
            large.run(answer.data(), true);
            f.cross = magnitude[0] != magnitude[1];
        } else {
            const int p = stage - 3, half = length / 2;
            for (int i = 0; i < 2 * part; ++i) {
                if (i >= part) { kernel[size_t(i)] = {}; continue; }
                const int n = p * part + i;
                const float x = float(n - half) / float(half), w = std::cos(tau / 4 * x);
                kernel[size_t(i)] = answer[size_t((n + half) & (length - 1))] * (w * w / float(length) / float(2 * part));
            }
            small.run(kernel.data(), false);
            const auto from = size_t(p * 2 * part);
            for (int k = 0; k < 2 * part; ++k) {
                const Bin z = kernel[size_t(k)], y = std::conj(kernel[size_t((2 * part - k) & (2 * part - 1))]);
                const Bin m = 0.5f * (z + y), s = Bin(0, -0.5f) * (z - y), a = 0.5f * (m + s), b = 0.5f * (m - s);
                f.are[from + size_t(k)] = a.real(), f.aim[from + size_t(k)] = a.imag(), f.bre[from + size_t(k)] = b.real(), f.bim[from + size_t(k)] = b.imag();
            }
        }
        if (++stage == 3 + kParts) stage = -1, ready = true;
    }
    void sum(const Parts& f) {
        const int n = 2 * part;
        std::fill(frame.begin(), frame.end(), Bin{});
        auto* y = reinterpret_cast<float*>(frame.data());
        for (int p = 0; p < kParts; ++p) {
            const auto from = size_t(((line - p + kParts) % kParts) * n), to = size_t(p * n);
            const auto add = [&](const float* a, const float* b, const float* c, const float* d) {
                for (int k = 0; k < n; ++k) {
                    y[2 * k] += a[k] * c[k] - b[k] * d[k];
                    y[2 * k + 1] += a[k] * d[k] + b[k] * c[k];
                }
            };
            add(&xre[from], &xim[from], &f.are[to], &f.aim[to]);
            if (f.cross) add(&mre[from], &mim[from], &f.bre[to], &f.bim[to]);
        }
        small.run(frame.data(), true);
    }
    void block() {
        line = (line + 1) % kParts;
        const int n = 2 * part;
        std::copy(input.begin(), input.end(), frame.begin());
        small.run(frame.data(), false);
        const auto from = size_t(line * n);
        for (int k = 0; k < n; ++k) {
            const Bin a = frame[size_t(k)], b = frame[size_t((n - k) & (n - 1))];
            xre[from + size_t(k)] = a.real(), xim[from + size_t(k)] = a.imag(), mre[from + size_t(k)] = b.real(), mim[from + size_t(k)] = -b.imag();
        }
        std::copy(input.begin() + part, input.end(), input.begin());
        const auto take = [&](int i) { const Bin y = frame[size_t(part + i)]; return Stereo{y.real() + y.imag(), y.real() - y.imag()}; };
        sum(filter[playing]);
        for (int i = 0; i < part; ++i) output[size_t(i)] = take(i);
        if (!ready) return;
        ready = false;
        playing = 1 - playing;
        sum(filter[playing]);
        for (int i = 0; i < part; ++i) {
            const auto y = take(i);
            auto& x = output[size_t(i)];
            const float t = (float(i) + 0.5f) / float(part);
            x = {x.left + t * (y.left - x.left), x.right + t * (y.right - x.right)};
        }
    }
    void render(float* l, float* r, int n) override {
        for (int i = 0; i < n; ++i) {
            tap.put(Tap::before, i, l[i], r[i]);
            if (key[0]) tap.put(Tap::chain, i, key[0][blockOffset + i], key[1][blockOffset + i]);
            const auto y = output[size_t(at)];
            input[size_t(part + at)] = {0.5f * (l[i] + r[i]), 0.5f * (l[i] - r[i])};
            l[i] = y.left, r[i] = y.right;
            tap.put(Tap::after, i, l[i], r[i]);
            if (++at == part) at = 0, block();
        }
        tap.keyed.store(key[0] != nullptr, std::memory_order_relaxed);
        tap.done(n);
    }

    // What was learned, for the window. It stays while the plug-in is loaded, the resulting curve belongs to the project.
    struct Learned {
        std::array<double, kThirds> own{}, other{};
        int ownFrames = 0, otherFrames = 0;
        juce::String file;
    } learned;

    class Picture final : public Pane {
        LinearEq& owner;
        Scan scan;
        Scan::Row in{}, out{};
    public:
        Picture(Editor& e, LinearEq& o) : Pane(e), owner(o) {
            help = "Drag a point: sideways the frequency, up and down the gain. The wheel changes its width, a double-click switches it on or off. Grey is the input, blue the output.";
            in.fill(-120), out.fill(-120);
            for (int i = 0; i < kBands; ++i) {
                const auto id = "band" + juce::String(i + 1);
                handles.push_back({.x = id + "Freq", .y = id + "Gain", .top = kReach, .bottom = -kReach, .colour = kInk[size_t(i)], .name = juce::String(i + 1), .wheel = id + "Q", .toggle = id + "On"});
            }
            chosen = e.pad;
        }
        void picked(int i) override { editor.choose(i); }
        void padChanged() override { chosen = editor.pad; }
        void refresh() override {
            scan.read(owner.tap, Tap::before, Tap::after);
            scan.show(in, owner.tap.rate, false), scan.show(out, owner.tap.rate, true);
            repaint();
        }
        juce::Path line(bool side) const {
            juce::Path p;
            for (int x = 0; x <= getWidth(); x += 2) {
                const float hz = along(float(x));
                float y = 1;
                for (int b = 0; b < kBands; ++b) {
                    const auto id = "band" + juce::String(b + 1);
                    const float place = value(id + "Place");
                    if (value(id + "On") > 0.5f && (place < 0.5f || (place > 1.5f) == side)) y *= power(int(value(id + "Shape")), value(id + "Freq"), value(id + "Gain"), value(id + "Q"), hz);
                }
                const float db = 10 * std::log10(y + 1.e-9f) + value("match") * thirds(owner.curve, hz);
                const juce::Point<float> at(float(x), std::clamp(slide(db, kReach, -kReach, float(getHeight())), -4.f, float(getHeight()) + 4));
                if (x) p.lineTo(at); else p.startNewSubPath(at);
            }
            return p;
        }
        void paint(juce::Graphics& g) override {
            grid(g);
            for (const int db : {-12, -6, 0, 6, 12}) {
                const float y = slide(float(db), kReach, -kReach, float(getHeight()));
                g.setColour(juce::Colour(kLine).withAlpha(db ? 0.5f : 1.f));
                g.drawHorizontalLine(juce::roundToInt(y), 2, float(getWidth()) - 2);
                write(g, {getWidth() - 38, juce::roundToInt(y) - 14, 32, 13}, (db > 0 ? "+" : "") + juce::String(db), 11, juce::Colour(kQuiet), juce::Justification::centredRight);
            }
            level(g, in, kQuiet, false), level(g, out, kBlue, true);
            const juce::Graphics::ScopedSaveState state(g);
            g.reduceClipRegion(getLocalBounds().reduced(1));
            bool two = false;
            for (int b = 1; b <= kBands; ++b) two |= value("band" + juce::String(b) + "On") > 0.5f && value("band" + juce::String(b) + "Place") > 0.5f;
            if (two) {
                g.setColour(juce::Colour(kViolet));
                g.strokePath(line(true), juce::PathStrokeType(2));
                write(g, {12, 8, 200, 15}, "White: middle   Violet: sides", 12, juce::Colour(kQuiet), juce::Justification::centredLeft);
            }
            g.setColour(juce::Colour(kText));
            g.strokePath(line(false), juce::PathStrokeType(2.2f));
            points(g);
        }
    };

    // Listens to the track and to the reference while the window is open and draws the difference.
    class Matcher final : public Display {
        LinearEq& owner;
        juce::TextButton file{"Reference..."}, learn{"Learn"}, clear{"Clear"};
        std::unique_ptr<juce::FileChooser> chooser;
        Scan scan;
        int ticks = 0;
        juce::String shown;
        static float width() { return 1.12246f; }  // half a third octave
        void listen() {
            auto& l = owner.learned;
            const float hz = owner.tap.rate;
            scan.read(owner.tap, Tap::before, Tap::chain);
            const bool chain = l.file.isEmpty() && owner.tap.keyed.load();
            std::array<double, kThirds> a, b;
            double loudA = 0, loudB = 0;
            for (int i = 0; i < kThirds; ++i) {
                loudA += a[size_t(i)] = scan.between(third(i) / width(), third(i) * width(), hz, false);
                loudB += b[size_t(i)] = scan.between(third(i) / width(), third(i) * width(), hz, true);
            }
            if (loudA > 1.e-6) { ++l.ownFrames; for (size_t i = 0; i < kThirds; ++i) l.own[i] += a[i]; }  // pauses teach nothing
            if (chain && loudB > 1.e-6) { ++l.otherFrames; for (size_t i = 0; i < kThirds; ++i) l.other[i] += b[i]; }
        }
        void draw() {
            const auto v = difference(owner.learned.own, owner.learned.ownFrames, owner.learned.other, owner.learned.otherFrames);
            for (int i = 0; i < kThirds; ++i) {
                auto& p = *editor.find("match" + juce::String(i + 1));
                p.beginChangeGesture();
                p.setValueNotifyingHost(p.convertTo0to1(v[size_t(i)]));
                p.endChangeGesture();
            }
        }
        void read(const juce::File& from) {
            const auto name = owner.analyse(from);
            editor.tell(name.isEmpty() ? "Could not read " + from.getFileName() : "Play the track and press Learn");
        }
    public:
        Matcher(Editor& e, LinearEq& o) : Display(e), owner(o) {
            help = "Choose a recording as reference, or a side chain. Then play this track and press Learn: the balance moves towards the reference.";
            for (auto* b : {&file, &learn, &clear}) addAndMakeVisible(*b), b->setHelpText(help);
            file.onClick = [this] {
                using F = juce::FileBrowserComponent;
                chooser = std::make_unique<juce::FileChooser>("Choose a reference", juce::File{}, "*.wav;*.aif;*.aiff;*.flac");
                chooser->launchAsync(F::openMode | F::canSelectFiles, [self = juce::Component::SafePointer<Matcher>(this)](const auto& dialog) {
                    if (self && dialog.getResult().existsAsFile()) self->read(dialog.getResult());
                });
            };
            learn.onClick = [this] {
                auto& l = owner.learned;
                if (learn.getToggleState()) { learn.setToggleState(false, juce::dontSendNotification); return; }
                if (l.file.isEmpty() && !owner.tap.keyed.load()) { editor.tell("Choose a reference or a side chain first"); return; }
                l.own.fill(0), l.ownFrames = 0;
                if (l.file.isEmpty()) l.other.fill(0), l.otherFrames = 0;
                editor.remember();
                learn.setToggleState(true, juce::dontSendNotification);
            };
            clear.onClick = [this] {
                learn.setToggleState(false, juce::dontSendNotification);
                owner.learned = {};
                editor.remember();
                draw();
            };
        }
        void resized() override {
            auto box = getLocalBounds();
            file.setBounds(box.removeFromTop(28));
            box.removeFromTop(5);
            auto row = box.removeFromTop(28);
            clear.setBounds(row.removeFromRight(54));
            learn.setBounds(row.withTrimmedRight(5));
        }
        void paint(juce::Graphics& g) override { write(g, getLocalBounds().removeFromBottom(20), shown, 12, juce::Colour(kQuiet), juce::Justification::centred); }
        void refresh() override {
            const auto& l = owner.learned;
            if (learn.getToggleState()) {
                listen();
                if (++ticks % 12 == 0 && l.ownFrames > 10 && l.otherFrames > 0) draw();
            }
            const auto now = learn.getToggleState() ? "Learning, " + juce::String(l.ownFrames / 30) + " s" : l.file.isNotEmpty() ? l.file : owner.tap.keyed.load() ? juce::String("Side chain") : juce::String("No reference");
            if (now != shown) shown = now, repaint();
        }
    };
    Design design() const override {
        return {1000, 560, {
            {"Equaliser without phase shift", {16, 64, 968, 316}, kCyan, {}},
            {"Band #", {16, 392, 524, 132}, kCyan, {"band#On", "band#Shape", "band#Freq", "band#Gain", "band#Q", "band#Place"}, 6},
            {"Match", {552, 392, 268, 132}, kViolet, {"match"}, 3},
            {"Output", {832, 392, 152, 132}, kAmber, {"mix", "level"}, 2},
        }, {}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<Picture>(e, *this), {28, 90, 944, 280});
        e.show(std::make_unique<Matcher>(e, *this), {650, 424, 158, 92});
    }
    struct Tune { int band; int form; double hz, db, q; int place = all; };
    static Values bandsOf(std::initializer_list<Tune> list, Values more = {}) {
        for (const auto& t : list) {
            const auto id = "band" + juce::String(t.band);
            more.insert(more.end(), {{id + "On", 1}, {id + "Shape", t.form}, {id + "Freq", t.hz}, {id + "Gain", t.db}, {id + "Q", t.q}, {id + "Place", t.place}});
        }
        return more;
    }
    std::vector<Preset> presets() const override {
        return {
            {"Mix/Flat", {}},
            {"Mix/Clear View", bandsOf({{1, lowCut, 28, 0, 1.4}, {3, bell, 260, -2, 0.8}, {6, bell, 3200, 1.2, 0.7}, {7, highShelf, 10000, 1.5, 0.7}})},
            {"Mix/Less Mud", bandsOf({{1, lowCut, 35, 0, 0.71}, {3, bell, 240, -3.5, 0.9}, {4, bell, 480, -1.5, 1}})},
            {"Master/Gentle Smile", bandsOf({{2, lowShelf, 90, 1.5, 0.6}, {4, bell, 600, -1, 0.5}, {7, highShelf, 9000, 1.8, 0.6}})},
            {"Master/Firm Middle", bandsOf({{1, lowCut, 120, 0, 0.71, sides}, {3, bell, 220, -1.5, 0.8, sides}, {5, bell, 1800, 1, 0.6, middle}})},
            {"Master/Wide Air", bandsOf({{1, lowCut, 100, 0, 0.71, sides}, {7, highShelf, 7500, 3, 0.6, sides}, {6, bell, 3000, -1, 0.8, middle}})},
            {"Voice/Clear Voice", bandsOf({{1, lowCut, 90, 0, 1.4}, {3, bell, 300, -3, 1}, {6, bell, 4200, 2.5, 0.8}, {7, highShelf, 11000, 2, 0.7}})},
            {"Instruments/Acoustic Guitar", bandsOf({{1, lowCut, 80, 0, 1}, {3, bell, 190, -4, 1.4}, {5, bell, 1500, -1.5, 1}, {7, highShelf, 8000, 2.5, 0.7}})},
            {"Drums/Kit in Shape", bandsOf({{2, lowShelf, 75, 2.5, 0.8}, {4, bell, 420, -4, 0.8}, {6, bell, 4500, 2, 0.8}})},
            {"Vintage/Warm Desk", bandsOf({{2, lowShelf, 110, 2.5, 0.5}, {5, bell, 900, 0.8, 0.4}, {7, highShelf, 6500, -2, 0.5}, {8, highCut, 16000, 0, 0.5}})},
            {"Vintage/Old Record", bandsOf({{1, lowCut, 130, 0, 0.9}, {5, bell, 1100, 3, 0.6}, {8, highCut, 6500, 0, 1}})},
            {"Vintage/Telephone Line", bandsOf({{1, lowCut, 380, 0, 2.8}, {5, bell, 1500, 5, 0.9}, {8, highCut, 3400, 0, 2.8}})},
            {"Modern/Club Curve", bandsOf({{1, lowCut, 26, 0, 1.4}, {2, lowShelf, 65, 3, 0.8}, {4, bell, 380, -3, 0.7}, {7, highShelf, 9500, 2.5, 0.7}})},
            {"Modern/Bright Pop", bandsOf({{1, lowCut, 32, 0, 1.4}, {3, bell, 280, -2, 0.8}, {6, bell, 5000, 1.5, 0.7}, {7, highShelf, 12000, 3.5, 0.6}})},
            {"Modern/Steep Split", bandsOf({{1, lowCut, 150, 0, 6}, {8, highCut, 12000, 0, 6}})},
        };
    }
public:
    // Levels per third octave of a whole recording, from up to 240 places in it.
    juce::String analyse(const juce::File& from) {
        juce::AudioFormatManager formats;
        formats.registerBasicFormats();
        const std::unique_ptr<juce::AudioFormatReader> reader(formats.createReaderFor(from));
        if (!reader || reader->sampleRate < 8000 || reader->lengthInSamples < 2048) return {};
        int n = 4096;
        while (n < 0.08 * reader->sampleRate && n < 32768) n *= 2;
        Scan scan;
        scan.window(n);
        juce::AudioBuffer<float> piece(2, n);
        Learned l;
        const auto last = std::max<juce::int64>(0, reader->lengthInSamples - n);
        const int places = int(std::clamp<juce::int64>(last / n + 1, 1, 240));
        for (int p = 0; p < places; ++p) {
            piece.clear();
            if (!reader->read(&piece, 0, int(std::min<juce::int64>(n, reader->lengthInSamples)), places > 1 ? last * p / (places - 1) : 0, true, true)) return {};
            for (int i = 0; i < n; ++i) {
                const float x = 0.5f * (piece.getSample(0, i) + piece.getSample(1, i));
                scan.frame[size_t(i)] = {std::isfinite(x) ? x * (0.5f - 0.5f * std::cos(tau * float(i) / float(n))) : 0.f, 0};
            }
            scan.fft.run(scan.frame.data(), false);
            double loud = 0;
            std::array<double, kThirds> now;
            for (int i = 0; i < kThirds; ++i) loud += now[size_t(i)] = scan.between(third(i) / 1.12246f, third(i) * 1.12246f, float(reader->sampleRate), false);
            if (loud < 1.e-6) continue;
            ++l.otherFrames;
            for (size_t i = 0; i < kThirds; ++i) l.other[i] += now[i];
        }
        if (!l.otherFrames) return {};
        l.file = from.getFileName();
        learned = l;
        return l.file;
    }
    // From one balance to the other, smooth, and without a change of the loudness.
    static std::array<float, kThirds> difference(const std::array<double, kThirds>& own, int ownFrames, const std::array<double, kThirds>& other, int otherFrames) {
        std::array<float, kThirds> d{}, v{};
        if (!ownFrames || !otherFrames) return v;
        float mean = 0;
        for (size_t i = 0; i < kThirds; ++i) {
            const double a = own[i] / ownFrames, b = other[i] / otherFrames;
            d[i] = 10 * float(std::log10((b + 1.e-9) / (a + 1.e-9)));  // both rest on the same floor: no lift where nothing is
            if (i >= 7 && i < 27) mean += d[i] / 20;
        }
        for (int i = 0; i < kThirds; ++i) {
            const auto beside = [&](int k) { return d[size_t(std::clamp(k, 0, kThirds - 1))] - mean; };
            v[size_t(i)] = std::clamp(0.4f * beside(i) + 0.22f * (beside(i - 1) + beside(i + 1)) + 0.08f * (beside(i - 2) + beside(i + 2)), -12.f, 12.f);
        }
        return v;
    }
    LinearEq() : Effect(JucePlugin_Name, {.effect = true, .key = true, .midi = false}) {
        constexpr std::array<float, kBands> places{30, 90, 220, 500, 1200, 3500, 9000, 17000};
        constexpr std::array<int, kBands> start{lowCut, lowShelf, bell, bell, bell, bell, highShelf, highCut};
        for (int i = 0; i < kBands; ++i) {
            const auto id = "band" + juce::String(i + 1), name = "Band " + juce::String(i + 1);
            auto& b = bands[size_t(i)];
            b.on = &knob(id + "On", name + " On", 0, 1, i > 0 && i < kBands - 1 ? 1.f : 0.f, {.label = "On", .help = "Switches this band. A double-click on its point does the same.", .choices = kOffOn});
            b.form = &knob(id + "Shape", name + " Shape", 0, forms - 1, float(start[size_t(i)]), {.label = "Shape", .help = "A bell around the frequency, a shelf to one side of it, or a cut.", .choices = {"Bell", "Low Shelf", "High Shelf", "Low Cut", "High Cut"}});
            b.hz = &knob(id + "Freq", name + " Frequency", 20, 20000, places[size_t(i)], {.step = 0.1f, .skew = 0.25f, .label = "Frequency", .unit = "Hz", .help = "Where this band works."});
            b.db = &knob(id + "Gain", name + " Gain", -kReach, kReach, 0, {.step = 0.1f, .label = "Gain", .unit = "dB", .help = "Up or down. A cut does not use it."});
            b.q = &knob(id + "Q", name + " Q", 0.2f, 12, 0.71f, {.skew = 0.35f, .label = "Q", .help = "High is narrow. For a cut it is the steepness: 0.71 falls by 12 dB per octave, 2.8 by 48 dB.",
                                                          .text = [](float v) { return juce::String(v, 2); }});
            b.place = &knob(id + "Place", name + " Place", 0, 2, 0, {.label = "Place", .help = "Works on the whole sound, only on its middle or only on its sides.", .choices = {"Stereo", "Middle", "Sides"}});
        }
        for (int i = 0; i < kThirds; ++i)
            curve[size_t(i)] = &knob("match" + juce::String(i + 1), "Match " + juce::String(i + 1), -12, 12, 0, {.step = 0.01f, .unit = "dB", .help = "One third octave of the learned difference.", .smooth = false, .automate = false});
        namePreset("Flat");
        addMotion();
    }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::LinearEq(); }

#include "drone-reels.h"
#include "editor.h"

using namespace tapemouth;

namespace {
const juce::StringArray kLengths{"1/4 bar", "1/2 bar", "1 bar", "2 bars", "4 bars", "8 bars", "16 bars"};

// Seamless four-second loops, tuned to 110 Hz: every partial completes whole turns.
const std::array<SamplePtr, 5>& sources() {
    static const auto all = [] {
        std::array<SamplePtr, 5> made;
        const char* names[] = {"Pad", "Strings", "Choir", "Glass", "Wind"};
        for (size_t k = 0; k < made.size(); ++k) {
            auto s = std::make_shared<Sample>();
            s->name = names[k];
            s->rate = 44100;
            const int size = s->rate * 4;
            s->data.setSize(k == 0 ? 1 : 2, size);
            s->data.clear();
            Random random;
            static const auto curve = [] {
                std::array<float, 4097> table;
                for (size_t i = 0; i < table.size(); ++i) table[i] = std::sin(tau * float(i) / 4096);
                return table;
            }();
            const auto look = [](double turns) {
                const double x = (turns - std::floor(turns)) * 4096;
                const int i = int(x);
                return curve[size_t(i)] + (curve[size_t(i) + 1] - curve[size_t(i)]) * float(x - i);
            };
            const auto partial = [&](int channel, int turns, float gain, float phase, float sway = 0, int swayTurns = 1) {
                auto* p = s->data.getWritePointer(channel);
                const double step = double(turns) / size, slow = double(swayTurns) / size, offset = double(phase / tau);
                if (sway == 0) for (int i = 0; i < size; ++i) p[i] += gain * look(step * i + offset);
                else for (int i = 0; i < size; ++i) p[i] += gain * look(step * i + offset + double(sway / tau * look(slow * i + offset)));
            };
            if (k == 0) {
                auto* p = s->data.getWritePointer(0);
                for (int i = 0; i < size; ++i) {
                    const float m = tau * float(i) / float(size), x = m * 440;
                    p[i] = 0.4f * std::sin(x + 0.18f * std::sin(m)) + 0.24f * std::sin(2 * x)
                         + (0.1f + 0.04f * std::cos(m)) * std::sin(3 * x + 0.4f)
                         + 0.1f * std::sin(4 * x + 0.24f * std::cos(2 * m)) + 0.07f * std::sin(7 * x) + 0.04f * std::sin(11 * x);
                }
            } else for (int c = 0; c < 2; ++c) {
                if (k == 1)  // three slightly detuned players per channel
                    for (int player = 0; player < 3; ++player)
                        for (int h = 1; h <= 24; ++h)
                            partial(c, 440 * h + (player - 1) * h + (c ? player : -player), 0.21f / float(h), tau * random.unit(), 0.5f, 3 + player);
                if (k == 2)  // harmonics under the formants of an "ah"
                    for (int h = 1; h <= 34; ++h) {
                        const float hz = 110.f * float(h);
                        const auto formant = [&](float at, float width) { const float d = (hz - at) / width; return std::exp(-d * d); };
                        const float gain = 0.05f / float(h) + 0.3f * formant(650, 130) + 0.17f * formant(1080, 150) + 0.05f * formant(2650, 260);
                        for (int voice = 0; voice < 2; ++voice)
                            partial(c, 440 * h + (voice ? h / 2 + 1 : -(h / 3)), 0.55f * gain, tau * random.unit(), 0.7f, 5 + 2 * voice + c);
                    }
                if (k == 3) {
                    const float modes[] = {1, 2.76f, 5.4f, 8.93f, 13.34f};
                    for (int m = 0; m < 5; ++m)
                        for (int beat = 0; beat < 2; ++beat)
                            partial(c, int(440 * modes[m]) + beat * (2 + m + c), 0.26f / float(1 + m), tau * random.unit());
                }
                if (k == 4) {  // noise between two one-pole filters, run twice so that the end meets the start
                    std::vector<float> white(static_cast<size_t>(size));
                    for (auto& x : white) x = random.bipolar();
                    float low = 0, lower = 0, rumble = 0;
                    auto* p = s->data.getWritePointer(c);
                    for (int i = 0; i < 2 * size; ++i) {
                        low += 0.16f * (white[size_t(i % size)] - low);
                        lower += 0.16f * (low - lower);
                        rumble += 0.012f * (lower - rumble);
                        p[i % size] = lower - rumble;
                    }
                }
            }
            const float peak = s->data.getMagnitude(0, size);
            s->data.applyGain((k == 0 ? 0.85f : 0.8f) / std::max(0.01f, peak));
            made[k] = std::move(s);
        }
        return made;
    }();
    return all;
}
}

class EuclideanDrone final : public Instrument {
    const float& sourceKind = knob("source", "Source", 0, 4, 0, {.help = "Built-in sound that the grains are cut from. A loaded file replaces it.",
                                   .choices = {"Pad", "Strings", "Choir", "Glass", "Wind"}});
    const float& reel = knob("reel", "Reel", 0, 10, 0, {.help = "Ten more sources, old tapes and new rhythms. They sound instead of the one on the left.", .choices = kReels});
    const float& start = knob("start", "Source start", 0, 0.99f, 0, {.label = "Start", .help = "Where the used part of the source begins.", .smooth = false});
    const float& end = knob("end", "Source end", 0.01f, 1, 1, {.label = "End", .help = "Where the used part of the source ends.", .smooth = false});
    const float& position = knob("position", "Position", 0, 1, 0, {.help = "Offset of the read position inside the source."});
    const float& tuning = knob("pitch", "Pitch", -24, 24, 0, {.step = 0.1f, .unit = "st", .help = "Transposes everything that sounds."});
    const float& reverse = knob("reverse", "Reverse", 0, 1, 0, {.help = "Plays every grain backwards.", .choices = kOffOn});

    const float& grainSize = knob("grainSize", "Grain size", 5, 750, 450, {.step = 1, .skew = 0.5f, .label = "Size", .unit = "ms", .help = "Short grains sound rough, long ones smooth."});
    const float& density = knob("density", "Grain density", 1, 160, 14, {.step = 1, .skew = 0.5f, .label = "Density", .unit = "/ s", .help = "New grains per second."});
    const float& spray = knob("spray", "Spray", 0, 5, 0.04f, {.skew = 0.4f, .unit = "s", .help = "Scatters the read position."});
    const float& spread = knob("spread", "Pitch spread", 0, 12, 0, {.skew = 0.5f, .label = "Detune", .unit = "st", .help = "Random detuning per grain."});
    const float& pan = knob("pan", "Pan spread", 0, 1, 0.3f, {.label = "Width", .help = "Random stereo position per grain."});
    const float& shape = knob("shape", "Window", 0, 1, 0, {.help = "Soft fades grains in and out smoothly, Triangle is a little sharper.", .choices = {"Soft", "Triangle"}});

    const float& harmony = knob("harmony", "Harmony", 0, 5, 0, {.help = "Grains also sound on other notes of this chord or scale.", .choices = {"Off", "Oct", "5th", "Major", "Minor", "Penta"}});
    const float& harmonyMix = knob("harmonyMix", "Harmony amount", 0, 1, 0.5f, {.label = "Amount", .help = "How many grains leave the played note for the harmony."});

    const float& cutoff = knob("cutoff", "Cutoff", 20, 20000, 800, {.step = 1, .skew = 0.3f, .unit = "Hz", .help = "Low-pass filter between two hits of the Filter lane."});
    const float& resonance = knob("resonance", "Resonance", 0, 1, 0.15f, {.help = "Emphasis at the cutoff frequency.", .legacy = 0});
    const float& attack = knob("attack", "Attack", 0.005f, 5, 0.08f, {.step = 0.005f, .skew = 0.45f, .unit = "s", .help = "Fade-in of a note.", .smooth = false});
    const float& release = knob("release", "Release", 0.01f, 5, 0.65f, {.skew = 0.45f, .unit = "s", .help = "Fade-out after the key is released.", .smooth = false});
    const float& space = knob("space", "Space", 0, 1, 0.32f, {.label = "Reverb", .help = "Size and amount of the reverb."});

    const float& sync = knob("sync", "Tempo sync", 0, 1, 1, {.label = "Sync", .help = "Locks the cycle to the tempo and the bars of the host.", .legacy = 0, .choices = kOffOn});
    const float& cycle = knob("cycle", "Cycle", 0.1f, 30, 16, {.step = 0.1f, .skew = 0.5f, .label = "Free time", .unit = "s", .help = "Length of one cycle without sync, or if the host has no tempo.", .smooth = false});
    const float& bars = knob("bars", "Cycle length", 0, 6, 4, {.label = "Length", .help = "Length of one cycle in sync.", .choices = kLengths});

    Rhythm filter{*this, "filter", "A Filter", 8, 4, 0};
    const float& depth = knob("depth", "Filter depth", -6, 6, 3.32f, {.label = "Depth", .unit = "oct", .help = "How far each hit opens (+) or closes (-) the filter."});
    Rhythm grains{*this, "texture", "B Texture", 7, 2, 1};
    const float& texture = knob("texture", "Texture depth", 0, 1, 1, {.label = "Depth", .help = "Each hit breaks the sound into short, scattered grains."});
    Rhythm bends{*this, "bend", "C Bend", 4, 2, 1};
    const float& pitch = knob("bend", "Bend depth", 0, 12, 1.25f, {.label = "Depth", .unit = "st", .help = "Hits bend the pitch down and up in turn."});
    Rhythm transpose{*this, "transpose", "D Pitch", 9, 3, 1};
    const float* intervals[4] = {interval(1, 12), interval(2, -12), interval(3, 7), interval(4, -5)};
    const float* interval(int n, float initial) {
        static const char* names[] = {"1", "2", "3", "4"};
        return &knob("interval" + juce::String(n), "Interval " + juce::String(n), -36, 36, initial,
                     {.step = 1, .label = names[n - 1], .unit = "st", .help = "Hits of the Pitch lane step through the four intervals. They move the grains that start during a hit.", .smooth = false});
    }

    struct Grain {
        double read = 0;
        float speed = 0, phase = 0, delta = 0, gain = 0, pan = 0;
    };
    struct Voice : VoiceBase {
        int count = 0;
        float velocity = 0, envelope = 0, countdown = 0, speed = 0, g = 0, h = 0;
        double phase = 0;
        Random random;
        Stereo ic1, ic2;
        std::array<Grain, 128> cloud;
    };
    std::array<Voice, 8> voices{};
    float damping = 2, seconds = 16;
    juce::Reverb room;

    const Sample& source() const { return sample(0) ? *sample(0) : reel > 0 ? *droneReels()[size_t(reel) - 1] : *sources()[size_t(sourceKind)]; }
    void prepare() override { auto more = std::async(std::launch::async, [] { droneReels(); }); sources(), more.get(); room.setSampleRate(rate); }
    void silence() override { for (auto& v : voices) v.key = -1; room.reset(); shownPhase = -1; }
    int active() const override { int n = 0; for (auto& v : voices) n += v.key >= 0; return n; }

    void note(int key, float velocity) override {
        if (velocity == 0) {
            for (auto& v : voices) if (v.key == key) v.off = true;
            return;
        }
        auto& v = take(voices);
        v.key = key;
        v.velocity = velocity;
        v.random.seed = 19871u + 7919u * v.order;
        if (sync && transport.playing) v.phase = barPhase();
        shape_voice(v);
    }
    double barPhase() const {
        const double x = transport.ppq / (transport.bar * std::exp2(double(bars) - 2));
        return x - std::floor(x);
    }
    void shape_voice(Voice& v) {
        const float hz = cutoff * std::exp2(depth * filter.pulse(v.phase, 0.04f / seconds) + 4 * wheel);
        v.g = std::tan(0.5f * tau * std::clamp(hz / rate, 0.0002f, 0.45f));
        v.h = 1 / (1 + v.g * (v.g + damping));
        const float direction = bends.index(v.phase) % 2 == 0 ? -1.f : 1.f;
        v.speed = bend * ratio(tuning + direction * pitch * bends.pulse(v.phase, 0.12f / seconds, 0.25f)) * (reverse ? -1.f : 1.f);
    }
    void control() override {
        filter.update();
        grains.update();
        bends.update();
        transpose.update();
        damping = 1.6f - 1.45f * resonance;
        seconds = sync && transport.bpm > 0 ? float(60 * transport.bar / transport.bpm * std::exp2(double(bars) - 2)) : float(cycle);
        room.setParameters({0.5f + 0.42f * space, 0.45f, space * 0.5f, 0.5f - 0.24f * space, 1, 0});
        const Voice* newest = nullptr;
        for (auto& v : voices) if (v.key >= 0) {
            if (sync && transport.playing) v.phase = barPhase();
            shape_voice(v);
            if (!newest || v.order > newest->order) newest = &v;
        }
        shownPhase.store(newest ? float(newest->phase) : -1.f, std::memory_order_relaxed);
    }
    void spawn(Voice& v, const Sample& s, int first, int length) {
        const float amount = grains.pulse(v.phase, 0.05f / seconds, 0.15f) * texture;
        const float speed = density * (1 + amount / 7);
        v.countdown += rate * (1 + 0.3f * v.random.bipolar()) / speed;
        if (v.count == int(v.cloud.size())) return;
        auto& g = v.cloud[size_t(v.count++)];
        const float time = grainSize * 0.001f * (1 - 14 * amount / 15) * (1 + 0.25f * v.random.bipolar());
        g.phase = 0;
        g.delta = 1 / std::max(3.f, time * rate);
        g.gain = 0.28f / std::sqrt(std::max(0.1f, speed * time * 0.375f));
        g.pan = v.random.bipolar() * (pan + (1 - pan) * amount);
        const int turn = transpose.index(v.phase);
        const double step = v.phase * transpose.count;
        const float shift = turn >= 0 && step - int(step) < 0.45 ? *intervals[turn % 4] : 0;
        float other = 0;
        if (harmony > 0 && v.random.unit() < harmonyMix) {
            static constexpr std::array<std::array<signed char, 8>, 5> notes{{{-12, 12, -12, 12, -12, 12, 24, 12}, {-12, -5, 7, 12, 19, 7, 12, -5},
                {-12, -8, -5, 4, 7, 12, 16, 19}, {-12, -9, -5, 3, 7, 12, 15, 19}, {-12, -8, -5, -3, 2, 4, 7, 9}}};
            other = notes[size_t(harmony) - 1][size_t(v.random.unit() * 8) & 7];
        }
        g.speed = ratio(float(v.key - 45) + shift + other + spread * v.random.bipolar()) * float(s.rate) / rate;
        double at = v.phase + position + (spray + 1.96f * amount) * v.random.bipolar() * float(s.rate) / float(length);
        at -= std::floor(at);
        // Recordings rarely loop cleanly: keep the grain inside, if the part is long enough for it.
        const double span = double(g.speed) * std::abs(v.speed) / g.delta;
        g.read = first + (sample(0) && span < length ? at * (length - span) + (reverse ? span : 0) : at * length);
    }
    void render(float* l, float* r, int frames) override {
        const auto& s = source();
        const int first = std::min(int(start * float(s.size())), s.size() - 2);
        const int last = std::clamp(int(end * float(s.size())), first + 2, s.size());
        const int length = last - first;
        for (int i = 0; i < frames; ++i) {
            const auto rest = stolen.next();
            l[i] += rest.left;
            r[i] += rest.right;
        }
        for (auto& v : voices) {
            if (v.key < 0) continue;
            for (int i = 0; i < frames; ++i) {
                v.envelope = std::min(1.f, v.envelope + (v.off ? -1 / release : 1 / attack) / rate);
                if (v.envelope <= 0) { v.key = -1; break; }
                if (v.countdown-- <= 0) spawn(v, s, first, length);
                Stereo mix;
                for (int j = v.count - 1; j >= 0; --j) {
                    auto& g = v.cloud[size_t(j)];
                    if (g.read >= last || g.read < first) g.read -= length * std::floor((g.read - first) / length);
                    const float x = 1 - std::abs(2 * g.phase - 1);
                    mix.add(s.read(g.read, first, last, true), g.gain * (shape ? x : x * x * (3 - 2 * x)), g.pan);
                    g.read += double(g.speed) * v.speed;
                    g.phase += g.delta;
                    if (g.phase >= 1) g = v.cloud[size_t(--v.count)];
                }
                const auto pass = [&](float x, float& a, float& b) {
                    const float band = v.h * (a + v.g * (x - b)), low = b + v.g * band;
                    a = 2 * band - a;
                    b = 2 * low - b;
                    return low;
                };
                const float gain = v.envelope * v.envelope * (3 - 2 * v.envelope) * v.velocity;
                v.last = {pass(mix.left, v.ic1.left, v.ic2.left) * gain, pass(mix.right, v.ic1.right, v.ic2.right) * gain};
                l[i] += v.last.left;
                r[i] += v.last.right;
                v.phase += 1.0 / (double(seconds) * rate);
                if (v.phase >= 1) v.phase -= 1;
            }
        }
        room.processStereo(l, r, frames);
    }

    Design design() const override {
        return {1000, 700, {
            {"Source", {16, 64, 476, 210}, kCyan, {"source", "reel", "position", "pitch", "reverse"}, 5},
            {"Grains", {504, 64, 480, 210}, kViolet, {"grainSize", "density", "spray", "spread", "pan", "shape", "harmony", "harmonyMix"}, 8},
            {"Tone", {16, 286, 476, 116}, kBlue, {"cutoff", "resonance", "attack", "release", "space", "level"}, 6},
            {"Cycle", {504, 286, 240, 116}, kMint, {"sync", "bars", "cycle"}, 3},
            {"Filter", {16, 414, 968, 44}, kBlue, {}}, {"Texture", {16, 462, 968, 44}, kViolet, {}},
            {"Bend", {16, 510, 968, 44}, kMint, {}}, {"Pitch", {16, 558, 968, 44}, kAmber, {}},
            {"Pitch steps", {756, 286, 228, 116}, kAmber, {"interval1", "interval2", "interval3", "interval4"}, 4},
        }, {16, 612, 968, 52}};
    }
    void displays(Editor& e) override {
        e.wave({32, 90, 444, 92}, 0, "start", "end");
        e.lane({16, 414, 968, 44}, "filter", "depth", kBlue);
        e.lane({16, 462, 968, 44}, "texture", "texture", kViolet);
        e.lane({16, 510, 968, 44}, "bend", "bend", kMint);
        e.lane({16, 558, 968, 44}, "transpose", {}, kAmber);
        e.cloud({520, 90, 448, 92});
    }
    SamplePtr builtin(int) const override { const int k = int(find("reel")->get()); return k > 0 ? droneReels()[size_t(k) - 1] : sources()[size_t(find("source")->get())]; }
    std::vector<Preset> presets() const override {
        return {
            {"Ambient/Magical Ambience", {}},
            {"Ambient/Slow Tide", {{"level", 1}, {"source", 1}, {"bars", 5}, {"cutoff", 420}, {"depth", 2.6f}, {"filterSteps", 5}, {"filterHits", 2}, {"textureHits", 0}, {"bend", 0.3f}, {"attack", 1.6f}, {"release", 2.8f}, {"space", 0.6f}, {"transposeHits", 0}, {"pan", 0.6f}}},
            {"Ambient/Glass Garden", {{"level", 0.68f}, {"source", 3}, {"cutoff", 2600}, {"depth", 1.8f}, {"grainSize", 260}, {"density", 18}, {"interval1", 12}, {"interval2", 7}, {"interval3", 19}, {"interval4", 24}, {"transposeSteps", 11}, {"transposeHits", 5}, {"space", 0.62f}, {"release", 1.8f}, {"texture", 0.4f}}},
            {"Ambient/Distant Choir", {{"level", 1}, {"source", 2}, {"cutoff", 1200}, {"depth", 1.4f}, {"attack", 0.9f}, {"release", 2.2f}, {"spread", 0.12f}, {"space", 0.7f}, {"textureHits", 1}, {"texture", 0.5f}, {"bend", 0.4f}, {"interval1", 7}, {"interval2", 12}, {"interval3", -5}, {"interval4", 5}}},
            {"Ambient/Weather Front", {{"level", 1}, {"source", 4}, {"cutoff", 600}, {"depth", 3}, {"filterSteps", 13}, {"filterHits", 5}, {"resonance", 0.55f}, {"attack", 1.2f}, {"release", 2.5f}, {"transposeHits", 0}, {"bend", 4}, {"pan", 0.8f}, {"space", 0.5f}}},
            {"Ambient/Fifth Halo", routed({{"level", 1}, {"source", 1}, {"harmony", 2}, {"harmonyMix", 0.6f}, {"cutoff", 900}, {"depth", 1.2f}, {"attack", 0.9f}, {"release", 2.6f}, {"transposeHits", 0}, {"space", 0.6f}, {"pan", 0.7f}, {"curve1Length", 8}, {"curve2Length", 7}},
                {{Motion::curve1, "position", 0.3}, {Motion::curve2, "cutoff", 0.16}, {Motion::wheel, "cutoff", 0.3}})},
            {"Ambient/Minor Swarm", routed({{"level", 0.95f}, {"source", 3}, {"harmony", 4}, {"harmonyMix", 0.8f}, {"cutoff", 1900}, {"depth", 1}, {"grainSize", 180}, {"density", 24}, {"spray", 0.8f}, {"transposeHits", 0}, {"space", 0.55f}, {"attack", 0.5f}, {"release", 2}, {"curve1Length", 7}},
                {{Motion::curve1, "harmonyMix", -0.6}, {Motion::velocity, "cutoff", 0.15}})},
            {"Ambient/Pentatonic Rain", routed({{"level", 0.9f}, {"source", 3}, {"harmony", 5}, {"harmonyMix", 0.9f}, {"grainSize", 120}, {"density", 14}, {"spray", 1.2f}, {"cutoff", 3200}, {"depth", 0.8f}, {"attack", 0.2f}, {"release", 2.4f}, {"transposeHits", 0}, {"bend", 0}, {"textureHits", 0}, {"space", 0.65f}, {"pan", 0.7f}, {"curve1Length", 6}, {"curve2Length", 8}},
                {{Motion::curve1, "density", 0.3}, {Motion::curve2, "cutoff", -0.2}, {Motion::velocity, "cutoff", 0.15}, {Motion::wheel, "grainSize", 0.4}})},
            {"Ambient/Major Dawn", routed({{"level", 1}, {"source", 2}, {"harmony", 3}, {"harmonyMix", 0.7f}, {"cutoff", 1500}, {"depth", 1.6f}, {"attack", 0.9f}, {"release", 3}, {"transposeHits", 0}, {"textureHits", 0}, {"bend", 0.2f}, {"space", 0.6f}, {"pan", 0.5f}, {"curve1Length", 8}},
                {{Motion::curve1, "cutoff", 0.25}, {Motion::pressure, "cutoff", 0.3}, {Motion::wheel, "harmonyMix", 0.3}})},
            {"Rhythmic/Drawn Gate", drawn(routed({{"harmony", 1}, {"harmonyMix", 0.3f}, {"cutoff", 500}, {"depth", 0.6f}, {"attack", 0.02f}, {"release", 0.4f}, {"level", 0.1f}, {"grainSize", 160}, {"density", 40}, {"textureHits", 0}, {"bend", 0}, {"transposeHits", 0}, {"space", 0.25f}, {"curve1Smooth", 0.12f}},
                {{Motion::curve1, "level", 0.65}, {Motion::curve1, "cutoff", 0.3}}), 1, {1, 0.1, 0.55, 0.1, 0.8, 0.1, 1, 0.3})},
            {"Rhythmic/Eight Three Pulse", {{"level", 0.6f}, {"bars", 2}, {"cutoff", 240}, {"depth", 4.6f}, {"filterSteps", 8}, {"filterHits", 3}, {"resonance", 0.4f}, {"grainSize", 120}, {"density", 40}, {"textureHits", 0}, {"bend", 0}, {"transposeSteps", 16}, {"transposeHits", 5}, {"space", 0.18f}, {"attack", 0.01f}, {"release", 0.3f}}},
            {"Rhythmic/String Machine", {{"level", 1}, {"source", 1}, {"position", 0.16f}, {"bars", 2}, {"cutoff", 320}, {"depth", 4}, {"filterSteps", 16}, {"filterHits", 9}, {"resonance", 0.3f}, {"grainSize", 180}, {"density", 32}, {"textureHits", 0}, {"bend", 0}, {"transposeHits", 0}, {"space", 0.22f}, {"attack", 0.01f}}},
            {"Rhythmic/Polymeter Bells", {{"source", 3}, {"bars", 3}, {"cutoff", 700}, {"depth", 4}, {"filterSteps", 13}, {"filterHits", 5}, {"grainSize", 90}, {"density", 46}, {"transposeSteps", 11}, {"transposeHits", 7}, {"interval1", 12}, {"interval2", 7}, {"interval3", 24}, {"interval4", 15}, {"textureSteps", 9}, {"textureHits", 2}, {"bend", 0}, {"space", 0.4f}}},
            {"Rhythmic/Ducking Bass", {{"level", 0.55f}, {"pitch", -12}, {"bars", 2}, {"cutoff", 900}, {"depth", -4}, {"filterSteps", 4}, {"filterHits", 4}, {"resonance", 0.25f}, {"textureHits", 0}, {"bend", 0}, {"transposeHits", 0}, {"pan", 0.05f}, {"space", 0.08f}, {"attack", 0.01f}, {"release", 0.25f}, {"grainSize", 200}, {"density", 30}}},
            {"Rhythmic/Falling Steps", drawn(drawn(routed({{"level", 0.9f}, {"source", 1}, {"position", 0.16f}, {"harmony", 2}, {"harmonyMix", 0.4f}, {"cutoff", 260}, {"depth", 0.8f}, {"resonance", 0.35f}, {"grainSize", 130}, {"density", 44}, {"textureHits", 0}, {"bend", 0}, {"transposeHits", 0}, {"space", 0.22f}, {"pan", 0.2f}, {"attack", 0.01f}, {"release", 0.4f}, {"curve1Length", 5}, {"curve1Smooth", 0.1f}, {"curve2Length", 7}},
                {{Motion::curve1, "cutoff", 0.5}, {Motion::curve2, "resonance", 0.3}, {Motion::wheel, "cutoff", 0.25}}), 1, {1, 0.75, 0.5, 0.25, 0.9, 0.6, 0.3, 0}), 2, {0, 0.3, 0.6, 1})},
            {"Rhythmic/Offbeat Breath", drawn(routed({{"level", 0.3f}, {"source", 2}, {"cutoff", 1900}, {"depth", 1}, {"grainSize", 240}, {"density", 30}, {"textureHits", 0}, {"bend", 0}, {"transposeHits", 0}, {"space", 0.35f}, {"pan", 0.4f}, {"attack", 0.02f}, {"release", 0.6f}, {"curve1Length", 5}, {"curve1Smooth", 0.8f}},
                {{Motion::curve1, "level", 0.7}, {Motion::curve1, "cutoff", 0.12}, {Motion::velocity, "resonance", 0.3}}), 1, {0, 0.1, 0.8, 1})},
            {"Dark/Reactor Hall", {{"level", 1}, {"source", 4}, {"pitch", -12}, {"cutoff", 260}, {"depth", 2.4f}, {"resonance", 0.7f}, {"filterSteps", 7}, {"filterHits", 3}, {"bend", 7}, {"bendSteps", 5}, {"space", 0.8f}, {"attack", 0.8f}, {"release", 3}, {"interval1", -12}, {"interval2", -24}, {"interval3", -5}, {"interval4", 1}}},
            {"Dark/Backwards Chapel", {{"level", 0.9f}, {"source", 2}, {"reverse", 1}, {"pitch", -5}, {"cutoff", 700}, {"depth", 1.8f}, {"spread", 0.3f}, {"grainSize", 620}, {"density", 12}, {"space", 0.85f}, {"attack", 1.4f}, {"release", 3.4f}, {"interval1", -12}, {"interval2", 1}, {"interval3", 6}, {"interval4", -7}}},
            {"Dark/Broken Signal", {{"level", 1}, {"source", 3}, {"cutoff", 1500}, {"depth", 3}, {"textureSteps", 11}, {"textureHits", 6}, {"spray", 1.4f}, {"spread", 1.6f}, {"grainSize", 60}, {"density", 60}, {"bend", 9}, {"bendSteps", 7}, {"bendHits", 4}, {"transposeSteps", 13}, {"transposeHits", 6}, {"space", 0.3f}, {"pan", 1}}},
            {"Dark/Sinking Ship", routed({{"level", 1}, {"source", 2}, {"pitch", -12}, {"cutoff", 420}, {"depth", 1.8f}, {"filterSteps", 7}, {"filterHits", 2}, {"resonance", 0.4f}, {"bend", 3}, {"bendSteps", 9}, {"bendHits", 2}, {"transposeHits", 0}, {"attack", 1}, {"release", 3.5f}, {"space", 0.7f}, {"curve1Length", 8}, {"curve2Length", 7}},
                {{Motion::curve1, "pitch", -0.02}, {Motion::curve2, "cutoff", 0.18}, {Motion::wheel, "bend", 0.5}})},
            {"Texture/Grain Rain", {{"level", 1}, {"source", 3}, {"grainSize", 22}, {"density", 34}, {"spray", 2}, {"cutoff", 5200}, {"depth", 1}, {"pan", 1}, {"space", 0.5f}, {"transposeSteps", 5}, {"transposeHits", 4}, {"interval1", 12}, {"interval2", 19}, {"interval3", 24}, {"interval4", 7}}},
            {"Texture/Glass Dust", routed({{"level", 1}, {"source", 3}, {"harmony", 1}, {"harmonyMix", 0.6f}, {"pitch", 12}, {"grainSize", 35}, {"density", 40}, {"spray", 2.5f}, {"cutoff", 7000}, {"depth", 0.5f}, {"transposeHits", 0}, {"bend", 0}, {"space", 0.55f}, {"pan", 0.8f}, {"curve1Length", 6}},
                {{Motion::curve1, "density", 0.35}, {Motion::wheel, "grainSize", 0.5}})},
            {"Texture/Velvet Noise", {{"level", 1}, {"source", 4}, {"grainSize", 90}, {"density", 70}, {"spray", 1}, {"cutoff", 1800}, {"depth", 2}, {"filterSteps", 16}, {"filterHits", 11}, {"bars", 3}, {"transposeHits", 0}, {"bend", 0}, {"space", 0.35f}}},
            {"Vintage/Wobbly Loop", routed({{"level", 0.8f}, {"reel", 1}, {"bars", 4}, {"cutoff", 1400}, {"depth", 0.8f}, {"spray", 0.02f}, {"textureHits", 0}, {"bend", 0.25f}, {"transposeHits", 0}, {"attack", 0.3f}, {"release", 1.4f}, {"space", 0.35f}, {"curve1Length", 7}},
                {{Motion::curve1, "pitch", 0.004}, {Motion::wheel, "cutoff", 0.3}})},
            {"Vintage/Numbers at Midnight", {{"level", 1}, {"reel", 2}, {"bars", 5}, {"cutoff", 3200}, {"depth", 1}, {"filterSteps", 13}, {"filterHits", 4}, {"grainSize", 320}, {"density", 16}, {"spray", 0.05f}, {"textureSteps", 11}, {"textureHits", 2}, {"texture", 0.5f}, {"bend", 0.6f}, {"transposeHits", 0}, {"pan", 0.5f}, {"attack", 0.4f}, {"release", 1.8f}, {"space", 0.45f}}},
            {"Vintage/Dusty Upright", {{"level", 0.9f}, {"reel", 3}, {"bars", 4}, {"cutoff", 2600}, {"depth", 0.5f}, {"grainSize", 240}, {"density", 22}, {"spray", 0.005f}, {"textureHits", 0}, {"bend", 0.2f}, {"transposeHits", 0}, {"pan", 0.2f}, {"attack", 0.02f}, {"release", 1.2f}, {"space", 0.4f}}},
            {"Vintage/Ballroom Ghosts", routed({{"level", 0.8f}, {"reel", 4}, {"bars", 5}, {"cutoff", 2000}, {"depth", 0.8f}, {"grainSize", 600}, {"density", 12}, {"spray", 0.15f}, {"textureHits", 0}, {"bend", 0.4f}, {"transposeHits", 0}, {"pan", 0.4f}, {"attack", 1.2f}, {"release", 3}, {"space", 0.8f}, {"curve1Length", 8}},
                {{Motion::curve1, "cutoff", -0.2}, {Motion::wheel, "spray", 0.4}})},
            {"Vintage/Old Power Station", {{"level", 0.7f}, {"reel", 5}, {"bars", 4}, {"cutoff", 420}, {"depth", 2.6f}, {"filterSteps", 7}, {"filterHits", 3}, {"resonance", 0.45f}, {"textureSteps", 13}, {"textureHits", 2}, {"texture", 0.4f}, {"bend", 0}, {"transposeHits", 0}, {"attack", 0.6f}, {"release", 2}, {"space", 0.55f}}},
            {"Vintage/Reversed Reel", {{"level", 0.8f}, {"reel", 3}, {"reverse", 1}, {"bars", 5}, {"cutoff", 1800}, {"depth", 1}, {"grainSize", 500}, {"density", 14}, {"spray", 0.03f}, {"textureHits", 0}, {"bend", 0.5f}, {"interval1", 12}, {"interval2", 7}, {"interval3", 12}, {"interval4", 0}, {"transposeSteps", 9}, {"transposeHits", 2}, {"attack", 0.8f}, {"release", 2.6f}, {"space", 0.7f}}},
            {"Modern/Concrete Grid", routed({{"level", 1}, {"reel", 6}, {"bars", 2}, {"cutoff", 1100}, {"depth", 3}, {"filterSteps", 16}, {"filterHits", 7}, {"resonance", 0.35f}, {"grainSize", 75}, {"density", 64}, {"spray", 0}, {"textureHits", 0}, {"bend", 0}, {"transposeHits", 0}, {"pan", 0.2f}, {"attack", 0.005f}, {"release", 0.25f}, {"space", 0.2f}, {"curve1Length", 7}},
                {{Motion::curve1, "cutoff", 0.25}, {Motion::wheel, "resonance", 0.5}})},
            {"Modern/Warehouse Rumble", {{"level", 0.75f}, {"reel", 7}, {"bars", 2}, {"cutoff", 260}, {"depth", 2}, {"filterSteps", 16}, {"filterHits", 5}, {"resonance", 0.2f}, {"grainSize", 90}, {"density", 48}, {"spray", 0}, {"textureHits", 0}, {"bend", 0}, {"transposeHits", 0}, {"pan", 0.1f}, {"attack", 0.005f}, {"release", 0.4f}, {"space", 0.3f}}},
            {"Modern/Vapour Trail", routed({{"level", 1}, {"reel", 8}, {"bars", 5}, {"harmony", 2}, {"harmonyMix", 0.3f}, {"cutoff", 2400}, {"depth", 1.4f}, {"spray", 0.3f}, {"textureHits", 0}, {"bend", 0}, {"transposeHits", 0}, {"pan", 0.7f}, {"attack", 1.4f}, {"release", 3.4f}, {"space", 0.75f}, {"curve1Length", 8}},
                {{Motion::curve1, "cutoff", 0.2}, {Motion::pressure, "harmonyMix", 0.4}})},
            {"Modern/Vowel Machine", {{"level", 1}, {"reel", 9}, {"bars", 2}, {"cutoff", 900}, {"depth", 3}, {"filterSteps", 16}, {"filterHits", 9}, {"grainSize", 110}, {"density", 44}, {"spray", 0}, {"textureHits", 0}, {"bend", 0}, {"transposeSteps", 16}, {"transposeHits", 3}, {"interval1", 12}, {"interval2", 7}, {"interval3", 12}, {"interval4", -12}, {"pan", 0.3f}, {"attack", 0.01f}, {"release", 0.35f}, {"space", 0.28f}}},
            {"Modern/Glitch Weather", {{"level", 1}, {"reel", 10}, {"bars", 3}, {"cutoff", 4200}, {"depth", 1.4f}, {"filterSteps", 11}, {"filterHits", 4}, {"grainSize", 80}, {"density", 48}, {"spray", 0.01f}, {"textureSteps", 13}, {"textureHits", 3}, {"texture", 0.7f}, {"bend", 0}, {"transposeSteps", 9}, {"transposeHits", 2}, {"pan", 0.8f}, {"attack", 0.01f}, {"release", 0.8f}, {"space", 0.45f}}},
            {"Modern/Slow Hydraulics", routed({{"level", 0.6f}, {"reel", 7}, {"pitch", -5}, {"bars", 4}, {"cutoff", 340}, {"depth", 3.4f}, {"filterSteps", 13}, {"filterHits", 5}, {"resonance", 0.6f}, {"grainSize", 300}, {"density", 24}, {"spray", 0.1f}, {"textureSteps", 9}, {"textureHits", 2}, {"texture", 0.5f}, {"bend", 5}, {"bendSteps", 7}, {"bendHits", 2}, {"transposeHits", 0}, {"attack", 0.3f}, {"release", 2.4f}, {"space", 0.6f}, {"curve1Length", 8}},
                {{Motion::curve1, "resonance", 0.25}, {Motion::wheel, "cutoff", 0.35}})},
        };
    }
public:
    EuclideanDrone() : Instrument(JucePlugin_Name, 1, 1) { namePreset("Magical Ambience"); addMotion(); }
    double getTailLengthSeconds() const override { return 12; }
};

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new EuclideanDrone; }

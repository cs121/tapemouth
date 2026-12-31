#include "drum-machines.h"
#include "editor.h"
#include <future>

using namespace tapemouth;

namespace {
constexpr int kKits = 4;
const char* const kPads[16] = {"Kick", "Rim", "Snare", "Clap", "Snare 2", "Low Tom", "Closed Hat", "Floor Tom",
                               "Pedal Hat", "Mid Tom", "Open Hat", "Perc 1", "High Tom", "Crash", "Perc 2", "Ride"};

SamplePtr drum(int kit, int pad) {
    // Per kit: pitch, length, noise, drive, metal
    constexpr float styles[kKits][5] = {{1, 1, 1, 0.6f, 1}, {0.86f, 1.9f, 0.75f, 0.3f, 1.25f}, {0.7f, 1.2f, 1.5f, 3, 0.62f}, {1.7f, 0.42f, 0.7f, 0.2f, 1.7f}};
    const auto& style = styles[kit];
    const float tune = style[0], longer = style[1], noisy = style[2], drive = style[3], metal = style[4];
    enum Kind { kick, rim, snare, clap, tom, hat, cymbal, perc };
    struct Shape { Kind kind; float hz, seconds; };
    constexpr Shape shapes[16] = {{kick, 49, 0.42f}, {rim, 820, 0.05f}, {snare, 186, 0.2f}, {clap, 1150, 0.22f}, {snare, 232, 0.14f}, {tom, 98, 0.34f},
                                  {hat, 1, 0.045f}, {tom, 74, 0.42f}, {hat, 0.85f, 0.07f}, {tom, 131, 0.3f}, {hat, 1, 0.36f}, {perc, 540, 0.16f},
                                  {tom, 175, 0.26f}, {cymbal, 0.8f, 1.1f}, {perc, 800, 0.12f}, {cymbal, 1.15f, 0.8f}};
    const auto shape = shapes[pad];
    const float rate = 48000, fall = shape.seconds * longer;
    auto s = std::make_shared<Sample>();
    s->name = kPads[pad];
    s->rate = 48000;
    s->data.setSize(1, int(rate * std::min(3.f, 0.03f + 5.2f * fall)));
    auto* p = s->data.getWritePointer(0);
    Random random{uint32_t(1 + 977 * kit + 31 * pad)};
    float phase = 0, second = 0, low = 0, high = 0, before = 0;
    float ring[6]{};
    constexpr float ratios[6] = {2, 3.01f, 4.16f, 5.43f, 6.79f, 8.21f};
    for (int i = 0; i < s->size(); ++i) {
        const float t = float(i) / rate, env = std::exp(-t / fall), white = random.bipolar();
        const float edge = white - before;
        before = white;
        const auto turn = [&](float& at, float hz) { at += hz / rate; at -= std::floor(at); return std::sin(tau * at); };
        float x = 0;
        switch (shape.kind) {
            case kick: x = turn(phase, shape.hz * tune * (1 + 5 * std::exp(-t * 48) + 0.6f * std::exp(-t * 14))) * env
                         + 0.25f * edge * std::exp(-t * 420); break;
            case tom: x = turn(phase, shape.hz * tune * (1 + 0.7f * std::exp(-t * 22))) * env + 0.1f * noisy * edge * std::exp(-t * 60); break;
            case rim: x = 0.6f * turn(phase, shape.hz * tune) * env + 0.6f * turn(second, 2.27f * shape.hz * tune) * std::exp(-t / (0.5f * fall)) + 0.3f * edge * std::exp(-t * 700); break;
            case snare:
                high += 0.62f * (white - high);
                x = 0.5f * (turn(phase, shape.hz * tune * (1 + 0.5f * std::exp(-t * 70))) + 0.6f * turn(second, 1.78f * shape.hz * tune)) * std::exp(-t / (0.45f * fall))
                    + 0.42f * noisy * (white - 0.7f * high) * env; break;
            case clap: {
                float bursts = std::exp(-std::max(0.f, t - 0.03f) / fall) * (t >= 0.03f ? 1.f : 0.f);
                for (float at : {0.f, 0.011f, 0.021f}) if (t >= at) bursts += std::exp(-(t - at) * 260);
                low += 0.18f * (white - low);
                high += 0.05f * (low - high);
                x = 1.5f * noisy * (low - high) * bursts; break;
            }
            case hat: case cymbal: {
                float sum = 0;
                for (int k = 0; k < 6; ++k) { turn(ring[k], 540 * ratios[k] * metal * shape.hz * 0.5f); sum += ring[k] < 0.5f ? 1.f : -1.f; }
                const float mixed = 0.13f * sum + 0.4f * noisy * white;
                low += 0.55f * (mixed - low);
                high += 0.55f * (mixed - low - high);
                x = 1.2f * (mixed - low - 0.4f * high) * env; break;
            }
            case perc: x = turn(phase, shape.hz * tune + 180 * metal * turn(second, 1.41f * shape.hz * tune) * env) * env; break;
        }
        p[i] = x * std::min(1.f, float(s->size() - i) / 480);
        p[i] = p[i] * (1 + drive) / (1 + drive * std::abs(p[i]));
    }
    s->data.applyGain((shape.kind == hat || shape.kind == cymbal ? 0.55f : shape.kind == kick ? 0.95f : 0.8f) / std::max(0.01f, s->data.getMagnitude(0, s->size())));
    return s;
}
constexpr int kBanks = 3;
using Kit = std::array<SamplePtr, 16>;
const std::array<Kit, kBanks * kKits>& kits() {
    static const auto all = [] {
        std::array<Kit, kBanks * kKits> made;
        std::array<std::future<void>, kBanks> work;
        for (int b = 0; b < kBanks; ++b) work[size_t(b)] = std::async(std::launch::async, [&made, b] {
            for (int k = b * kKits; k < (b + 1) * kKits; ++k)
                for (int p = 0; p < 16; ++p) made[size_t(k)][size_t(p)] = b == 0 ? drum(k, p) : machines::drum(k - kKits, p);
        });
        for (auto& w : work) w.get();
        return made;
    }();
    return all;
}
const Kit& kitOf(float bank, float kit) { return kits()[size_t(int(bank) * kKits + int(kit))]; }
float decaySeconds(float v) { return 0.02f * std::pow(250.f, v); }
juce::String decayText(float v) {
    const float s = decaySeconds(v);
    return v > 0.995f ? juce::String("Full") : s < 1 ? juce::String(juce::roundToInt(1000 * s)) + " ms" : juce::String(s, 1) + " s";
}
juce::String panText(float v) {
    const int n = juce::roundToInt(100 * v);
    return n == 0 ? juce::String("Center") : juce::String(std::abs(n)) + (n < 0 ? " L" : " R");
}
juce::String toneText(float v) {
    const float hz = 180 * std::exp2(6.7f * v);
    return v > 0.995f ? juce::String("Open") : hz < 1000 ? juce::String(juce::roundToInt(hz)) + " Hz" : juce::String(hz / 1000, 1) + " kHz";
}
}

class SliceSampler final : public Instrument {
    const float& kit = knob("kit", "Kit", 0, kKits - 1, 0, {.help = "Built-in drums for the pads without a recording.", .choices = {"Studio", "Long", "Factory", "Pocket"}});
    const float& tuning = knob("pitch", "Pitch", -24, 24, 0, {.step = 0.1f, .unit = "st", .help = "Transposes all pads."});
    const float& sync = knob("sync", "Tempo sync", 0, 1, 1, {.label = "Sync", .help = "The pattern follows the tempo and the bars of the host.", .legacy = 0, .choices = kOffOn});
    const float& run = knob("run", "Play with host", 0, 1, 0, {.label = "Auto play", .help = "The pattern runs whenever the host plays. Otherwise hold C4 (MIDI 60).", .choices = kOffOn});
    const float& bpm = knob("bpm", "Tempo", 40, 300, 120, {.step = 0.1f, .label = "Free tempo", .unit = "BPM", .help = "Tempo without sync, or if the host has none.", .smooth = false});
    const float& bars = knob("bars", "Bars", 1, 4, 1, {.step = 1, .help = "Length of the pattern in bars.", .smooth = false});
    const float& swing = knob("swing", "Swing", 0, 1, 0, {.help = "Delays every second step."});
    const float& bank = knob("bank", "Bank", 0, kBanks - 1, 0, {.help = "Era of the built-in drums. Every bank has its own four kits.", .legacy = 0, .choices = {"Standard", "Vintage", "Modern"}});
    struct PadControls {
        const float &level, &pan, &pitch, &start, &decay, &tone, &choke, &reverse, &gate, &end, &layers, &chance, &repeat;
    };
    std::deque<Rhythm> rhythms;
    std::deque<PadControls> settings;
    struct Pad { int variant = 0, step = -1, struck = 0; bool live = false; };
    std::array<Pad, 16> pads{};
    struct Voice : VoiceBase {
        const Sample* source = nullptr;
        int first = 0, lastFrame = 0;
        double position = 0;
        float gain = 0, fade = 1, fading = 0, speed = 0, envelope = 1, fall = 1, alpha = 1, pan = 0;
        Stereo low, lower;
    };
    std::array<Voice, 32> voices{};
    double phase = 0;
    float gate = 0;
    bool running = false;

    struct Output { float *left = nullptr, *right = nullptr; Declick fade; };
    std::array<Output, 16> outputs;
    void prepare() override {
        kits();
        for (auto& bus : outputs) bus.fade.fall = stolen.fall;
    }
    void beginBlock(juce::AudioBuffer<float>& audio) override {
        int c = 2;
        for (int i = 0; i < 16; ++i) {
            auto& out = outputs[size_t(i)];
            out.left = out.right = nullptr;
            if (getChannelCountOfBus(false, i + 1) != 2) continue;
            if (c + 1 < audio.getNumChannels()) {
                out.left = audio.getWritePointer(c);
                out.right = audio.getWritePointer(c + 1);
            }
            c += 2;
        }
    }
    void retire(const VoiceBase& v) override { outputs[size_t(v.key)].fade.add(v.last); }
    void silence() override {
        voices = {};
        pads = {};
        for (auto& bus : outputs) bus.fade.rest = {};
        gate = 0;
        running = false;
        shownPhase = -1;
    }
    int active() const override { int n = 0; for (auto& v : voices) n += v.key >= 0; return n; }
    void shape(Voice& v) {
        const auto& p = settings[size_t(v.key)];
        v.speed = ratio(tuning + p.pitch) * bend * float(v.source->rate) / rate * (p.reverse ? -1.f : 1.f);
        v.fall = p.decay > 0.995f ? 1 : std::exp(-3 / (decaySeconds(p.decay) * rate));
        v.alpha = p.tone > 0.995f ? 1 : 1 - std::exp(-tau * std::min(0.45f, 180 * std::exp2(6.7f * p.tone) / rate));
        v.pan = p.pan;
        v.gain = 0.6f * p.level;
    }
    void strike(int pad, float velocity) {
        motion.aim[Motion::velocity] = velocity;  // hits of the pattern count like played ones
        motion.aim[Motion::chance] = motion.random.bipolar();
        const auto& p = settings[size_t(pad)];
        if (p.choke > 0)
            for (auto& v : voices)
                if (v.key >= 0 && settings[size_t(v.key)].choke == p.choke) v.fading = 1 / (0.004f * rate), v.off = true;
        auto& v = take(voices);
        auto& index = pads[size_t(pad)].variant;
        int count = 0;
        while (count < 8 && sample(pad * 8 + count)) ++count;
        if (count > 0) {
            const int layers = p.layers ? std::min(count, int(p.layers) == 1 ? count : int(p.layers)) : 1;
            const int layer = std::clamp(int(velocity * float(layers)), 0, layers - 1);
            const int first = layer * count / layers, next = (layer + 1) * count / layers;
            v.source = sample(8 * pad + first + index % (next - first));
            index = (index + 1) % 840;  // common multiple of every possible variant count
        }
        if (!v.source) v.source = kitOf(bank, kit)[size_t(pad)].get();
        v.key = pad;
        v.envelope = velocity;
        const int size = v.source->size();
        const int start = std::clamp(int(p.start * float(size)), 0, size - 2);
        const int end = std::clamp(int(p.end * float(size)), start + 2, size);
        v.first = p.reverse ? size - end : start;
        v.lastFrame = p.reverse ? size - start : end;
        v.position = p.reverse ? v.lastFrame - 1 : v.first;
        shape(v);
        hits[size_t(pad)].fetch_add(1, std::memory_order_relaxed);
    }
    void note(int key, float velocity) override {
        if (key == 60) {
            gate = velocity;
            if (velocity == 0) return;
            phase = 0;
            for (auto& pad : pads) pad.step = -1;
            running = true;
            align();
        } else if (key >= 36 && key < 52) {
            if (velocity > 0) strike(key - 36, velocity);
            else if (settings[size_t(key - 36)].gate)
                for (auto& v : voices) if (v.key == key - 36) v.fading = 1 / (0.012f * rate), v.off = true;
        }
    }
    void control() override {
        for (auto& rhythm : rhythms) rhythm.update();
        for (auto& v : voices) if (v.key >= 0) shape(v);
        const bool now = gate > 0 || (run && transport.playing);
        if (now && !running) {
            if (gate == 0) phase = 0;
            for (auto& pad : pads) pad.step = -1;
        }
        running = now;
        align();
        shownPhase.store(running ? float(phase) : -1.f, std::memory_order_relaxed);
    }
    void align() {  // to the bars of the host
        if (!running || !sync || !transport.playing) return;
        const double x = transport.ppq / (transport.bar * bars), at = x - std::floor(x), apart = std::abs(at - phase);
        if (std::min(apart, 1 - apart) < 1.e-4) return;
        phase = at;
        for (size_t j = 0; j < 16; ++j) {  // do not strike in the middle of a step
            const double step = phase * rhythms[j].count;
            pads[j].step = step - std::floor(step) < 0.02 ? -1 : place(rhythms[j]);
        }
    }
    int place(const Rhythm& rhythm) const {  // the step that sounds now, with swing
        const double x = phase * rhythm.count;
        const int step = std::min(int(x), rhythm.count - 1);
        return step % 2 && x - step < 0.5 * double(swing) ? step - 1 : step;
    }
    void render(float* l, float* r, int frames) override {
        const double tempo = sync && transport.bpm > 0 ? transport.bpm : double(bpm);
        const double advance = tempo / (60 * (sync ? transport.bar : 4) * bars * rate);
        for (int i = 0; i < frames; ++i) {
            if ((running && run && transport.playing) || gate > 0) {
                for (size_t j = 0; j < 16; ++j) {
                    const auto& rhythm = rhythms[j];
                    if (int(rhythm.hits) == 0) continue;
                    const int step = place(rhythm);
                    auto& pad = pads[j];
                    const float force = gate > 0 ? gate : 0.85f;
                    const int times = int(settings[j].repeat);
                    if (pad.step != step) {
                        pad.step = step;
                        pad.live = rhythm.order[size_t(step)] >= 0 && (settings[j].chance >= 1 || random.unit() < settings[j].chance);
                        if (pad.live) strike(int(j), force);
                        pad.struck = int((phase * rhythm.count - step) * times);
                    } else if (times > 1 && pad.live) {
                        const int part = std::min(times - 1, int((phase * rhythm.count - step) * times));
                        if (part > pad.struck) pad.struck = part, strike(int(j), force * (1 - 0.5f * float(part) / float(times)));
                    }
                }
                phase += advance;
                if (phase >= 1) {
                    phase -= 1;
                    for (auto& pad : pads) pad.step = -1;
                }
            }
            std::array<Stereo, 16> mix{};
            for (auto& v : voices) {
                if (v.key < 0) continue;
                auto x = v.source->read(v.position, v.first, v.lastFrame, false);
                if (v.alpha < 1) {
                    v.low.left += v.alpha * (x.left - v.low.left);
                    v.low.right += v.alpha * (x.right - v.low.right);
                    v.lower.left += v.alpha * (v.low.left - v.lower.left);
                    v.lower.right += v.alpha * (v.low.right - v.lower.right);
                    x = v.lower;
                }
                v.last = {};
                v.last.add(x, v.gain * v.envelope * v.fade, v.pan);
                mix[size_t(v.key)].add(v.last, 1);
                v.envelope *= v.fall;
                v.fade -= v.fading;
                v.position += v.speed;
                if (v.position >= v.lastFrame || v.position < v.first || v.fade <= 0 || v.envelope < 1.e-5f) {
                    if (v.fade > 0) retire(v);
                    v.key = -1;
                }
            }
            Stereo sum;
            for (size_t j = 0; j < mix.size(); ++j) {
                auto& out = outputs[j];
                mix[j].add(out.fade.next(), 1);
                if (out.left) {
                    out.left[blockOffset + i] = mix[j].left;
                    out.right[blockOffset + i] = mix[j].right;
                }
                sum.add(mix[j], 1);
            }
            l[i] = sum.left;
            r[i] = sum.right;
        }
    }

    Design design() const override {
        return {1000, 640, {
            {"Selected pad", {508, 64, 476, 344}, kCyan, {"pad#Level", "pad#Pan", "pad#Pitch", "pad#Tone", "pad#Decay", "pad#Layers", "pad#Start", "pad#End", "pad#Choke", "pad#Reverse", "pad#Gate"}, 6},
            {"Pattern of this pad", {508, 420, 476, 184}, kMint, {"pad#Steps", "pad#Hits", "pad#Rotate", "pad#Chance", "pad#Repeat"}, 5},
            {"Kit and playback", {16, 396, 480, 208}, kBlue, {"bank", "kit", "pitch", "level", "swing", "run", "sync", "bpm", "bars"}, 5},
        }, {}};
    }
    void displays(Editor& e) override {
        e.pads({16, 64, 480, 320});
        e.wave({524, 90, 444, 84}, -1, "pad#Start", "pad#End");
        e.lane({524, 450, 444, 52}, "pad#", {}, kMint);
    }
    SamplePtr builtin(int pad) const override { return kitOf(find("bank")->get(), find("kit")->get())[size_t(pad)]; }

    static Values beat(std::initializer_list<std::array<int, 4>> lanes, Values more = {}) {
        Values all;
        for (int i = 1; i <= 16; ++i) all.emplace_back("pad" + juce::String(i) + "Hits", 0.f);
        for (const auto& lane : lanes) {
            const auto id = "pad" + juce::String(lane[0]);
            all.emplace_back(id + "Steps", float(lane[1]));
            all.emplace_back(id + "Hits", float(lane[2]));
            all.emplace_back(id + "Rotate", float(lane[3]));
        }
        all.insert(all.end(), more.begin(), more.end());
        return all;
    }
    std::vector<Preset> presets() const override {
        return {
            {"Beats/Straight Studio", {}},
            {"Beats/Four on the Floor", beat({{1, 16, 4, 0}, {3, 16, 2, 4}, {7, 16, 4, 2}, {11, 4, 1, 3}}, {{"pad7Level", 0.7f}, {"pad11Level", 0.45f}})},
            {"Beats/Tresillo", beat({{1, 8, 3, 0}, {4, 16, 2, 4}, {7, 16, 9, 0}, {2, 16, 5, 1}}, {{"swing", 0.2f}, {"pad7Level", 0.55f}, {"pad2Level", 0.5f}, {"pad2Pan", 0.35f}})},
            {"Beats/Half Time", beat({{1, 16, 3, 0}, {3, 2, 1, 1}, {7, 16, 8, 0}, {11, 16, 1, 14}}, {{"bars", 1}, {"kit", 1}, {"swing", 0.25f}, {"pad7Level", 0.6f}})},
            {"Beats/Breakneck", beat({{1, 16, 3, 0}, {3, 16, 2, 4}, {5, 16, 3, 7}, {7, 16, 11, 0}, {16, 8, 3, 1}}, {{"pad5Level", 0.4f}, {"pad7Level", 0.6f}, {"pad16Level", 0.4f}, {"pitch", 2}})},
            {"Beats/Rolling Hats", beat({{1, 16, 3, 0}, {3, 16, 2, 4}, {7, 16, 8, 0}, {11, 16, 1, 14}, {2, 16, 5, 1}},
                routed({{"kit", 3}, {"pad7Repeat", 3}, {"pad7Chance", 0.8f}, {"pad7Level", 0.6f}, {"pad2Chance", 0.5f}, {"pad2Level", 0.45f}, {"pad3Repeat", 2}, {"curve1Length", 6}}, {{Motion::curve1, "pad7Tone", -0.45}, {Motion::curve1, "pad7Pitch", 0.12}}))},
            {"Beats/Never Twice", beat({{1, 16, 5, 0}, {3, 16, 2, 4}, {5, 16, 7, 1}, {7, 16, 11, 0}, {12, 12, 5, 2}, {15, 16, 4, 3}},
                {{"kit", 1}, {"bars", 2}, {"swing", 0.2f}, {"pad1Chance", 0.85f}, {"pad5Chance", 0.35f}, {"pad5Level", 0.4f}, {"pad7Chance", 0.7f}, {"pad7Level", 0.55f}, {"pad12Chance", 0.6f}, {"pad12Level", 0.6f}, {"pad12Pan", -0.4f}, {"pad15Chance", 0.45f}, {"pad15Repeat", 2}, {"pad15Pan", 0.4f}})},
            {"Beats/Broken Two Step", beat({{1, 16, 2, 0}, {3, 16, 2, 4}, {7, 16, 7, 1}, {11, 16, 1, 6}, {2, 16, 3, 3}, {5, 16, 2, 7}},
                {{"kit", 3}, {"bars", 2}, {"swing", 0.4f}, {"pad5Chance", 0.5f}, {"pad5Level", 0.4f}, {"pad7Level", 0.55f}, {"pad2Level", 0.5f}, {"pad2Chance", 0.7f}, {"pad2Pan", 0.3f}, {"pad11Level", 0.45f}})},
            {"Beats/Filter House", beat({{1, 16, 4, 0}, {4, 16, 2, 4}, {7, 16, 16, 0}, {11, 4, 1, 3}, {2, 16, 3, 2}},
                routed({{"pad7Level", 0.4f}, {"pad11Level", 0.5f}, {"pad2Level", 0.45f}, {"pad2Pan", -0.3f}, {"swing", 0.15f}, {"curve1Length", 7}, {"curve2Length", 5}}, {{Motion::curve1, "pad7Tone", -0.5}, {Motion::curve2, "pad7Level", -0.15}, {Motion::wheel, "pad1Tone", -0.6}}))},
            {"Beats/Slow Trap", beat({{1, 16, 3, 0}, {4, 2, 1, 1}, {7, 16, 8, 0}, {11, 16, 1, 10}, {5, 16, 1, 15}},
                routed({{"kit", 1}, {"level", 0.7f}, {"pad7Repeat", 2}, {"pad7Level", 0.5f}, {"pad7Chance", 0.9f}, {"pad11Level", 0.45f}, {"pad5Repeat", 4}, {"pad5Level", 0.4f}, {"curve1Length", 6}}, {{Motion::curve1, "pad7Pitch", 0.15}, {Motion::chance, "pad7Pan", 0.2}}))},
            {"Polymeter/Eleven Bells", beat({{1, 16, 4, 0}, {16, 11, 5, 0}, {2, 13, 5, 1}, {9, 7, 3, 2}, {3, 16, 1, 12}},
                {{"bars", 2}, {"pad16Level", 0.45f}, {"pad16Pan", 0.4f}, {"pad2Level", 0.5f}, {"pad2Pan", -0.4f}, {"pad9Level", 0.5f}, {"pad3Level", 0.8f}})},
            {"Polymeter/Seven Against Five", beat({{1, 7, 3, 0}, {3, 5, 2, 1}, {7, 16, 7, 0}, {12, 11, 5, 0}, {15, 13, 4, 2}}, {{"bars", 2}, {"pad12Pan", -0.5f}, {"pad15Pan", 0.5f}, {"pad12Level", 0.6f}, {"pad15Level", 0.6f}})},
            {"Polymeter/Tom Circle", beat({{1, 16, 4, 0}, {6, 12, 5, 0}, {8, 16, 3, 5}, {10, 12, 5, 2}, {13, 9, 4, 1}, {9, 16, 8, 1}}, {{"pad10Pan", -0.4f}, {"pad13Pan", 0.4f}, {"pad9Level", 0.5f}, {"level", 0.62f}})},
            {"Industrial/Rust Engine", beat({{1, 16, 7, 0}, {5, 16, 4, 2}, {12, 16, 5, 3}, {2, 16, 11, 0}, {14, 16, 1, 0}},
                routed({{"level", 0.42f}, {"kit", 2}, {"pitch", -3}, {"pad5Repeat", 2}, {"pad5Level", 0.6f}, {"pad2Level", 0.4f}, {"pad2Chance", 0.7f}, {"pad12Level", 0.6f}, {"pad12Pan", -0.3f}, {"pad14Level", 0.25f}, {"pad14Decay", 0.5f}, {"curve1Length", 7}}, {{Motion::curve1, "pad12Pitch", -0.15}, {Motion::curve1, "pad2Tone", -0.4}}))},
            {"Industrial/Press Hall", beat({{1, 16, 4, 0}, {3, 16, 2, 4}, {14, 8, 1, 6}, {12, 16, 7, 1}, {2, 16, 9, 0}}, {{"level", 0.55f}, {"kit", 2}, {"pad14Level", 0.4f}, {"pad14Decay", 0.6f}, {"pad12Tone", 0.5f}, {"pad2Level", 0.5f}})},
            {"Industrial/Conveyor", beat({{1, 16, 6, 0}, {4, 16, 3, 3}, {7, 16, 16, 0}, {15, 7, 3, 0}}, {{"level", 0.36f}, {"kit", 2}, {"pitch", -4}, {"pad7Level", 0.4f}, {"pad15Reverse", 1}})},
            {"Minimal/Dust and Air", beat({{1, 16, 3, 0}, {2, 16, 3, 2}, {9, 16, 5, 1}, {15, 14, 2, 5}, {4, 16, 1, 12}},
                {{"kit", 3}, {"bars", 2}, {"swing", 0.3f}, {"pad2Chance", 0.7f}, {"pad2Pan", 0.4f}, {"pad9Level", 0.5f}, {"pad9Pan", -0.3f}, {"pad15Chance", 0.6f}, {"pad15Pan", -0.5f}, {"pad15Level", 0.5f}, {"pad4Level", 0.5f}})},
            {"Minimal/Pocket Clicks", beat({{1, 16, 4, 0}, {2, 16, 5, 2}, {7, 16, 7, 1}, {12, 9, 2, 1}, {15, 16, 3, 3}}, {{"kit", 3}, {"swing", 0.35f}, {"pad2Pan", -0.4f}, {"pad15Pan", 0.4f}})},
            {"Vintage/Electro Boom", beat({{1, 16, 3, 0}, {3, 16, 2, 4}, {7, 16, 16, 0}, {12, 16, 5, 2}, {4, 16, 1, 12}, {15, 16, 3, 3}},
                {{"bank", 1}, {"kit", 1}, {"level", 0.7f}, {"pad7Level", 0.5f}, {"pad12Level", 0.4f}, {"pad12Pan", 0.3f}, {"pad15Level", 0.4f}, {"pad15Pan", -0.4f}, {"pad4Level", 0.7f}})},
            {"Vintage/Slow Machine Soul", beat({{1, 16, 3, 0}, {4, 16, 2, 4}, {7, 16, 8, 0}, {11, 16, 1, 14}, {13, 16, 3, 6}, {2, 16, 5, 1}},
                {{"bank", 1}, {"kit", 1}, {"swing", 0.25f}, {"level", 0.7f}, {"pad7Level", 0.5f}, {"pad11Level", 0.5f}, {"pad13Level", 0.5f}, {"pad13Pan", 0.4f}, {"pad13Chance", 0.7f}, {"pad2Level", 0.35f}, {"pad2Pan", -0.3f}})},
            {"Vintage/First Warehouse", beat({{1, 16, 4, 0}, {4, 16, 2, 4}, {7, 16, 16, 0}, {11, 16, 4, 2}, {2, 16, 5, 1}, {16, 8, 8, 0}},
                {{"bank", 1}, {"kit", 2}, {"level", 0.6f}, {"pad7Level", 0.35f}, {"pad11Level", 0.6f}, {"pad2Level", 0.4f}, {"pad2Pan", 0.3f}, {"pad16Level", 0.25f}})},
            {"Vintage/Acid Shuffle", beat({{1, 16, 4, 0}, {3, 16, 2, 4}, {5, 16, 3, 7}, {7, 16, 11, 0}, {11, 16, 4, 2}, {6, 16, 3, 3}},
                {{"bank", 1}, {"kit", 2}, {"swing", 0.3f}, {"level", 0.6f}, {"pad5Level", 0.4f}, {"pad5Chance", 0.7f}, {"pad7Level", 0.45f}, {"pad11Level", 0.5f}, {"pad6Level", 0.5f}, {"pad6Chance", 0.6f}})},
            {"Vintage/Big Hair Ballad", beat({{1, 16, 3, 0}, {3, 16, 2, 4}, {4, 16, 2, 4}, {7, 16, 8, 0}, {15, 16, 4, 2}, {10, 16, 1, 13}, {6, 16, 1, 14}, {8, 16, 1, 15}},
                {{"bank", 1}, {"kit", 0}, {"level", 0.68f}, {"pad4Level", 0.6f}, {"pad7Level", 0.55f}, {"pad15Level", 0.4f}, {"pad15Pan", 0.4f}, {"pad10Pan", 0.3f}, {"pad8Pan", -0.4f}, {"pad10Chance", 0.5f}, {"pad6Chance", 0.5f}, {"pad8Chance", 0.5f}})},
            {"Vintage/Lounge Box", beat({{1, 16, 4, 0}, {15, 16, 5, 0}, {9, 16, 16, 0}, {7, 16, 4, 2}, {13, 16, 3, 3}, {10, 16, 2, 6}},
                {{"bank", 1}, {"kit", 3}, {"swing", 0.15f}, {"pad15Level", 0.6f}, {"pad15Pan", 0.25f}, {"pad9Level", 0.45f}, {"pad13Level", 0.7f}, {"pad13Pan", -0.4f}, {"pad10Level", 0.7f}, {"pad10Pan", -0.2f}})},
            {"Modern/Low End Trap", beat({{1, 16, 3, 0}, {4, 2, 1, 1}, {7, 16, 8, 0}, {11, 16, 1, 10}, {5, 16, 1, 15}, {15, 16, 2, 6}},
                routed({{"bank", 2}, {"kit", 1}, {"level", 0.6f}, {"pad7Repeat", 2}, {"pad7Level", 0.6f}, {"pad7Chance", 0.9f}, {"pad11Level", 0.5f}, {"pad5Repeat", 4}, {"pad5Level", 0.45f}, {"pad15Level", 0.25f}, {"pad15Pan", 0.4f}, {"curve1Length", 6}}, {{Motion::curve1, "pad7Pitch", 0.12}, {Motion::chance, "pad7Pan", 0.2}}))},
            {"Modern/Sliding Drill", beat({{1, 16, 5, 0}, {4, 16, 1, 6}, {3, 16, 1, 14}, {7, 16, 6, 0}, {2, 16, 3, 3}, {11, 16, 1, 11}},
                routed({{"bank", 2}, {"kit", 1}, {"bars", 2}, {"level", 0.55f}, {"pad1Decay", 0.62f}, {"pad7Repeat", 3}, {"pad7Chance", 0.8f}, {"pad7Level", 0.55f}, {"pad2Level", 0.4f}, {"pad2Pan", -0.3f}, {"pad11Level", 0.4f}, {"curve2Length", 6}}, {{Motion::curve2, "pad1Pitch", 0.1}}))},
            {"Modern/Concrete Techno", beat({{1, 16, 4, 0}, {4, 16, 2, 4}, {7, 16, 16, 0}, {11, 16, 4, 2}, {12, 16, 3, 3}, {16, 16, 7, 1}},
                routed({{"bank", 2}, {"kit", 2}, {"level", 0.5f}, {"pad7Level", 0.35f}, {"pad11Level", 0.55f}, {"pad4Level", 0.6f}, {"pad12Level", 0.3f}, {"pad12Pan", 0.35f}, {"pad16Level", 0.3f}, {"pad16Pan", -0.3f}, {"curve1Length", 7}}, {{Motion::curve1, "pad12Pitch", 0.15}, {Motion::curve1, "pad7Tone", -0.3}}))},
            {"Modern/Fast Liquid", beat({{1, 16, 2, 2}, {3, 16, 2, 4}, {5, 16, 3, 7}, {7, 16, 8, 0}, {15, 16, 16, 0}, {16, 8, 3, 1}},
                {{"bank", 2}, {"kit", 0}, {"swing", 0.12f}, {"level", 0.65f}, {"pad5Level", 0.4f}, {"pad5Chance", 0.7f}, {"pad7Level", 0.55f}, {"pad15Level", 0.25f}, {"pad15Pan", 0.3f}, {"pad16Level", 0.35f}, {"pad16Pan", -0.3f}, {"pitch", 1}})},
            {"Modern/Night Bus Garage", beat({{1, 16, 2, 0}, {3, 16, 2, 4}, {7, 16, 7, 1}, {11, 16, 2, 6}, {12, 16, 3, 3}, {5, 16, 2, 7}},
                {{"bank", 2}, {"kit", 0}, {"bars", 2}, {"swing", 0.45f}, {"level", 0.7f}, {"pad7Level", 0.55f}, {"pad11Level", 0.4f}, {"pad12Level", 0.4f}, {"pad12Pan", 0.35f}, {"pad12Chance", 0.7f}, {"pad5Level", 0.45f}, {"pad5Chance", 0.6f}})},
            {"Modern/Rainy Window", beat({{1, 16, 3, 0}, {3, 16, 2, 4}, {7, 16, 8, 0}, {5, 16, 1, 15}, {12, 16, 3, 6}, {15, 16, 5, 1}},
                {{"bank", 2}, {"kit", 3}, {"swing", 0.5f}, {"level", 0.75f}, {"pad7Level", 0.5f}, {"pad7Chance", 0.9f}, {"pad5Level", 0.4f}, {"pad5Chance", 0.5f}, {"pad12Level", 0.35f}, {"pad12Pan", 0.3f}, {"pad12Chance", 0.5f}, {"pad15Level", 0.3f}, {"pad15Pan", -0.35f}})},
            {"Minimal/Empty Kit (MIDI only)", beat({})},
        };
    }
public:
    SliceSampler() : Instrument(JucePlugin_Name, 16, 8, 16) {
        namePreset("Straight Studio");
        for (int i = 0; i < 16; ++i) {
            const auto id = "pad" + juce::String(i + 1), name = "Pad " + juce::String(i + 1);
            const int hits = i == 0 ? 4 : i == 2 ? 2 : i == 6 ? 7 : 0;
            rhythms.emplace_back(*this, id, name, 16, hits, i == 2 ? 4 : 0);
            settings.push_back({
                knob(id + "Level", name + " Level", 0, 1.5f, 1, {.label = "Level", .help = "Loudness of this pad."}),
                knob(id + "Pan", name + " Pan", -1, 1, 0, {.label = "Pan", .help = "Stereo position of this pad.", .text = panText}),
                knob(id + "Pitch", name + " Pitch", -24, 24, 0, {.step = 0.1f, .label = "Pitch", .unit = "st", .help = "Transposes this pad."}),
                knob(id + "Start", name + " Start", 0, 0.99f, 0, {.label = "Start", .help = "Skips the beginning of the sound. Drag in the waveform.", .smooth = false}),
                knob(id + "Decay", name + " Decay", 0, 1, 1, {.label = "Decay", .help = "Fades the sound out. Full plays it to its end.", .text = decayText}),
                knob(id + "Tone", name + " Tone", 0, 1, 1, {.label = "Tone", .help = "Low-pass filter of this pad.", .text = toneText}),
                knob(id + "Choke", name + " Choke", 0, 4, i == 6 || i == 8 || i == 10 ? 1.f : 0.f,
                     {.label = "Choke", .help = "Pads of the same group cut each other off, like open and closed hi-hats.", .legacy = 0, .choices = {"Off", "1", "2", "3", "4"}}),
                knob(id + "Reverse", name + " Reverse", 0, 1, 0, {.label = "Reverse", .help = "Plays the sound backwards.", .choices = kOffOn}),
                knob(id + "Gate", name + " Gate", 0, 1, 0, {.label = "Gate", .help = "On: the sound stops when the key is released.", .choices = kOffOn}),
                knob(id + "End", name + " End", 0.01f, 1, 1, {.step = 0.001f, .label = "End", .help = "End of the slice. Drag the right edge in the waveform.", .smooth = false}),
                knob(id + "Layers", name + " Layers", 0, 4, 0, {.label = "Layers", .help = "Order recordings from soft to loud. Rotate cycles all samples. Velocity uses one per layer. With 2–4 layers, samples rotate within a layer.", .choices = {"Rotate", "Velocity", "2", "3", "4"}}),
                knob(id + "Chance", name + " Chance", 0, 1, 1, {.label = "Chance", .help = "How often a hit of the pattern really sounds.", .smooth = false}),
                knob(id + "Repeat", name + " Repeat", 1, 8, 1, {.step = 1, .label = "Repeat", .help = "Splits every hit of the pattern into a roll that gets softer.", .smooth = false})});
        }
        addMotion();
    }
    double getTailLengthSeconds() const override { return 30; }
};

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new SliceSampler; }

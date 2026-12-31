#include "editor.h"
#include "../dsp.h"

using namespace tapemouth;

namespace {
const SamplePtr& whale() {  // the call that sounds without recordings
    static const SamplePtr call = [] {
        auto s = std::make_shared<Sample>();
        s->name = "Synthetic call";
        s->rate = 44100;
        s->data.setSize(1, s->rate * 5);
        for (int i = 0; i < s->size(); ++i) {
            const float t = float(i) / float(s->rate);
            const float p = tau * 115 * t + 5 * std::sin(3 * t) + 0.6f * std::sin(27 * t);
            s->data.setSample(0, i, 0.63f * std::sin(p) + 0.25f * std::sin(2.01f * p) + 0.12f * std::sin(4.05f * p));
        }
        return s;
    }();
    return call;
}
constexpr float kBeats[] = {0.25f, 0.5f, 0.75f, 1, 1.5f};
}

class VaultResonance final : public Instrument {
    const float& octave = knob("octave", "Octave", -2, 2, 0, {.step = 1, .help = "Moves the pad by whole octaves.", .legacy = -1, .smooth = false});
    const float& movement = knob("movement", "Movement", 0, 1, 0.48f, {.help = "Slow drift of phase and stereo position. The modulation wheel adds to it."});
    const float& overtone = knob("overtone", "Overtone", 0, 1, 0.45f, {.help = "A slightly detuned upper partial."});
    const float& texture = knob("texture", "Texture", 0, 1, 0.62f, {.help = "Level of the independent cloud of short, scattered partials. Classic mode retains the old overtone mix."});
    const float& harmonics = knob("harmonics", "Harmonics", 0, 1, 0.25f, {.label = "Brightness", .help = "Adds the higher harmonics. Velocity opens them.", .legacy = 0});
    const float& attack = knob("attack", "Attack", 0.005f, 5, 0.38f, {.step = 0.005f, .skew = 0.5f, .unit = "s", .help = "Time to full level.", .smooth = false});
    const float& hold = knob("hold", "Hold", 0, 2, 0.22f, {.skew = 0.5f, .unit = "s", .help = "Time at full level before the decay.", .smooth = false});
    const float& decay = knob("decay", "Decay", 0.01f, 5, 1.55f, {.skew = 0.5f, .unit = "s", .help = "Time down to the sustain level.", .smooth = false});
    const float& sustain = knob("sustain", "Sustain", 0, 1, 0.78f, {.help = "Level while the key is held."});
    const float& release = knob("release", "Release", 0.02f, 5, 1.6f, {.skew = 0.5f, .unit = "s", .help = "Fade-out after the key is released.", .smooth = false});
    const float& hall = knob("hall", "Hall", 0, 1, 0.35f, {.help = "Dense reverb of a large vault over everything.", .legacy = 0});
    const float& space = knob("space", "Space", 0, 1, 0.55f, {.label = "Echoes", .help = "Level of the early reflections and the echo."});
    const float& shimmer = knob("shimmer", "Shimmer", 0, 1, 0, {.help = "Feeds the echoes back one octave higher."});
    const float& sync = knob("sync", "Echo sync", 0, 1, 1, {.label = "Sync", .help = "The echo follows the tempo of the host.", .legacy = 0, .choices = kOffOn});
    const float& division = knob("division", "Echo time", 0, 4, 2, {.label = "Time", .help = "Note value of the echo.", .choices = {"1/16", "1/8", "1/8 dot", "1/4", "1/4 dot"}});
    const float& bpm = knob("bpm", "Echo (BPM)", 40, 240, 72, {.step = 0.1f, .label = "Free tempo", .unit = "BPM", .help = "Tempo of the echo without sync, or if the host has none."});
    const float& activity = knob("activity", "Call activity", 0, 1, 0.4f, {.label = "Activity", .help = "How often a held note asks for a call. 0 turns the calls off."});
    const float& probability = knob("probability", "Probability", 0, 1, 0.65f, {.label = "Chance", .help = "Chance that a call really sounds."});
    const float& gap = knob("gap", "Min gap", 0.08f, 5, 0.65f, {.skew = 0.5f, .label = "Gap", .unit = "s", .help = "Shortest time between two calls."});
    const float& length = knob("length", "Call length", 0.1f, 5, 2, {.skew = 0.6f, .label = "Length", .unit = "s", .help = "Longest duration of a call."});
    const float& distance = knob("distance", "Distance", 0, 1, 0.5f, {.help = "Far calls are quieter and darker."});
    const float& root = knob("root", "Call root", 36, 72, 38, {.step = 1, .label = "Root", .help = "Key at which a recording plays at its own pitch.", .text = [](float v) { return noteName(v); }, .smooth = false});
    const float& detune = knob("detune", "Detune", 0, 12, 2.4f, {.unit = "st", .help = "Random pitch of each call."});
    const float& granular = knob("granular", "Granular calls", 0, 1, 0, {.label = "Granular", .help = "Breaks the calls into grains.", .choices = kOffOn});
    const float& grainSize = knob("grainSize", "Grain size", 5, 300, 115, {.step = 1, .label = "Size", .unit = "ms", .help = "Length of a grain."});
    const float& density = knob("density", "Grain density", 1, 160, 28, {.step = 1, .skew = 0.5f, .label = "Density", .unit = "/ s", .help = "Grains per second."});
    const float& spray = knob("spray", "Spray", 0, 1, 0.33f, {.help = "Scatters the grains inside the recording."});
    const float& lfo = knob("lfo", "Call LFO", 0.02f, 5, 0.23f, {.skew = 0.4f, .label = "Rate", .unit = "Hz", .help = "Speed of the modulation of the calls."});
    const float& filter = knob("filter", "Filter LFO", 0, 3, 0, {.label = "Filter", .unit = "oct", .help = "Depth of the modulation of the call filter."});
    const float& position = knob("position", "Grain LFO", 0, 1, 0, {.label = "Position", .help = "Moves the grains through the recording."});
    const float& pan = knob("pan", "Pan LFO", 0, 1, 0, {.label = "Pan", .help = "Moves the calls between left and right."});

    const float& textureMode = knob("textureMode", "Texture engine", 0, 1, 1, {.label = "Engine", .help = "Cloud adds a separate layer of grains. Classic recalls early projects.", .legacy = 0, .choices = {"Classic", "Cloud"}});
    const float& padLevel = knob("padLevel", "Pad level", 0, 1, 1, {.label = "Pad", .help = "Volume of the pitched body, independent of the cloud and calls."});
    const float& callLevel = knob("callLevel", "Call level", 0, 1, 1, {.label = "Calls", .help = "Volume of the random events."});
    const float& rough = knob("rough", "Roughness", 0, 1, 0.32f, {.help = "Shorter grains, more pitch variation and wider intervals."});
    const float& tension = knob("tension", "Tension", 0, 1, 0, {.help = "Raises dissonance, grain motion, call density and stereo movement together."});
    const float& seed = knob("seed", "Seed", 1, 65535, 19871, {.step = 1, .help = "Reproduces the sequence of calls and textures on playback from reset.", .smooth = false});
    const float& scene = knob("scene", "Scene", 0, 3, 0, {.help = "Destination for Morph. The current patch is the starting point.", .choices = {"Still", "Frost", "Swarm", "Orbit"}});
    const float& morph = knob("morph", "Scene morph", 0, 1, 0, {.label = "Morph", .help = "Blends the current atmosphere into the selected scene."});
    const float& width = knob("width", "Call spread", 0, 1, 0.4f, {.label = "Spread", .help = "Spreads individual events across the stereo field and in depth.", .legacy = 0});
    const float& irMix = knob("irMix", "Room response", 0, 1, 0.28f, {.label = "IR mix", .help = "Mix of the imported impulse response, up to 8 seconds."});
    const float& freeze = knob("freeze", "Freeze hall", 0, 1, 0, {.label = "Freeze", .help = "Holds what is in the hall for as long as it is on. New notes play over it.", .choices = kOffOn});
    struct EventSettings { const float &weight, &depth, &azimuth; };
    std::deque<EventSettings> events;

    struct Room final : Bank::Prepared {
        Ir ir;
        Convolver filter;
        Room(const std::vector<float>& data, float hz) : ir(data.data(), int(data.size() / 2)), filter(hz) { filter.next = &ir; }
    };
    std::shared_ptr<Bank::Prepared> prepareBank(const Bank& bank) override {
        const auto& s = bank.slots[16];
        if (!s) return {};
        const auto frames = std::clamp(int(double(s->size()) * rate / s->rate), 1, int(8 * rate));
        std::vector<float> response(size_t(frames) * 2);
        double energy = 0;
        for (int i = 0; i < frames; ++i) {
            const auto v = s->read(double(i) * s->rate / rate, 0, s->size(), false);
            response[size_t(i) * 2] = v.left;
            response[size_t(i) * 2 + 1] = v.right;
            energy += 0.5 * (v.left * v.left + v.right * v.right);
        }
        const auto gain = float(1 / std::sqrt(std::max(1.0, energy)));
        for (auto& v : response) v *= gain;
        return std::make_shared<Room>(response, rate);
    }

    struct Particle {
        float progress = 1, speed = 0, phase = 0, step = 0, pan = 0;
    };
    struct Voice : VoiceBase {
        Random dust;
        std::array<Particle, 4> particles{};
        float until = 0;
        float gain = 0, pitch = 0, envelope = 0, fall = 0, bright = 0, high = 0, drift = 0, balance = 0;
        double age = 0, bass = 0, upper = 0, delta = 0;
    };
    struct Grain {
        double read = 0;
        float phase = 1, delta = 0;
    };
    struct Call {
        int slot = 0;
        float depth = 0, azimuth = 0, phase = 0;
        const Sample* source = nullptr;
        float pitch = 1, age = 0, duration = 0, countdown = 0;
        Stereo filtered, last;
        std::array<Grain, 48> cloud{};
    };
    std::array<Voice, 16> voices{};
    std::array<Call, 8> calls{};
    unsigned nextCall = 0;
    int lastSeed = 0;
    float stress = 0, motion = 0, scatter = 0, body = 0, mist = 0, presence = 0, frequency = 0, reach = 0;
    Random locations;
    float countdown = 0, echo = 1000, echoTarget = 1000, brightness = 0;
    int head = 0, window = 0, positionInWindow = 0, lowest = 128;
    std::vector<Stereo> room;
    juce::Reverb vault;

    void prepare() override {
        whale();
        room.resize(size_t(2.0 * rate) + 4);
        window = 2 * int(0.026 * rate);
        vault.setSampleRate(rate);
        echo = 0;
    }
    void silence() override {
        if (auto* roomIR = static_cast<Room*>(preparedBank())) roomIR->filter.reset();
        lastSeed = 0;
        countdown = 0;
        voices = {};
        calls = {};
        nextCall = 0;
        std::fill(room.begin(), room.end(), Stereo{});
        vault.reset();
        head = positionInWindow = 0;
        echo = 0;
    }
    int active() const override { int n = 0; for (auto& v : voices) n += v.key >= 0; return n; }
    void note(int key, float velocity) override {
        bool held = false;
        for (auto& v : voices)
            if (v.key >= 0 && !v.off) {
                if (v.key == key) v.off = true, v.fall = v.envelope;
                else held = true;
            }
        if (velocity == 0) return;
        auto& v = take(voices);
        v.key = key;
        v.gain = 0.24f * std::pow(velocity, 1.25f);
        v.bright = 0.35f + 0.65f * velocity;
        v.pitch = 440 * ratio(float(key - 69));
        v.dust.seed = uint32_t(seed) ^ (v.order * 2654435761u) ^ uint32_t(key);
        shape(v);
        if (!held) countdown = 0.12f * rate;
    }
    void shape(Voice& v) {
        const float hz = v.pitch * std::exp2(octave) * bend, move = std::min(1.f, motion + wheel);
        v.delta = tau * hz / rate;
        v.high = hz * 4.01f < rate * 0.46f ? 0.19f * overtone + (textureMode ? 0 : 0.1f * texture) : 0;
        v.drift = 0.11f * move * std::sin(tau * 0.19f * float(v.age) + 0.13f * float(v.key));
        v.balance = 0.44f * move * std::sin(tau * 0.13f * float(v.age) + float(v.key));
    }
    void control() override {
        if (int(seed) != lastSeed) {
            lastSeed = int(seed);
            random.seed = uint32_t(lastSeed);
            locations.seed = random.seed ^ 0x7f4a7c15u;
        }
        struct Atmosphere { float tension, movement, roughness, pad, cloud, calls, activity, distance, light; };
        static constexpr Atmosphere scenes[] = {
            {0, 0.05f, 0.08f, 1, 0.12f, 0.25f, 0.12f, 0.86f, 0.08f},
            {0.24f, 0.36f, 0.4f, 0.55f, 1, 0.5f, 0.26f, 0.7f, 0.9f},
            {0.95f, 0.83f, 1, 0.36f, 0.9f, 1, 1, 0.1f, 0.64f},
            {0.4f, 1, 0.34f, 0.78f, 0.5f, 1, 0.72f, 0.32f, 0.35f}
        };
        const auto& target = scenes[size_t(scene)];
        const auto blend = [&](float a, float b) { return a + morph * (b - a); };
        stress = blend(tension, target.tension);
        motion = std::min(1.f, blend(movement, target.movement) + 0.45f * stress);
        scatter = std::min(1.f, blend(rough, target.roughness) + 0.65f * stress);
        body = blend(padLevel, target.pad);
        mist = textureMode ? blend(texture, target.cloud) : 0;
        presence = blend(callLevel, target.calls);
        frequency = blend(activity, target.activity) * (1 + 3 * stress);
        reach = blend(distance, target.distance);
        lowest = 128;
        for (auto& v : voices) if (v.key >= 0) {
            shape(v);
            if (!v.off) lowest = std::min(lowest, v.key);
        }
        const double tempo = sync && transport.bpm > 0 ? transport.bpm : double(bpm);
        echoTarget = std::clamp(float(60 * double(kBeats[size_t(division)]) / tempo) * rate, 32.f, 1.98f * rate);
        if (echo == 0) echo = echoTarget;
        brightness = blend(harmonics, target.light);
        const float held = freeze > 0 ? std::max(0.5f, float(hall)) : float(hall);
        vault.setParameters({0.55f + 0.42f * held, 0.35f, 0.42f * held, 0.5f * (1 - 0.35f * held), 1, float(freeze)});
        shownPhase.store(calls[(nextCall + 7) % 8].source ? calls[(nextCall + 7) % 8].age / calls[(nextCall + 7) % 8].duration : -1.f, std::memory_order_relaxed);
    }
    void startCall(int key) {
        countdown = rate * std::max(float(gap), 60 / (72 * frequency));
        if (random.unit() >= probability) return;
        int n = 0;
        while (n < 16 && sample(n)) ++n;
        float total = 0;
        for (int i = 0; i < std::max(n, 1); ++i) total += events[size_t(i)].weight;
        if (total <= 0) return;
        float pick = (n ? random.unit() : 0.f) * total;
        int slot = 0;
        while (slot + 1 < n && pick >= events[size_t(slot)].weight) {
            pick -= events[size_t(slot)].weight;
            ++slot;
        }
        auto& c = calls[nextCall++ % calls.size()];
        if (c.source) stolen.add(c.last);
        c = {};
        c.slot = slot;
        c.source = n ? sample(slot) : whale().get();
        c.azimuth = locations.bipolar();
        c.depth = locations.bipolar() * 0.45f;
        c.phase = locations.unit() * tau;
        c.pitch = ratio(std::clamp(float(key) - root + random.bipolar() * detune, -24.f, 24.f)) * float(c.source->rate) / rate;
        c.duration = std::min(length * rate, float(c.source->size() - 1) / c.pitch);
        hits[0].fetch_add(1, std::memory_order_relaxed);
    }
    void addCall(Call& c, Stereo& out) {
        const auto& s = *c.source;
        const float mod = std::sin(tau * lfo * c.age / rate);
        Stereo sound;
        if (!granular) sound = s.read(std::min(double(c.age) * c.pitch, double(s.size() - 1)), 0, s.size(), false);
        else {
            if (c.countdown-- <= 0) {
                c.countdown += rate / density;
                for (auto& g : c.cloud) if (g.phase >= 1) {
                    const double at = c.age / c.duration + 0.5f * (spray * random.bipolar() + position * mod);
                    g = {(at - std::floor(at)) * s.size(), 0, 1000 / (grainSize * rate)};
                    break;
                }
            }
            const float norm = 1 / std::sqrt(std::max(1.f, density * grainSize * 0.000375f));
            for (auto& g : c.cloud) if (g.phase < 1) {
                if (g.read >= s.size()) g.read = std::fmod(g.read, double(s.size()));
                const float x = 1 - std::abs(2 * g.phase - 1);
                sound.add(s.read(g.read, 0, s.size(), true), norm * x * x * (3 - 2 * x));
                g.phase += g.delta;
                g.read += c.pitch;
            }
        }
        const auto& event = events[size_t(c.slot)];
        const float orbit = std::sin(c.phase + tau * lfo * c.age / rate);
        const float far = std::clamp(reach + event.depth + width * c.depth + stress * 0.15f * orbit, 0.f, 1.f);
        const float angle = std::clamp(event.azimuth + pan * mod + width * c.azimuth + (stress * 0.4f + (scene == 3 ? morph : 0)) * orbit, -1.f, 1.f);
        const float alpha = 1 - std::exp(-tau * std::min(0.45f, 8000 / rate * std::exp2(filter * mod - 4 * far)));
        c.filtered.left += alpha * (sound.left - c.filtered.left);
        c.filtered.right += alpha * (sound.right - c.filtered.right);
        c.last = {};
        c.last.add(c.filtered, presence * 0.17f * (1 - 0.8f * far) * std::sin(0.5f * tau * c.age / c.duration), angle);
        out.add(c.last, 1);
        if (++c.age >= c.duration) c.source = nullptr;
    }
    void cloud(Voice& v) {
        if (v.until-- <= 0) {
            const float size = rate * (0.18f - 0.145f * scatter);
            v.until += size * 0.33f;
            for (auto& grain : v.particles) if (grain.progress >= 1) {
                const float harmonic = 1 + std::floor(v.dust.unit() * (3 + 5 * scatter));
                const float spread = v.dust.bipolar() * (0.12f + 1.7f * scatter + 4.f * stress);
                float step = float(v.delta) * harmonic * ratio(spread);
                while (step > tau * 0.45f) step *= 0.5f;
                grain = {0, 1 / size, tau * v.dust.unit(), step, v.dust.bipolar() * motion};
                break;
            }
        }
        for (auto& grain : v.particles) if (grain.progress < 1) {
            const float window = 4 * grain.progress * (1 - grain.progress);
            const float x = 0.19f * mist * v.gain * v.envelope * window * window * std::sin(grain.phase);
            v.last.add({x, x}, 1, grain.pan);
            grain.phase += grain.step;
            if (grain.phase >= tau) grain.phase -= tau;
            grain.progress += grain.speed;
        }
    }
    void render(float* l, float* r, int frames) override {
        for (int i = 0; i < frames; ++i) {
            const auto rest = stolen.next();
            l[i] += rest.left;
            r[i] += rest.right;
        }
        for (auto& v : voices) {
            if (v.key < 0) continue;
            // Three more harmonics, faded out before they reach the upper limit.
            const float bright = brightness * v.bright * std::clamp(4 - 20 * float(v.delta) / tau, 0.f, 1.f);
            for (int i = 0; i < frames; ++i) {
                if (!v.off)
                    v.envelope = std::min(1.f, float(v.age) / attack)
                        * (1 - std::clamp((float(v.age) - attack - hold) / decay, 0.f, 1.f) * (1 - sustain));
                else {
                    v.envelope -= v.fall / (release * rate);
                    if (v.envelope <= 0) { v.key = -1; break; }
                }
                const float p = float(v.bass) + v.drift, sine = std::sin(p), cosine = std::cos(p);
                const float second = 2 * sine * cosine;
                float tone = 0.48f * sine + 0.25f * second + v.high * std::sin(float(v.upper) + 2.3f * v.drift);
                if (bright > 0) {
                    const float third = 2 * cosine * second - sine, fourth = 2 * cosine * third - second;
                    const float fifth = 2 * cosine * fourth - third, sixth = 2 * cosine * fifth - fourth;
                    tone += bright * (0.2f * third + 0.17f * fourth + 0.1f * fifth + 0.09f * sixth);
                }
                const float value = body * v.gain * v.envelope * tone;
                v.last = {value * (1 - std::max(0.f, v.balance)), value * (1 + std::min(0.f, v.balance))};
                if (mist > 0) cloud(v);
                l[i] += v.last.left;
                r[i] += v.last.right;
                v.bass += v.delta;
                v.upper += v.delta * (4.01 + 0.23 * stress);
                v.age += 1.0 / rate;
            }
            v.bass = std::fmod(v.bass, double(tau));
            v.upper = std::fmod(v.upper, double(tau));
        }
        const int size = int(room.size());
        const auto tap = [&](int delay) { return room[size_t((head + size - delay) % size)]; };
        const int shifted = int(rate * 0.17f) + window;
        for (int i = 0; i < frames; ++i) {
            echo += std::clamp(echoTarget - echo, -0.4f, 0.4f);  // glides like tape instead of jumping
            Stereo wet, signal{l[i], r[i]};
            wet.add(tap(int(rate * 0.047f)), 0.4f);
            wet.add(tap(int(rate * 0.078f)), 0.36f);
            const int whole = int(echo);
            const float part = echo - float(whole);
            wet.add(tap(whole), 0.24f * (1 - part));
            wet.add(tap(whole + 1), 0.24f * part);
            std::swap(wet.left, wet.right);
            if (shimmer > 0) {
                const float w = 0.5f - 0.5f * std::cos(tau * float(positionInWindow) / float(window));
                wet.add(tap(shifted - positionInWindow), w * shimmer);
                wet.add(tap(shifted - (positionInWindow + window / 2) % window), (1 - w) * shimmer);
            }
            positionInWindow = (positionInWindow + 1) % window;
            room[size_t(head)] = signal;
            room[size_t(head)].add(wet, 0.44f);
            head = (head + 1) % size;
            signal.add(wet, 0.65f * space);
            if (lowest < 128 && frequency > 0 && countdown-- <= 0) startCall(lowest);
            for (auto& call : calls) if (call.source) addCall(call, signal);
            l[i] = std::tanh(signal.left);
            r[i] = std::tanh(signal.right);
        }
        if (hall > 0 || freeze > 0) vault.processStereo(l, r, frames);
        if (auto* roomIR = static_cast<Room*>(preparedBank())) {
            float response[2 * kTick];
            for (int i = 0; i < frames; ++i) response[2 * i] = l[i], response[2 * i + 1] = r[i];
            roomIR->filter.run(response, frames);
            for (int i = 0; i < frames; ++i) {
                l[i] += irMix * (response[2 * i] - l[i]);
                r[i] += irMix * (response[2 * i + 1] - r[i]);
            }
        }
    }

    Design design() const override {
        return {1000, 778, {
            {"Pad", {16, 64, 480, 124}, kCyan, {"octave", "movement", "overtone", "texture", "harmonics"}, 5},
            {"Envelope", {508, 64, 476, 208}, kMint, {"attack", "hold", "decay", "sustain", "release"}, 5},
            {"Space", {16, 200, 480, 208}, kBlue, {"hall", "freeze", "shimmer", "irMix", "level", "space", "sync", "division", "bpm"}, 5},
            {"Calls", {508, 284, 476, 262}, kAmber, {"activity", "probability", "gap", "length", "distance", "root", "detune"}, 7},
            {"Call grains", {16, 420, 236, 126}, kViolet, {"granular", "grainSize", "density", "spray"}, 4},
            {"Call motion", {260, 420, 236, 126}, kViolet, {"lfo", "filter", "position", "pan"}, 4},
            {"Atmosphere", {16, 558, 586, 126}, kCyan, {"tension", "scene", "morph", "padLevel", "callLevel", "textureMode", "rough", "seed"}, 8},
            {"Event designer", {614, 558, 370, 126}, kAmber, {"call#Weight", "call#Depth", "call#Pan", "width"}, 4},
        }, {16, 694, 968, 48}};
    }
    void displays(Editor& e) override {
        e.envelope({524, 90, 444, 92}, {"attack", "hold", "decay", "sustain", "release"});
        e.wave({524, 312, 242, 134}, 0, {}, {});
        e.samplePicker({778, 346, 190, 62}, 1, "Room IR...", "Import the first eight seconds of a room response. Adjust IR mix in Space.");
        struct Selector final : Display {
            juce::ComboBox box;
            unsigned revision = ~0u;
            explicit Selector(Editor& window) : Display(window) {
                help = "Select the recording to edit. Spread is global. Weight, Depth and Pan belong to one event.";
                box.onChange = [this] { if (box.getSelectedId() > 0) editor.choose(box.getSelectedId() - 1); };
                addAndMakeVisible(box);
                refresh();
            }
            void resized() override { box.setBounds(getLocalBounds()); }
            void refresh() override {
                const auto next = editor.synth.bankRevision.load();
                if (revision == next) return;
                revision = next;
                box.clear(juce::dontSendNotification);
                for (int i = 0; i < 16; ++i) {
                    const auto name = editor.synth.slotName(i);
                    if (i > 0 && name.isEmpty()) break;
                    box.addItem(juce::String(i + 1) + "  " + (name.isEmpty() ? "Synthetic call" : name), i + 1);
                }
                editor.choose(std::min(editor.pad, box.getNumItems() - 1));
                box.setSelectedId(editor.pad + 1, juce::dontSendNotification);
            }
        };
        e.show(std::make_unique<Selector>(e), {758, 564, 214, 24});
    }
    SamplePtr builtin(int group) const override { return group == 0 ? whale() : SamplePtr{}; }
    int capacity(int group) const override { return group == 0 ? 16 : 1; }
    std::vector<Preset> presets() const override {
        return {
            {"Pads/Open Vault", {}},
            {"Pads/Slow Orbit", {{"scene", 3}, {"morph", 0.75f}, {"width", 0.8f}, {"pan", 0.4f}, {"hall", 0.6f}}},
            {"Pads/Crystal Dust", {{"scene", 1}, {"morph", 0.85f}, {"shimmer", 0.45f}, {"attack", 0.7f}, {"release", 2.8f}}},
            {"Pads/Warm Stone", {{"overtone", 0.2f}, {"texture", 0.2f}, {"harmonics", 0.45f}, {"attack", 0.7f}, {"release", 2.4f}, {"activity", 0}, {"hall", 0.5f}}},
            {"Pads/Cathedral Light", {{"octave", 1}, {"shimmer", 0.6f}, {"harmonics", 0.3f}, {"attack", 1.1f}, {"release", 3.2f}, {"space", 0.8f}, {"hall", 0.7f}, {"activity", 0.15f}}},
            {"Pads/Organ Crypt", {{"attack", 0.03f}, {"hold", 0}, {"sustain", 1}, {"release", 0.35f}, {"harmonics", 0.85f}, {"overtone", 0.7f}, {"movement", 0.2f}, {"activity", 0}, {"hall", 0.55f}, {"space", 0.2f}}},
            {"Pads/Shimmer Veil", {{"shimmer", 1}, {"attack", 1.8f}, {"release", 4}, {"harmonics", 0.1f}, {"movement", 0.8f}, {"space", 1}, {"hall", 0.6f}, {"activity", 0}}},
            {"Pads/Moving Walls", routed({{"scene", 3}, {"morph", 0.2f}, {"shimmer", 0.2f}, {"hall", 0.55f}, {"attack", 0.6f}, {"release", 2.6f}, {"curve1Length", 8}, {"curve2Length", 4}},
                {{Motion::curve1, "morph", 0.65}, {Motion::curve1, "tension", 0.2}, {Motion::curve2, "harmonics", 0.25}, {Motion::wheel, "shimmer", 0.6}})},
            {"Pads/Breathing Choir", routed({{"harmonics", 0.2f}, {"overtone", 0.35f}, {"texture", 0.35f}, {"attack", 0.9f}, {"release", 2.8f}, {"hall", 0.55f}, {"activity", 0}, {"curve1Length", 7}, {"curve2Length", 8}},
                {{Motion::curve1, "harmonics", 0.35}, {Motion::curve2, "movement", 0.4}, {Motion::pressure, "shimmer", 0.6}, {Motion::velocity, "harmonics", 0.2}})},
            {"Pads/Frost Line", routed({{"octave", 1}, {"scene", 1}, {"morph", 0.4f}, {"harmonics", 0.15f}, {"texture", 0.8f}, {"attack", 1.2f}, {"release", 3.4f}, {"hall", 0.65f}, {"shimmer", 0.35f}, {"activity", 0}, {"curve1Length", 8}},
                {{Motion::curve1, "morph", 0.5}, {Motion::wheel, "tension", 0.5}})},
            {"Keys/Gated Vault", drawn(routed({{"level", 0.25f}, {"attack", 0.01f}, {"hold", 0.1f}, {"sustain", 0.9f}, {"release", 0.4f}, {"harmonics", 0.65f}, {"overtone", 0.3f}, {"texture", 0.15f}, {"space", 0.4f}, {"hall", 0.25f}, {"activity", 0}, {"curve1Length", 5}, {"curve1Smooth", 0.1f}},
                {{Motion::curve1, "level", 0.65}, {Motion::curve1, "harmonics", 0.25}, {Motion::wheel, "hall", 0.5}}), 1, {1, 0.2, 0.7, 0.2, 1, 0.5, 0, 0.7})},
            {"Keys/Velvet Organ", routed({{"attack", 0.02f}, {"hold", 0}, {"sustain", 1}, {"release", 0.25f}, {"harmonics", 0.45f}, {"overtone", 0.5f}, {"texture", 0}, {"movement", 0.3f}, {"space", 0.15f}, {"hall", 0.3f}, {"activity", 0}},
                {{Motion::wheel, "movement", 0.6}, {Motion::pressure, "harmonics", 0.4}, {Motion::key, "overtone", -0.3}})},
            {"Keys/Struck Bell Vault", {{"attack", 0.005f}, {"hold", 0}, {"decay", 1.8f}, {"sustain", 0}, {"release", 1.6f}, {"overtone", 1}, {"texture", 1}, {"harmonics", 0.4f}, {"movement", 0.2f}, {"activity", 0}, {"hall", 0.5f}}},
            {"Keys/Dub Stabs", {{"attack", 0.005f}, {"hold", 0.05f}, {"decay", 0.3f}, {"sustain", 0}, {"release", 0.3f}, {"harmonics", 0.9f}, {"space", 1}, {"division", 2}, {"hall", 0.2f}, {"activity", 0}}},
            {"Keys/Low Drone", {{"octave", -1}, {"attack", 0.9f}, {"sustain", 1}, {"release", 2.8f}, {"harmonics", 0.6f}, {"movement", 0.7f}, {"activity", 0.1f}}},
            {"Creatures/Night Watch", routed({{"padLevel", 0.6f}, {"activity", 0.5f}, {"probability", 0.8f}, {"gap", 0.9f}, {"length", 2.6f}, {"distance", 0.55f}, {"detune", 4}, {"width", 0.9f}, {"hall", 0.7f}, {"harmonics", 0.15f}, {"seed", 4711}, {"curve1Length", 8}},
                {{Motion::curve1, "distance", 0.35}, {Motion::wheel, "activity", 0.5}})},
            {"Creatures/Rising Panic", routed({{"scene", 2}, {"morph", 0.2f}, {"activity", 0.6f}, {"gap", 0.3f}, {"probability", 0.9f}, {"width", 0.8f}, {"hall", 0.5f}, {"harmonics", 0.3f}, {"seed", 902}, {"curve1Length", 8}, {"curve1Mode", 2}},
                {{Motion::curve1, "tension", 0.8}, {Motion::curve1, "morph", 0.5}, {Motion::wheel, "tension", 0.4}})},
            {"Creatures/Deep Callers", {{"activity", 0.8f}, {"probability", 0.9f}, {"distance", 0.25f}, {"length", 3.4f}, {"detune", 5}, {"hall", 0.6f}, {"harmonics", 0.1f}}},
            {"Creatures/Approaching Swarm", {{"scene", 2}, {"morph", 0.86f}, {"gap", 0.17f}, {"granular", 1}, {"grainSize", 47}, {"seed", 524}, {"width", 0.87f}}},
            {"Creatures/Ritual Echoes", {{"seed", 3344}, {"texture", 0.25f}, {"padLevel", 0.35f}, {"tension", 0.54f}, {"gap", 0.45f}, {"hall", 0.65f}, {"probability", 0.95f}}},
            {"Creatures/Far Colony", {{"activity", 1}, {"gap", 0.3f}, {"probability", 0.8f}, {"distance", 0.8f}, {"length", 1.2f}, {"detune", 9}, {"pan", 0.9f}, {"lfo", 0.6f}, {"hall", 0.8f}}},
            {"Creatures/Insect Walls", {{"activity", 1}, {"gap", 0.12f}, {"probability", 1}, {"granular", 1}, {"grainSize", 14}, {"density", 70}, {"spray", 0.8f}, {"distance", 0.3f}, {"root", 36}, {"detune", 12}, {"filter", 1.4f}, {"lfo", 3.2f}, {"pan", 0.7f}}},
            {"Creatures/Frozen Breath", {{"granular", 1}, {"grainSize", 240}, {"density", 18}, {"position", 0.7f}, {"lfo", 0.1f}, {"length", 5}, {"activity", 0.6f}, {"probability", 1}, {"distance", 0.4f}, {"attack", 1.4f}, {"release", 3}, {"hall", 0.7f}}},
        };
    }
public:
    VaultResonance() : Instrument(JucePlugin_Name, 2, 16) {
        for (int i = 1; i <= 16; ++i) {
            const auto id = "call" + juce::String(i), name = "Call " + juce::String(i);
            events.push_back({
                knob(id + "Weight", name + " weight", 0, 1, 1, {.label = "Weight", .help = "Relative chance of picking this event. Zero excludes it."}),
                knob(id + "Depth", name + " depth", -1, 1, 0, {.label = "Depth", .help = "Distance offset for this event. Negative brings it closer."}),
                knob(id + "Pan", name + " pan", -1, 1, 0, {.label = "Pan", .help = "Stereo position of this event before motion."})
            });
        }
        namePreset("Open Vault");
        addMotion();
    }
    double getTailLengthSeconds() const override { return 24; }
};

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new VaultResonance; }

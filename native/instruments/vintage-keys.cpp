// Four keyboards that are played and not sampled: an organ with turning wheels, two electric pianos and a plucked clav.
#include "mixing.h"

namespace tapemouth {
namespace {
enum Kind_ { organ, tine, reed, clav, kinds };
constexpr int kBars = 9, kWheels = 91, kLowest = 24;  // the wheels cover MIDI 24 to 114
constexpr std::array<int, kBars> kSteps{-12, 7, 0, 12, 19, 24, 28, 31, 36};
constexpr std::array<const char*, kBars> kFeet{"16'", "5 1/3'", "8'", "4'", "2 2/3'", "2'", "1 3/5'", "1 1/3'", "1'"};

struct Table {
    std::array<float, 2049> data;
    Table() { for (size_t i = 0; i < data.size(); ++i) data[i] = std::sin(tau * float(i) / 2048); }
    float operator()(float turns) const {
        const float x = (turns - std::floor(turns)) * 2048;
        const int i = std::min(int(x), 2047);
        return data[size_t(i)] + (data[size_t(i) + 1] - data[size_t(i)]) * (x - float(i));
    }
};
const Table& sine1() { static const Table table; return table; }

// tanh without the overtones that fold back: the mean over the way between two samples.
struct Valve {
    double before = 0;
    static double area(double x) { const double a = std::abs(x); return a + std::log1p(std::exp(-2 * a)) - 0.6931471805599453; }
    float tick(double x) {
        const double d = x - before, y = std::abs(d) < 1.e-4 ? std::tanh(0.5 * (x + before)) : (area(x) - area(before)) / d;
        before = x;
        return float(y);
    }
};

class VintageKeys final : public Instrument {
    const float& instrument = knob("instrument", "Instrument", 0, kinds - 1, tine, {.help = "The keyboard that is played. Notes that already sound keep theirs.", .choices = {"Organ", "Tine Piano", "Reed Piano", "Clav"}});
    std::array<const float*, kBars> bars{};
    const float& percussion = knob("percussion", "Percussion", 0, 2, 0, {.help = "A short ping on the first note after all keys were up, an octave or a fifth above it.", .choices = {"Off", "2nd", "3rd"}});
    const float& percFall = knob("percDecay", "Percussion Decay", 0.1f, 1.5f, 0.35f, {.skew = 0.6f, .label = "Ping", .unit = "s", .help = "How long the percussion rings."});
    const float& click = knob("click", "Key Click", 0, 1, 0.4f, {.label = "Click", .help = "Nine contacts close one after the other. Up: hard and audible, down: soft."});
    const float& leak = knob("leak", "Leakage", 0, 1, 0.25f, {.help = "The other wheels can be heard faintly while a key is down."});
    const float& scanner = knob("vibrato", "Organ Vibrato", 0, 6, 0, {.label = "Vibrato", .help = "V moves the pitch, C adds the straight sound to it: the chorus of the organ.", .choices = {"Off", "V1", "V2", "V3", "C1", "C2", "C3"}});

    const float& hardness = knob("hardness", "Hardness", 0, 1, 0.5f, {.help = "Felt or wood on the hammer. Hard brings out bell and bite."});
    const float& pickup = knob("pickup", "Pickup", 0, 1, 0.4f, {.help = "Pianos: how close and how far off the middle the pickup sits, from round to growling. Clav: from the neck to the bridge."});
    const float& bell = knob("bell", "Bell", 0, 1, 0.5f, {.help = "The ringing overtone of the tine or the reed. Clav: the brightness of the string."});
    const float& fall = knob("decay", "Decay", 0.3f, 12, 4, {.skew = 0.45f, .unit = "s", .help = "How long a held note rings in the middle of the keyboard."});
    const float& release = knob("release", "Release", 0.02f, 2, 0.12f, {.skew = 0.4f, .unit = "s", .help = "How quickly the damper stops the note after the key is released."});
    const float& noise = knob("mechanics", "Mechanics", 0, 1, 0.3f, {.label = "Noise", .help = "Thump of the hammer and sound of the falling key."});
    const float& mute = knob("mute", "Mute", 0, 1, 0, {.help = "A strip of felt against the strings or tines: short and dry."});
    const float& touch = knob("touch", "Touch", 0, 1, 0.7f, {.help = "How much a hard key is louder than a soft one. The sound always follows the touch."});
    const float& coils = knob("coils", "Clav Coils", 0, 3, 2, {.label = "Coils", .help = "Pickups of the clav. Opposed takes one from the other: thin and nasal.", .choices = {"Neck", "Bridge", "Both", "Opposed"}});

    const float& rotor = knob("rotor", "Rotor", 0, 2, 0, {.help = "A cabinet with turning horns. It takes its time to change speed. The modulation wheel turns Slow into Fast.", .choices = {"Off", "Slow", "Fast"}});
    const float& doppler = knob("rotorDepth", "Rotor Depth", 0, 1, 0.8f, {.label = "Depth", .help = "How clearly pitch and loudness turn."});
    const float& horn = knob("rotorBalance", "Rotor Balance", 0, 1, 0.5f, {.label = "Horn", .help = "Down: more of the drum for the bass, up: more of the horn for the treble."});
    const float& mics = knob("rotorWidth", "Rotor Width", 0, 1, 0.8f, {.label = "Width", .help = "Distance of the two microphones."});

    const float& drive = knob("drive", "Drive", 0, 1, 0.1f, {.help = "Pushes the valves of the amplifier."});
    const float& bass = knob("bass", "Bass", -12, 12, 0, {.step = 0.1f, .unit = "dB", .help = "Below about 250 Hz."});
    const float& treble = knob("treble", "Treble", -12, 12, 0, {.step = 0.1f, .unit = "dB", .help = "Above about 2 kHz."});
    const float& chorus = knob("chorus", "Chorus", 0, 1, 0, {.help = "A wide, slow shimmer as from an old pedal."});
    const float& tremolo = knob("tremolo", "Tremolo", 0, 1, 0, {.help = "The loudness swings."});
    const float& speed = knob("tremoloRate", "Tremolo Rate", 0.5f, 12, 5, {.step = 0.1f, .skew = 0.5f, .label = "Rate", .unit = "Hz", .help = "Speed of the tremolo."});
    const float& sway = knob("tremoloWidth", "Tremolo Width", 0, 1, 1, {.label = "Sway", .help = "0 %: both sides together. 100 %: from side to side."});

    struct Voice : VoiceBase {
        int kind = tine, age = 0, string = 0;
        float velocity = 0, gain = 0, first = 0, second = 0, third = 0, air = 0, strike = 0, thump = 0, dull = 0, block = 0, heard = 0, width = 1, tone = 0;
        double phase = 0;
        bool ping = false;
        std::array<float, kBars> contact{};
        std::array<int, kBars> wait{};
        Random random;  // of its own, or the sound would depend on the size of the blocks
    };
    std::array<Voice, 20> voices{};
    std::array<double, kWheels> wheel{};
    std::array<float, kWheels> turn{};
    std::array<std::array<float, kTick>, kWheels> spin{};
    std::array<float, kBars> gains{};
    std::vector<float> strings;
    int length = 0;
    float ping = 0, pinging = 0, humming = 0;
    std::unique_ptr<RotaryNode> cabinet;
    std::vector<float> scan, left, right;  // delay lines
    int64_t at = 0;
    double scanPhase = 0, chorusPhase = 0, tremoloPhase = 0;
    Valve valve;
    float deep = 0, high = 0, rotating = 0, pushed = 1;

    void prepare() override {
        sine1();
        length = juce::nextPowerOfTwo(int(rate / 22));
        strings.assign(voices.size() * size_t(length), 0);
        const auto size = size_t(juce::nextPowerOfTwo(int(0.03f * rate)));
        scan.assign(size, 0), left.assign(size, 0), right.assign(size, 0);
        cabinet = std::make_unique<RotaryNode>(double(rate));
        for (int i = 0; i < kWheels; ++i) {  // gears only come close to the tuning
            const float off = 0.7f * std::sin(float(i % 12) * 2.4f);
            turn[size_t(i)] = 440 * std::exp2((float(i + kLowest - 69) + off / 100) / 12) / rate;
        }
    }
    void silence() override {
        voices = {};
        for (int i = 0; i < kWheels; ++i) wheel[size_t(i)] = std::fmod(i * 0.377, 1.);
        std::fill(strings.begin(), strings.end(), 0.f);
        for (auto* line : {&scan, &left, &right}) std::fill(line->begin(), line->end(), 0.f);
        ping = pinging = humming = deep = high = rotating = 0;
        at = 0, scanPhase = chorusPhase = tremoloPhase = 0, valve = {};
        if (cabinet) {
            auto& c = *cabinet;
            c.horn = c.drum = 0, c.horn_hz = 0.8, c.drum_hz = 0.67;
            c.split = c.split2 = c.shade = {};
            std::fill(c.air.data.begin(), c.air.data.end(), 0.f), c.air.head = 0;
        }
    }
    int active() const override { int n = 0; for (auto& v : voices) n += v.key >= 0; return n; }

    static int wheelOf(int key) {  // the outer octaves repeat
        while (key < kLowest) key += 12;
        while (key >= kLowest + kWheels) key -= 12;
        return key - kLowest;
    }
    void note(int key, float velocity) override {
        if (velocity == 0) {
            for (auto& v : voices) if (v.key == key && !v.off) {
                v.off = true, v.age = 0;
                for (auto& w : v.wait) w = int(random.unit() * 0.002f * rate);
                if (v.kind != organ) v.thump = 0.35f * noise;
            }
            return;
        }
        const int kind = int(instrument);
        bool held = false;
        for (auto& v : voices) {
            held |= v.key >= 0 && v.kind == organ && !v.off;
            if (v.key == key && v.kind != organ && !v.off) v.off = true, v.age = 0;  // the same tine is struck again
        }
        auto& v = take(voices);
        v.string = int(&v - voices.data());
        v.key = key, v.kind = kind;
        v.random.seed = 7919u + 6661u * v.order;
        v.velocity = velocity;
        v.gain = 1 - touch + touch * velocity * std::sqrt(velocity);
        for (auto& w : v.wait) w = int(random.unit() * 0.003f * rate);
        if (kind == organ) {
            v.gain = 1;
            if (!held) ping = 1;
            return;
        }
        v.first = 1, v.second = 1, v.third = 1;
        v.thump = noise * velocity;
        v.air = std::exp2(float(key - 60) / 12);  // pitch against the middle
        if (kind == clav) {
            auto* line = strings.data() + v.string * length;
            std::fill(line, line + length, 0.f);
            const float ms = 2.3f - 1.3f * hardness - 1.f * velocity;
            v.width = std::max(2.f, std::max(0.1f, ms) * 0.001f * rate / std::sqrt(std::max(1.f, v.air)));
        }
    }

    void control() override {
        for (size_t i = 0; i < kBars; ++i) gains[i] = *bars[i] < 0.05f ? 0 : 0.085f * gainOf(-3 * (8 - *bars[i])) * std::min(1.f, *bars[i]);
        const bool quick = (rotor > 1) != (rotor > 0 && wheel_() > 0.5f);
        const double p[5]{quick ? 1. : 0., 0, doppler, horn, mics};
        if (cabinet) cabinet->update(p, {0, false});
        pushed = gainOf(-14 + 44 * drive);
    }
    float wheel_() const { return Instrument::wheel; }

    void playOrgan(Voice& v, float* to, int n) {
        const float quick = 1 - std::exp(-1 / ((0.0035f - 0.00335f * std::sqrt(click)) * rate));
        std::array<const float*, kBars> from;
        for (int b = 0; b < kBars; ++b) from[size_t(b)] = spin[size_t(wheelOf(v.key + kSteps[size_t(b)]))].data();
        const float* high_ = percussion > 0 ? spin[size_t(wheelOf(v.key + (percussion > 1 ? 19 : 12)))].data() : nullptr;
        for (int i = 0; i < n; ++i, ++v.age) {
            float sum = 0, most = 0;
            for (size_t b = 0; b < kBars; ++b) {
                const float goal = v.off ? 0.f : 1.f;
                if (v.age >= v.wait[b]) v.contact[b] += quick * (goal - v.contact[b]);
                sum += v.contact[b] * gains[b] * from[b][i];
                most = std::max(most, v.contact[b]);
            }
            if (high_) sum += 0.16f * v.contact[2] * ping * std::exp(-float(i) * pinging) * high_[i];
            v.last = {sum, sum};
            to[i] += sum;
            if (v.off && most < 1.e-4f) { v.key = -1; return; }
        }
    }
    void playPiano(Voice& v, float* to, int n) {
        const auto& sine = sine1();
        const float hz = 440 * std::exp2(float(v.key - 69) / 12) * bend, step = hz / rate;
        const float high_ = std::max(0.25f, v.air);
        const float held = fall / std::pow(high_, 0.55f) * (1 - 0.93f * mute), stop = v.off ? std::min(release, held) : held;
        const float f1 = std::exp(-1 / (std::max(0.01f, stop) * 0.45f * rate)), f2 = std::exp(-1 / (std::min(stop, (v.kind == tine ? 0.55f : 0.07f) * (1 - 0.7f * mute) / std::sqrt(high_)) * rate)),
                    f3 = std::exp(-1 / (std::min(stop, 0.045f) * rate)), rise = 1 - std::exp(-1 / ((0.0022f - 0.0018f * hardness * v.velocity) * rate)),
                    quiet = std::exp(-1 / (0.018f * rate)), dark = 1 - std::exp(-tau * 520 / rate), dc = 1 - std::exp(-tau * 12 / rate);
        const float swing = (v.kind == tine ? 0.2f + 0.85f * v.velocity : 0.25f + 0.7f * v.velocity) / std::pow(std::max(1.f, high_), 0.45f);
        const float one = v.kind == tine ? 6.267f : 6.3f, two = v.kind == tine ? 17.55f : 17.6f;
        const auto fits = [&](float ratio_) { return std::clamp(4 - 9 * step * ratio_, 0.f, 1.f); };
        const float ring = bell * (0.06f + 0.5f * hardness * v.velocity + 0.12f * hardness) * (v.kind == tine ? 0.5f : 0.3f);
        const float a2 = ring * fits(one), a3 = 0.35f * ring * hardness * fits(two);
        const float offset = 0.1f + 0.55f * pickup, close = v.kind == tine ? 3 + 6 * pickup : 0.25f + 0.68f * pickup;
        for (int i = 0; i < n; ++i, ++v.age) {
            v.first *= f1, v.second *= f2, v.third *= f3;
            v.strike += rise * (1 - v.strike);
            const float p = float(v.phase), s1 = sine(p), c1 = sine(p + 0.25f);
            const float ding = a2 * v.second * sine(float(std::fmod(v.phase * double(one), 1.))) + a3 * v.third * sine(float(std::fmod(v.phase * double(two), 1.)));
            float y;
            if (v.kind == tine) {  // the tine swings past a magnet: what it gives is the change of the field
                const float x = swing * v.first * s1 + offset, field = 1 + close * x * x;
                y = 2 * close * x / (field * field) * (swing * v.first * c1 + 2 * ding) * 0.5f;
            } else {               // the reed swings against a plate: the nearer, the stronger
                const float x = swing * v.first * (0.9f * s1 + 0.1f * sine(2 * p)) + 0.6f * ding;
                y = 0.42f * x / (1 - close * std::clamp(x, -1.05f, 1.05f));
            }
            y *= v.strike;
            v.block += dc * (y - v.block);
            v.thump *= quiet;
            v.dull += dark * (v.thump * v.random.bipolar() - v.dull);
            const float out = ((y - v.block) * v.gain + 0.5f * v.dull) * 0.8f;
            v.last = {out, out};
            to[i] += out;
            v.phase += double(step);
            if (v.phase >= 4096) v.phase -= 4096;
            if (v.first < 1.e-4f && v.thump < 1.e-4f) { v.key = -1; return; }
        }
    }
    void playClav(Voice& v, float* to, int n) {
        auto* line = strings.data() + v.string * length;
        const int mask = length - 1;
        const float hz = 440 * std::exp2(float(v.key - 69) / 12) * bend, around = std::clamp(rate / hz, 6.f, float(length) - 8);
        const float high_ = std::max(0.25f, v.air), held = 1.4f * fall / std::pow(high_, 0.4f) * (1 - 0.9f * mute);
        const float stop = std::max(0.02f, v.off ? std::min(held, 0.7f * release) : held);
        const float keep = std::exp(-6.9f * around / (stop * rate));
        const float felt = std::clamp((0.62f - 0.5f * bell) * (1 - 0.35f * std::min(1.f, high_ / 4)) + 0.25f * mute + (v.off ? 0.15f : 0.f), 0.02f, 0.9f) * std::min(1.f, rate / 96000 + 0.5f);
        const float w = tau * hz / rate;
        // Only so much damping that the fundamental can still last as long as the dial says.
        const float q = 2 * (0.99995f / std::min(keep, 0.9999f) - 1) / (w * w), dull = std::min(felt, (2 * q + 1 - std::sqrt(4 * q + 1)) / (2 * q));
        const float late = std::atan2(dull * std::sin(w), 1 - dull * std::cos(w)) / w;
        const float back = std::max(2.f, around - late), loss = std::sqrt(1 - 2 * dull * std::cos(w) + dull * dull) / (1 - dull);
        const float g = std::min(0.99995f, keep * loss);
        const float neck = (0.34f - 0.1f * pickup) * around, bridge = (0.16f - 0.11f * pickup) * around;
        const float quiet = std::exp(-1 / (0.012f * rate)), dark = 1 - std::exp(-tau * 1800 / rate), slow = std::exp(-1 / (0.05f * rate));
        const int which = int(coils);
        const auto read = [&](float delay) {
            const int whole = int(delay);
            const float t = delay - float(whole);
            const auto x = [&](int k) { return line[(v.age - whole - k) & mask]; };
            const float a = x(-1), b = x(0), c = x(1), d = x(2);
            return b + 0.5f * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)));
        };
        for (int i = 0; i < n; ++i, ++v.age) {
            const float y = read(back);
            v.tone = (1 - dull) * y + dull * v.tone;
            float push = 0;
            if (const float t = float(v.age) / v.width; !v.off && t < 1) push = (0.5f - 0.5f * std::cos(tau * t)) * (0.85f + 0.15f * v.random.bipolar());
            line[v.age & mask] = g * v.tone + push;
            const float here = line[v.age & mask], n1 = here - read(neck + 1), b1 = here - read(bridge + 1);
            const float mix = which == 0 ? n1 : which == 1 ? 1.2f * b1 : which == 2 ? 0.7f * (n1 + b1) : 1.5f * (n1 - b1);
            v.thump *= quiet;
            v.dull += dark * (v.thump * v.random.bipolar() - v.dull);
            const float out = 0.55f * mix * v.gain + 0.35f * v.dull;
            v.heard = std::max(std::abs(out), v.heard * slow);
            v.last = {out, out};
            to[i] += out;
            if (v.heard < 2.e-5f && float(v.age) > 0.05f * rate) { v.key = -1; return; }
        }
    }

    void render(float* l, float* r, int n) override {
        const auto& sine = sine1();
        std::array<float, kTick> wheels{}, keys{};
        bool turning = humming > 1.e-4f;
        for (auto& v : voices) turning |= v.key >= 0 && v.kind == organ;
        for (int w = 0; w < kWheels; ++w) {  // they turn whether somebody plays or not
            auto& p = wheel[size_t(w)];
            const double d = double(turn[size_t(w)] * bend);
            if (turning) for (int i = 0; i < n; ++i) spin[size_t(w)][size_t(i)] = sine(float(p + d * i));
            p += d * n;
            p -= std::floor(p);
        }
        pinging = 1 / (0.3f * percFall * rate);
        bool pressed = false;
        for (auto& v : voices) {
            if (v.key < 0) continue;
            if (v.kind == organ) pressed |= !v.off, playOrgan(v, wheels.data(), n);
            else if (v.kind == clav) playClav(v, keys.data(), n);
            else playPiano(v, keys.data(), n);
        }
        ping *= std::exp(-float(n) * pinging);
        if (ping < 1.e-5f) ping = 0;
        if (turning) for (int i = 0; i < n; ++i) {
            humming += 0.002f * ((pressed ? 1.f : 0.f) - humming);
            float all = 0;
            for (int w = 0; w < kWheels; w += 3) all += spin[size_t(w)][size_t(i)];
            wheels[size_t(i)] += 0.0028f * leak * leak * humming * all;
        }

        const auto size = int64_t(scan.size()), mask = size - 1;
        const auto read = [&](const std::vector<float>& line, float delay) {
            const auto whole = int64_t(delay);
            const float t = delay - float(whole), a = line[size_t((at - whole) & mask)], b = line[size_t((at - whole - 1) & mask)];
            return a + t * (b - a);
        };
        const int vib = int(scanner);
        constexpr std::array<float, 4> reach{0, 0.00016f, 0.00032f, 0.00052f};
        const float depth = reach[size_t(vib > 3 ? vib - 3 : vib)] * rate;
        const float lowK = 1 - std::exp(-tau * 250 / rate), highK = 1 - std::exp(-tau * 2000 / rate), lowG = gainOf(bass) - 1, highG = gainOf(treble) - 1;
        const float makeup = std::pow(pushed, -0.72f) * 1.25f, fade = 1 - std::exp(-1 / (0.02f * rate));
        std::array<float, 2 * kTick> cab;
        std::array<Stereo, kTick> straight;
        for (int i = 0; i < n; ++i, ++at) {
            const auto slot = size_t(at & mask);
            scan[slot] = wheels[size_t(i)];
            float x = wheels[size_t(i)];
            if (vib) {
                const float moved = read(scan, 2 + depth * (1 + sine(float(scanPhase))));
                x = vib > 3 ? 0.68f * (x + moved) : moved;
            }
            scanPhase += 6.9 / double(rate);
            const auto rest = stolen.next();
            x = makeup * valve.tick(double(pushed * (x + keys[size_t(i)] + rest.left)));
            deep += lowK * (x - deep), high += highK * (x - high);
            x += lowG * deep + highG * (x - high);
            left[slot] = x;
            Stereo y{x, x};
            if (chorus > 0.001f) {
                const float base = 0.0075f * rate, wide = 0.0022f * rate;
                const float a = read(left, base + wide * sine(float(chorusPhase))), b = read(left, base + wide * sine(float(chorusPhase) + 0.5f));
                const float much = 0.7f * chorus;
                y = {(1 - 0.35f * chorus) * x + much * a, (1 - 0.35f * chorus) * x + much * b};
            }
            chorusPhase += 0.63 / double(rate);
            if (tremolo > 0.0005f) {
                const float p = float(tremoloPhase);
                y.left *= 1 - tremolo * (0.5f - 0.5f * sine(p + 0.25f));
                y.right *= 1 - tremolo * (0.5f - 0.5f * sine(p + 0.25f + 0.5f * sway));
            }
            tremoloPhase += double(speed / rate);
            straight[size_t(i)] = y;
            cab[size_t(2 * i)] = y.left, cab[size_t(2 * i) + 1] = y.right;
        }
        for (auto* p : {&scanPhase, &chorusPhase, &tremoloPhase}) *p -= std::floor(*p);
        cabinet->run(cab.data(), n, nullptr);  // always: switching it on must not click
        for (int i = 0; i < n; ++i) {
            rotating += fade * ((rotor > 0 ? 1.f : 0.f) - rotating);
            l[i] += straight[size_t(i)].left + rotating * (1.15f * cab[size_t(2 * i)] - straight[size_t(i)].left);
            r[i] += straight[size_t(i)].right + rotating * (1.15f * cab[size_t(2 * i) + 1] - straight[size_t(i)].right);
        }
    }

    // ------------------------------------------------------------------ window
    struct Choice final : Display {
        int known = -1;
        explicit Choice(Editor& e) : Display(e) { help = "Click the keyboard you want to play. Its own dials appear below."; }
        juce::Rectangle<int> tab(int i) const { const int w = getWidth() / kinds; return juce::Rectangle<int>(i * w, 0, w, getHeight()).reduced(4, 0); }
        void refresh() override { if (const int now = int(editor.find("instrument")->get()); now != known) known = now, editor.turn(now == organ ? 1 : 2), repaint(); }
        void paint(juce::Graphics& g) override {
            constexpr std::array<const char*, kinds> names{"Organ", "Tine Piano", "Reed Piano", "Clav"}, about{"wheels and drawbars", "round, with a bell", "warm, with a growl", "plucked and percussive"};
            for (int i = 0; i < kinds; ++i) {
                const auto box = tab(i);
                const bool on = known == i;
                const auto colour = juce::Colour(i == organ ? kAmber : i == clav ? kViolet : kCyan);
                g.setColour(on ? colour.withAlpha(0.2f) : juce::Colour(kPanel));
                g.fillRoundedRectangle(box.toFloat(), 8);
                g.setColour(on ? colour : juce::Colour(kLine));
                g.drawRoundedRectangle(box.toFloat().reduced(0.8f), 8, on ? 2.f : 1.f);
                write(g, box.withTrimmedBottom(20), names[size_t(i)], 17, juce::Colour(on ? kText : kQuiet), juce::Justification::centred, true);
                write(g, box.withTrimmedTop(28), about[size_t(i)], 12, juce::Colour(kQuiet));
            }
        }
        void mouseDown(const juce::MouseEvent& e) override {
            for (int i = 0; i < kinds; ++i) if (tab(i).contains(e.getPosition())) editor.remember(), editor.edit(*editor.find("instrument"), float(i));
            refresh();
        }
    };
    struct Drawbars final : Display {
        int held = -1;
        std::array<float, kBars> shown{};
        explicit Drawbars(Editor& e) : Display(e) { help = "Pull the bars down to add overtones, or sweep across all of them. A double-click pushes a bar in."; }
        static juce::String id(int i) { return "bar" + juce::String(i + 1); }
        void refresh() override {
            bool changed = false;
            for (int i = 0; i < kBars; ++i) if (const float v = editor.find(id(i))->get(); v != shown[size_t(i)]) shown[size_t(i)] = v, changed = true;
            if (changed) repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const float w = float(getWidth()) / kBars, h = float(getHeight()) - 42;
            for (int i = 0; i < kBars; ++i) {
                constexpr std::array<uint32_t, kBars> colours{0xff8a5a3c, 0xff8a5a3c, kText, kText, 0xff3d464c, kText, 0xff3d464c, 0xff3d464c, kText};
                const float v = shown[size_t(i)], x = float(i) * w, pulled = 14 + v / 8 * (h - 34);
                const juce::Rectangle<float> stick(x + w / 2 - 7, 4, 14, pulled);
                g.setColour(juce::Colour(0xff1b2830)), g.fillRoundedRectangle(x + w / 2 - 9, 4, 18, h, 4);
                g.setColour(juce::Colour(kQuiet).withAlpha(0.65f)), g.fillRect(stick);
                g.setColour(juce::Colour(kBack));
                for (int k = 1; k <= int(v); ++k) write(g, {juce::roundToInt(stick.getX()), juce::roundToInt(4 + pulled - float(k) * (h - 34) / 8 - 1), 14, 12}, juce::String(int(v) + 1 - k), 9, juce::Colour(kBack), juce::Justification::centred, true);
                const juce::Rectangle<float> cap(x + w / 2 - 17, 4 + pulled, 34, 20);
                g.setColour(juce::Colour(colours[size_t(i)])), g.fillRoundedRectangle(cap, 5);
                g.setColour(juce::Colour(kQuiet)), g.drawRoundedRectangle(cap, 5, 1);
                write(g, {juce::roundToInt(x), getHeight() - 36, juce::roundToInt(w), 16}, kFeet[size_t(i)], 12, juce::Colour(kQuiet));
                write(g, {juce::roundToInt(x), getHeight() - 20, juce::roundToInt(w), 16}, juce::String(juce::roundToInt(v)), 13, juce::Colour(kText), juce::Justification::centred, true);
            }
        }
        void pull(const juce::MouseEvent& e) {
            const int i = std::clamp(int(e.position.x / float(getWidth()) * kBars), 0, kBars - 1);
            const float h = float(getHeight()) - 42, v = std::clamp(std::round((e.position.y - 28) / (h - 34) * 8), 0.f, 8.f);
            if (held != i) { release(); held = i; editor.find(id(i))->beginChangeGesture(); }
            auto& p = *editor.find(id(i));
            p.setValueNotifyingHost(p.convertTo0to1(v));
            refresh();
        }
        void release() { if (held >= 0) editor.find(id(held))->endChangeGesture(); held = -1; }
        void mouseDown(const juce::MouseEvent& e) override { editor.remember(); pull(e); }
        void mouseDrag(const juce::MouseEvent& e) override { pull(e); }
        void mouseUp(const juce::MouseEvent&) override { release(); }
        void mouseDoubleClick(const juce::MouseEvent& e) override { editor.edit(*editor.find(id(std::clamp(int(e.position.x / float(getWidth()) * kBars), 0, kBars - 1))), 0); }
    };
    Design design() const override {
        return {1000, 604, {
            {"Drawbars", {16, 138, 548, 236}, kAmber, {}, 0, 1},
            {"Organ", {576, 138, 408, 236}, kAmber, {"percussion", "percDecay", "vibrato", "click", "leak"}, 3, 1},
            {"Pianos and Clav", {16, 138, 968, 236}, kCyan, {"hardness", "pickup", "bell", "touch", "mechanics", "decay", "release", "mute", "coils"}, 6, 2},
            {"Rotor", {16, 386, 330, 118}, kAmber, {"rotor", "rotorDepth", "rotorBalance", "rotorWidth"}, 4},
            {"Amplifier", {358, 386, 626, 118}, kMint, {"drive", "bass", "treble", "chorus", "tremolo", "tremoloRate", "tremoloWidth", "level"}, 8},
        }, {16, 516, 968, 52}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<Choice>(e), {12, 66, 976, 60});
        e.on(1);
        e.show(std::make_unique<Drawbars>(e), {32, 166, 516, 200});
    }
    static Values pulled(const char* digits, Values more = {}) {  // the way organists write it: 888000000
        more.emplace_back("instrument", organ);
        for (int i = 0; i < kBars; ++i) more.emplace_back("bar" + juce::String(i + 1), digits[i] - '0');
        return more;
    }
    std::vector<Preset> presets() const override {
        const auto keys = [](int kind, Values more) { more.emplace_back("instrument", kind); return more; };
        return {
            {"Tine Piano/Suitcase", {{"tremolo", 0.4}, {"chorus", 0}}},
            {"Tine Piano/Stage Dry", keys(tine, {{"tremolo", 0}, {"chorus", 0}, {"drive", 0.05}, {"pickup", 0.35}, {"bell", 0.6}})},
            {"Tine Piano/Chorus Ballad", keys(tine, {{"chorus", 0.65}, {"tremolo", 0}, {"bell", 0.8}, {"hardness", 0.6}, {"pickup", 0.25}, {"treble", 2.5}, {"release", 0.25}})},
            {"Tine Piano/Growl", keys(tine, {{"pickup", 0.9}, {"hardness", 0.7}, {"drive", 0.4}, {"bell", 0.3}, {"bass", 2}})},
            {"Tine Piano/Felt and Dust", keys(tine, {{"hardness", 0.08}, {"bell", 0.2}, {"pickup", 0.2}, {"mechanics", 0.8}, {"treble", -5}, {"tremolo", 0.15}, {"tremoloRate", 2.4}, {"level", 1}})},
            {"Tine Piano/Crystal", keys(tine, {{"bell", 1}, {"hardness", 0.85}, {"pickup", 0.1}, {"chorus", 0.5}, {"treble", 4}, {"bass", -3}, {"level", 1}})},
            {"Reed Piano/Diner", keys(reed, {{"tremolo", 0.5}, {"tremoloRate", 5.8}, {"tremoloWidth", 0}, {"pickup", 0.55}, {"drive", 0.18}})},
            {"Reed Piano/Bark", keys(reed, {{"pickup", 0.95}, {"hardness", 0.75}, {"drive", 0.38}, {"bell", 0.4}, {"tremolo", 0}})},
            {"Reed Piano/Soft Evening", keys(reed, {{"pickup", 0.25}, {"hardness", 0.25}, {"treble", -3}, {"tremolo", 0.35}, {"tremoloRate", 4.2}, {"release", 0.3}, {"level", 1}})},
            {"Reed Piano/Overdriven Stage", keys(reed, {{"pickup", 0.7}, {"drive", 0.68}, {"bass", -2}, {"treble", 1}, {"tremolo", 0}})},
            {"Organ/Jazz Trio", pulled("888000000", {{"percussion", 2}, {"percDecay", 0.3}, {"vibrato", 6}, {"rotor", 1}, {"drive", 0.12}})},
            {"Organ/Gospel", pulled("888888888", {{"rotor", 2}, {"vibrato", 0}, {"drive", 0.3}, {"click", 0.5}, {"level", 0.6}})},
            {"Organ/Soul Pad", pulled("876543211", {{"rotor", 1}, {"vibrato", 5}, {"drive", 0.15}, {"click", 0.15}})},
            {"Organ/Rock Grind", pulled("888600000", {{"rotor", 1}, {"drive", 0.72}, {"vibrato", 6}, {"click", 0.7}, {"leak", 0.5}})},
            {"Organ/Whistle and Ground", pulled("800000008", {{"rotor", 1}, {"vibrato", 4}, {"level", 1}})},
            {"Organ/Reggae Bubble", pulled("808000000", {{"percussion", 1}, {"percDecay", 0.15}, {"rotor", 0}, {"click", 0.6}, {"vibrato", 0}})},
            {"Organ/House Stab", pulled("800800000", {{"percussion", 2}, {"percDecay", 0.25}, {"rotor", 0}, {"vibrato", 4}, {"drive", 0.3}, {"click", 0.8}})},
            {"Organ/Church in the Valley", pulled("668777654", {{"rotor", 0}, {"vibrato", 5}, {"click", 0}, {"leak", 0}, {"chorus", 0.5}, {"drive", 0}})},
            {"Clav/Funk Machine", keys(clav, {{"coils", 2}, {"bell", 0.75}, {"hardness", 0.75}, {"pickup", 0.6}, {"decay", 3}, {"release", 0.05}, {"tremolo", 0}, {"drive", 0.15}, {"level", 0.9}})},
            {"Clav/Thin and Nasal", keys(clav, {{"coils", 3}, {"bell", 0.9}, {"hardness", 0.9}, {"pickup", 0.5}, {"release", 0.05}, {"tremolo", 0}, {"level", 1}})},
            {"Clav/Muted Strut", keys(clav, {{"coils", 0}, {"mute", 0.75}, {"bell", 0.6}, {"hardness", 0.6}, {"release", 0.04}, {"drive", 0.35}, {"tremolo", 0}, {"level", 1}})},
            {"Clav/Harpsichord Cousin", keys(clav, {{"coils", 1}, {"bell", 1}, {"hardness", 1}, {"pickup", 0.9}, {"decay", 7}, {"release", 0.2}, {"treble", 3}, {"chorus", 0.2}, {"tremolo", 0}, {"drive", 0}, {"touch", 0.2}, {"level", 1}})},
            {"Clav/Wheel Wah", routed(keys(clav, {{"coils", 2}, {"bell", 0.6}, {"treble", -6}, {"tremolo", 0}, {"drive", 0.3}, {"level", 0.9}}), {{Motion::wheel, "treble", 0.75}, {Motion::velocity, "treble", 0.3}, {Motion::velocity, "bell", 0.2}})},
        };
    }
public:
    VintageKeys() : Instrument(JucePlugin_Name) {
        constexpr std::array<float, kBars> start{8, 8, 8, 0, 0, 0, 0, 0, 0};
        for (int i = 0; i < kBars; ++i)
            bars[size_t(i)] = &knob("bar" + juce::String(i + 1), "Drawbar " + juce::String(kFeet[size_t(i)]), 0, 8, start[size_t(i)], {.step = 0.01f, .label = kFeet[size_t(i)], .help = "One overtone of the organ. Each step is 3 dB.", .text = [](float v) { return juce::String(v, 2); }});
        namePreset("Suitcase");
        addMotion();
    }
    double getTailLengthSeconds() const override { return 3; }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::VintageKeys(); }

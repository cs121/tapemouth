#include "editor.h"
#include <complex>
#include <xmmintrin.h>

using namespace tapemouth;

namespace {
juce::String materialName(float v) {
    static const char* names[] = {"Wood", "Stone", "Glass", "Metal"};
    const float place = v * 3;
    const int near = juce::roundToInt(place);
    return std::abs(place - float(near)) < 0.17f ? juce::String(names[near]) : juce::String(names[int(place)]) + "-" + names[int(place) + 1];
}

constexpr int kModes = 24;

// The partials of a struck body, measured in a recording: pitch, level and how fast each one falls silent.
struct Body final : Bank::Prepared {
    int count = 0;
    float hz = 0;  // the partial that is heard as the pitch
    std::array<float, kModes> ratio{}, level{}, fall{};
};

// Bodies that are built in. Written for key C4: ratio to the played pitch, level, decay per second.
const juce::StringArray kBodies{"Material", "Tine", "Reed", "Celesta", "Kalimba", "Handpan", "Bar"};
const Body& builtIn(int kind) {
    struct Partial { float ratio, level, fall; };
    static const auto all = [] {
        const std::vector<Partial> lists[] = {
            {{1, 1, 0.75f}, {2, 0.05f, 1.6f}, {3, 0.02f, 2.6f}, {6.27f, 0.3f, 6}, {11.3f, 0.06f, 15}, {17.55f, 0.16f, 13}},                 // a struck rod with a tuned bar beside it
            {{1, 1, 1.5f}, {2, 0.34f, 2.1f}, {3, 0.2f, 2.8f}, {4, 0.1f, 3.8f}, {5, 0.06f, 5}, {6.3f, 0.14f, 14}, {17.6f, 0.06f, 30}},      // a steel reed
            {{1, 1, 2.1f}, {2, 0.05f, 4}, {2.76f, 0.1f, 9}, {4, 0.24f, 5}, {5.41f, 0.12f, 12}, {8.94f, 0.08f, 22}, {13.3f, 0.04f, 40}},     // plates over wooden boxes
            {{1, 1, 3.6f}, {2.01f, 0.05f, 6}, {5.42f, 0.24f, 15}, {6.2f, 0.12f, 19}, {14.7f, 0.12f, 38}, {17.1f, 0.05f, 50}},               // a plucked tongue
            {{1, 1, 1.9f}, {2.003f, 0.62f, 2.5f}, {2.995f, 0.36f, 3.3f}, {4.02f, 0.12f, 6}, {5.13f, 0.09f, 8}, {6.71f, 0.07f, 12}, {9.2f, 0.04f, 20}},  // octave and twelfth are tuned
            {{1, 1, 2.4f}, {3.98f, 0.3f, 7}, {9.9f, 0.12f, 18}, {16.8f, 0.04f, 36}},                                                          // a bar with a tuned second partial
        };
        std::array<Body, std::size(lists)> made;
        for (size_t k = 0; k < made.size(); ++k) {
            float energy = 0;
            made[k].hz = 261.6f;
            for (const auto& p : lists[k]) {
                const auto m = size_t(made[k].count++);
                made[k].ratio[m] = p.ratio, made[k].level[m] = p.level, made[k].fall[m] = p.fall;
                energy += p.level * p.level;
            }
            for (auto& level : made[k].level) level *= 1 / std::sqrt(energy);
        }
        return made;
    }();
    return all[size_t(kind - 1)];
}

void fourier(std::vector<std::complex<float>>& x) {
    const size_t n = x.size();
    for (size_t i = 1, j = 0; i < n; ++i) {
        size_t bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) std::swap(x[i], x[j]);
    }
    for (size_t size = 2; size <= n; size *= 2) {
        std::vector<std::complex<float>> turn(size / 2);
        for (size_t k = 0; k < turn.size(); ++k) turn[k] = std::polar(1.f, -tau * float(k) / float(size));
        for (size_t i = 0; i < n; i += size)
            for (size_t k = 0; k < size / 2; ++k) {
                const auto a = x[i + k], b = x[i + k + size / 2] * turn[k];
                x[i + k] = a + b, x[i + k + size / 2] = a - b;
            }
    }
}

std::shared_ptr<Body> measure(const Sample& s) {
    const int size = s.size(), channels = s.data.getNumChannels();
    const auto hz = float(s.rate);
    std::vector<float> x(static_cast<size_t>(size));
    float peak = 0;
    for (int i = 0; i < size; ++i) {
        for (int c = 0; c < channels; ++c) x[size_t(i)] += s.data.getSample(c, i) / float(channels);
        peak = std::max(peak, std::abs(x[size_t(i)]));
    }
    if (peak < 1.e-4f) return {};
    int from = 0;
    while (std::abs(x[size_t(from)]) < 0.2f * peak) ++from;
    from = std::min(from + int(0.004f * hz), size - 1);  // past the click of the strike
    const int used = std::min(size - from, 32768);
    if (used < 1024) return {};

    std::vector<std::complex<float>> spectrum(65536);
    for (int i = 0; i < used; ++i) spectrum[size_t(i)] = x[size_t(from + i)] * (0.5f + 0.5f * std::cos(0.5f * tau * float(i) / float(used)));
    fourier(spectrum);
    const float bin = hz / float(spectrum.size());
    std::vector<float> size_(spectrum.size() / 2);
    for (size_t i = 0; i < size_.size(); ++i) size_[i] = std::abs(spectrum[i]);
    const int low = int(28 / bin), high = std::min(int(size_.size()) - 2, int(std::min(15000.f, 0.45f * hz) / bin));
    const int apart = std::max(3, int(std::max(14.f, 2 * hz / float(used)) / bin));
    float loudest = 0;
    for (int i = low; i < high; ++i) loudest = std::max(loudest, size_[size_t(i)]);
    std::vector<int> peaks;
    for (int i = low; i < high; ++i) {
        const float here = size_[size_t(i)];
        if (here < 0.003f * loudest || here < size_[size_t(i - 1)] || here <= size_[size_t(i + 1)]) continue;
        bool top = true;
        for (int k = std::max(0, i - apart); k <= std::min(high, i + apart) && top; ++k) top = size_[size_t(k)] <= here;
        if (top) peaks.push_back(i);
    }
    std::sort(peaks.begin(), peaks.end(), [&](int a, int b) { return size_[size_t(a)] > size_[size_t(b)]; });
    if (peaks.size() > kModes) peaks.resize(kModes);
    std::sort(peaks.begin(), peaks.end());
    if (peaks.empty()) return {};

    auto body = std::make_shared<Body>();
    std::array<float, kModes> pitch{};
    float strongest = 0;
    for (const int i : peaks) {
        const float a = std::log(size_[size_t(i - 1)] + 1.e-9f), b = std::log(size_[size_t(i)] + 1.e-9f), c = std::log(size_[size_t(i + 1)] + 1.e-9f);
        const float f = (float(i) + std::clamp(0.5f * (a - c) / std::min(-1.e-6f, a - 2 * b + c), -0.5f, 0.5f)) * bin;
        // Follow this partial through time: level in short windows, then a straight line through the decibels.
        const int step = std::max(64, int(hz * std::max(0.012f, 3 / f)));
        double sx = 0, sy = 0, sxx = 0, sxy = 0;
        int n = 0;
        float first = 0;
        for (int at = 0; at + step <= used && n < 400; at += step) {
            std::complex<double> sum;
            const std::complex<double> turn = std::polar(1., -2 * std::numbers::pi * double(f) / double(hz));
            std::complex<double> phase = 1;
            for (int k = 0; k < step; ++k, phase *= turn) sum += double(x[size_t(from + at + k)]) * (1 - std::cos(2 * std::numbers::pi * k / step)) * phase;
            const float level = float(2 * std::abs(sum) / step);
            if (n == 0) first = level;
            if (level < 0.012f * first || level < 1.e-6f) break;
            const double t = (at + 0.5 * step) / hz, y = std::log(double(level));
            sx += t, sy += y, sxx += t * t, sxy += t * y, ++n;
        }
        if (n == 0) continue;
        float fall = 80, level = first;
        if (n > 2) {
            const double slope = (n * sxy - sx * sy) / std::max(1.e-12, n * sxx - sx * sx);
            fall = std::clamp(float(-slope), 0.4f, 300.f);
            level = std::min(4 * first, float(std::exp((sy - slope * sx) / n)));
        }
        const auto m = size_t(body->count++);
        pitch[m] = f, body->fall[m] = fall, body->level[m] = level;
        strongest = std::max(strongest, level);
    }
    if (body->count == 0) return {};
    float energy = 0;
    for (int i = 0; i < body->count; ++i) {
        if (body->hz == 0 && body->level[size_t(i)] > 0.2f * strongest) body->hz = pitch[size_t(i)];
        energy += body->level[size_t(i)] * body->level[size_t(i)];
    }
    for (int i = 0; i < body->count; ++i) {
        body->ratio[size_t(i)] = pitch[size_t(i)] / body->hz;
        body->level[size_t(i)] *= 1.4f / std::sqrt(energy);  // as loud as the built-in bodies
    }
    return body;
}
}

// Six modal ratios and the damping law of audio/resonator.py, or up to 24 partials measured in a recording.
class MaterialResonator final : public Instrument {
    const float& excitation = knob("excitation", "Excitation", 0, 1, 0.2f, {.label = "Length", .help = "Length of the strike, from a click to a short brush."});
    const float& hardness = knob("hardness", "Hardness", 0, 1, 0.75f, {.help = "A soft mallet or a hard one. Velocity makes it harder too.", .legacy = 1});
    const float& strike = knob("strike", "Strike position", 0, 1, 0.3f, {.label = "Position", .help = "Where the body is struck. It decides which partials ring.", .legacy = 0});
    const float& bow = knob("bow", "Bow", 0, 1, 0, {.help = "Rubs the body for as long as the key is held."});
    const float& material = knob("material", "Material", 0, 1, 0.65f, {.help = "Wood, stone, glass, metal and everything between. With a recording it decides how long the high partials ring.", .text = materialName});
    const float& frequency = knob("frequency", "Frequency", 30, 2400, 261.6f, {.step = 0.1f, .skew = 0.4f, .label = "Tuning", .unit = "Hz", .help = "Pitch of key C4. 261.6 Hz is in tune with other instruments."});
    const float& size = knob("size", "Size", 0, 1, 0.5f, {.help = "Large bodies ring longer. With Keep pitch off they also sound lower."});
    const float& lock = knob("lock", "Keep pitch", 0, 1, 1, {.help = "Size leaves the tuning alone.", .legacy = 0, .choices = kOffOn});
    const float& beating = knob("beating", "Beating", 0, 1, 0.15f, {.help = "Every partial gets a slightly detuned twin.", .legacy = 0});
    const float& damping = knob("damping", "Damping", 0, 1, 0.35f, {.help = "How fast the body falls silent."});
    const float& ring = knob("ring", "Ring", 0, 1, 1, {.help = "100 % rings on after the key is released, less mutes it.", .legacy = 1});
    const float& duration = knob("duration", "Duration", 0.1f, 5, 2.5f, {.skew = 0.6f, .label = "Limit", .unit = "s", .help = "Longest time a strike may ring.", .smooth = false});
    const float& width = knob("width", "Width", 0, 1, 0.45f, {.help = "Spreads the partials between left and right.", .legacy = 0});
    const float& kind = knob("body", "Body", 0, 6, 0, {.help = "Material is the body that the dial Material shapes. The others are tuned bodies with a felt hammer. A recording replaces them.", .choices = kBodies});
    const float& pickup = knob("pickup", "Pickup", 0, 1, 0, {.help = "An electric pickup close to the body. Loud notes growl, soft ones stay round."});
    const float& tremolo = knob("tremolo", "Tremolo", 0, 1, 0, {.help = "Loudness swings up and down. With Width it wanders between left and right."});
    const float& speed = knob("speed", "Tremolo speed", 0.5f, 12, 5, {.step = 0.1f, .skew = 0.6f, .label = "Speed", .unit = "Hz", .help = "Speed of the tremolo."});
    const float& space = knob("space", "Space", 0, 1, 0.18f, {.label = "Reverb", .help = "Room around the body.", .legacy = 0});

    // Four resonators at a time. The detuned twins follow the partials, both parts are padded to whole groups of four.
    static constexpr int kLanes = 2 * kModes;
    struct alignas(16) Voice : VoiceBase {
        alignas(16) std::array<float, kLanes> x{}, y{}, cosine{}, sine{}, decay{}, rub{};
        float pitch = 0, velocity = 0, soft = 1, smooth = 0, rubbing = 0;
        int age = 0, left = 0;
        float hammer = 0;  // length of its touch in samples
        Stereo offset;
        Random random;
    };
    std::array<Voice, 24> voices{};
    alignas(16) std::array<float, kLanes> toLeft{}, toRight{};
    std::array<float, 10> known{};
    const Body* body = nullptr;
    float swing = 0;
    int count = 6, stride = 8;
    juce::Reverb room;

    std::shared_ptr<Bank::Prepared> prepareBank(const Bank& bank) override {
        return bank.slots[0] ? measure(*bank.slots[0]) : nullptr;
    }
    static float multiple(float material, int i) {
        constexpr float profiles[4][6] = {
            {1, 2.02f, 3.08f, 4.16f, 5.31f, 6.49f}, {1, 1.48f, 2.45f, 3.93f, 5.56f, 8.20f},
            {1, 2.36f, 4.37f, 6.63f, 9.22f, 12.2f}, {1, 2.61f, 4.14f, 6.79f, 8.49f, 11.09f}};
        const int low = std::min(2, int(material * 3));
        return std::lerp(profiles[low][i], profiles[low + 1][i], material * 3 - float(low));
    }
    static float tail(float damping, float size, bool lock) {
        return (0.07f + 1.5f * (1 - damping) * (1 - damping)) * (lock ? 0.4f + 1.2f * size : 1);
    }
    static float fall(float material, float damping, float size, bool lock, int i) {  // decay per second
        return (5 + float(i) * (2.8f - 2.2f * material)) / tail(damping, size, lock);
    }
    // A recorded body rings as it did at the default settings. Wood swallows its highs, metal keeps them.
    static float fall(const Body& body, float material, float damping, float size, bool lock, int i) {
        const float tilt = std::max(0.25f, 1 + (0.65f - material) * std::log2(std::max(1.f, body.ratio[size_t(i)])));
        return body.fall[size_t(i)] * tilt * tail(0.35f, 0.5f, true) / tail(damping, size, lock);
    }
    static float comb(float strike, float partial) {
        return 1 - strike + strike * 1.4f * std::abs(std::sin(0.5f * tau * partial * (0.08f + 0.42f * strike)));
    }
    bool tuned() const { return body && kind > 0 && !preparedBank(); }
    void tune(Voice& voice) const {
        const float mute = voice.off ? 60 * (1 - ring) * (1 - ring) : 0;
        const float base = frequency * (lock ? 1 : 1.5f - size) * voice.pitch * bend;
        for (int i = 0; i < count; ++i) {
            const float fell = body ? fall(*body, material, damping, size, lock > 0, i) * (tuned() ? std::sqrt(voice.pitch) : 1) : fall(material, damping, size, lock > 0, i);
            const auto set = [&](int lane, float hz) {
                const auto m = size_t(lane);
                const float decay = hz < 0.48f * rate ? std::exp(-(fell + mute) / rate) : 0;
                voice.decay[m] = decay;
                voice.cosine[m] = decay * std::cos(tau * hz / rate);
                voice.sine[m] = decay * std::sin(tau * hz / rate);
                voice.rub[m] = 0.2f * std::sqrt(1 - decay * decay);
            };
            const float hz = (body ? body->ratio[size_t(i)] : multiple(material, i)) * base;
            set(i, hz);
            set(stride + i, hz * (1 + 0.006f * beating) + 0.7f * beating);
        }
        voice.soft = hardness > 0.995f ? 1 : 1 - std::exp(-tau * std::min(0.45f, 350 * std::exp2(5.6f * hardness + 1.6f * voice.velocity) / rate));
    }
    void prepare() override { builtIn(1); room.setSampleRate(rate); }
    void silence() override { voices = {}; room.reset(); swing = 0; }
    int active() const override { int n = 0; for (auto& v : voices) n += v.key >= 0; return n; }
    void note(int key, float velocity) override {
        if (velocity == 0) {
            for (auto& v : voices) if (v.key == key && !v.off) { v.off = true; tune(v); }
            return;
        }
        auto& v = take(voices);
        v.key = key;
        v.velocity = velocity;
        v.pitch = ratio(float(key - 60));
        v.left = int(duration * rate);
        v.random.seed = 19871u + 7919u * v.order;
        v.hammer = std::max(8.f, 0.009f * rate * std::exp2(-3.4f * hardness - 1.3f * velocity) / std::pow(std::max(0.5f, v.pitch), 0.8f));
        tune(v);
        hits[0].fetch_add(1, std::memory_order_relaxed);
    }
    void control() override {
        const auto* now = static_cast<const Body*>(preparedBank());
        if (!now && kind > 0) now = &builtIn(int(kind));
        if (now != body) {
            for (auto& v : voices) if (v.key >= 0) stolen.add(v.last), v.key = -1;
            body = now;
            known[0] = -1;
        }
        count = body ? body->count : 6;
        stride = (count + 3) / 4 * 4;
        const float both = beating > 0.001f ? 0.62f : 1;
        toLeft = {}, toRight = {};
        for (int i = 0; i < count; ++i) {
            const float weight = both * (body ? body->level[size_t(i)] * comb(strike, body->ratio[size_t(i)]) : comb(strike, float(i + 1)) / (1 + 0.55f * float(i)));
            const float side = width * (i == 0 ? 0.f : i % 2 ? 0.85f : -0.85f);
            for (const int lane : {i, stride + i}) {
                toLeft[size_t(lane)] = weight * (1 - std::max(0.f, side));
                toRight[size_t(lane)] = weight * (1 + std::min(0.f, side));
            }
        }
        room.setParameters({0.35f + 0.5f * space, 0.5f, 0.45f * space, 0.5f - 0.15f * space, 1, 0});
        const std::array<float, 10> dials{material, frequency, size, lock, beating, damping, ring, hardness, bend, 0};
        if (dials == known) return;
        known = dials;
        for (auto& v : voices) if (v.key >= 0) tune(v);
    }
    void render(float* l, float* r, int frames) override {
        for (int i = 0; i < frames; ++i) {
            const auto rest = stolen.next();
            l[i] += rest.left;
            r[i] += rest.right;
        }
        const float burst = (0.002f + 0.09f * excitation) * rate;
        const float gain = 0.42f / std::sqrt(burst) * (1 + 0.5f * (1 - hardness));
        const bool felt = tuned();
        const float reach = 1.7f + 13 * pickup, place = 0.55f, rest = std::tanh(place), even = 1 / (reach * (1 - rest * rest)), settle = 1 - std::exp(-tau * 18 / rate);
        const int lanes = beating > 0.001f ? 2 * stride : stride;
        for (auto& v : voices) {
            if (v.key < 0) continue;
            for (int f = 0; f < frames; ++f, ++v.age) {
                const bool held = bow > 0.001f && !v.off;
                v.rubbing += ((held ? 1.f : 0.f) - v.rubbing) * 30 / rate;
                if (held) v.left = std::max(v.left, int(duration * rate));
                if (--v.left <= 0) { v.key = -1; break; }
                const float noise = v.random.bipolar();
                v.smooth += v.soft * (noise - v.smooth);
                float hit = float(v.age) < burst ? v.smooth * (1 - float(v.age) / burst) * gain * (1 - 0.8f * bow) : 0;
                if (felt) {
                    hit *= excitation;
                    if (float(v.age) < v.hammer) hit += (1 - std::cos(tau * float(v.age) / v.hammer)) / v.hammer * 0.34f * (1 - 0.9f * bow);
                }
                const __m128 push = _mm_set1_ps(hit), stroke = _mm_set1_ps(v.smooth * v.rubbing * bow);
                __m128 sumLeft = _mm_setzero_ps(), sumRight = sumLeft;
                for (int m = 0; m < lanes; m += 4) {
                    const auto k = size_t(m);
                    const __m128 c = _mm_load_ps(&v.cosine[k]), s = _mm_load_ps(&v.sine[k]), y = _mm_load_ps(&v.y[k]);
                    const __m128 x = _mm_add_ps(_mm_load_ps(&v.x[k]), _mm_add_ps(push, _mm_mul_ps(stroke, _mm_load_ps(&v.rub[k]))));
                    const __m128 out = _mm_add_ps(_mm_mul_ps(c, y), _mm_mul_ps(s, x));
                    _mm_store_ps(&v.x[k], _mm_sub_ps(_mm_mul_ps(c, x), _mm_mul_ps(s, y)));
                    _mm_store_ps(&v.y[k], out);
                    sumLeft = _mm_add_ps(sumLeft, _mm_mul_ps(out, _mm_load_ps(&toLeft[k])));
                    sumRight = _mm_add_ps(sumRight, _mm_mul_ps(out, _mm_load_ps(&toRight[k])));
                }
                const __m128 pairs = _mm_add_ps(_mm_unpacklo_ps(sumLeft, sumRight), _mm_unpackhi_ps(sumLeft, sumRight));
                alignas(16) float sum[4];
                _mm_store_ps(sum, _mm_add_ps(pairs, _mm_movehl_ps(pairs, pairs)));
                const float level = v.velocity * std::min(1.f, float(v.left) / (rate * 0.01f));
                v.last = {sum[0] * level, sum[1] * level};
                if (pickup > 0) {
                    const auto bark = [&](float x, float& mean) {
                        const float y = (std::tanh(place + reach * x) - rest) * even;
                        mean += settle * (y - mean);
                        return x + std::min(1.f, 10 * pickup) * ((y - mean) * (1 + 1.4f * pickup) - x);
                    };
                    v.last = {bark(v.last.left, v.offset.left), bark(v.last.right, v.offset.right)};
                }
                l[f] += v.last.left;
                r[f] += v.last.right;
            }
        }
        if (tremolo > 0) for (int i = 0; i < frames; ++i) {
            l[i] *= 1 - 0.85f * tremolo * (0.5f + 0.5f * std::sin(tau * swing));
            r[i] *= 1 - 0.85f * tremolo * (0.5f + 0.5f * std::sin(tau * (swing + 0.5f * width)));
            swing += speed / rate;
            if (swing >= 1) swing -= 1;
        }
        if (space > 0) room.processStereo(l, r, frames);
    }

    // The partials as they will ring: position, level and decay.
    class Modes final : public Display {
        MaterialResonator& synth;
        int known = 0;
        float flash = 0;
    public:
        Modes(Editor& e, MaterialResonator& s) : Display(e), synth(s) {
            help = "The partials of the body: pitch, level and how long each one rings. Click to strike it.";
        }
        void mouseDown(const juce::MouseEvent&) override { synth.press(60, 0.85f); }
        void mouseUp(const juce::MouseEvent&) override { synth.press(60, -1); }
        void refresh() override {
            if (const int now = synth.hits[0].load(); now != known) known = now, flash = 1;
            flash *= 0.88f;
            repaint();
        }
        void paint(juce::Graphics& g) override {
            field(g);
            const auto value = [&](const char* id) { return synth.find(id)->get(); };
            const float body = value("material"), wide = value("size"), struck = value("strike");
            const bool keep = value("lock") > 0;
            const float base = value("frequency") * (keep ? 1 : 1.5f - wide);
            const auto area = getLocalBounds().toFloat().reduced(14, 12);
            const auto across = [&](float hz) { return area.getX() + area.getWidth() * std::clamp(std::log2(hz / 30) / 9.4f, 0.f, 1.f); };
            g.setFont(juce::FontOptions(12.f));
            for (float hz : {100.f, 1000.f, 10000.f}) {
                g.setColour(juce::Colour(kLine));
                g.drawVerticalLine(int(across(hz)), area.getY(), area.getBottom() - 14);
                g.setColour(juce::Colour(kQuiet));
                g.drawText(hz < 1000 ? "100 Hz" : hz < 5000 ? "1 kHz" : "10 kHz", int(across(hz)) - 30, int(area.getBottom()) - 13, 60, 14, juce::Justification::centred);
            }
            const float floor = area.getBottom() - 18, high = floor - area.getY() - 20;
            const auto prepared = synth.shownPrepared();
            const auto* recorded = static_cast<const Body*>(prepared.get());
            const int kind = int(value("body"));
            if (!recorded && kind > 0) recorded = &builtIn(kind);
            const int many = recorded ? recorded->count : 6;
            for (int i = many - 1; i >= 0; --i) {
                const float partial = recorded ? recorded->ratio[size_t(i)] : multiple(body, i), hz = partial * base;
                if (hz > 20000) continue;
                const float level = std::clamp(recorded ? comb(struck, partial) * recorded->level[size_t(i)] : comb(struck, float(i + 1)) / (1 + 0.55f * float(i)), 0.03f, 1.2f) / 1.2f;
                const float fell = recorded ? fall(*recorded, body, value("damping"), wide, keep, i) : fall(body, value("damping"), wide, keep, i);
                const float seconds = std::min(value("duration"), 4 / fell);
                const float x = across(hz), top = floor - high * level, spread = 6 + 34 * std::sqrt(std::min(1.f, seconds / 2));
                juce::Path bell;
                bell.startNewSubPath(x - spread, floor);
                bell.quadraticTo(x - spread * 0.15f, floor, x, top);
                bell.quadraticTo(x + spread * 0.15f, floor, x + spread, floor);
                bell.closeSubPath();
                const auto colour = juce::Colour(kCyan).interpolatedWith(juce::Colour(kAmber), float(i) / float(std::max(5, many - 1)));
                g.setColour(colour.withAlpha(0.16f + 0.4f * flash));
                g.fillPath(bell);
                g.setColour(colour.withAlpha(0.85f));
                g.strokePath(bell, juce::PathStrokeType(1.4f));
                g.fillEllipse(x - 3, top - 3, 6, 6);
            }
            g.setColour(juce::Colour(kText));
            g.setFont(juce::FontOptions(14.f, juce::Font::bold));
            g.drawText((prepared ? "Recorded body" : kind > 0 ? kBodies[kind] : materialName(body)) + "   /   C4 sounds as " + noteName(69 + 12 * std::log2(base / 440)), getLocalBounds().reduced(16, 9),
                       juce::Justification::topRight);
        }
    };

    Design design() const override {
        return {900, 560, {
            {"Recording", {652, 64, 232, 150}, kViolet, {}},
            {"Strike", {16, 226, 428, 124}, kAmber, {"excitation", "hardness", "strike", "bow"}, 4},
            {"Body", {456, 226, 428, 124}, kCyan, {"body", "material", "frequency", "size", "lock", "beating"}, 6},
            {"Decay", {16, 362, 428, 124}, kMint, {"damping", "ring", "duration"}, 3},
            {"Output", {456, 362, 428, 124}, kBlue, {"pickup", "tremolo", "speed", "width", "space", "level"}, 6},
        }, {16, 496, 868, 34}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<Modes>(e, *this), {16, 64, 624, 150});
        e.wave({660, 92, 216, 114}, 0, {}, {});
    }
    std::vector<Preset> presets() const override {
        return {
            {"Mallets/Glass Marimba", {}},
            {"Mallets/Rosewood Bars", {{"level", 1}, {"material", 0}, {"hardness", 0.45f}, {"damping", 0.42f}, {"size", 0.6f}, {"strike", 0.4f}, {"excitation", 0.05f}, {"beating", 0}}},
            {"Mallets/Vibraphone Haze", {{"level", 0.55f}, {"material", 0.9f}, {"hardness", 0.35f}, {"damping", 0.05f}, {"size", 0.85f}, {"strike", 0.55f}, {"beating", 0.5f}, {"ring", 0.7f}, {"duration", 5}, {"space", 0.35f}}},
            {"Mallets/Music Box", {{"level", 1}, {"material", 1}, {"frequency", 1046.5f}, {"hardness", 0.95f}, {"excitation", 0}, {"damping", 0.3f}, {"size", 0.5f}, {"beating", 0.2f}, {"space", 0.25f}}},
            {"Mallets/Touch Sensitive", routed({{"level", 1}, {"material", 0.3f}, {"hardness", 0.25f}, {"damping", 0.3f}, {"excitation", 0.06f}, {"beating", 0}, {"space", 0.2f}},
                {{Motion::velocity, "hardness", 0.55}, {Motion::velocity, "material", 0.25}, {Motion::chance, "strike", 0.12}, {Motion::wheel, "damping", -0.3}})},
            {"Mallets/Soft Kalimba", routed({{"level", 1}, {"material", 0.22f}, {"hardness", 0.3f}, {"damping", 0.3f}, {"excitation", 0.03f}, {"strike", 0.22f}, {"beating", 0.08f}, {"size", 0.55f}, {"space", 0.22f}},
                {{Motion::velocity, "hardness", 0.35}, {Motion::chance, "strike", 0.06}})},
            {"Mallets/Stone Garden", routed({{"level", 1}, {"material", 0.42f}, {"hardness", 0.5f}, {"damping", 0.22f}, {"excitation", 0.05f}, {"size", 0.7f}, {"beating", 0.1f}, {"width", 0.7f}, {"space", 0.4f}},
                {{Motion::chance, "strike", 0.3}, {Motion::chance, "material", 0.08}, {Motion::velocity, "hardness", 0.35}})},
            {"Bells/Clock Tower", {{"level", 0.65f}, {"material", 0.92f}, {"frequency", 130.8f}, {"hardness", 0.6f}, {"damping", 0.02f}, {"size", 0.95f}, {"beating", 0.45f}, {"strike", 0.35f}, {"duration", 5}, {"space", 0.5f}}},
            {"Bells/Wind Chimes", routed({{"level", 1}, {"material", 0.85f}, {"frequency", 1046.5f}, {"hardness", 0.7f}, {"excitation", 0}, {"damping", 0.1f}, {"size", 0.7f}, {"beating", 0.35f}, {"width", 1}, {"space", 0.45f}, {"duration", 5}},
                {{Motion::chance, "strike", 0.4}, {Motion::chance, "material", -0.15}, {Motion::key, "damping", 0.2}})},
            {"Bells/Temple Bowl", {{"level", 0.62f}, {"material", 0.95f}, {"frequency", 130.8f}, {"hardness", 0.3f}, {"damping", 0}, {"size", 1}, {"beating", 0.8f}, {"duration", 5}, {"strike", 0.2f}, {"space", 0.4f}}},
            {"Bells/Crystal Drops", {{"level", 1}, {"material", 0.68f}, {"frequency", 1046.5f}, {"hardness", 1}, {"excitation", 0}, {"damping", 0.2f}, {"width", 0.9f}, {"space", 0.5f}}},
            {"Bowed/Pressure Cello", routed({{"level", 0.55f}, {"bow", 0.75f}, {"material", 0.28f}, {"frequency", 130.8f}, {"hardness", 0.35f}, {"damping", 0.3f}, {"ring", 0.5f}, {"strike", 0.15f}, {"beating", 0.2f}, {"space", 0.35f}},
                {{Motion::pressure, "hardness", 0.5}, {Motion::velocity, "bow", 0.2}, {Motion::wheel, "beating", 0.6}})},
            {"Bowed/Glass Harmonica", {{"level", 0.68f}, {"bow", 1}, {"material", 0.66f}, {"hardness", 0.5f}, {"damping", 0.05f}, {"ring", 0.75f}, {"strike", 0.1f}, {"beating", 0.5f}, {"space", 0.45f}}},
            {"Bowed/Iron Breath", {{"level", 0.58f}, {"bow", 1}, {"material", 1}, {"frequency", 130.8f}, {"hardness", 0.9f}, {"damping", 0.35f}, {"ring", 0.8f}, {"beating", 0.7f}, {"width", 0.9f}, {"space", 0.55f}}},
            {"Bowed/Hollow Log", {{"level", 0.68f}, {"bow", 0.8f}, {"material", 0.05f}, {"frequency", 130.8f}, {"hardness", 0.4f}, {"damping", 0.5f}, {"ring", 0.6f}, {"space", 0.3f}}},
            {"Bowed/Breathing Glass", routed({{"level", 0.62f}, {"bow", 0.35f}, {"material", 0.6f}, {"hardness", 0.45f}, {"damping", 0.05f}, {"ring", 0.7f}, {"beating", 0.3f}, {"space", 0.5f}, {"curve1Length", 6}, {"curve2Length", 7}},
                {{Motion::curve1, "bow", 0.6}, {Motion::curve2, "strike", 0.3}, {Motion::pressure, "hardness", 0.4}})},
            {"Percussion/Tin Roof", routed({{"level", 1}, {"material", 0.78f}, {"frequency", 392}, {"damping", 0.6f}, {"excitation", 0.12f}, {"hardness", 0.9f}, {"strike", 0.6f}, {"beating", 0.4f}, {"width", 0.8f}, {"space", 0.2f}},
                {{Motion::chance, "strike", 0.35}, {Motion::chance, "damping", 0.15}, {Motion::velocity, "excitation", 0.15}})},
            {"Percussion/Stone Clicks", {{"level", 1}, {"material", 0.33f}, {"frequency", 523.3f}, {"damping", 0.72f}, {"excitation", 0.04f}, {"hardness", 1}, {"duration", 0.6f}, {"beating", 0}, {"space", 0.1f}}},
            {"Percussion/Pipe Hits", {{"material", 0.85f}, {"frequency", 98}, {"damping", 0.45f}, {"excitation", 0.35f}, {"hardness", 0.8f}, {"strike", 0.7f}, {"space", 0.3f}}},
            {"Percussion/Brushed Sheet", {{"material", 1}, {"excitation", 1}, {"hardness", 1}, {"damping", 0.4f}, {"strike", 0.9f}, {"width", 1}, {"beating", 1}, {"space", 0.25f}}},
            {"Vintage/Suitcase Tines", routed({{"level", 0.62f}, {"body", 1}, {"excitation", 0}, {"strike", 0.1f}, {"hardness", 0.35f}, {"damping", 0.3f}, {"ring", 0.35f}, {"duration", 5}, {"beating", 0.04f}, {"pickup", 0.3f}, {"tremolo", 0.5f}, {"speed", 4.6f}, {"width", 1}, {"space", 0.12f}},
                {{Motion::velocity, "hardness", 0.3}, {Motion::velocity, "pickup", 0.2}, {Motion::wheel, "tremolo", 0.5}})},
            {"Vintage/Barking Stage", routed({{"level", 0.58f}, {"body", 1}, {"excitation", 0}, {"strike", 0.25f}, {"hardness", 0.55f}, {"damping", 0.4f}, {"ring", 0.3f}, {"duration", 5}, {"beating", 0}, {"pickup", 0.65f}, {"width", 0.2f}, {"space", 0.06f}},
                {{Motion::velocity, "hardness", 0.35}, {Motion::velocity, "pickup", 0.35}, {Motion::wheel, "tremolo", 0.8}})},
            {"Vintage/Reed Combo", routed({{"level", 0.66f}, {"body", 2}, {"excitation", 0}, {"strike", 0.1f}, {"hardness", 0.5f}, {"damping", 0.35f}, {"ring", 0.28f}, {"duration", 5}, {"beating", 0}, {"pickup", 0.5f}, {"tremolo", 0.45f}, {"speed", 5.6f}, {"width", 0}, {"space", 0.08f}},
                {{Motion::velocity, "hardness", 0.3}, {Motion::velocity, "pickup", 0.4}, {Motion::wheel, "tremolo", 0.5}})},
            {"Vintage/Worn Tape Piano", routed({{"level", 0.56f}, {"body", 1}, {"excitation", 0.02f}, {"strike", 0.05f}, {"hardness", 0.12f}, {"damping", 0.42f}, {"ring", 0.45f}, {"duration", 5}, {"beating", 0.3f}, {"pickup", 0.45f}, {"width", 0.3f}, {"space", 0.2f}, {"curve1Length", 5}, {"curve2Length", 7}},
                {{Motion::curve1, "frequency", 0.0012}, {Motion::curve2, "frequency", 0.0015}, {Motion::velocity, "hardness", 0.2}})},
            {"Vintage/Celesta Cabinet", routed({{"level", 0.7f}, {"body", 3}, {"frequency", 523.3f}, {"excitation", 0}, {"strike", 0.15f}, {"hardness", 0.55f}, {"damping", 0.3f}, {"ring", 0.6f}, {"duration", 4}, {"beating", 0.06f}, {"width", 0.5f}, {"space", 0.3f}},
                {{Motion::velocity, "hardness", 0.3}})},
            {"Vintage/Motor Vibes", routed({{"level", 0.7f}, {"body", 6}, {"excitation", 0}, {"strike", 0.1f}, {"hardness", 0.35f}, {"damping", 0}, {"ring", 0.7f}, {"duration", 5}, {"beating", 0.05f}, {"tremolo", 0.45f}, {"speed", 5.8f}, {"width", 0.2f}, {"space", 0.3f}},
                {{Motion::velocity, "hardness", 0.35}, {Motion::wheel, "tremolo", 0.5}})},
            {"Modern/Thumb Piano", routed({{"level", 0.72f}, {"body", 4}, {"excitation", 0.02f}, {"strike", 0.3f}, {"hardness", 0.55f}, {"damping", 0.3f}, {"beating", 0.03f}, {"width", 0.5f}, {"space", 0.2f}},
                {{Motion::velocity, "hardness", 0.3}, {Motion::chance, "strike", 0.15}})},
            {"Modern/Handpan Sunrise", routed({{"level", 0.62f}, {"body", 5}, {"excitation", 0.01f}, {"strike", 0.2f}, {"hardness", 0.35f}, {"damping", 0.22f}, {"duration", 5}, {"beating", 0.12f}, {"width", 0.7f}, {"space", 0.42f}},
                {{Motion::velocity, "hardness", 0.35}, {Motion::chance, "strike", 0.25}})},
            {"Modern/Muted Lo-Fi Mallets", routed({{"level", 0.72f}, {"body", 6}, {"excitation", 0.03f}, {"strike", 0.05f}, {"hardness", 0.12f}, {"damping", 0.68f}, {"ring", 0.6f}, {"beating", 0.2f}, {"pickup", 0.5f}, {"width", 0.3f}, {"space", 0.16f}, {"curve1Length", 6}},
                {{Motion::curve1, "frequency", 0.0015}, {Motion::velocity, "hardness", 0.25}})},
            {"Modern/Sunset Pluck", routed({{"level", 0.68f}, {"body", 4}, {"excitation", 0}, {"strike", 0.5f}, {"hardness", 0.75f}, {"damping", 0.55f}, {"ring", 0.7f}, {"beating", 0.15f}, {"pickup", 0.4f}, {"width", 0.8f}, {"space", 0.3f}},
                {{Motion::velocity, "hardness", 0.25}, {Motion::key, "damping", 0.1}})},
            {"Modern/Deep Pan Night", {{"level", 0.5f}, {"body", 5}, {"frequency", 130.8f}, {"excitation", 0.02f}, {"strike", 0.4f}, {"hardness", 0.25f}, {"damping", 0.1f}, {"duration", 5}, {"beating", 0.35f}, {"width", 0.9f}, {"space", 0.6f}}},
            {"Modern/Glass Tines", routed({{"level", 0.68f}, {"body", 1}, {"frequency", 523.3f}, {"excitation", 0}, {"strike", 0.45f}, {"hardness", 0.8f}, {"damping", 0.2f}, {"ring", 0.7f}, {"duration", 5}, {"beating", 0.5f}, {"pickup", 0.2f}, {"tremolo", 0.3f}, {"speed", 3}, {"width", 1}, {"space", 0.45f}},
                {{Motion::velocity, "hardness", 0.2}})},
            {"Modern/Bowed Handpan", {{"level", 1}, {"body", 5}, {"bow", 0.85f}, {"excitation", 0.05f}, {"strike", 0.2f}, {"hardness", 0.35f}, {"damping", 0.1f}, {"ring", 0.8f}, {"beating", 0.4f}, {"width", 0.9f}, {"space", 0.6f}}},
        };
    }
public:
    MaterialResonator() : Instrument(JucePlugin_Name, 1, 1) { namePreset("Glass Marimba"); addMotion(); }
    double getTailLengthSeconds() const override { return 8; }
};

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new MaterialResonator; }

// An analog polyphonic synthesizer as it was built around 1980: two oscillators, a mixer, a filter with four poles and two
// envelopes on every voice card, Poly-Mod inside the card and Wheel-Mod for all of them.
#include "analog-five.h"
#include "finish.h"

namespace tapemouth {
using namespace analog;
namespace {
constexpr int kVoices = 16, kReach = 4, kFine = 64;  // samples on each side of an edge, steps between two samples

// What a sampled edge and a sampled corner lack to have no overtones above the sampling rate.
struct Edges {
    std::array<std::array<float, kFine + 1>, 2 * kReach> step{}, ramp{};
    Edges() {
        constexpr int per = kFine * 8, all = 2 * kReach * per;
        const auto bessel = [](double x) { double sum = 1, term = 1; for (int k = 1; k < 30; ++k) term *= x * x / (4. * k * k), sum += term; return sum; };
        std::vector<double> area(size_t(all) + 1), second(size_t(all) + 1);
        double sum = 0;
        const auto pulse = [&](double t) {
            const double x = std::numbers::pi * t, side = 1 - t * t / (kReach * kReach);
            return (std::abs(x) < 1.e-9 ? 1 : std::sin(x) / x) * bessel(5.2 * std::sqrt(std::max(0., side))) / bessel(5.2);
        };
        for (int i = 0; i < all; ++i) area[size_t(i)] = sum, sum += pulse((i + 0.5) / per - kReach);
        area[size_t(all)] = sum;
        for (auto& x : area) x /= sum;
        double lack = 0;
        for (int i = 0; i < all; ++i) second[size_t(i)] = lack, lack += ((area[size_t(i)] + area[size_t(i) + 1]) / 2 - (i >= all / 2 ? 1 : 0)) / per;
        second[size_t(all)] = lack;
        for (int k = 0; k < 2 * kReach; ++k) for (int j = 0; j <= kFine; ++j) {
            const auto at = size_t(k * per + j * 8);
            step[size_t(k)][size_t(j)] = float(area[at] - (k >= kReach ? 1 : 0)), ramp[size_t(k)][size_t(j)] = float(second[at]);
        }
    }
};
const Edges kEdges;

// One oscillator. Its waves come from one phase, so they can sound together. They arrive kReach samples late.
struct Wave {
    float phase = 0, saw = 0, pulse = 0, triangle = 0, width = 0.5f;
    bool high = true, rising = true;
    std::array<float, 16> line{};
    void put(const std::array<std::array<float, kFine + 1>, 2 * kReach>& table, unsigned at, float much, float ago) {
        if (much == 0) return;
        const float place = std::clamp(ago, 0.f, 1.f) * kFine;
        const auto j = size_t(std::min(int(place), kFine - 1));
        const float t = place - float(j);
        for (size_t k = 0; k < 2 * kReach; ++k) line[(at + k) & 15] += much * (table[k][j] + t * (table[k][j + 1] - table[k][j]));
    }
    float value() const { return saw * (2 * phase - 1) + pulse * ((high ? 1.f : -1.f) - (2 * width - 1)) + triangle * (rising ? 4 * phase - 1 : 3 - 4 * phase); }
    // Goes on for `left` of a sample, `after` of it follow later. Returns how long ago the wave began anew, or -1.
    float run(unsigned at, float step, float left, float after) {
        float began = -1;
        for (;;) {
            float next = 1;
            int what = 0;
            if (high && width < next) next = std::max(width, phase), what = 1;
            if (rising && 0.5f < next) next = std::max(0.5f, phase), what = 2;
            const float need = (next - phase) / step;
            if (!(need <= left)) { phase += step * left; return began; }  // also without a step, before the first control()
            left -= need, phase = next;
            const float ago = left + after;
            if (what == 1) high = false, put(kEdges.step, at, -2 * pulse, ago);
            else if (what == 2) rising = false, put(kEdges.ramp, at, -8 * step * triangle, ago);
            else {
                put(kEdges.step, at, 2 * pulse - 2 * saw, ago), put(kEdges.ramp, at, 8 * step * triangle, ago);
                phase = 0, high = rising = true, began = ago;
            }
        }
    }
    void restart(unsigned at, float ago) {
        const float old = value();
        phase = 0, high = rising = true;
        put(kEdges.step, at, value() - old, ago);
    }
    float take(unsigned at) {
        line[(at + kReach) & 15] += value();
        const float y = line[at & 15];
        line[at & 15] = 0;
        return y;
    }
};

inline float bentOf(float x) { const float a = x * x; return ((a + 105) * a + 945) / ((15 * a + 420) * a + 945); }  // tanh(x) / x

// Four poles in a row with a loop around them. The early circuit bends in every stage, the late one only at its entrance.
struct Ladder {
    std::array<float, 4> s{};
    float before = 0;
    float tick(float in, float f, float r, bool early) {
        const float half = 0.5f * (in + before);
        before = in;
        const float t0 = bentOf(std::clamp(half - r * s[3], -4.f, 4.f));
        const auto bent = [early](float x) { return early ? bentOf(std::clamp(x, -4.f, 4.f)) : 1.f; };
        const float t1 = bent(s[0]), t2 = bent(s[1]), t3 = bent(s[2]), t4 = bent(s[3]);
        const float g0 = 1 / (1 + f * t1), g1 = 1 / (1 + f * t2), g2 = 1 / (1 + f * t3), g3 = 1 / (1 + f * t4);
        const float f3 = f * t3 * g3, f2 = f * t2 * g2 * f3, f1 = f * t1 * g1 * f2, f0 = f * t0 * g0 * f1;
        const float y3 = (g3 * s[3] + f3 * g2 * s[2] + f2 * g1 * s[1] + f1 * g0 * s[0] + f0 * in) / (1 + r * f0);
        const float x = t0 * (in - r * y3), y0 = t1 * g0 * (s[0] + f * x), y1 = t2 * g1 * (s[1] + f * y0), y2 = t3 * g2 * (s[2] + f * y1);
        s[0] += 2 * f * (x - y0), s[1] += 2 * f * (y0 - y1), s[2] += 2 * f * (y1 - y2), s[3] += 2 * f * (y2 - t4 * y3);
        return y3;
    }
};
inline float tangent(float x) { const float a = x * x; return x * (945 - 105 * a + a * a) / (945 - 420 * a + 15 * a * a); }

const Look switch_(const char* label, const char* help) { return {.label = label, .help = help, .choices = kOffOn}; }
const juce::StringArray kFollow{"Off", "Half", "Full"};
} // namespace

constexpr float kEarly = 0.040f, kLate = -0.003f;  // how far a loud whistle would fall flat
class AnalogFive final : public Instrument {
    const float& pitchA = knob("oscAPitch", "Osc A Pitch", -24, 36, 0, {.step = 1, .label = "Pitch", .unit = "st", .help = "Oscillator A in semitones above or below the key."});
    const float& sawA = knob("oscASaw", "Osc A Saw", 0, 1, 1, switch_("Saw", "Bright, with all overtones. Saw and Pulse can sound together."));
    const float& pulseA = knob("oscAPulse", "Osc A Pulse", 0, 1, 0, switch_("Pulse", "Hollow in the middle, thin and nasal towards the edges of Width."));
    const float& widthA = knob("oscAWidth", "Osc A Width", 0, 1, 0.5f, {.label = "Width", .help = "Width of the pulse. 50 % is a square."});
    const float& sync = knob("oscASync", "Osc A Sync", 0, 1, 0, switch_("Sync", "A begins anew with every wave of B. Then move the pitch of A: the tearing lead of 1980."));
    const float& pitchB = knob("oscBPitch", "Osc B Pitch", -48, 60, 0, {.step = 1, .label = "Pitch", .unit = "st", .help = "Oscillator B in semitones above or below the key."});
    const float& fineB = knob("oscBFine", "Osc B Fine", -50, 50, 4, {.step = 0.1f, .label = "Fine", .unit = "ct", .help = "A few cents against A make the sound float."});
    const float& sawB = knob("oscBSaw", "Osc B Saw", 0, 1, 1, switch_("Saw", "Bright, with all overtones."));
    const float& triangleB = knob("oscBTriangle", "Osc B Triangle", 0, 1, 0, switch_("Triangle", "Soft, almost a sine. Good for Poly-Mod."));
    const float& pulseB = knob("oscBPulse", "Osc B Pulse", 0, 1, 0, switch_("Pulse", "Hollow or nasal, depending on Width."));
    const float& widthB = knob("oscBWidth", "Osc B Width", 0, 1, 0.5f, {.label = "Width", .help = "Width of the pulse. 50 % is a square."});
    const float& lowB = knob("oscBLow", "Osc B Low", 0, 1, 0, switch_("Low Freq", "B runs seven and a half octaves lower: a slow movement for every voice by itself."));
    const float& keysB = knob("oscBKeys", "Osc B Keyboard", 0, 1, 1, switch_("Keyboard", "Off: B stays at one pitch, whatever is played."));

    const float& mixA = knob("mixA", "Mixer A", 0, 1, 0.8f, {.label = "Osc A", .help = "Level of oscillator A. High levels push the filter."});
    const float& mixB = knob("mixB", "Mixer B", 0, 1, 0.8f, {.label = "Osc B", .help = "Level of oscillator B. At 0 it still works for Sync and Poly-Mod."});
    const float& mixNoise = knob("mixNoise", "Mixer Noise", 0, 1, 0, {.label = "Noise", .help = "White noise for breath, wind and drums."});

    const float& circuit = knob("circuit", "Circuit", 0, 1, 0, {.help = "Early: warm, bends in every stage. Late: cleaner and tighter, as in the third revision.", .choices = {"Early", "Late"}});
    const float& cutoff = knob("cutoff", "Cutoff", 16, 18000, 1200, {.step = 1, .skew = 0.25f, .unit = "Hz", .help = "What lies above fades by 24 dB per octave."});
    const float& resonance = knob("resonance", "Resonance", 0, 1, 0.1f, {.help = "Stresses the edge of the filter. At the top it sings by itself."});
    const float& sweep = knob("filterEnv", "Filter Envelope", 0, 10, 3, {.step = 0.01f, .label = "Envelope", .unit = "oct", .help = "How far the filter envelope opens the filter."});
    const float& follow = knob("filterKeys", "Filter Keyboard", 0, 2, 1, {.label = "Keyboard", .help = "High keys open the filter. Full with much Resonance: the filter plays melodies.", .choices = kFollow});
    const float& filterTouch = knob("filterTouch", "Filter Touch", 0, 1, 0.3f, {.label = "Touch", .help = "How much a soft key takes from the filter envelope. The machines of 1980 had none."});

    std::array<const float*, 4> filterTimes{}, ampTimes{};
    const float& ampTouch = knob("ampTouch", "Touch", 0, 1, 0.5f, {.help = "How much softer a soft key is."});
    const float& ring = knob("releaseOn", "Release Switch", 0, 1, 1, switch_("Ring Out", "Off: notes end at once, as with the switch on the panel."));

    const float& polyEnv = knob("pmEnv", "Poly-Mod Envelope", 0, 1, 0, {.label = "Filter Env", .help = "Source: the filter envelope of the voice."});
    const float& polyB = knob("pmOscB", "Poly-Mod Osc B", 0, 1, 0, {.label = "Osc B", .help = "Source: oscillator B of the voice. At the speed of a tone it makes bells and growls."});
    const float& polyPitch = knob("pmPitchA", "Poly-Mod Pitch A", 0, 1, 0, switch_("Pitch A", "Goal: the pitch of oscillator A."));
    const float& polyWidth = knob("pmWidthA", "Poly-Mod Width A", 0, 1, 0, switch_("Width A", "Goal: the pulse width of oscillator A."));
    const float& polyFilter = knob("pmFilter", "Poly-Mod Filter", 0, 1, 0, switch_("Filter", "Goal: the cutoff of the filter."));

    const float& speed = knob("lfoRate", "LFO Rate", 0.03f, 60, 5, {.skew = 0.35f, .label = "Rate", .unit = "Hz", .help = "Speed of the movement for all voices."});
    const float& lfoSaw = knob("lfoSaw", "LFO Saw", 0, 1, 0, switch_("Saw", "Climbs and drops. The shapes add up."));
    const float& lfoTriangle = knob("lfoTriangle", "LFO Triangle", 0, 1, 1, switch_("Triangle", "Swings to both sides: vibrato."));
    const float& lfoSquare = knob("lfoSquare", "LFO Square", 0, 1, 0, switch_("Square", "Jumps up and back: a trill."));
    const float& lfoAmount = knob("lfoAmount", "LFO Amount", 0, 1, 0, {.label = "Amount", .help = "Movement that is always there. The modulation wheel adds to it."});
    const float& wheelNoise = knob("wmNoise", "Wheel-Mod Noise", 0, 1, 0, {.label = "LFO / Noise", .help = "Left the LFO, right a slow noise moves the goals."});
    const float& wheelPitchA = knob("wmPitchA", "Wheel-Mod Pitch A", 0, 1, 1, switch_("Pitch A", "Goal: the pitch of oscillator A."));
    const float& wheelPitchB = knob("wmPitchB", "Wheel-Mod Pitch B", 0, 1, 1, switch_("Pitch B", "Goal: the pitch of oscillator B."));
    const float& wheelWidthA = knob("wmWidthA", "Wheel-Mod Width A", 0, 1, 0, switch_("Width A", "Goal: the pulse width of oscillator A."));
    const float& wheelWidthB = knob("wmWidthB", "Wheel-Mod Width B", 0, 1, 0, switch_("Width B", "Goal: the pulse width of oscillator B."));
    const float& wheelFilter = knob("wmFilter", "Wheel-Mod Filter", 0, 1, 0, switch_("Filter", "Goal: the cutoff of the filter."));

    const float& mode = knob("voiceMode", "Mode", 0, 2, 0, {.help = "Unison plays all voices on one note. Legato also keeps the envelopes running while keys overlap.", .choices = {"Poly", "Unison", "Legato"}});
    const float& count = knob("voices", "Voices", 1, kVoices, 10, {.step = 1, .help = "How many voices there are. The first machines had 5. One voice in Unison is a mono synthesizer.", .smooth = false});
    const float& detune = knob("unisonDetune", "Unison Detune", 0, 50, 10, {.step = 0.1f, .skew = 0.6f, .label = "Detune", .unit = "ct", .help = "How far the voices lie apart in Unison."});
    const float& spread = knob("spread", "Spread", 0, 1, 0, {.help = "How wide the voices stand between the speakers. The original is mono."});
    const float& glide = knob("glide", "Glide", 0, 5, 0, {.step = 0.001f, .skew = 0.4f, .unit = "s", .help = "Time to slide from the last note to the next one."});
    const float& vintage = knob("vintage", "Vintage", 0, 1, 0.3f, {.help = "Every voice card differs a little and drifts. 0 % is perfectly tuned, 100 % needs a technician."});
    const float& transpose = knob("transpose", "Transpose", -24, 24, 0, {.step = 1, .unit = "st", .help = "Moves the whole keyboard.", .smooth = false});
    const float& tune = knob("tune", "Tune", -100, 100, 0, {.step = 0.1f, .unit = "ct", .help = "Fine tuning."});
    const float& drive = knob("drive", "Drive", 0, 1, 0, {.help = "Warms the whole sound, then distorts it."});
    Finish finish{*this};

    struct Envelope {
        float level = 0;
        bool climbing = false;
        // The chip of the third revision moves in curves, the one before almost in straight lines: it aims past its goal and stops there.
        void tick(const std::array<const float*, 4>& t, bool off, float time, float slower, bool straight) {
            const float top = straight ? 3.f : 1.27f, hold = off ? 0 : *t[2];
            if (!off && climbing) {
                level = top - (top - level) * std::exp(-std::log(top / (top - 1)) * time / (*t[0] * slower));
                if (level >= 1) level = 1, climbing = false;
            } else if (straight && level > hold) {
                const float aim = hold - std::max(1 - hold, 0.05f);
                level = std::max(hold, aim + (level - aim) * std::exp(-1.155f * time / (*t[off ? 3 : 1] * slower)));  // there after 60 % of the time
            } else level = hold + (level - hold) * std::exp(-4.6f * time / (*t[off ? 3 : 1] * slower));
        }
    };
    struct Voice : VoiceBase {
        float velocity = 0, pitch = 60, goal = 60, age = 0, side = 0, amount = 1, cents = 0;
        bool fresh = true;
        Envelope filter, amp;
        Wave a, b;
        Ladder ladder;
        float gain = 0, gainStep = 0, cut = 0, cutStep = 0, stepA = 0, stepB = 0, widthA = 0.5f, widthStep = 0, moved = 0;
        unsigned at = 0;
        Random random;
    };
    struct Card { std::array<float, 8> off{}; float slow = 0; };  // the faults of a voice card, each between -1 and 1
    std::array<Voice, kVoices> voices{};
    std::array<Card, kVoices> cards{};
    std::array<int, 24> held{};
    int holding = 0;
    float lastPitch = 60, swing = 0, pushed = 1;
    double lfo = 0, drift = 0;
    std::array<float, 3> pink{};
    Random dice;
public:
    Tap tap;
private:
    void prepare() override {
        finish.prepare(rate), tap.prepare(rate);
        Random r{.seed = 52711};
        for (auto& c : cards) { for (auto& x : c.off) x = r.bipolar(); c.slow = r.unit(); }
    }
    void silence() override { voices = {}, holding = 0, lastPitch = 60, swing = 0, lfo = drift = 0, pink = {}, dice = {}, finish.silence(), tap.clear(); }
    int active() const override { int n = 0; for (auto& v : voices) n += v.key >= 0; return n; }

    // ------------------------------------------------------------------ notes
    void begin(Voice& v, int key, float velocity) { v.key = key, v.off = false, v.velocity = velocity, v.goal = float(key), v.filter.climbing = v.amp.climbing = true; }
    Voice& free() {
        if (active() >= int(count)) {
            Voice* old = nullptr;
            for (auto& v : voices) if (v.key >= 0 && (!old || v.off > old->off || (v.off == old->off && v.order < old->order))) old = &v;
            if (old) retire(*old), old->key = -1;
        }
        auto& v = take(voices);
        v.random.seed = 7919u + 6661u * v.order;
        v.a.phase = v.random.unit(), v.b.phase = v.random.unit();  // the oscillators never stop, a note finds them anywhere
        return v;
    }
    void note(int key, float velocity) override {
        if (velocity == 0) {
            for (int i = 0; i < holding; ++i) if (held[size_t(i)] == key) { std::copy(held.begin() + i + 1, held.begin() + holding, held.begin() + i), --holding; break; }
            for (auto& v : voices) if (v.key == key && !v.off) {
                if (mode > 0 && holding > 0) v.key = held[size_t(holding - 1)], v.goal = lastPitch = float(v.key);
                else v.off = true;
            }
            return;
        }
        if (holding == int(held.size())) std::copy(held.begin() + 1, held.end(), held.begin()), --holding;
        held[size_t(holding++)] = key;
        const float from = glide > 0.001f ? lastPitch : float(key);
        lastPitch = float(key);
        if (mode < 1) {
            Voice* same = nullptr;  // a key that is struck again keeps its voice, as on the machine
            for (auto& v : voices) if (v.key == key) same = &v;
            auto& v = same ? *same : free();
            v.order = ++serial;
            begin(v, key, velocity), v.pitch = from;
            const auto slot = int(&v - voices.data());
            v.side = (slot % 2 ? 1.f : -1.f) * (0.35f + 0.65f * float((slot / 2 * 3) % 8) / 7);
            return;
        }
        const int stack = int(count);
        int n = 0;
        for (auto& v : voices) if (v.key >= 0) {
            if (n >= stack) { v.off = true; continue; }
            if (mode > 1 && !v.off) v.key = key, v.goal = float(key);
            else begin(v, key, velocity);
            if (glide <= 0.001f) v.pitch = float(key);
            place(v, n++, stack);
        }
        while (n < stack) { auto& v = free(); begin(v, key, velocity), v.pitch = from, place(v, n++, stack); }
    }
    void place(Voice& v, int i, int stack) {
        const float side = stack > 1 ? 2 * float(i) / float(stack - 1) - 1 : 0;
        v.side = (i % 2 ? 1.f : -1.f) * std::abs(side), v.cents = side, v.amount = 1.8f / std::sqrt(float(stack));  // one key at a time leaves room
    }

    // ------------------------------------------------------------------ sixteen samples ahead
    void control() override {
        const float time = float(kTick) / rate;
        lfo += double(speed) * double(time), lfo -= std::floor(lfo), drift += double(time);
        const float p = float(lfo), white = dice.bipolar();
        pink[0] += 0.02f * (white - pink[0]), pink[1] += 0.1f * (white - pink[1]), pink[2] += 0.4f * (white - pink[2]);
        const float waves = lfoSaw * p + lfoTriangle * (p < 0.25f ? 4 * p : p < 0.75f ? 2 - 4 * p : 4 * p - 4) + lfoSquare * (p < 0.5f ? 1.f : 0.f);
        swing = (1 - wheelNoise) * waves + wheelNoise * std::clamp(4 * pink[0] + 1.5f * pink[1] + 0.5f * pink[2], -1.f, 1.f);
        pushed = gainOf(30 * drive);
        for (auto& v : voices) if (v.key >= 0) advance(v, time);
        finish.control();
    }
    void advance(Voice& v, float time) {
        const auto& card = cards[size_t(&v - voices.data())];
        const auto fault = [&](size_t i) { return vintage * card.off[i]; };
        v.age += time;
        v.pitch = glide > 0.001f ? v.goal + (v.pitch - v.goal) * std::exp(-4 * time / glide) : v.goal;
        v.filter.tick(filterTimes, v.off, time, std::exp2(0.4f * fault(4)), circuit < 0.5f);
        v.amp.tick(ampTimes, v.off, ring > 0.5f || !v.off ? time : std::max(time, time * *ampTimes[3] / 0.02f), std::exp2(0.4f * fault(5)), false);
        if (v.off && v.amp.level < 5.e-5f) { v.key = -1; return; }
        const float amount = std::min(1.f, lfoAmount + Instrument::wheel), m = swing * amount, deep = swing * amount * amount;
        const float semis = v.pitch + transpose + (tune + detune * v.cents) / 100;
        const float wander = vintage * 0.06f * std::sin(tau * float(std::fmod(drift * (0.05 + 0.08 * double(card.slow)) + double(card.slow), 1.)));
        const auto stepOf = [&](float semitones) { return std::clamp(440 * std::exp2((semitones - 69) / 12) * bend / finish.fast, 1.e-7f, 0.45f); };
        const float goalA = polyPitch > 0.5f ? 4 * polyEnv * polyEnv * v.filter.level : 0;
        v.stepA = stepOf(semis + pitchA + 0.16f * fault(0) + wander + 12 * (goalA + (wheelPitchA > 0.5f ? deep : 0)));
        v.stepB = stepOf((keysB > 0.5f ? semis : 60 + transpose + tune / 100) + pitchB + fineB / 100 + 0.16f * fault(1) - wander - (lowB > 0.5f ? 90 : 0) + (wheelPitchB > 0.5f ? 12 * deep : 0));
        const float wide = widthA + 0.03f * fault(2) + (wheelWidthA > 0.5f ? 0.5f * m : 0) + (polyWidth > 0.5f ? 0.5f * polyEnv * v.filter.level : 0);
        v.b.width = std::clamp(widthB - 0.03f * fault(2) + (wheelWidthB > 0.5f ? 0.5f * m : 0), 0.01f, 0.99f);
        const float touched = 1 - filterTouch * (1 - v.velocity);
        const float octaves = std::log2(cutoff) + sweep * v.filter.level * touched + 0.5f * follow * (v.pitch + transpose - 60) / 12 + 0.25f * fault(3) + 1.5f * filterTouch * (v.velocity - 0.8f)
            + (wheelFilter > 0.5f ? 4 * m : 0) + (polyFilter > 0.5f ? 5 * polyEnv * v.filter.level : 0) + std::log2(bend) * 0.5f * follow;
        const float loud = v.amp.level * (1 - ampTouch * (1 - v.velocity * v.velocity)) * v.amount * (1 + 0.15f * fault(6));
        const float part = 1 / float(kTick * finish.factor);
        if (v.fresh) v.fresh = false, v.cut = octaves, v.widthA = wide;
        v.cutStep = (octaves - v.cut) * part, v.widthStep = (wide - v.widthA) * part, v.gainStep = (loud - v.gain) * part;
        v.a.saw = sawA, v.a.pulse = 0.8f * pulseA, v.b.saw = sawB, v.b.pulse = 0.8f * pulseB, v.b.triangle = 1.15f * triangleB;
    }

    // ------------------------------------------------------------------ sound
    void play(Voice& v, float* bus, int frames) {
        const bool early = circuit < 0.5f, tied = sync > 0.5f;
        // The filters begin to sing between 7.5 and 9.5 on the dial, not all at the same point.
        const float r = 4 * std::pow(resonance / 0.83f, 1.25f) * (1 + 0.07f * vintage * cards[size_t(&v - voices.data())].off[7]), over = std::max(0.f, r - 4), entrance = (early ? 0.62f : 0.42f) * (1 + (early ? 0.3f : 0.12f) * r), out = (early ? 0.62f : 0.9f);
        const float toPitch = polyPitch > 0.5f ? 3 * polyB * polyB : 0, toWidth = polyWidth > 0.5f ? 0.5f * polyB : 0, toFilter = polyFilter > 0.5f ? 5 * polyB * polyB : 0;
        const float place = spread * v.side, left = std::min(1.f, 1 - 0.85f * place), right = std::min(1.f, 1 + 0.85f * place);
        const float turn = std::numbers::pi_v<float> / finish.fast * (1 + (early ? kEarly : kLate) * over), top = 0.42f * finish.fast;
        float y = 0;
        for (int s = 0; s < frames; ++s, ++v.at) {
            const float began = v.b.run(v.at, v.stepB, 1, 0);
            const float step = toPitch > 0 ? std::min(0.45f, v.stepA * std::exp2(toPitch * v.moved)) : v.stepA;
            v.a.width = std::clamp(v.widthA + toWidth * v.moved, 0.01f, 0.99f);
            if (tied && began >= 0) v.a.run(v.at, step, 1 - began, began), v.a.restart(v.at, began), v.a.run(v.at, step, began, 0);
            else v.a.run(v.at, step, 1, 0);
            const float a = v.a.take(v.at), b = v.b.take(v.at);
            v.moved = b;
            const float in = mixA * a + mixB * b + (mixNoise > 0 ? 1.4f * mixNoise * v.random.bipolar() : 0);
            const float hz = std::clamp(std::exp2(v.cut + toFilter * b), 12.f, top);
            const float clean = v.ladder.tick(entrance * in + 1.e-9f, tangent(turn * hz), r, early);
            y = out * v.gain * clean * bentOf(std::clamp(0.45f * clean, -4.f, 4.f));  // the amplifier of the voice bends loud sounds
            v.cut += v.cutStep, v.widthA += v.widthStep, v.gain += v.gainStep;
            bus[2 * s] += y * left, bus[2 * s + 1] += y * right;
        }
        v.last = {y * left, y * right};
    }
    void render(float* l, float* r, int n) override {
        std::array<float, 4 * kTick> bus{};
        bool any = false;
        for (auto& v : voices) if (v.key >= 0) play(v, bus.data(), n * finish.factor), any = true;
        const float makeup = std::pow(pushed, -0.62f);
        std::array<float, kTick> dryLeft{}, dryRight{};
        finish.run(bus.data(), dryLeft.data(), dryRight.data(), n, any, transport.bpm, stolen, 0.9f,
                   [&](float x) { x *= 0.9f; if (pushed > 1.001f) { const float z = x * pushed * 1.2f; x = makeup * z / std::sqrt(1 + z * z) / 1.2f * (1 + 0.5f * drive); } return x; }, [](float*) {});
        for (int i = 0; i < n; ++i) l[i] += dryLeft[size_t(i)], r[i] += dryRight[size_t(i)], tap.put(Tap::before, i, dryLeft[size_t(i)], dryRight[size_t(i)]);
        tap.done(n);
    }

    Design design() const override;
    void displays(Editor&) override;
    std::vector<Preset> presets() const override { return factoryPresets(); }
public:
    AnalogFive() : Instrument(JucePlugin_Name) {
        const auto times = [&](const char* id, const juce::String& name, std::array<const float*, 4>& t, std::array<float, 4> start) {
            t[0] = &knob(id + juce::String("Attack"), name + " Attack", 0.0005f, 10, start[0], {.step = 0.001f, .skew = 0.25f, .label = "Attack", .unit = "s", .help = "Time to the highest point."});
            t[1] = &knob(id + juce::String("Decay"), name + " Decay", 0.005f, 20, start[1], {.step = 0.001f, .skew = 0.25f, .label = "Decay", .unit = "s", .help = "Time from there down to Sustain."});
            t[2] = &knob(id + juce::String("Sustain"), name + " Sustain", 0, 1, start[2], {.label = "Sustain", .help = "Height while the key is held."});
            t[3] = &knob(id + juce::String("Release"), name + " Release", 0.005f, 20, start[3], {.step = 0.001f, .skew = 0.25f, .label = "Release", .unit = "s", .help = "Time to silence after the key is up."});
        };
        times("filter", "Filter", filterTimes, {0.005f, 0.6f, 0.3f, 0.4f});
        times("amp", "Amp", ampTimes, {0.003f, 0.8f, 0.8f, 0.3f});
        addMotion();
    }
    double getTailLengthSeconds() const override { return 6; }
};

#include "analog-five-window.h"
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::AnalogFive(); }

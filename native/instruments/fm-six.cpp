// FM synthesis with six operators: the envelopes, scalings and 32 algorithms of the eighties, played twice as fast as the
// host to keep it clean, with waveforms, unison, a filter and effects that came later.
#include "mixing.h"
#include "four.h"
#include "fm-six.h"

namespace tapemouth {
namespace {
using namespace fm;
const juce::StringArray kWaves{"Sine", "Half", "Round", "Pulse", "Octave", "Triangle", "Saw", "Square", "Noise"};
const juce::StringArray kCurves{"- Line", "- Curve", "+ Curve", "+ Line"};

// Levels count in octaves of loudness. A full operator reaches kFull, below kSilent it is not heard.
constexpr float kFull = 15.125f, kSilent = 0.1f, kJump = 6.7f, kCeiling = 17;
inline float stepsOf(float level) {  // 0 to 99 as the steps of 0.75 dB it stands for
    static constexpr std::array<float, 21> low{0, 5, 9, 13, 17, 20, 23, 25, 27, 29, 31, 33, 35, 37, 39, 41, 42, 43, 45, 46, 48};
    if (level >= 20) return 28 + level;
    const int i = int(std::max(0.f, level));
    return low[size_t(i)] + (level - float(i)) * (low[size_t(i) + 1] - low[size_t(i)]);
}
inline float speedOf(float q) {  // octaves per second of an envelope, q from 0 to 63
    q = std::clamp(q, 0.f, 63.f);
    const float whole = std::floor(q / 4);
    return (4 + (q - 4 * whole)) * std::exp2(2 + whole) * 44100.f / 16777216.f;
}
inline float scaled(float key, float from, float left, float right, int leftCurve, int rightCurve) {
    const float away = key - from, groups = std::floor((std::abs(away) + 1) / 3);
    const float depth = away < 0 ? left : right;
    const int curve = away < 0 ? leftCurve : rightCurve;
    if (depth <= 0 || away == 0) return 0;
    const float reach = curve == 0 || curve == 3 ? groups * depth * 329 / 4096
                                                 : depth * 329 / 32768 * (groups <= 9 ? groups : groups <= 24 ? 9 * std::exp2((groups - 9) / 3.94f) : std::min(250.f, 126 + 16 * (groups - 24)));
    return curve < 2 ? -reach : reach;
}

class FmSix final : public Instrument {
    struct Operator {
        const float *on, *wave, *coarse, *fine, *fixed, *hertz, *detune, *level, *velocity, *feedback, *tremolo, *pan, *follow, *from, *left, *right, *leftCurve, *rightCurve;
        std::array<const float*, 4> rate{}, goal{};
    };
    std::array<Operator, kOperators> ops{};
    const float& brightness = knob("brightness", "Brightness", -1, 1, 0, {.help = "Turns all modulating operators up or down together. Up: bright and biting, down: soft and round."});
    const float& touch = knob("touch", "Touch", 0, 1, 0.5f, {.help = "How much the sound follows the strength of a key. 50 % is what the operators say."});
    const float& slowAttack = knob("envAttack", "Attack", -1, 1, 0, {.help = "All envelopes at once: left faster, right slower."});
    const float& slowDecay = knob("envDecay", "Decay", -1, 1, 0, {.help = "How long a held note lives, all envelopes at once."});
    const float& slowRelease = knob("envRelease", "Release", -1, 1, 0, {.help = "How long a note rings after the key is up, all envelopes at once."});
    const float& vintage = knob("vintage", "Vintage", 0, 1, 0, {.help = "The coarse converter and the small faults of an old machine. 50 % is close to twelve bits."});
    const float& drive = knob("drive", "Drive", 0, 1, 0, {.help = "Warms the whole sound, then distorts it."});

    const float& mode = knob("voiceMode", "Mode", 0, 2, 0, {.help = "Mono plays one note. Legato also keeps the envelopes running while keys overlap.", .choices = {"Poly", "Mono", "Legato"}});
    const float& glide = knob("glide", "Glide", 0, 2, 0, {.step = 0.001f, .skew = 0.4f, .unit = "s", .help = "Time to slide from the last note to the next one."});
    const float& unison = knob("unison", "Unison", 1, 4, 1, {.step = 1, .help = "Copies of every note.", .smooth = false});
    const float& detune = knob("unisonDetune", "Detune", 0, 50, 12, {.step = 0.1f, .skew = 0.6f, .unit = "ct", .help = "How far the copies lie apart."});
    const float& spread = knob("unisonSpread", "Spread", 0, 1, 0.7f, {.help = "How wide the copies stand between the speakers."});

    const float& filter = knob("filterType", "Filter", 0, 4, 0, {.help = "A filter for every voice, after the operators.", .choices = {"Off", "Low 12", "Low 24", "Band", "High"}});
    const float& cutoff = knob("cutoff", "Cutoff", 30, 18000, 8000, {.step = 1, .skew = 0.25f, .unit = "Hz", .help = "Where the filter begins. It follows the keyboard halfway."});
    const float& resonance = knob("resonance", "Resonance", 0, 1, 0.1f, {.help = "Stresses the edge of the filter."});
    const float& sweep = knob("filterEnv", "Filter Sweep", -4, 6, 0, {.step = 0.01f, .label = "Sweep", .unit = "oct", .help = "How far every note opens the filter at its start."});
    const float& sweepTime = knob("filterDecay", "Sweep Time", 0.01f, 6, 0.4f, {.skew = 0.35f, .label = "Time", .unit = "s", .help = "How quickly the filter closes again."});
    const float& filterTouch = knob("filterTouch", "Filter Touch", 0, 1, 0.3f, {.label = "Touch", .help = "How much a hard key opens the filter."});

    const float& chorus = knob("chorus", "Chorus", 0, 1, 0, {.help = "Slow, wide copies, as on the racks of the eighties."});
    const float& echo = knob("echo", "Echo", 0, 1, 0, {.help = "Repeats from side to side."});
    const float& echoTime = knob("echoTime", "Echo Time", 0, 6, 3, {.label = "Time", .help = "Distance of the repeats in the tempo of the song.", .choices = {"1/16", "1/8T", "1/8", "1/8D", "1/4", "1/4D", "1/2"}});
    const float& echoMore = knob("echoFeedback", "Echo Feedback", 0, 0.9f, 0.35f, {.label = "Repeats", .help = "How many repeats follow."});
    const float& space = knob("space", "Space", 0, 1, 0, {.label = "Reverb", .help = "A hall around the sound."});
    const float& size_ = knob("spaceSize", "Hall Size", 0, 1, 0.5f, {.label = "Size", .help = "From a small room to a cathedral."});

    const float& shape = knob("lfoShape", "LFO Shape", 0, 5, 0, {.label = "Shape", .help = "The form of the slow movement.", .choices = {"Triangle", "Saw Down", "Saw Up", "Square", "Sine", "Random"}});
    const float& speed = knob("lfoRate", "LFO Rate", 0.05f, 50, 5.5f, {.skew = 0.35f, .label = "Rate", .unit = "Hz", .help = "Speed of vibrato and tremolo."});
    const float& delay = knob("lfoDelay", "LFO Delay", 0, 5, 0, {.skew = 0.45f, .label = "Delay", .unit = "s", .help = "A note begins still and starts to swing after this time."});
    const float& restart = knob("lfoSync", "LFO Restart", 0, 1, 0, {.label = "Restart", .help = "On: the movement begins again with every note.", .choices = {"Off", "On"}});
    const float& vibrato = knob("vibrato", "Vibrato", 0, 1, 0, {.step = 0.001f, .skew = 0.5f, .help = "How far the pitch swings. 100 % is an octave."});
    const float& wheelVibrato = knob("wheelVibrato", "Wheel Vibrato", 0, 1, 0.05f, {.step = 0.001f, .skew = 0.5f, .label = "Wheel", .help = "Vibrato that the modulation wheel adds."});
    const float& tremolo = knob("tremolo", "Tremolo", 0, 1, 0, {.help = "How far the operators swing that have Tremolo turned up. On a modulator it is a wah, on a carrier a tremolo."});

    const float& algorithm = knob("algorithm", "Algorithm", 0, kAlgorithms - 1, 4, {.step = 1, .help = "Who moves whom. Operators in the bottom row are heard, those above shape them.", .text = [](float v) { return juce::String(juce::roundToInt(v) + 1); }, .smooth = false});
    const float& loop = knob("feedback", "Feedback", 0, 7, 0, {.step = 0.01f, .help = "The operator with the loop feeds itself: from a round tone to a saw and on to noise.", .text = [](float v) { return juce::String(v, 1); }});
    const float& second = knob("morphTo", "Morph To", 0, kAlgorithms - 1, 31, {.step = 1, .help = "A second algorithm. Morph moves from the first one to this one.", .text = [](float v) { return juce::String(juce::roundToInt(v) + 1); }, .smooth = false});
    const float& morph = knob("morph", "Morph", 0, 1, 0, {.help = "Blends the wiring of two algorithms. Give it to the wheel, the touch or a curve."});
    std::array<const float*, 4> pitchRate{}, pitchGoal{};
    const float& transpose = knob("transpose", "Transpose", -24, 24, 0, {.step = 1, .unit = "st", .help = "Moves the whole keyboard.", .smooth = false});
    const float& tune = knob("tune", "Tune", -100, 100, 0, {.step = 0.1f, .unit = "ct", .help = "Fine tuning."});
    const float& free = knob("oscSync", "Phase", 0, 1, 0, {.help = "Same: every note begins alike and hits clearly. Free: every note begins differently.", .choices = {"Same", "Free"}});

    struct Stage {
        float level = 0, gain = 0, slope = 0, wait = 0;
        int stage = 0;
        bool resting = false;
    };
    struct Voice : VoiceBase {
        float velocity = 0, pitch = 60, goal = 60, age = 0, opened = 0, bends = 0, pitchLevel = 0, stray = 0, amount = 1;
        int pitchStage = 0, copies = 1;
        std::array<Stage, kOperators> env{};
        std::array<std::array<uint32_t, 4>, kOperators> phase{}, step{};
        std::array<std::array<float, 4>, kOperators> last1{}, last2{}, noiseFrom{}, noiseTo{};
        std::array<std::array<int, 4>, kOperators> noiseAt{};
        std::array<float, 4> cents{}, side{};
        std::array<std::array<float, 4>, 2> low{};  // of the filter: both channels, two halves with two values each
        float g = 0, k = 1, g2 = 0;
        Random random;
    };
    std::array<Voice, 20> voices{};
    std::array<int, 24> held{};
    int holding = 0;
    float lastPitch = 60;

    // What all voices share between two control updates
    int factor = 2;
    float fast = 96000;
    std::array<std::array<float, kOperators>, kOperators> wires{};
    std::array<float, kOperators> heard{}, own{}, ratios{}, fixedHz{};
    struct Back { int to = 0, from = 0; float amount = 0; };
    std::array<Back, 2> backs{};
    double lfo = 0;
    float swing = 0, chance = 0, pushed = 1;
    Random dice;

    // Behind the voices
    std::vector<float> taps;
    std::array<std::array<float, 128>, 2> before{};
    int head = 0;
    std::vector<float> wideLeft, wideRight, echoLeft, echoRight;
    int64_t at = 0;
    double chorusPhase = 0;
    float echoLength = 0, dullLeft = 0, dullRight = 0, blockLeft = 0, blockRight = 0, edgeLeft = 0, edgeRight = 0;
    std::unique_ptr<ReverbNode> hall;
    std::array<float, 2 * kTick> hallIn{}, hallOut{};
    int hallAt = 0, quiet = 0;
    bool ringing = false;
public:
    std::array<std::atomic<float>, kOperators> glow{};  // how loud each operator is, for the window
private:

    void prepare() override {
        factor = rate < 60000 ? 2 : 1;
        fast = rate * float(factor);
        taps = Oversampler(2).taps;
        const auto size = size_t(juce::nextPowerOfTwo(int(0.04f * rate)));
        wideLeft.assign(size, 0), wideRight.assign(size, 0);
        const auto longest = size_t(juce::nextPowerOfTwo(int(2.1f * rate)));
        echoLeft.assign(longest, 0), echoRight.assign(longest, 0);
        hall = std::make_unique<ReverbNode>(double(rate), 2);
        echoLength = 0;
    }
    void silence() override {
        voices = {};
        holding = 0, lastPitch = 60;
        before = {}, head = 0;
        for (auto* line : {&wideLeft, &wideRight, &echoLeft, &echoRight}) std::fill(line->begin(), line->end(), 0.f);
        at = 0, chorusPhase = 0, lfo = 0, dice = {}, chance = 0;
        dullLeft = dullRight = blockLeft = blockRight = edgeLeft = edgeRight = 0, echoLength = 0;
        if (hall) emptyHall(), hall->at = 0, hall->wait = hall->wait_goal;
        hallIn = {}, hallOut = {}, hallAt = 0, quiet = 0, ringing = false;
    }
    void emptyHall() {  // on the audio thread, so nothing may be allocated
        auto& h = *hall;
        std::fill(h.lines.begin(), h.lines.end(), 0.f);
        for (auto& side : h.diffuser) for (auto& line : side) std::fill(line.begin(), line.end(), 0.f);
        for (auto& side : h.place) for (auto& x : side) x = 0;
        std::fill(h.input.data.begin(), h.input.data.end(), 0.f), h.input.head = 0;
        h.low_a = h.low_b = h.high_a = h.high_b = {};
        for (int k = 0; k < ReverbNode::kLines; ++k) h.store[k] = h.sway[k] = 0, h.length[k] = h.goal[k], h.phase[k] = k * 0.618;
    }
    int active() const override { int n = 0; for (auto& v : voices) n += v.key >= 0; return n; }

    // ------------------------------------------------------------------ notes
    void begin(Voice& v, int key, float velocity) {  // the envelopes start from where they are
        v.key = key, v.off = false, v.velocity = velocity, v.goal = float(key), v.age = 0, v.opened = 1;
        v.pitchStage = 0, v.pitchLevel = *pitchGoal[3];
        for (auto& e : v.env) e.stage = 0, e.wait = -1, e.resting = false;
        if (restart > 0.5f) lfo = 0;
    }
    void release(Voice& v) {
        if (v.off) return;
        v.off = true, v.pitchStage = 3;
        for (auto& e : v.env) e.stage = 3, e.wait = -1, e.resting = false;
    }
    void note(int key, float velocity) override {
        if (velocity == 0) {
            for (int i = 0; i < holding; ++i) if (held[size_t(i)] == key) { std::copy(held.begin() + i + 1, held.begin() + holding, held.begin() + i), --holding; break; }
            for (auto& v : voices) if (v.key == key && !v.off) {
                if (mode > 0 && holding > 0) v.key = held[size_t(holding - 1)], v.goal = lastPitch = float(v.key);
                else release(v);
            }
            return;
        }
        if (holding == int(held.size())) std::copy(held.begin() + 1, held.end(), held.begin()), --holding;
        held[size_t(holding++)] = key;
        if (mode > 0) {
            Voice* playing = nullptr;
            for (auto& v : voices) if (v.key >= 0 && (!playing || v.order > playing->order)) playing = &v;
            for (auto& v : voices) if (v.key >= 0 && &v != playing) release(v);
            if (playing) {
                if (mode > 1 && !playing->off) playing->key = key, playing->goal = float(key);
                else begin(*playing, key, velocity);
                if (glide < 0.001f) playing->pitch = float(key);
                lastPitch = float(key);
                return;
            }
        } else for (auto& v : voices) if (v.key == key && !v.off) release(v);
        auto& v = take(voices);
        v.random.seed = 7919u + 6661u * v.order;
        begin(v, key, velocity);
        for (size_t i = 0; i < kOperators; ++i) v.env[i].level = stepsOf(*ops[i].goal[3]) / 8;
        v.pitch = glide > 0.001f ? lastPitch : float(key);
        lastPitch = float(key);
        v.copies = int(unison);
        v.amount = 1 / std::sqrt(float(v.copies));
        v.stray = v.random.bipolar();
        for (int k = 0; k < 4; ++k) {
            v.side[size_t(k)] = v.copies > 1 ? 2 * float(k) / float(v.copies - 1) - 1 : 0;
            const float start = free > 0.5f || (v.copies > 1 && k > 0) ? 8 * v.random.unit() : 0;  // in turns of the played note
            for (size_t i = 0; i < kOperators; ++i) {
                const double turns = double(start) * double(ratioOf(ops[i]));
                v.phase[i][size_t(k)] = uint32_t((turns - std::floor(turns)) * 4294967295.);
                v.noiseFrom[i][size_t(k)] = v.random.bipolar(), v.noiseTo[i][size_t(k)] = v.random.bipolar();
            }
        }
    }
    static float ratioOf(const Operator& o) { return (*o.coarse < 0.5f ? 0.5f : *o.coarse) * (1 + *o.fine); }

    // ------------------------------------------------------------------ sixteen samples ahead
    void control() override {
        const Algorithm &a = kTable[size_t(algorithm)], &b = kTable[size_t(second)];
        for (size_t i = 0; i < kOperators; ++i) {
            const auto& o = ops[i];
            for (size_t j = 0; j < kOperators; ++j) wires[i][j] = 2.08f * ((a.moves[i] >> j & 1) * (1 - morph) + (b.moves[i] >> j & 1) * morph);
            heard[i] = (a.heard >> i & 1) * (1 - morph) / float(a.count()) + (b.heard >> i & 1) * morph / float(b.count());
            own[i] = 0.5f * 0.45f * *o.feedback * *o.feedback;
            ratios[i] = ratioOf(o) * std::exp2(*o.detune / 1200);
            fixedHz[i] = *o.fixed > 0.5f ? *o.hertz * std::exp2(*o.detune / 1200) : 0;
        }
        const float amount = loop <= 0 ? 0 : loop < 1 ? loop / 64 : std::exp2(loop - 7);
        backs = {Back{a.loopTo, a.loopFrom, 0.5f * amount * (1 - morph)}, Back{b.loopTo, b.loopFrom, 0.5f * amount * morph}};
        const float time = float(kTick) / rate;
        const double old = lfo;
        lfo += double(speed) * double(time);
        lfo -= std::floor(lfo);
        if (lfo < old) chance = dice.bipolar();
        const float p = float(lfo);
        switch (int(shape)) {
            case 0: swing = p < 0.25f ? 4 * p : p < 0.75f ? 2 - 4 * p : 4 * p - 4; break;
            case 1: swing = 1 - 2 * p; break;
            case 2: swing = 2 * p - 1; break;
            case 3: swing = p < 0.5f ? 1.f : -1.f; break;
            case 4: swing = std::sin(tau * p); break;
            default: swing = chance;
        }
        pushed = gainOf(36 * drive);
        std::array<float, kOperators> lit{};
        for (auto& v : voices) if (v.key >= 0) advance(v, time, lit);
        for (size_t i = 0; i < kOperators; ++i) glow[i].store(std::max(lit[i], 0.9f * glow[i].load(std::memory_order_relaxed)), std::memory_order_relaxed);
        if (hall) {
            const double parameters[]{0.5 + 7.5 * size_ * size_, 8 + 22. * size_, 0.25 + 0.7 * size_, 0.45, 180, 9000, 0.5, 1};
            hall->update(parameters, {0, false});
        }
    }
    void advance(Voice& v, float time, std::array<float, kOperators>& lit) {
        v.age += time;
        v.pitch = glide > 0.001f ? v.goal + (v.pitch - v.goal) * std::exp(-4 * time / glide) : v.goal;
        {   // the envelope of the pitch
            const float goal = *pitchGoal[size_t(v.pitchStage)], r = *pitchRate[size_t(v.pitchStage)];
            const float reach = time * (r < 50 ? 1 + 0.78f * r : 40 * std::exp((r - 50) * 0.0378f)) / 21.3f;
            const float now = octavesOf(v.pitchLevel), to = octavesOf(goal);
            v.bends = now + std::clamp(to - now, -reach, reach);
            v.pitchLevel = levelOf(v.bends);
            if (std::abs(to - v.bends) < 1.e-4f && v.pitchStage < 2) ++v.pitchStage;
        }
        const float fade = delay > 0.001f ? std::clamp((v.age - 0.5f * delay) / (0.5f * delay), 0.f, 1.f) : 1.f;
        const float deep = fade * (vibrato + wheel_() * wheelVibrato);
        const float semis = v.pitch + transpose + tune / 100 + 12 * (v.bends + deep * swing) + vintage * 0.05f * v.stray;
        const float hz = 440 * std::exp2((semis - 69) / 12) * bend;
        std::array<float, 4> copy;
        for (size_t k = 0; k < 4; ++k) copy[k] = v.copies > 1 ? std::exp2(detune * v.side[k] / 1200) : 1.f;
        const float key = float(v.key) + transpose, follow = std::clamp(key / 3 - 7, 0.f, 31.f);
        bool sounds = false;
        for (size_t i = 0; i < kOperators; ++i) {
            const auto& o = ops[i];
            for (size_t k = 0; k < 4; ++k) {
                const double turn = double(std::min(0.49f * fast, fixedHz[i] > 0 ? fixedHz[i] * copy[k] : hz * ratios[i] * copy[k])) / double(fast);
                v.step[i][k] = uint32_t(turn * 4294967296.);
            }
            auto& e = v.env[i];
            // How loud the operator can get: dial, place on the keyboard, touch, brightness.
            float steps = *o.on > 0.5f ? stepsOf(*o.level) : -200;
            steps = std::min(127.f, steps + scaled(key, *o.from, *o.left, *o.right, int(*o.leftCurve), int(*o.rightCurve)));
            const float soft = 1 - v.velocity;
            steps += 2 * touch * *o.velocity * (15 - 130 * std::pow(soft, 1.43f) - 110 * std::pow(soft, 12.f)) / 16;
            if (heard[i] < 1.e-4f) steps = std::min(132.f, steps + 30 * brightness);
            const float reach = steps / 8 - 16.625f;
            const int s = e.stage;
            const float slower = s == 0 ? slowAttack : s == 3 ? slowRelease : slowDecay;
            const float pace = speedOf(*o.rate[size_t(s)] * 0.640625f + std::floor(*o.follow * follow / 8)) * std::exp2(-3 * slower) * time;
            float now = e.level + reach;
            const float goal = stepsOf(*o.goal[size_t(s)]) / 8 + reach;
            if (e.wait < 0) e.wait = s < 3 && std::abs(goal - now) < 0.01f ? 1.68f : 0;  // a stage without a way to go is a pause
            if (e.wait > 0) e.wait = std::max(0.f, e.wait - pace);
            else if (!e.resting) {
                if (goal > now) now = std::min(goal, kCeiling - (kCeiling - std::max(now, std::min(goal, kJump))) * std::exp(-pace));
                else now = std::max(goal, now - pace);
                if (std::abs(goal - now) < 1.e-4f) { if (s < 2) ++e.stage, e.wait = -1; else e.resting = true; }
            }
            if (s == 3 && e.resting) now -= std::max(pace, 2 * time);  // a released note always ends
            e.level = std::max(0.f, now - reach);
            if (s == 3 && e.resting) e.level = std::max(-8.f, now - reach);
            float loud = now > kSilent ? std::exp2(std::min(now, kFull + 0.6f) - kFull) : 0.f;
            if (*o.tremolo > 0 && tremolo > 0) loud *= std::exp2(-5 * *o.tremolo * tremolo * fade * (0.5f - 0.5f * swing));
            e.slope = (loud - e.gain) / float(kTick * factor);
            lit[i] = std::max(lit[i], loud);
            if (heard[i] > 1.e-4f) sounds |= now > kSilent || e.gain > 1.e-5f || (!e.resting && s < 3);
        }
        if (!sounds) { v.key = -1; return; }
        v.opened *= std::exp(-time / (0.35f * sweepTime));
        const float from = cutoff * std::exp2(sweep * v.opened + 0.5f * (key - 60) / 12 + 3 * filterTouch * (v.velocity - 0.8f));
        v.g = std::tan(std::numbers::pi_v<float> * std::clamp(from, 20.f, 0.45f * fast) / fast);
        v.k = 1.9f * std::pow(0.03f, resonance);
    }
    static float octavesOf(float level) {  // of the pitch envelope: 50 is the played note, 0 and 99 are four octaves away
        const float d = level - 50, a = std::abs(d);
        return std::copysign((a < 35 ? a : 35 + (a - 35) * 6.6f) / 32, d);
    }
    static float levelOf(float octaves) { const float a = 32 * std::abs(octaves); return 50 + std::copysign(a < 35 ? a : 35 + (a - 35) / 6.6f, octaves); }
    float wheel_() const { return Instrument::wheel; }

    // ------------------------------------------------------------------ sound
    Four shaped(int kind, Four x, Voice& v, size_t i) {
        switch (kind) {
            case 1: return most(sineOf(x), Four(0.f)) * Four(1.4f) - Four(0.4456f);
            case 2: return size(sineOf(x)) * Four(1.6f) - Four(1.0186f);
            case 3: { const Four s = sineOf(x); return s * size(s); }
            case 4: { const Four s = sineOf(wrapped(x + x)); return s * most(signedLike(Four(1.f), x), Four(0.f)); }
            case 5: return signedLike(Four(1.f) - size(size(x) * Four(4.f) - Four(1.f)), x);
            case 6: return sineOf(wrapped(x + sineOf(x) * Four(0.21f)));
            case 7: { const Four s = sineOf(x) * Four(4.f); return s * Four(1.03f) / root(Four(1.f) + s * s); }
            case 8: {  // a new random value sixteen times in every turn
                std::array<float, 4> turns, y;
                x.store(turns.data());
                for (size_t k = 0; k < 4; ++k) {
                    const float place = (turns[k] + 0.5f) * 16;
                    const int cell = std::min(15, int(place));
                    if (cell != v.noiseAt[i][k]) v.noiseAt[i][k] = cell, v.noiseFrom[i][k] = v.noiseTo[i][k], v.noiseTo[i][k] = v.random.bipolar();
                    y[k] = v.noiseFrom[i][k] + (place - float(cell)) * (v.noiseTo[i][k] - v.noiseFrom[i][k]);
                }
                return Four::load(y.data());
            }
            default: return sineOf(x);
        }
    }
    void play(Voice& v, float* bus, int frames) {
        struct Running { Four last1, last2, left, right, gain, slope; Phases phase, step; int kind; bool on; std::array<int, kOperators> from; int sources; };
        std::array<Running, kOperators> r;
        std::array<float, 4> l, rr;
        for (size_t i = 0; i < kOperators; ++i) {
            auto& x = r[i];
            auto& e = v.env[i];
            x.on = e.gain > 1.e-6f || e.slope > 0;
            if (!x.on) { e.gain = 0; x.last1 = x.last2 = Four(0.f); continue; }
            x.last1 = Four::load(v.last1[i].data()), x.last2 = Four::load(v.last2[i].data());
            x.phase = Phases::load(v.phase[i].data()), x.step = Phases::load(v.step[i].data());
            x.gain = Four(e.gain), x.slope = Four(e.slope), x.kind = int(*ops[i].wave);
            const float pan = *ops[i].pan;
            for (int k = 0; k < 4; ++k) {
                const float side = std::clamp(pan + spread * v.side[size_t(k)], -1.f, 1.f), on = k < v.copies ? heard[i] * v.amount : 0;
                l[size_t(k)] = on * std::min(1.f, 1 - 0.85f * side), rr[size_t(k)] = on * std::min(1.f, 1 + 0.85f * side);
            }
            x.left = Four::load(l.data()), x.right = Four::load(rr.data());
            x.sources = 0;
            for (int j = kOperators - 1; j > int(i); --j) if (wires[i][size_t(j)] > 1.e-5f) x.from[size_t(x.sources++)] = j;
        }
        // The converter of an old machine has few steps, but fine ones for soft sounds.
        const float rough = vintage > 0.005f ? std::exp2(4 + 12 * (1 - vintage)) : 0;
        const int kind = int(filter);
        const float g = v.g, k = v.k, a1 = 1 / (1 + g * (g + k)), a2 = g * a1, a3 = g * a2;
        const float k2 = 1.3f, b1 = 1 / (1 + g * (g + k2)), b2 = g * b1, b3 = g * b2;
        std::array<Four, kOperators> out;
        float y[2]{};
        for (int s = 0; s < frames; ++s) {
            Four left, right;
            for (int i = kOperators - 1; i >= 0; --i) {
                auto& x = r[size_t(i)];
                if (!x.on) { out[size_t(i)] = Four(0.f); continue; }
                Four moved = (x.last1 + x.last2) * Four(own[size_t(i)]);
                for (const auto& b : backs) if (b.to == i && b.amount > 0) moved = moved + (r[size_t(b.from)].last1 + r[size_t(b.from)].last2) * Four(b.amount);
                for (int j = 0; j < x.sources; ++j) { const auto from = size_t(x.from[size_t(j)]); moved = moved + out[from] * Four(wires[size_t(i)][from]); }
                const Four value = shaped(x.kind, wrapped(x.phase.turns() + moved), v, size_t(i)) * x.gain;
                out[size_t(i)] = value;
                x.last2 = x.last1, x.last1 = value;
                x.gain = x.gain + x.slope;
                x.phase.add(x.step);
                left = left + value * x.left, right = right + value * x.right;
            }
            y[0] = total(left), y[1] = total(right);
            if (rough > 0) for (auto& x : y) if (std::abs(x) > 1.e-6f) {
                const float grid = rough * std::exp2(-std::ceil(std::max(-7.f, std::log2(std::abs(x)))));
                x = std::round(x * grid) / grid;
            }
            if (kind) for (size_t c = 0; c < 2; ++c) {
                auto& z = v.low[c];
                const auto pass = [&](float in, float& s1, float& s2, float c1, float c2, float c3, float& band) {
                    const float h = in - s2;
                    band = c1 * s1 + c2 * h;
                    const float low_ = s2 + c2 * s1 + c3 * h;
                    s1 = 2 * band - s1, s2 = 2 * low_ - s2;
                    return low_;
                };
                float band = 0;
                const float low_ = pass(y[c], z[0], z[1], a1, a2, a3, band);
                if (kind == 1) y[c] = low_;
                else if (kind == 2) y[c] = pass(low_, z[2], z[3], b1, b2, b3, band);
                else if (kind == 3) y[c] = k * band * 1.4f;
                else y[c] = y[c] - k * band - low_;
            }
            bus[2 * s] += y[0], bus[2 * s + 1] += y[1];
        }
        v.last = {y[0], y[1]};
        for (size_t i = 0; i < kOperators; ++i) {
            auto& x = r[i];
            x.last1.store(v.last1[i].data()), x.last2.store(v.last2[i].data());
            if (x.on) x.phase.store(v.phase[i].data()), v.env[i].gain = std::max(0.f, v.env[i].gain + float(frames) * v.env[i].slope);
        }
    }

    void render(float* l, float* r, int n) override {
        std::array<float, 4 * kTick> bus{};
        bool any = false;
        for (auto& v : voices) if (v.key >= 0) play(v, bus.data(), n * factor), any = true;
        const auto wideMask = int64_t(wideLeft.size()) - 1, echoMask = int64_t(echoLeft.size()) - 1;
        static constexpr std::array<double, 7> beats{0.25, 1. / 3, 0.5, 0.75, 1, 1.5, 2};
        const double bpm = transport.bpm > 0 ? transport.bpm : 120;
        const float wanted = float(std::min(2., beats[size_t(echoTime)] * 60 / bpm)) * rate;
        if (echoLength == 0) echoLength = wanted;
        const float makeup = 1.15f * std::pow(pushed, -0.62f), dark = 1 - std::exp(-tau * 4200 / rate), dc = 1 - std::exp(-tau * 6 / rate);
        quiet = any || echo > 0.001f ? 0 : std::min(quiet + n, 1 << 29);
        const bool room = space > 0.0005f;
        const auto read = [](const std::vector<float>& line, int64_t now, float late, int64_t mask) {
            const auto whole = int64_t(late);
            const float t = late - float(whole), a = line[size_t((now - whole) & mask)], b = line[size_t((now - whole - 1) & mask)];
            return a + t * (b - a);
        };
        const int length = int(taps.size());
        for (int i = 0; i < n; ++i, ++at) {
            float y[2];
            for (size_t c = 0; c < 2; ++c) {
                const auto bent = [&](float x) { x *= 0.8f; if (pushed > 1.001f) { const float z = x * pushed * 1.4f; x = makeup / 1.15f * z / std::sqrt(1 + z * z) / 1.4f * (1 + 0.5f * drive); } return x; };
                if (factor == 1) { y[c] = bent(bus[size_t(2 * i) + c]); continue; }
                for (int s = 0; s < 2; ++s) {
                    const auto slot = size_t((head + s) & 63);
                    before[c][slot] = before[c][slot + 64] = bent(bus[size_t(4 * i + 2 * s) + c]);
                }
                y[c] = dot(taps.data(), &before[c][size_t(((head + 1) & 63) + 64 - length + 1)], length);
            }
            if (factor == 2) head = (head + 2) & 63;
            const auto rest = stolen.next();
            y[0] += 0.8f * rest.left, y[1] += 0.8f * rest.right;
            blockLeft += dc * (y[0] - blockLeft), blockRight += dc * (y[1] - blockRight);
            y[0] -= blockLeft, y[1] -= blockRight;
            if (vintage > 0.005f) {  // and its gentle output filter
                const float soft = 1 - std::exp(-tau * (16000 - 9000 * vintage) / rate);
                edgeLeft += soft * (y[0] - edgeLeft), edgeRight += soft * (y[1] - edgeRight);
                y[0] = edgeLeft, y[1] = edgeRight;
            }
            wideLeft[size_t(at & wideMask)] = y[0], wideRight[size_t(at & wideMask)] = y[1];
            if (chorus > 0.001f) {
                const float p = float(chorusPhase), base = 0.0085f * rate, far = 0.0026f * rate, much = 0.62f * chorus;
                const auto wave = [&](float turn) { const float x = p + turn, t = x - std::floor(x); return 1 - 4 * std::abs(t - 0.5f); };
                const float a = read(wideLeft, at, base + far * wave(0), wideMask), b = read(wideRight, at, base + far * wave(0.5f), wideMask),
                            c = read(wideLeft, at, 1.37f * base + 0.7f * far * wave(0.27f), wideMask), d = read(wideRight, at, 1.37f * base + 0.7f * far * wave(0.77f), wideMask);
                y[0] = (1 - 0.3f * chorus) * y[0] + much * (a + 0.5f * d), y[1] = (1 - 0.3f * chorus) * y[1] + much * (b + 0.5f * c);
            }
            chorusPhase += 0.55 / double(rate);
            echoLength += 0.0004f * (wanted - echoLength);
            const float fromLeft = read(echoLeft, at, echoLength, echoMask), fromRight = read(echoRight, at, echoLength, echoMask);
            dullLeft += dark * (fromLeft - dullLeft), dullRight += dark * (fromRight - dullRight);
            echoLeft[size_t(at & echoMask)] = 0.5f * (y[0] + y[1]) + echoMore * dullRight, echoRight[size_t(at & echoMask)] = (0.5f + 0.5f * echoMore) * dullLeft;
            y[0] += echo * dullLeft, y[1] += echo * dullRight;
            // The hall works in whole pieces, whatever the host asks for.
            hallIn[size_t(2 * hallAt)] = y[0], hallIn[size_t(2 * hallAt) + 1] = y[1];
            const float wet = 0.75f * space;
            l[i] += y[0] * (1 - 0.25f * space) + wet * hallOut[size_t(2 * hallAt)];
            r[i] += y[1] * (1 - 0.25f * space) + wet * hallOut[size_t(2 * hallAt) + 1];
            if (++hallAt == kTick) {
                hallAt = 0;
                const bool on = room && float(quiet) < 14 * rate;
                if (on) hallOut = hallIn, hall->run(hallOut.data(), kTick, nullptr);
                else {
                    hallOut = {};
                    if (ringing) emptyHall();
                }
                ringing = on;
            }
        }
        chorusPhase -= std::floor(chorusPhase);
    }

    Design design() const override;
    void displays(Editor&) override;
    std::vector<Preset> presets() const override { return factoryPresets(); }
    juce::String bankPattern() const override { return "*.syx"; }
    std::vector<std::pair<juce::String, Values>> readBank(const juce::MemoryBlock& data) const override { return readVoices(data); }
public:
    FmSix() : Instrument(JucePlugin_Name) {
        for (int n = 0; n < kOperators; ++n) {
            auto& o = ops[size_t(n)];
            const auto id = "op" + juce::String(n + 1), name = "Operator " + juce::String(n + 1) + " ";
            const auto add = [&](const char* what, const char* label, float low, float high, float start, Look look) -> const float* {
                look.label = label;
                return &knob(id + what, name + label, low, high, start, std::move(look));
            };
            o.on = add("On", "On", 0, 1, 1, {.help = "Turns the operator off to hear what it does.", .choices = kOffOn});
            o.wave = add("Wave", "Wave", 0, float(kWaves.size() - 1), 0, {.help = "Sine is the classic. The others bring their own overtones, Noise brings breath and dirt.", .choices = kWaves});
            o.coarse = add("Coarse", "Ratio", 0, 31, 1, {.step = 1, .help = "Pitch as a multiple of the played note. Whole numbers are in tune, 0 stands for one half.", .text = [](float v) { return v < 0.5f ? juce::String("0.5") : juce::String(juce::roundToInt(v)); }, .smooth = false});
            o.fine = add("Fine", "Fine", 0, 0.99f, 0, {.help = "Raises the ratio by up to 99 %. Odd values sound like bells and metal."});
            o.fixed = add("Fixed", "Fixed", 0, 1, 0, {.help = "On: the operator ignores the keys and stays at Hertz.", .choices = kOffOn});
            o.hertz = add("Hertz", "Hertz", 0.5f, 10000, 440, {.step = 0.01f, .skew = 0.25f, .unit = "Hz", .help = "Pitch while Fixed is on. Very low values make a slow movement."});
            o.detune = add("Detune", "Detune", -50, 50, 0, {.step = 0.1f, .unit = "ct", .help = "A few cents make the sound float."});
            o.level = add("Level", "Level", 0, 99, n ? 0.f : 99.f, {.step = 0.1f, .help = "Bottom row: how loud it is. Above: how strongly it shapes the operator below.", .text = [](float v) { return juce::String(juce::roundToInt(v)); }});
            o.velocity = add("Velocity", "Touch", 0, 7, 0, {.step = 0.1f, .help = "How much a hard key turns the operator up.", .text = [](float v) { return juce::String(v, 1); }});
            o.feedback = add("Feedback", "Self", 0, 1, 0, {.help = "The operator moves itself: towards a saw, then noise. Every operator has its own."});
            o.tremolo = add("Tremolo", "Tremolo", 0, 1, 0, {.help = "How much the tremolo of the LFO moves this operator."});
            o.pan = add("Pan", "Pan", -1, 1, 0, {.help = "Place between the speakers, for operators in the bottom row."});
            o.follow = add("RateKey", "Key Rate", 0, 7, 0, {.step = 0.1f, .help = "High notes run through the envelope faster, as on a real string.", .text = [](float v) { return juce::String(v, 1); }});
            o.from = add("BreakKey", "Break", 21, 120, 60, {.step = 1, .help = "The key from which Left and Right count.", .text = [](float v) { return noteName(v); }, .smooth = false});
            o.left = add("LeftDepth", "Left", 0, 99, 0, {.step = 0.1f, .help = "Changes the level below the break key.", .text = [](float v) { return juce::String(juce::roundToInt(v)); }});
            o.leftCurve = add("LeftCurve", "L Curve", 0, 3, 0, {.help = "Minus: quieter with the distance. Plus: louder.", .choices = kCurves});
            o.right = add("RightDepth", "Right", 0, 99, 0, {.step = 0.1f, .help = "Changes the level above the break key.", .text = [](float v) { return juce::String(juce::roundToInt(v)); }});
            o.rightCurve = add("RightCurve", "R Curve", 0, 3, 0, {.help = "Minus: quieter with the distance. Plus: louder.", .choices = kCurves});
            envelopeKnobs(id, name, o.rate, o.goal, {99, 99, 99, 90}, {99, 99, 99, 0});
        }
        envelopeKnobs("pitch", "Pitch ", pitchRate, pitchGoal, {99, 99, 99, 99}, {50, 50, 50, 50});
        addMotion();
        const auto first = presets().front();
        for (const auto& [id, value] : first.values) if (auto* p = find(id)) p->AudioParameterFloat::operator=(float(value));
        namePreset(juce::String(first.name).fromLastOccurrenceOf("/", false, false));
    }
    double getTailLengthSeconds() const override { return 6; }
private:
    void envelopeKnobs(const juce::String& id, const juce::String& name, std::array<const float*, 4>& rates, std::array<const float*, 4>& goals, std::array<float, 4> r, std::array<float, 4> l) {
        for (int k = 0; k < 4; ++k) {
            const auto number = juce::String(k + 1);
            const auto whole = [](float v) { return juce::String(juce::roundToInt(v)); };
            rates[size_t(k)] = &knob(id + "Rate" + number, name + "Rate " + number, 0, 99, r[size_t(k)], {.step = 0.1f, .help = "Speed on the way to this point of the envelope. 99 is at once.", .text = whole});
            goals[size_t(k)] = &knob(id + "Goal" + number, name + "Level " + number, 0, 99, l[size_t(k)], {.step = 0.1f, .help = "Height of this point of the envelope. The third one holds as long as the key is down.", .text = whole});
        }
    }
};
#include "fm-six-window.h"
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::FmSix(); }

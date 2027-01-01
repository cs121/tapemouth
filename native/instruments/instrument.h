#pragma once
#include <juce_audio_processors/juce_audio_processors.h>
#include <juce_audio_formats/juce_audio_formats.h>
#include <array>
#include <bitset>
#include <deque>
#include <limits>
#include <numbers>

namespace tapemouth {

constexpr float tau = 2 * std::numbers::pi_v<float>;
constexpr int kTick = 16;  // samples between two control updates, counted across host blocks
inline float ratio(float semitones) { return std::exp2(semitones / 12); }

struct Random {
    uint32_t seed = 19871;
    float unit() {
        seed = 1664525u * seed + 1013904223u;
        return float(seed >> 8) / 16777216.f;
    }
    float bipolar() { return 2 * unit() - 1; }
};

struct Stereo {
    float left = 0, right = 0;
    void add(Stereo x, float gain, float pan = 0) {
        left += x.left * gain * (1 - std::max(0.f, pan));
        right += x.right * gain * (1 + std::min(0.f, pan));
    }
};

// Continues from the last value of a sound that had to end at once, and fades within a few milliseconds.
struct Declick {
    Stereo rest;
    float fall = 0.99f;
    void add(Stereo x) { rest.left += x.left; rest.right += x.right; }
    Stereo next() {
        rest.left *= fall;
        rest.right *= fall;
        if (std::abs(rest.left) + std::abs(rest.right) < 1.e-5f) rest = {};
        return rest;
    }
};

struct Sample {
    juce::String name;
    int rate = 0;
    juce::AudioBuffer<float> data;
    int size() const { return data.getNumSamples(); }
    int bytes() const { return size() * data.getNumChannels() * 2; }
    // Cubic interpolation inside [first, last). A loop wraps at its ends, otherwise the outer samples repeat.
    Stereo read(double position, int first, int last, bool loop) const {
        const int frame = int(position);
        const float t = float(position - frame);
        int at[4];
        for (int i = 0; i < 4; ++i) {
            int k = frame + i - 1;
            if (k < first) k = loop ? k + last - first : first;
            else if (k >= last) k = loop ? k - last + first : last - 1;
            at[i] = std::clamp(k, first, last - 1);
        }
        const auto channel = [&](int c) {
            const float* p = data.getReadPointer(c);
            const float a = p[at[0]], b = p[at[1]], d = p[at[2]], e = p[at[3]];
            const float slope = 0.5f * (d - a), curve = a - 2.5f * b + 2 * d - 0.5f * e, cube = 0.5f * (e - a) + 1.5f * (b - d);
            return ((cube * t + curve) * t + slope) * t + b;
        };
        const float left = channel(0);
        return {left, data.getNumChannels() > 1 ? channel(1) : left};
    }
};
using SamplePtr = std::shared_ptr<const Sample>;

struct Bank {
    struct Prepared { virtual ~Prepared() = default; };
    std::array<SamplePtr, 128> slots;
    std::shared_ptr<Prepared> prepared;
    int bytes() const;
    bool same(const Bank& other) const;
};

// How a parameter reads in the editor and in the host.
struct Look {
    float step = 0.01f, skew = 1;
    const char* label = nullptr;  // short name inside its group
    const char* unit = "";        // Hz, s, ms, st, "" (0..1 reads as percent)
    const char* help = "";
    float legacy = std::numeric_limits<float>::quiet_NaN();  // value in projects saved before the parameter existed
    juce::StringArray choices = {};
    juce::String (*text)(float) = nullptr;
    bool smooth = true;
    bool automate = true;  // false: kept with the sound, but not offered to the host
    bool motion = false;   // belongs to the modulation, not to the sound itself
};

class Parameter final : public juce::AudioParameterFloat {
public:
    Parameter(const juce::String& id, const juce::String& name, float low, float high, float initial, Look l);
    const Look look;
    const juce::String label;
    const float initial;
    bool stepped() const { return look.step >= 1 || isChoice(); }
    bool isChoice() const { return !look.choices.isEmpty(); }
    bool isToggle() const { return isChoice() && look.choices.size() == 2 && look.choices[0] == "Off"; }
    juce::String text(float value) const;
    float parse(const juce::String&) const;
private:
    int getNumSteps() const override;
    bool isDiscrete() const override { return stepped(); }
    bool isBoolean() const override { return isToggle(); }
    juce::String getText(float normal, int) const override { return text(convertFrom0to1(normal)); }
    float getValueForText(const juce::String& s) const override { return convertTo0to1(parse(s)); }
};

struct Control {
    Parameter* parameter;
    float value;             // what the instrument plays
    float base = value;      // the setting itself, smoothed
    float offset = 0;        // sum of the modulation, in turns of the dial
    int code = 0;            // names it as a target
    bool movable() const { return !parameter->look.motion && !parameter->stepped() && (parameter->look.smooth || parameter->paramID == "level"); }
    static int codeOf(const juce::String& id) {  // short and stable, so that new parameters never shift old projects
        uint32_t hash = 2166136261u;
        for (auto c : id) hash = (hash ^ uint32_t(c)) * 16777619u;
        return std::max(1, int((hash >> 16) ^ (hash & 0xffff)));
    }
};

// Drawn curves and played values that move the dials. All of it is stored in parameters: presets, undo and projects know it.
struct Motion {
    enum Source { none, curve1, curve2, velocity, key, wheel, pressure, chance, count };
    enum Mode { loop, restart, once };
    static constexpr int curves = 2, points = 16, slots = 16;
    struct Curve {
        const float *length = nullptr, *rate = nullptr, *smooth = nullptr, *mode = nullptr;
        std::array<const float*, points> point{};
        double phase = 0;
        std::atomic<float> shown{0};
        static float at(double phase, float smooth, bool wrap, const std::array<float, points>& p) {
            const double x = std::clamp(phase, 0., 1.) * points;
            const int i = std::min(int(x), points - 1), next = i + 1 < points ? i + 1 : wrap ? 0 : i;
            const float t = float(x - i), from = 1 - smooth;
            if (t <= from) return p[size_t(i)];
            return p[size_t(i)] + (p[size_t(next)] - p[size_t(i)]) * (t - from) / std::max(1.e-4f, smooth);
        }
    };
    struct Slot {
        const float *source = nullptr, *target = nullptr, *amount = nullptr;
        int code = 0;
        Control* control = nullptr;
        std::atomic<float> shown{0};
    };
    std::array<Curve, curves> curve;
    std::array<Slot, slots> slot;
    std::array<float, count> now{}, aim{};
    Random random;
};

struct Transport {
    double bpm = 0, ppq = 0, bar = 4;  // quarter notes; bpm 0: the host does not tell
    bool playing = false;
};

struct Preset {
    const char* name;  // "Group/Name"
    std::vector<std::pair<juce::String, double>> values;  // everything else keeps its default
    const char* words = "";  // for a plug-in that is told more than numbers
};

// For presets: what moves which dial, and a drawn curve.
using Values = std::vector<std::pair<juce::String, double>>;
struct Route { Motion::Source source; const char* target; double amount; };
inline Values routed(Values values, std::initializer_list<Route> routes) {
    int n = 0;
    for (const auto& r : routes) {
        const auto id = "mod" + juce::String(++n);
        values.emplace_back(id + "Source", r.source);
        values.emplace_back(id + "Target", Control::codeOf(r.target));
        values.emplace_back(id + "Amount", r.amount);
    }
    return values;
}
inline Values drawn(Values values, int curve, std::initializer_list<double> points) {  // repeated up to 16
    for (int i = 0; i < Motion::points; ++i)
        values.emplace_back("curve" + juce::String(curve) + "Point" + juce::String(i + 1), points.begin()[size_t(i) % points.size()]);
    return values;
}

struct Group {
    const char* title;
    juce::Rectangle<int> area;
    uint32_t colour;
    std::vector<juce::String> ids;  // '#' stands for the chosen pad
    int columns = 0;
    int page = 0;  // 0: always there, otherwise only while the window shows this page
};
struct Design {
    int width, height;
    std::vector<Group> groups;
    juce::Rectangle<int> keyboard;
};

struct VoiceBase {
    int key = -1;
    bool off = false;
    unsigned order = 0;
    Stereo last;
};

// What the host connects. An effect gets its input in place, `key` adds a side chain.
struct Role { bool effect = false, key = false, midi = true; float mix = 1; };  // mix: where an effect starts

class Instrument : public juce::AudioProcessor {
public:
    explicit Instrument(juce::String name, int groups = 0, int variants = 0, int padOutputs = 0, Role role = {});
    const juce::String getName() const override { return title; }
    bool acceptsMidi() const override { return role.midi; }
    bool producesMidi() const override { return false; }
    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram(int) override {}
    const juce::String getProgramName(int) override { return "Default"; }
    void changeProgramName(int, const juce::String&) override {}
    bool isBusesLayoutSupported(const BusesLayout& layout) const override {
        for (int i = 1; i < layout.outputBuses.size(); ++i)
            if (!layout.outputBuses[i].isDisabled() && layout.outputBuses[i] != juce::AudioChannelSet::stereo()) return false;
        for (int i = 1; i < layout.inputBuses.size(); ++i)
            if (const auto& bus = layout.inputBuses[i]; !bus.isDisabled() && bus != juce::AudioChannelSet::mono() && bus != juce::AudioChannelSet::stereo()) return false;
        return (role.effect ? layout.getMainInputChannelSet() == juce::AudioChannelSet::stereo() : layout.getMainInputChannelSet().isDisabled())
            && layout.getMainOutputChannelSet() == juce::AudioChannelSet::stereo();
    }
    void prepareToPlay(double sampleRate, int) final;
    void releaseResources() final {}
    void processBlock(juce::AudioBuffer<float>&, juce::MidiBuffer&) final;
    void processBlockBypassed(juce::AudioBuffer<float>&, juce::MidiBuffer&) final;
    void reset() final;
    void getStateInformation(juce::MemoryBlock&) final;
    void setStateInformation(const void*, int) final;
    juce::AudioProcessorEditor* createEditor() final;
    bool hasEditor() const final { return true; }

    const float& knob(const juce::String& id, const juce::String& name, float low, float high, float initial, Look look = {});

    // For the editor
    virtual Design design() const = 0;
    virtual void displays(class Editor&) {}
    virtual std::vector<Preset> presets() const { return {}; }
    virtual juce::String bankPattern() const { return {}; }  // files with sounds of another instrument, such as "*.syx"
    virtual std::vector<std::pair<juce::String, std::vector<std::pair<juce::String, double>>>> readBank(const juce::MemoryBlock&) const { return {}; }
    virtual SamplePtr builtin(int /*group*/) const { return {}; }
    virtual int capacity(int /*group*/) const { return variants; }
    Parameter* find(const juce::String& id) const;
    juce::String replace(int group, const juce::Array<juce::File>& files);
    juce::String slice(const juce::File& file);
    juce::String describe(int group);
    SamplePtr shown(int group);
    std::shared_ptr<Bank::Prepared> shownPrepared() { const juce::ScopedLock lock(edits); return current.prepared; }
    // Finds one fitting recording per pad. Any thread, may take seconds.
    static std::array<juce::File, 16> choose(const juce::File& folder, uint32_t seed, const std::atomic<bool>& stop, int& found);
    juce::String fill(const std::array<juce::File, 16>&);
    juce::String slotName(int slot) {
        const juce::ScopedLock lock(edits);
        const auto& s = current.slots.at(size_t(slot));
        return s ? s->name : juce::String{};
    }
    virtual juce::String words() const { return {}; }  // kept with the sound, beside the parameters
    virtual void setWords(const juce::String&) {}
    std::atomic<unsigned> bankRevision{0};
    void apply(const Preset&);
    juce::String presetName();
    void namePreset(const juce::String&);
    void press(int key, float velocity) { touch[size_t(key)].store(velocity); touched.store(true); }
    bool isDown(int key) const { return (lit[size_t(key) / 64].load() >> (key % 64)) & 1; }

    const juce::String title;
    const Role role;
    const int groups, variants;
    juce::String sourceName(int source) const;  // of the modulation
    std::deque<Control> controls;
    juce::String kitFolder;  // for the window, until the plug-in is closed
    std::atomic<float> meter{0}, shownPhase{-1}, zoom{1};
    std::atomic<int> motionShown{-1};  // the modulation in the window: closed, open, or -1 before anyone chose
    std::atomic<int> sounding{0};
    std::array<std::atomic<int>, 16> hits{};
    Motion motion;
protected:
    void rebuild() { const juce::ScopedLock lock(edits); publish(current); }  // calls prepareBank and hands the result over
    void addMotion();  // last in the constructor: the host lists these parameters at the end
    virtual std::shared_ptr<Bank::Prepared> prepareBank(const Bank&) { return {}; }
    Bank::Prepared* preparedBank() const { return banks[size_t(reading)].prepared.get(); }
    virtual void prepare() {}
    virtual void beginBlock(juce::AudioBuffer<float>&) {}
    virtual void retire(const VoiceBase& voice) { stolen.add(voice.last); }
    int blockOffset = 0;
    virtual void control() {}  // every kTick samples, after the smoothed values moved
    virtual void silence() = 0;
    virtual int active() const = 0;
    virtual void note(int key, float velocity) = 0;
    virtual void render(float* left, float* right, int frames) = 0;  // an effect finds its input there
    const float* key[2]{};                  // side chain of this block, read it from blockOffset on
    const float* onlyDifference = nullptr;  // a switch: play what the effect takes away
    const Sample* sample(int index) const { return banks[size_t(reading)].slots[size_t(index)].get(); }

    // Free voices first, then the oldest released one, then the oldest.
    template<class V, size_t N> V& take(std::array<V, N>& voices) {
        const auto rank = [](const V& v) { return v.key < 0 ? 0 : v.off ? 1 : 2; };
        auto* best = &voices[0];
        for (auto& v : voices)
            if (rank(v) < rank(*best) || (rank(v) == rank(*best) && v.order < best->order)) best = &v;
        if (best->key >= 0) retire(*best);
        *best = {};
        best->order = ++serial;
        return *best;
    }
    float rate = 48000, bend = 1, wheel = 0;
    Transport transport;
    Declick stolen;
    unsigned serial = 0;
    Random random;
private:
    void tick(bool snap);
    void move(bool snap);
    void on(int key, float velocity);
    void off(int key);
    void allOff();
    void readTransport();
    void follow(const float* left, const float* right, int offset, int frames);
    Stereo delayed(Stereo);
    void publish(const Bank& bank);
    static SamplePtr load(const juce::File& file, juce::String& problem);
    const float& level;
    const float* mix = nullptr;
    std::vector<Stereo> dry;  // the input, as late as the effect
    size_t dryAt = 0;
    std::array<float, 2> heard{};  // loudness of input and side chain
    float soon = 0, lately = 0;  // two followers: an attack lifts the first above the second
    int sinceAttack = 0;
    float loudness = 0, bendTarget = 1, wheelTarget = 0, smoothing = 1, falling = 1;
    unsigned clock = 0;
    bool pedal = false, fresh = true;
    std::bitset<128> down, pedalled;
    Declick cut;
    Stereo out;
    std::array<std::atomic<float>, 128> touch{};
    std::atomic<bool> touched{false};
    std::array<std::atomic<uint64_t>, 2> lit{};

    // Only the editor/state thread touches shared ownership. Swap whole banks at a block boundary.
    static constexpr int dirty = 4;
    std::array<Bank, 3> banks;
    int reading = 0, writing = 1;
    std::atomic<int> pending{2};
    juce::CriticalSection edits;
    Bank current;
    juce::String preset;
};

// Matching audio/synthesis/euclidean_drone.py: ascending rotated floor(k * steps / hits).
struct Rhythm {
    const float &steps, &hits, &rotate;
    std::array<int, 32> order{};
    int count = 1, known = -1;
    Rhythm(Instrument& owner, const juce::String& id, const juce::String& name, int s, int h, int r)
        : steps(owner.knob(id + "Steps", name + " Steps", 1, 32, float(s),
                           {.step = 1, .label = "Steps", .help = "Length of the pattern in steps.", .smooth = false})),
          hits(owner.knob(id + "Hits", name + " Hits", 0, 32, float(h),
                          {.step = 1, .label = "Hits", .help = "Hits, spread as evenly as possible over the steps. 0 turns the pattern off.", .smooth = false})),
          rotate(owner.knob(id + "Rotate", name + " Rotate", 0, 31, float(r),
                            {.step = 1, .label = "Rotate", .help = "Moves the pattern by whole steps.", .smooth = false})) {}
    static std::array<int, 32> pattern(int count, int hits, int rotate) {
        std::array<int, 32> order;
        const int n = std::min(count, hits);
        order.fill(-1);
        for (int i = 0; i < n; ++i) order[size_t((i * count / n + rotate) % count)] = 0;
        int next = 0;
        for (auto& index : order) if (index >= 0) index = next++;
        return order;
    }
    void update() {
        const int now = int(steps) | int(hits) << 8 | int(rotate) << 16;
        if (now == known) return;
        known = now;
        count = int(steps);
        order = pattern(count, int(hits), int(rotate));
    }
    int index(double phase) const { return order[size_t(std::clamp(int(phase * count), 0, count - 1))]; }
    float pulse(double phase, float attack, float hold = 0) const {
        if (index(phase) < 0) return 0;
        const double step = phase * count;
        const float x = float(step - int(step));
        const float release = std::min(1.f, (1 - x) / (1 - hold));
        return std::min(1.f, x / std::min(0.5f, attack * count)) * release * release;
    }
};

// An effect: everything of an instrument without the notes.
class Effect : public Instrument {
public:
    Effect(juce::String name, Role r) : Instrument(std::move(name), 0, 0, 0, r) {}
protected:
    double getTailLengthSeconds() const override { return 0.1; }
    int active() const override { return 1; }
    void note(int, float) override {}
};

const juce::StringArray kOffOn{"Off", "On"};
juce::String noteName(float midi);

} // namespace tapemouth

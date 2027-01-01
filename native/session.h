// Turns messages of the application into graphs and keeps everything alive that the audio thread may still read.
#pragma once
#include <map>
#include <mutex>
#include <set>
#include <stdexcept>
#include <string>
#include <juce_audio_processors/juce_audio_processors.h>
#include "engine.h"

struct Writer {
    std::vector<uint8_t> data;
    void bytes(const void* p, size_t n) { data.insert(data.end(), static_cast<const uint8_t*>(p), static_cast<const uint8_t*>(p) + n); }
    template <typename T> Writer& put(T value) { bytes(&value, sizeof(value)); return *this; }
    Writer& text(const std::string& s) { put<int64_t>(static_cast<int64_t>(s.size())); bytes(s.data(), s.size()); return *this; }
};

struct Reader {
    const uint8_t* at;
    size_t left;

    Reader(const void* data, size_t size) : at(static_cast<const uint8_t*>(data)), left(size) {}
    const uint8_t* bytes(size_t count) {
        if (count > left) throw std::runtime_error("Truncated message");
        const auto* start = at;
        at += count, left -= count;
        return start;
    }
    template <typename T> T get() {
        T value;
        std::memcpy(&value, bytes(sizeof(T)), sizeof(T));
        return value;
    }
    int integer() { return static_cast<int>(get<int64_t>()); }
    int64_t whole() { return get<int64_t>(); }
    uint64_t id() { return get<uint64_t>(); }
    double real() { return get<double>(); }
    bool flag() { return get<int64_t>() != 0; }
    size_t count(size_t item) {
        const auto n = get<int64_t>();
        if (n < 0 || static_cast<uint64_t>(n) > left / std::max<size_t>(1, item)) throw std::runtime_error("Invalid length");
        return static_cast<size_t>(n);
    }
    std::string text() {
        const auto n = count(1);
        const auto* start = bytes(n);
        return {reinterpret_cast<const char*>(start), n};
    }
    template <typename T> std::vector<T> list() {
        const auto n = count(sizeof(T));
        std::vector<T> values(n);
        if (n) std::memcpy(static_cast<void*>(values.data()), bytes(n * sizeof(T)), n * sizeof(T));
        return values;
    }
    Curve curve() {
        auto points = list<Point>();
        for (size_t i = 1; i < points.size(); ++i)
            if (!(points[i - 1].frame <= points[i].frame)) throw std::runtime_error("Unordered curve");
        return points;
    }
    Param param() { Param p; p.value = real(), p.curve = curve(); return p; }
};

// Which plug-in runs on this thread. When the engine crashes, it can tell the application whose fault it was.
struct Inside {
    static inline thread_local uint64_t plugin = 0;
    uint64_t before;
    explicit Inside(uint64_t id) : before(std::exchange(plugin, id)) {}
    ~Inside() { plugin = before; }
};

struct PluginNode : Node, NoteSink, juce::AudioPlayHead {
    std::shared_ptr<juce::AudioPluginInstance> plugin;
    uint64_t id;
    juce::AudioBuffer<float> buffer;
    juce::MidiBuffer midi, midi_out;
    PositionInfo now;
    std::vector<double> turned;
    int bent[16], sent[16][129];  // the last values per channel, so that only changes are sent
    int touched[16][3];
    bool mpe = false;
    struct Pair { int left = -1, right = -1; bool heard = true; } input, side;  // channels of the buffer, equal for a mono bus
    std::vector<Pair> outputs;

    PluginNode(std::shared_ptr<juce::AudioPluginInstance> instance, uint64_t key, double hz, bool instrument)
        : Node(kPlugin, hz, instrument ? 0 : instance->getLatencySamples()), plugin(std::move(instance)), id(key),
          turned(static_cast<size_t>(plugin->getParameters().size()), -1.0) {
        std::fill(std::begin(bent), std::end(bent), -1);
        std::fill(&sent[0][0], &sent[0][0] + 16 * 129, -1);
        std::fill_n(&touched[0][0], 48, -1);
        buffer.setSize(std::max({2, plugin->getTotalNumInputChannels(), plugin->getTotalNumOutputChannels()}), kQuantum);
        midi.ensureSize(4096);
        midi_out.ensureSize(4096);
        input = pair(true, 0), side = pair(true, 1);
        // The other outputs of an instrument join the main one, unless the plug-in leaves them off by itself: those often
        // repeat what the main one contains. An effect may use them for its own purposes.
        for (int bus = 0; bus < (instrument ? plugin->getBusCount(false) : 1); ++bus)
            if (Pair p = pair(false, bus); p.left >= 0) p.heard = bus == 0 || (!pads() && plugin->getBus(false, bus)->isEnabledByDefault()), outputs.push_back(p);
    }
    // The Slice Sampler and the Drum Synth play every pad on a bus of its own as well. Their main output already contains them.
    bool pads() const { return plugin->getTotalNumOutputChannels() == 34 && (plugin->getName() == "Slice Sampler" || plugin->getName() == "Drum Synth"); }
    Pair pair(bool in, int bus) const {
        if (bus >= plugin->getBusCount(in)) return {};
        const int width = plugin->getChannelCountOfBus(in, bus);
        if (width < 1) return {};
        const int first = plugin->getChannelIndexInProcessBlockBuffer(in, bus, 0);
        return {first, width > 1 ? first + 1 : first};
    }
    static void fill(juce::AudioBuffer<float>& part, Pair to, const float* x, int n) {
        if (to.left < 0) return;
        float *l = part.getWritePointer(to.left), *r = part.getWritePointer(to.right);
        if (l == r) for (int i = 0; i < n; ++i) l[i] = 0.5f * (x[2 * i] + x[2 * i + 1]);
        else for (int i = 0; i < n; ++i) l[i] = x[2 * i], r[i] = x[2 * i + 1];
    }
    void run(float* x, int n, const float* key) override {
        auto& part = buffer;
        // The non-owning AudioBuffer constructor allocates a pointer table above 31 channels.
        part.setSize(buffer.getNumChannels(), n, false, false, true);
        part.clear();
        fill(part, input, x, n);
        fill(part, side, key ? key : x, n);  // without a side chain a plug-in listens to its own signal, as if it had no such input
        const juce::ScopedTryLock guard(plugin->getCallbackLock());
        // A plug-in may rearrange its channels on its own. It stays silent until the application has loaded it again.
        midi_out.clear();
        if (guard.isLocked() && std::max(plugin->getTotalNumInputChannels(), plugin->getTotalNumOutputChannels()) <= buffer.getNumChannels()) {
            const Inside mark(id);
            plugin->setPlayHead(this);
            plugin->processBlock(part, midi);
            plugin->setPlayHead(nullptr);  // the plug-in can outlive this node
            midi_out.swapWith(midi);
        }
        midi.clear();
        std::fill_n(x, 2 * n, 0.f);
        for (const Pair& from : outputs) if (from.heard) add(from, x, n);
    }
    void add(const Pair& from, float* x, int n) const {
        const float *l = buffer.getReadPointer(from.left), *r = buffer.getReadPointer(from.right);
        for (int i = 0; i < n; ++i) x[2 * i] += std::isfinite(l[i]) ? l[i] : 0.f, x[2 * i + 1] += std::isfinite(r[i]) ? r[i] : 0.f;
    }
    // One output for a strip of its own, and with `rest` also those from there on.
    void read_output(int which, int rest, float* x, int n) const override {
        if (n > buffer.getNumSamples()) return;
        if (const auto i = static_cast<size_t>(which); i < outputs.size()) add(outputs[i], x, n);
        if (rest > 0) for (auto i = static_cast<size_t>(rest); i < outputs.size(); ++i) if (outputs[i].heard) add(outputs[i], x, n);
    }
    void turn(int control, double goal) override {  // only on a change, so that a hand on the control is not fought
        const auto at = static_cast<size_t>(control);
        if (at >= turned.size() || turned[at] == goal) return;
        const Inside mark(id);
        turned[at] = goal;
        plugin->getParameters()[control]->setValue(static_cast<float>(std::clamp(goal, 0.0, 1.0)));
    }
    void note(int offset, int pitch, double velocity, int channel = 1) override {
        const int ch = std::clamp(channel, 1, 16);
        midi.addEvent(velocity > 0 ? juce::MidiMessage::noteOn(ch, pitch, static_cast<float>(velocity))
                                   : juce::MidiMessage::noteOff(ch, pitch), offset);
    }
    void wheel(int offset, double bend, int channel = 1) override {
        const int ch = std::clamp(channel, 1, 16);
        const int now_at = std::clamp(static_cast<int>(8192 + 8191 * bend), 0, 16383);
        if (std::exchange(bent[ch - 1], now_at) != now_at) midi.addEvent(juce::MidiMessage::pitchWheel(ch, now_at), offset);
    }
    void control(int offset, int number, double goal, int channel = 1) override {
        const int ch = std::clamp(channel, 1, 16);
        const int now_at = std::clamp(static_cast<int>(std::lround(127 * goal)), 0, 127);
        if (std::exchange(sent[ch - 1][number], now_at) == now_at) return;
        midi.addEvent(number == 128 ? juce::MidiMessage::channelPressureChange(ch, now_at) : juce::MidiMessage::controllerEvent(ch, number, now_at), offset);
    }
    void poly_pressure(int offset, int note, double pressure, int channel = 1) override {
        const int ch = std::clamp(channel, 1, 16);
        midi.addEvent(juce::MidiMessage::aftertouchChange(
                          ch, std::clamp(note, 0, 127),
                          std::clamp(static_cast<int>(std::lround(pressure * 127)), 0, 127)),
                      offset);
    }
    void forward_midi_to(NoteSink& next) const override {
        if (!midi_out.isEmpty()) next.accept_midi(&midi_out);
    }
    void accept_midi(const void* buf) override {
        const auto* src = static_cast<const juce::MidiBuffer*>(buf);
        if (src && !src->isEmpty()) midi.addEvents(*src, 0, kQuantum, 0);
    }
    void silence() override {
        waiting = 0;
        for (int ch = 1; ch <= 16; ++ch) midi.addEvent(juce::MidiMessage::allNotesOff(ch), 0);
    }
    void touch(int offset, int channel, double bend, double pressure, double slide) override {
        int* was = touched[channel - 1];
        const int goals[] = {std::clamp(static_cast<int>(std::lround(8192 + 8191 * bend)), 0, 16383),
                             std::clamp(static_cast<int>(std::lround(127 * pressure)), 0, 127), std::clamp(static_cast<int>(std::lround(127 * slide)), 0, 127)};
        if (std::exchange(was[0], goals[0]) != goals[0]) midi.addEvent(juce::MidiMessage::pitchWheel(channel, goals[0]), offset);
        if (std::exchange(was[1], goals[1]) != goals[1]) midi.addEvent(juce::MidiMessage::channelPressureChange(channel, goals[1]), offset);
        if (std::exchange(was[2], goals[2]) != goals[2]) midi.addEvent(juce::MidiMessage::controllerEvent(channel, 74, goals[2]), offset);
    }
    // Tells the plug-in that channels 2 to 16 carry one note each, or that they no longer do. VST3 hands controllers of one block
    // over without their order, so each gets a short block of its own.
    void zone(bool on) override {
        if (std::exchange(mpe, on) == on) return;
        for (const auto& [number, setting] : {std::pair{101, 0}, {100, 6}, {6, on ? 15 : 0}, {100, 127}}) {
            float unheard[2 * kQuantum]{};
            midi.addEvent(juce::MidiMessage::controllerEvent(1, number, setting), 0);
            run(unheard, kQuantum, nullptr);
        }
        std::fill_n(&touched[0][0], 48, -1);
    }
    void clock(double bpm, double beat, const Meter& meter, double seconds, bool rolling) override {
        now.setBpm(bpm), now.setPpqPosition(beat), now.setTimeInSeconds(seconds), now.setIsPlaying(rolling);
        now.setTimeInSamples(static_cast<int64_t>(std::llround(seconds * rate)));
        now.setTimeSignature(TimeSignature{static_cast<int>(std::lround(meter.count)), static_cast<int>(std::lround(4 / meter.step))});
        const double bar = meter.step * meter.count;
        now.setPpqPositionOfLastBarStart(meter.beat + bar * std::floor((beat - meter.beat) / bar));
    }
    juce::Optional<PositionInfo> getPosition() const override { return now; }
};

// Notes what the user does in the window of a plug-in. The callbacks may come from any thread, also from the audio thread.
struct Watch : juce::AudioProcessorListener {
    enum What { Begin, Change, End, Latency };
    std::shared_ptr<juce::AudioPluginInstance> plugin;
    struct Touch { std::atomic<bool> held{false}, began{false}, moved{false}, ended{false}; };
    std::vector<Touch> touches;
    std::atomic<bool> any{false}, latency{false};

    explicit Watch(std::shared_ptr<juce::AudioPluginInstance> p) : plugin(std::move(p)), touches(static_cast<size_t>(plugin->getParameters().size())) {
        plugin->addListener(this);
    }
    ~Watch() override { plugin->removeListener(this); }
    Touch* touch(int index) { return index >= 0 && index < static_cast<int>(touches.size()) ? &touches[static_cast<size_t>(index)] : nullptr; }
    void audioProcessorParameterChanged(juce::AudioProcessor*, int index, float) override {
        if (auto* t = touch(index); t && t->held) t->moved = true, any = true;
    }
    void audioProcessorParameterChangeGestureBegin(juce::AudioProcessor*, int index) override {
        if (auto* t = touch(index)) t->held = true, t->began = true, any = true;
    }
    void audioProcessorParameterChangeGestureEnd(juce::AudioProcessor*, int index) override {
        if (auto* t = touch(index)) t->held = false, t->ended = true, any = true;
    }
    void audioProcessorChanged(juce::AudioProcessor*, const ChangeDetails& details) override {
        if (details.latencyChanged) latency = true, any = true;
    }
    template <typename F> void collect(F&& report) {  // report(what, control, value)
        if (!any.exchange(false)) return;
        if (latency.exchange(false)) report(Latency, 0, static_cast<double>(plugin->getLatencySamples()));
        const auto& controls = plugin->getParameters();
        for (int i = 0; i < std::min(static_cast<int>(touches.size()), controls.size()); ++i) {
            Touch& t = touches[static_cast<size_t>(i)];
            const bool began = t.began.exchange(false), moved = t.moved.exchange(false), ended = t.ended.exchange(false);
            if (!began && !moved && !ended) continue;
            const double value = controls[i]->getValue();
            if (began) report(Begin, i, value);
            if (moved) report(Change, i, value);
            if (ended) report(End, i, value);
        }
    }
};

struct Plugins {  // loaded on the message thread
    std::mutex lock;
    std::map<uint64_t, std::shared_ptr<juce::AudioPluginInstance>> loaded;
    std::map<uint64_t, std::unique_ptr<Watch>> watches;
    std::shared_ptr<juce::AudioPluginInstance> get(uint64_t id) {
        const std::scoped_lock guard(lock);
        auto found = loaded.find(id);
        if (found == loaded.end()) throw std::runtime_error("The plug-in is not loaded");
        return found->second;
    }
};

struct Instance {
    int rate;
    Recordings& recordings;
    Plugins& plugins;
    std::vector<float> accent, normal;
    std::unique_ptr<Engine> engine;
    std::mutex lock, producer;
    std::map<uint64_t, std::shared_ptr<Events>> events;
    std::map<uint64_t, std::shared_ptr<Ir>> irs;
    std::map<uint64_t, std::shared_ptr<SampleMap>> maps;
    std::map<uint64_t, std::shared_ptr<Wavetable>> tables;
    std::map<uint64_t, std::weak_ptr<Node>> nodes;
    int convolutions = 0;
    std::map<uint64_t, std::weak_ptr<Strip>> strips;
    std::map<int64_t, std::shared_ptr<Recording>> live;
    struct Kept { std::shared_ptr<Graph> graph; int64_t released = -1; };
    std::map<uint64_t, Kept> graphs;
    std::shared_ptr<Graph> latest;
    uint64_t version = 0;

    Instance(int hz, std::vector<float> high, std::vector<float> low, Recordings& r, Plugins& p)
        : rate(hz), recordings(r), plugins(p), accent(std::move(high)), normal(std::move(low)) {
        if (rate < 8000 || rate > 192000 || accent.empty() || accent.size() != normal.size())
            throw std::runtime_error("Invalid engine settings");
    }

    void read_events(Reader& in) {
        const auto id = in.id();
        auto result = std::make_shared<Events>();
        std::vector<std::shared_ptr<Recording>> files;
        for (auto n = in.count(8); n--;) files.push_back(recordings.open(in.text()));
        auto wire = in.list<WireEvent>();
        std::vector<Event> list(wire.size());
        for (size_t i = 0; i < wire.size(); ++i) static_cast<WireEvent&>(list[i]) = wire[i];
        for (size_t n = in.count(24); n--;) {
            Control c;
            c.origin = in.whole(), c.bend = in.curve(), c.depth = in.curve(), c.level = in.curve();
            for (auto k = in.count(16); k--;) {
                const int number = std::clamp(in.integer(), 0, 128);
                c.raw.emplace_back(number, in.curve());
            }
            result->controls.push_back(std::move(c));
        }
        int64_t start = INT64_MIN, reach = INT64_MIN;
        for (Event& e : list) {
            int64_t index;  // travels in the place of the pointer: file number and first frame
            std::memcpy(&index, &e.audio, sizeof(index));
            if (e.rate == 0.0) e.rate = 1.0;
            if (e.start < start || e.frames < 0 || e.gate < 0 || e.pitch < 0 || e.pitch > 127 ||
                e.control < 0 || e.control > static_cast<int64_t>(result->controls.size()) || e.cut < 0 ||
                e.source_frames < 0 || !(e.rate >= 0.125 && e.rate <= 4.0) ||
                e.touch < 0 || e.touch > static_cast<int64_t>(result->controls.size()))
                throw std::runtime_error("Invalid event");
            if (e.touch) result->controls[static_cast<size_t>(e.touch - 1)].single = true;
            const int64_t avail = e.source_frames > 0 ? e.source_frames : e.frames;
            e.source_frames = avail;
            start = e.start, reach = e.reach = std::max(reach, e.start + e.frames);
            e.audio = nullptr;
            e.stream = nullptr;
            e.stream_offset = 0;
            if (index < 0) continue;
            const auto file = static_cast<size_t>(index >> 40);
            const int64_t first = index & ((int64_t(1) << 40) - 1);
            if (file >= files.size() || first + avail > files[file]->frames()) throw std::runtime_error("Event leaves its recording");
            if (const float* ram = files[file]->data()) {
                e.audio = ram + 2 * first;
            } else {
                e.stream = files[file]->stream.get();
                e.stream_offset = first;
            }
        }
        result->list = std::move(list);
        for (auto& f : files) result->keep.push_back(std::move(f));
        const std::scoped_lock guard(lock);
        events[id] = std::move(result);
    }

    void read_ir(Reader& in) {
        const auto id = in.id();
        const auto audio = in.list<float>();
        const auto frames = std::min<size_t>(audio.size() / 2, static_cast<size_t>(8 * rate));
        if (!frames) throw std::runtime_error("Empty impulse response");
        auto ir = std::make_shared<Ir>(audio.data(), static_cast<int>(frames));
        const std::scoped_lock guard(lock);
        irs[id] = std::move(ir);
    }

    void read_drop(Reader& in) {
        const std::scoped_lock guard(lock);
        for (auto id : in.list<uint64_t>()) events.erase(id), irs.erase(id), maps.erase(id), tables.erase(id);
    }

    void read_samples(Reader& in) {
        const auto id = in.id();
        auto map = std::make_shared<SampleMap>();
        std::vector<std::shared_ptr<Recording>> files;
        for (auto n = in.count(8); n--;) files.push_back(recordings.open(in.text(), true));
        map->zones = in.list<Zone>();
        for (size_t i = 0; i < map->zones.size(); ++i) {
            Zone& z = map->zones[i];
            int64_t file;
            std::memcpy(&file, &z.audio, sizeof(file));
            if (file < 0 || file >= static_cast<int64_t>(files.size())) throw std::runtime_error("Missing recording");
            z.audio = files[static_cast<size_t>(file)]->data(), z.frames = std::floor(static_cast<double>(files[static_cast<size_t>(file)]->frames()) / std::max(1.0, z.steps));
            z.end = z.end > 0 ? std::min(z.end, z.frames) : z.frames;
            const bool fits = z.start >= 0 && z.start < z.end && z.loop_start >= 0 && z.loop_end <= z.end && z.loop_fade >= 0 &&
                z.loop_fade <= std::max(0.0, z.loop_end - z.loop_start) && z.rate >= 1000 && z.turns >= 0 && z.release > 0 && z.full > 0 && z.low_key >= 0 &&
                z.steps >= 1 && z.steps == std::floor(z.steps);
            if (!fits) throw std::runtime_error("Invalid sample zone");
            for (int key = static_cast<int>(z.low_key); key <= std::min(127, static_cast<int>(z.high_key)); ++key) map->keys[key].push_back(static_cast<int>(i));
        }
        for (auto& f : files) map->keep.push_back(std::move(f));
        const std::scoped_lock guard(lock);
        maps[id] = std::move(map);
    }

    void read_table(Reader& in) {
        const auto id = in.id();
        auto file = recordings.open(in.text(), true);
        auto table = std::make_shared<Wavetable>();
        table->frames = static_cast<int>(2 * file->frames() / (int64_t(kTableLevels) * kTableSize));
        if (table->frames < 1 || table->frames > 256) throw std::runtime_error("Invalid wavetable");
        table->data = file->data();
        table->keep = std::move(file);
        const std::scoped_lock guard(lock);
        tables[id] = std::move(table);
    }

    std::shared_ptr<Node> node(uint64_t id, int kind, int option, uint64_t plugin) {
        auto found = nodes[id].lock();
        if (found) {
            if (found->kind != kind) throw std::runtime_error("A node changed its kind");
            return found;
        }
        if (kind == kPlugin) found = std::make_shared<PluginNode>(plugins.get(plugin), plugin, rate, option != 0);
        else found = make_node(kind, rate, option);
        if (!found) throw std::runtime_error("Unknown effect");
        if (auto* reverb = dynamic_cast<ConvolutionNode*>(found.get())) reverb->convolver.stagger(convolutions++);
        nodes[id] = found;
        return found;
    }

    static std::vector<Steer> read_steers(Reader& in) {
        std::vector<Steer> steers;
        for (auto n = in.count(16); n--;) {
            Steer s{in.integer(), in.curve()};
            if (s.control < 0 || s.curve.empty()) throw std::runtime_error("Invalid automation");
            steers.push_back(std::move(s));
        }
        return steers;
    }

    Effect read_effect(Reader& in, Graph& g, size_t tracks, int depth = 0) {
        if (depth > 2) throw std::runtime_error("Effects are nested too deeply");
        Effect e;
        const auto id = in.id();
        e.kind = in.integer();
        const int option = in.integer();
        const auto plugin = in.id();
        e.key = in.integer(), e.delay = in.integer(), e.key_delay = in.integer(), e.latency = in.integer(), e.midi = in.integer();
        if (e.key >= static_cast<int>(tracks) || e.key < -1 || e.midi >= static_cast<int>(tracks) || e.midi < -1 ||
            e.delay < 0 || e.delay > kMaxEffectDelay || e.key_delay < 0 ||
            e.key_delay > kMaxRouteDelay || option < 0 || option > 65536) throw std::runtime_error("Invalid effect");
        e.mix = in.param();
        for (auto n = in.count(16); n--;) e.params.push_back(in.param());
        if (e.params.size() > kMaxParams) throw std::runtime_error("Too many parameters");
        for (auto n = in.count(16); n--;) {
            IrStep step;
            step.frame = in.real();
            const auto found = irs.find(in.id());
            if (found == irs.end()) throw std::runtime_error("Missing impulse response");
            step.ir = found->second.get();
            g.keep.push_back(found->second);
            e.irs.push_back(step);
        }
        for (auto n = in.count(16); n--;) e.children.push_back(read_effect(in, g, tracks, depth + 1));
        if (e.kind == kPlugin) e.steers = read_steers(in);
        static constexpr int kNeeded[kKinds] = {3, 4, 57, 7, 7, 3, 2, 3, 2, 1, 3, 3, 1, 1, 1, 1, 0, 0, 8, 7, 8, 14, 3, 3, 8, 6, 5, 5};
        if (e.kind < 0 || e.kind >= kKinds || static_cast<int>(e.params.size()) < kNeeded[e.kind] ||
            (e.kind == kDrive && option != 1 && option != 2 && option != 4 && option != 8)) throw std::runtime_error("Invalid effect settings");
        auto owned = node(id, e.kind, option, plugin);
        if (e.kind == kAmp && !e.irs.empty())
            if (auto* amp = dynamic_cast<AmpNode*>(owned.get())) amp->enable_ir();
        if (e.delay > 0 && owned->held.data.empty()) throw std::runtime_error("Invalid effect");
        e.node = owned.get();
        g.keep.push_back(std::move(owned));
        return e;
    }

    Channel read_channel(Reader& in, Graph& g, size_t tracks, size_t buses) {
        Channel c;
        const auto id = in.id();
        auto strip = strips[id].lock();
        if (!strip) strips[id] = strip = std::make_shared<Strip>(rate);
        c.strip = strip.get();
        g.keep.push_back(std::move(strip));
        c.structure = in.id();
        if (const auto source = in.id()) {
            const auto found = events.find(source);
            if (found == events.end()) throw std::runtime_error("Missing events");
            c.events = found->second;
        }
        c.source = in.integer();
        c.midi_channel = std::clamp(in.integer(), 1, 16);
        c.output_pair = in.integer();
        if (c.output_pair < -1 || c.output_pair > 30) throw std::runtime_error("Invalid output pair");
        const auto synth = in.list<double>();
        if (synth.size() == kSynthFields) std::memcpy(&c.synth, synth.data(), sizeof(Synth));
        else throw std::runtime_error("Invalid instrument: expected " + std::to_string(kSynthFields)
                                      + " fields, got " + std::to_string(synth.size()) + " (rebuild aether-engine)");
        if (const auto map = in.id()) {
            const auto found = maps.find(map);
            if (found == maps.end()) throw std::runtime_error("Missing recordings");
            c.samples = found->second.get(), g.keep.push_back(found->second);
        }
        for (const auto*& table : c.tables)
            if (const auto key = in.id()) {
                const auto found = tables.find(key);
                if (found == tables.end()) throw std::runtime_error("Missing wavetable");
                table = found->second.get(), g.keep.push_back(found->second);
            }
        if (c.source == 1 && !(c.synth.voices >= 1 && c.synth.voices <= 7 && c.synth.decay > 0 && c.synth.release > 0 && c.synth.fm_decay > 0 &&
                               c.synth.filter_decay > 0 && c.synth.filter_release > 0)) throw std::runtime_error("Invalid instrument parameters");
        if (c.source == 1 && (is(c.synth.osc1, kString) || is(c.synth.osc2, kString))) {
            if (!c.strip->strings) c.strip->strings = std::make_shared<Strings>(rate);
            c.strings = c.strip->strings.get();
        }
        if (c.source == 2) {
            const auto key = in.id();
            const auto plugin = in.id();
            auto owned = node(key, kPlugin, 1, plugin);
            c.plugin = owned.get();
            g.keep.push_back(std::move(owned));
            c.mpe = in.flag(), c.steers = read_steers(in);
        }
        for (auto n = in.count(16); n--;) c.effects.push_back(read_effect(in, g, tracks));
        for (auto n = in.count(24); n--;) {
            Route r{};
            r.bus = in.integer(), r.delay = in.integer(), r.level = in.real(), r.early = in.flag();
            r.level_curve = in.curve();
            if (r.bus < 0 || r.bus >= static_cast<int>(buses) || r.delay < 0 || r.delay > kMaxRouteDelay) throw std::runtime_error("Invalid route");
            c.routes.push_back(std::move(r));
        }
        for (auto n = in.count(16); n--;) {
            Feed f{};
            f.track = in.integer(), f.delay = in.integer();
            if (f.track < 0 || f.track >= static_cast<int>(tracks) || f.delay < 0 || f.delay > kMaxRouteDelay) throw std::runtime_error("Invalid feed");
            c.feeds.push_back(f);
        }
        c.latency = in.whole(), c.left = in.real(), c.right = in.real(), c.pre_gain = in.real();
        c.volume = in.curve(), c.pan = in.curve();
        return c;
    }

    // What an insert does right now: how far it turns the sound down, and the sound it lets out.
    void inspect(uint64_t id, int most, Writer& out) {
        std::shared_ptr<Node> found;
        {
            const std::scoped_lock guard(lock);
            if (const auto at = nodes.find(id); at != nodes.end()) found = at->second.lock();
        }
        for (int band = 0; band < 4; ++band) out.put(found ? found->reduction[band].load(std::memory_order_relaxed) : 0.f);
        Scope* scope = found && most > 0 ? found->scope.load(std::memory_order_acquire) : nullptr;
        if (found && most > 0 && !scope) found->scope.store(new Scope, std::memory_order_release);
        const int64_t head = scope ? scope->head.load(std::memory_order_acquire) : 0;
        const int64_t count = std::min<int64_t>({head, most, Scope::kSize / 2});
        out.put<int64_t>(head).put<int64_t>(count);
        for (auto i = head - count; i < head; ++i) out.put(scope->data[i % Scope::kSize].load(std::memory_order_relaxed));
    }

    void read_graph(Reader& in) {
        const std::scoped_lock guard(lock);
        auto g = std::make_shared<Graph>();
        g->version = ++version;
        g->mix = in.id(), g->seek = in.id(), g->cycle = in.id();
        g->frames = in.whole(), g->target = in.whole(), g->first = in.whole(), g->last = in.whole();
        g->fade_in = in.whole(), g->fade_out = in.whole(), g->latency = in.whole(), g->preroll = in.whole();
        g->loop = in.flag(), g->endless = in.flag(), g->click = in.flag(), g->playing = in.flag(), g->mono_master = in.flag();
        g->tempos = in.list<Tempo>(), g->meters = in.list<Meter>();
        if (g->tempos.empty() || g->meters.empty()) throw std::runtime_error("The graph has no tempo");
        const auto tracks = in.count(64), buses = in.count(64);
        if (tracks > kMaxTracks || !buses || buses > kMaxBuses) throw std::runtime_error("Too many channels");
        for (size_t i = 0; i < tracks; ++i) g->tracks.push_back(read_channel(in, *g, tracks, buses));
        for (size_t i = 0; i < tracks; ++i) {
            auto& channel = g->tracks[i];
            if (channel.source != 2 || channel.feeds.empty()) continue;
            const auto* node = dynamic_cast<const PluginNode*>(channel.plugin);
            if (!node) continue;
            const bool pads = node->pads();
            channel.split = true;
            g->split_instruments.push_back(int(i));
            int bus = pads ? 1 : 0;
            for (const auto& feed : channel.feeds) {
                auto& strip = g->tracks[size_t(feed.track)];
                strip.pad_source = channel.plugin;
                strip.pad_rest = bus == 0 ? static_cast<int>(channel.feeds.size()) : 0;
                strip.pad_bus = bus++;
            }
        }
        for (size_t i = 0; i < buses; ++i) g->buses.push_back(read_channel(in, *g, tracks, buses));
        std::set<int> seen;
        for (auto row : in.list<int64_t>()) {
            if (row < 0 || row >= static_cast<int64_t>(tracks) || !seen.insert(static_cast<int>(row)).second) throw std::runtime_error("Invalid order");
            g->order.push_back(static_cast<int>(row));
        }
        g->arrange();
        prefetch(*g, g->target, rate / 2);
        latest = g;
        graphs[g->version] = {g, -1};
        if (!engine) engine = std::make_unique<Engine>(rate, accent, normal, g.get());
        else if (const auto skipped = engine->send(g.get())) graphs.erase(skipped);
        collect();
    }

    void collect() {
        if (!engine) return;
        const auto reached = engine->reached.load(std::memory_order_acquire);
        Reading reading{};
        engine->read(reading);
        for (auto it = graphs.begin(); it != graphs.end();) {
            if (it->first >= reached) break;
            // Convolutions fade from their former response for a moment after the exchange.
            if (it->second.released < 0) it->second.released = reading.processed;
            if (reading.processed - it->second.released > 4 * kLarge) it = graphs.erase(it);
            else ++it;
        }
    }

    // Apply lock-free live overrides for strip gains and insert scalar parameters without rebuilding the graph.
    void patch(Reader& in) {
        const std::scoped_lock guard(lock);
        for (auto n = in.count(24); n--;) {
            const auto strip_id = in.id();
            const double left = in.real(), right = in.real();
            if (const auto found = strips.find(strip_id); found != strips.end()) {
                if (auto strip = found->second.lock()) strip->set_live_gain(left, right);
            }
        }
        for (auto n = in.count(24); n--;) {
            const auto node_id = in.id();
            const bool has_mix = in.flag();
            const double mix = in.real();
            const auto param_count = in.count(16);
            std::shared_ptr<Node> node;
            if (const auto found = nodes.find(node_id); found != nodes.end()) node = found->second.lock();
            if (node && has_mix) {
                node->live_mix.store(mix, std::memory_order_relaxed);
                node->live_mix_on.store(true, std::memory_order_release);
            }
            for (size_t i = 0; i < param_count; ++i) {
                const int idx = in.integer();
                const double val = in.real();
                if (node && idx >= 0 && idx < kMaxParams) {
                    node->live_param[idx].store(val, std::memory_order_relaxed);
                    node->live_param_on[idx].store(true, std::memory_order_release);
                }
            }
        }
        if (in.left) {
            for (auto n = in.count(24); n--;) {
                const auto strip_id = in.id();
                const int bus = in.integer();
                const double level = in.real();
                if (const auto found = strips.find(strip_id); found != strips.end()) {
                    if (auto strip = found->second.lock()) strip->set_live_send(bus, level);
                }
            }
        }
    }

    void command(Reader& in) {
        const std::scoped_lock guard(lock);
        Command c;
        c.type = static_cast<Command::Type>(std::clamp(in.integer(), 0, 6));
        const auto strip = strips[in.id()].lock();
        c.pitch = std::clamp(in.integer(), 0, 127), c.key = in.whole(), c.frames = in.whole(), c.wait = std::max<int64_t>(0, in.whole());
        c.velocity = in.real(), c.gain = in.real(), c.right = in.real(), c.release = in.real(), c.bend = in.real(), c.depth = in.real();
        c.stops[0] = in.id(), c.stops[1] = in.id();
        const auto path = in.text();
        c.articulation = in.whole();
        c.strip = strip.get();
        if (c.type == Command::SampleOn) {
            auto file = recordings.open(path, true);
            c.audio = file->data(), c.frames = file->frames();
            Reading reading{};
            if (engine) engine->read(reading);
            for (auto it = live.begin(); it != live.end();)  // nothing rings longer than a minute
                it = it->first < reading.processed - 60 * int64_t(rate) ? live.erase(it) : std::next(it);
            int64_t slot = reading.processed;
            while (live.count(slot)) ++slot;
            live[slot] = std::move(file);
        }
        if (engine && strip) engine->commands.push(c);
    }

    // Fill streaming ring buffers ahead of the playhead so the audio thread never touches the disk.
    void prefetch(const Graph& g, int64_t position, int64_t length) {
        for (const auto& t : g.tracks) {
            if (!t.events) continue;
            const auto& list = t.events->list;
            auto e = std::upper_bound(list.begin(), list.end(), position, [](int64_t at, const Event& x) { return at < x.reach; });
            for (; e != list.end() && e->start < position + length; ++e) {
                if (!e->stream) continue;
                const auto first = std::max(position, e->start) - e->start;
                const auto last = std::min(position + length, e->start + e->frames) - e->start;
                const double speed = e->rate > 0 ? e->rate : 1.0;
                const int64_t src_limit = e->source_frames > 0 ? e->source_frames : e->frames;
                const int64_t margin = e->stretch_mode == 1 ? 4096 : 4;
                const int64_t src_first = std::max<int64_t>(0, static_cast<int64_t>(std::floor(first * speed)) - 2);
                const int64_t src_last = std::min<int64_t>(src_limit, static_cast<int64_t>(std::ceil(last * speed)) + margin);
                if (src_last > src_first)
                    const_cast<StreamReader*>(e->stream)->ensure_range(e->stream_offset + src_first, src_last - src_first);
            }
        }
    }

    void look_ahead() {
        std::shared_ptr<Graph> g;
        Reading reading{};
        {
            const std::scoped_lock guard(lock);
            if (!engine) return;
            g = latest;
            engine->read(reading);
            collect();
        }
        if (!g || !reading.playing) return;
        prefetch(*g, reading.position, 3 * rate);
        if (reading.loop) prefetch(*g, reading.first, rate);
    }
};

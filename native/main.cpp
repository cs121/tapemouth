// The audio engine of Tapemouth. It runs as its own process: a crashing plug-in ends the sound, not the
// application, which starts the engine again and sends the project once more.
#include <iostream>
#include <thread>
#include <juce_audio_devices/juce_audio_devices.h>
#include <juce_gui_basics/juce_gui_basics.h>
#include "session.h"
#if JUCE_WINDOWS
 #define NOMINMAX
 #include <windows.h>
#else
 #include <pthread.h>
 #include <unistd.h>
#endif

namespace {
enum Request {
    kCreate = 1, kClose, kEvents, kResponse, kDrop, kGraph, kCommand, kRender, kPlay, kHalt, kDevices, kDevice,
    kSound, kPluginScan, kPluginLoad, kPluginState, kPluginEditor, kPluginDrop, kLatency, kPluginParameters,
    kFeed, kFeedStop, kInput, kDescribe, kPanel, kListen, kAdvance, kSamples, kWavetableFile, kPluginProgram, kInspect, kPing
};
constexpr uint32_t kMagic = 0x41455247;
constexpr int kManualOutputs = 6;  // of the device "Manual" when all are open
constexpr size_t kMaxMessage = size_t(1) << 30;

struct Editor : juce::DocumentWindow {
    std::function<void()> closed;
    Editor(juce::AudioPluginInstance& plugin, std::function<void()> done)
        : DocumentWindow(plugin.getName(), juce::Colours::darkgrey, closeButton | minimiseButton), closed(std::move(done)) {
        setUsingNativeTitleBar(true);
        auto* editor = plugin.hasEditor() ? plugin.createEditorAndMakeActive() : nullptr;
        if (!editor) editor = new juce::GenericAudioProcessorEditor(plugin);
        setContentOwned(editor, true);
        setResizable(editor->isResizable(), false);
        centreWithSize(getWidth(), getHeight());
        setVisible(true);
        toFront(true);
    }
    void closeButtonPressed() override { closed(); }
};

template <typename F> auto on_message_thread(F&& work) {
    using Result = decltype(work());
    std::exception_ptr failure;
    std::optional<Result> result;
    juce::MessageManager::callSync([&] {
        try { result.emplace(work()); } catch (...) { failure = std::current_exception(); }
    });
    if (failure) std::rethrow_exception(failure);
    if (!result) throw std::runtime_error("The engine is closing");
    return std::move(*result);
}

// Last words on the way down: the plug-in that ran on this thread and, on Windows, the file whose code failed.
void report_crash([[maybe_unused]] void* details) {
    static std::atomic<bool> told{false};
    if (told.exchange(true)) return;
    char text[1200];
#if JUCE_WINDOWS
    wchar_t file[512]{};
    if (const auto* pointers = static_cast<EXCEPTION_POINTERS*>(details)) {
        HMODULE module = nullptr;
        if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                               static_cast<LPCWSTR>(pointers->ExceptionRecord->ExceptionAddress), &module))
            GetModuleFileNameW(module, file, 511);
    }
    char name[1024]{};
    WideCharToMultiByte(CP_UTF8, 0, file, -1, name, sizeof(name) - 1, nullptr, nullptr);
    const int size = std::snprintf(text, sizeof(text), "\ncrash %llu %s\n", static_cast<unsigned long long>(Inside::plugin), name);
    DWORD written = 0;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), text, static_cast<DWORD>(size), &written, nullptr);
#else
    const int size = std::snprintf(text, sizeof(text), "\ncrash %llu \n", static_cast<unsigned long long>(Inside::plugin));
    if (write(1, text, static_cast<size_t>(size)) < 0) return;
#endif
}

// Half of the processor at most, so that the interface and other programs keep running.
int helper_count(int most) {
    const auto wanted = juce::SystemStats::getEnvironmentVariable("AETHERFORGE_THREADS", {});
    if (wanted.isNotEmpty()) return std::clamp(wanted.getIntValue(), 0, 32);
    return std::clamp(static_cast<int>(std::thread::hardware_concurrency()) / 2 - 1, 0, most);
}

// The device waits for the helpers, so they must not wait for other programs. Without the permission it works as well.
void prefer_this_thread() {
#if JUCE_WINDOWS
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
    using Join = HANDLE(WINAPI*)(LPCWSTR, LPDWORD);
    if (const HMODULE library = LoadLibraryExW(L"avrt.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32))
        if (const auto join = reinterpret_cast<Join>(reinterpret_cast<void*>(GetProcAddress(library, "AvSetMmThreadCharacteristicsW")))) {
            DWORD task = 0;
            join(L"Pro Audio", &task);
        }
#else
    sched_param wanted{};
    wanted.sched_priority = 8;
    pthread_setschedparam(pthread_self(), SCHED_RR, &wanted);
#endif
}

struct Stamp { int64_t input, timeline, rolling; };

constexpr int64_t kFeedFrames = 1 << 16, kInputFloats = 1 << 21;

struct Host : juce::AudioIODeviceCallback {
    juce::StreamingSocket socket;
    std::mutex writing, state;
    std::unique_ptr<Pool> pool;  // outlives the device
    juce::AudioDeviceManager devices;
    juce::VST3PluginFormat vst3;
    Recordings recordings;
    Plugins plugins;
    std::map<uint64_t, std::unique_ptr<Editor>> editors;
    std::map<uint64_t, std::shared_ptr<Instance>> instances;
    std::atomic<bool> running{true}, stopped{true};
    std::atomic<int> xruns{0};
    // Exchanged under `swap`, which the audio thread only tries to take.
    juce::SpinLock swap;
    std::shared_ptr<Instance> playing;
    uint64_t playing_id = 0, reported_id = 0;
    std::shared_ptr<Instance> reported;  // the same for the other threads, under `state`
    // Sound that the application computes while it plays, such as the instruments of the sound designer.
    std::vector<float> feed = std::vector<float>(2 * kFeedFrames);
    std::atomic<int64_t> feed_head{0}, feed_tail{0};
    float feed_last[2]{};
    // Recording: the chosen inputs on their way to the application, which writes the files.
    std::vector<float> take = std::vector<float>(kInputFloats);
    std::atomic<int64_t> take_head{0}, take_tail{0};
    std::atomic<int> lost{0};
    std::vector<int> input_channels;
    std::vector<Monitor> monitors;
    int64_t input_frames = 0;
    Fifo<Stamp, 1024> stamps;
    std::mutex reporting;  // one report at a time
    std::thread silent;  // stands in for a sound card on machines without one
    std::atomic<bool> silence{false};
    int first_output = 0, main_output = 0;  // the pair of the mix on the device, and among the open channels
    bool all_outputs = false;
    // A click that leaves through one output and is awaited at one input, to measure the way through a device.
    struct Ping {
        std::vector<float> click, heard;
        int output = 0, input = 0;
        int64_t at = -1;
        bool done = false;
    } ping;
    std::vector<float> mix = std::vector<float>(2 * 16384);
    std::string problem;
    // A driver whose device was unplugged often just stops calling. The reports notice that.
    std::atomic<uint64_t> turns{0};
    std::atomic<double> device_rate{0};  // of the open device, 0 without one
    std::atomic<bool> rate_changed{false}, device_lost{false};

    // ------------------------------------------------------------------ audio thread
    void audioDeviceIOCallbackWithContext(const float* const* inputs, int input_count, float* const* outputs, int channels,
                                          int frames, const juce::AudioIODeviceCallbackContext&) override {
        exchange(inputs, input_count, outputs, channels, frames);
    }
    void exchange(const float* const* inputs, int input_count, float* const* outputs, int channels, int frames) {
        const auto begun = juce::Time::getHighResolutionTicks();
        turns.fetch_add(1, std::memory_order_relaxed);
        for (int c = 0; c < channels; ++c) if (outputs[c]) std::fill_n(outputs[c], frames, 0.f);
        const juce::SpinLock::ScopedLockType guard(swap);  // only ever held to exchange pointers
        if (!input_channels.empty()) store_input(inputs, input_count, frames);
        for (int done = 0; done < frames;) {
            const int n = std::min(frames - done, 16384);
            std::fill_n(mix.data(), 2 * n, 0.f);
            if (playing && playing->engine) {
                Engine& engine = *playing->engine;
                const float* from[256];
                const int count = std::min(input_count, 256);
                for (int c = 0; c < count; ++c) from[c] = inputs[c] + done;
                float* to[256];
                const int open = std::min(channels, 256);
                for (int c = 0; c < open; ++c) to[c] = outputs[c] ? outputs[c] + done : nullptr;
                engine.outputs = to, engine.output_count = open;
                engine.inputs = from, engine.input_count = count, engine.monitors = &monitors, engine.pool = pool.get();
                stopped = engine.process(mix.data(), n) || stopped;
                engine.inputs = nullptr, engine.outputs = nullptr;
            }
            add_feed(n);
            for (int i = 0; i < n; ++i) {
                const float l = std::clamp(mix[2 * i], -1.f, 1.f), r = std::clamp(mix[2 * i + 1], -1.f, 1.f);
                if (channels == 1) outputs[0][done + i] = (l + r) / 2;
                else if (channels > main_output + 1) outputs[main_output][done + i] = l, outputs[main_output + 1][done + i] = r;
            }
            done += n;
        }
        if (ping.at >= 0) play_ping(inputs, input_count, outputs, channels, frames);
        for (int c = 0; c < channels; ++c)
            if (channels > 2 && outputs[c]) for (int i = 0; i < frames; ++i) outputs[c][i] = std::clamp(outputs[c][i], -1.f, 1.f);
        if (playing && playing->engine) {
            const double seconds = juce::Time::highResolutionTicksToSeconds(juce::Time::getHighResolutionTicks() - begun);
            const auto now = static_cast<float>(seconds * playing->rate / frames);
            auto& load = playing->engine->load;
            load.store(std::max(now, load.load(std::memory_order_relaxed) * 0.98f), std::memory_order_relaxed);
        }
    }
    void play_ping(const float* const* inputs, int input_count, float* const* outputs, int channels, int frames) {
        const auto length = static_cast<int64_t>(ping.heard.size());
        for (int i = 0; i < frames && ping.at < length; ++i, ++ping.at) {
            if (ping.at < static_cast<int64_t>(ping.click.size()) && ping.output < channels && outputs[ping.output])
                outputs[ping.output][i] += ping.click[static_cast<size_t>(ping.at)];
            if (ping.input < input_count) ping.heard[static_cast<size_t>(ping.at)] = inputs[ping.input][i];
        }
        if (ping.at >= length) ping.at = -1, ping.done = true;
    }
    void add_feed(int n) {
        const int64_t tail = feed_tail.load(std::memory_order_relaxed);
        const int64_t ready = feed_head.load(std::memory_order_acquire) - tail;
        for (int i = 0; i < n; ++i)
            for (int c = 0; c < 2; ++c) {
                float& last = feed_last[c];
                last = i < ready ? feed[2 * ((tail + i) % kFeedFrames) + c] : std::abs(last) < 1e-5f ? 0.f : last * 0.98f;
                mix[2 * i + c] += last;
            }
        feed_tail.store(tail + std::min<int64_t>(n, std::max<int64_t>(0, ready)), std::memory_order_release);
    }
    void store_input(const float* const* inputs, int count, int frames) {
        const auto width = static_cast<int64_t>(input_channels.size());
        const int64_t head = take_head.load(std::memory_order_relaxed);
        Stamp stamp{input_frames, 0, 0};
        if (playing && playing->engine) {
            const auto& e = *playing->engine;
            stamp = {input_frames, e.cursor.position - std::max<int64_t>(0, e.cursor.preroll) - e.current->latency, e.cursor.playing};
        }
        input_frames += frames;
        if (head + width * frames - take_tail.load(std::memory_order_acquire) > kInputFloats) { ++lost; return; }
        for (int i = 0; i < frames; ++i)
            for (int64_t c = 0; c < width; ++c) {
                const int from = input_channels[static_cast<size_t>(c)];
                take[static_cast<size_t>((head + i * width + c) % kInputFloats)] = from < count ? inputs[from][i] : 0.f;
            }
        take_head.store(head + width * frames, std::memory_order_release);
        stamps.push(stamp);
    }
    void audioDeviceAboutToStart(juce::AudioIODevice* device) override {
        const double wanted = device_rate;
        if (wanted > 0 && device->getCurrentSampleRate() != wanted) rate_changed = true;
    }
    void audioDeviceStopped() override {}
    void audioDeviceError(const juce::String& message) override {
        const std::scoped_lock guard(state);
        problem = message.toStdString();
    }

    // ------------------------------------------------------------------ messages
    void send(uint32_t id, uint8_t status, const std::vector<uint8_t>& payload) {
        Writer head;
        head.put<uint32_t>(static_cast<uint32_t>(payload.size())).put(id).put(status);
        head.bytes(payload.data(), payload.size());
        const std::scoped_lock guard(writing);
        for (size_t sent = 0; sent < head.data.size();) {
            const int n = socket.write(head.data.data() + sent, static_cast<int>(std::min<size_t>(head.data.size() - sent, 1 << 20)));
            if (n <= 0) { running = false; return; }
            sent += static_cast<size_t>(n);
        }
    }

    bool receive(void* data, size_t size) {
        for (size_t got = 0; got < size;) {
            const int n = socket.read(static_cast<char*>(data) + got, static_cast<int>(std::min<size_t>(size - got, 1 << 20)), true);
            if (n <= 0) return false;
            got += static_cast<size_t>(n);
        }
        return true;
    }

    std::shared_ptr<Instance> instance(uint64_t id) {
        const std::scoped_lock guard(state);
        const auto found = instances.find(id);
        if (found == instances.end()) throw std::runtime_error("Unknown engine instance");
        return found->second;
    }

    void attach(uint64_t id, std::shared_ptr<Instance> next) {
        {
            const std::scoped_lock guard(state);
            reported = next, reported_id = id;
        }
        const juce::SpinLock::ScopedLockType guard(swap);
        std::swap(playing, next);
        playing_id = id, stopped = false;
    }

    Writer handle(int request, Reader& in) {
        Writer out;
        switch (request) {
            case kCreate: {
                const auto id = in.id();
                const int rate = in.integer();
                auto high = in.list<float>(), low = in.list<float>();
                auto made = std::make_shared<Instance>(rate, std::move(high), std::move(low), recordings, plugins);
                const std::scoped_lock guard(state);
                instances[id] = std::move(made);
                break;
            }
            case kClose: {
                const auto id = in.id();
                if (playing_id == id) attach(0, nullptr);
                std::shared_ptr<Instance> gone;
                const std::scoped_lock guard(state);
                gone = std::move(instances[id]);
                instances.erase(id);
                break;
            }
            case kEvents: { auto i = instance(in.id()); i->read_events(in); break; }
            case kResponse: { auto i = instance(in.id()); i->read_ir(in); break; }
            case kSamples: { auto i = instance(in.id()); i->read_samples(in); break; }
            case kWavetableFile: { auto i = instance(in.id()); i->read_table(in); break; }
            case kDrop: { auto i = instance(in.id()); i->read_drop(in); break; }
            case kGraph: { auto i = instance(in.id()); i->read_graph(in); break; }
            case kCommand: { auto i = instance(in.id()); i->command(in); break; }
            case kRender: render(in); break;
            case kPlay: { const auto id = in.id(); attach(id, instance(id)); break; }
            case kHalt: attach(0, nullptr); break;
            case kFeed: {
                const auto audio = in.list<float>();
                const int64_t head = feed_head.load(std::memory_order_relaxed), n = static_cast<int64_t>(audio.size() / 2);
                if (head + n - feed_tail.load(std::memory_order_acquire) > kFeedFrames) throw std::runtime_error("Too much audio at once");
                for (int64_t i = 0; i < n; ++i)
                    for (int c = 0; c < 2; ++c) feed[static_cast<size_t>(2 * ((head + i) % kFeedFrames) + c)] = audio[static_cast<size_t>(2 * i + c)];
                feed_head.store(head + n, std::memory_order_release);
                out.put<int64_t>(head + n - feed_tail.load(std::memory_order_acquire));
                break;
            }
            case kFeedStop: {
                const juce::SpinLock::ScopedLockType guard(swap);
                feed_tail.store(feed_head.load());
                break;
            }
            case kInput: {
                std::shared_ptr<Instance> target;
                if (const auto id = in.id()) target = instance(id);
                std::vector<int> channels;
                for (auto c : in.list<int64_t>()) channels.push_back(static_cast<int>(std::clamp<int64_t>(c, 0, 255)));
                std::vector<Monitor> heard;
                for (auto n = in.count(32); n--;) {
                    const auto strip = in.id();
                    const int left = in.integer(), right = in.integer();
                    const auto gain = static_cast<float>(in.real());
                    if (left < 0 || right < 0 || !target) throw std::runtime_error("Invalid input");
                    const std::scoped_lock guard(target->lock);
                    if (auto owned = target->strips[strip].lock()) heard.push_back({owned, left, right, gain});
                }
                if (channels.size() > 64) throw std::runtime_error("Too many inputs");
                const juce::SpinLock::ScopedLockType guard(swap);
                std::swap(input_channels, channels), std::swap(monitors, heard);
                take_tail.store(take_head.load()), lost = 0, input_frames = 0;
                break;
            }
            case kDevices: out.text(on_message_thread([&] { return list_devices(); })); break;
            case kDescribe: out.text(on_message_thread([&] { return describe(in, false); })); break;
            case kPanel: out.text(on_message_thread([&] { return describe(in, true); })); break;
            case kDevice: out.text(on_message_thread([&] { return open_device(in); })); break;
            case kPluginScan: out.text(on_message_thread([&] { return scan(in.text()); })); break;
            case kPluginLoad: out.text(on_message_thread([&] { return load_plugin(in); })); break;
            case kPluginState: {
                const auto id = in.id();
                auto plugin = plugins.get(id);
                const auto data = in.list<uint8_t>();
                on_message_thread([&] {
                    const Inside mark(id);
                    if (!data.empty()) plugin->setStateInformation(data.data(), static_cast<int>(data.size()));
                    juce::MemoryBlock block;
                    plugin->getStateInformation(block);
                    out.put<int64_t>(static_cast<int64_t>(block.getSize()));
                    out.bytes(block.getData(), block.getSize());
                    out.put<int64_t>(plugin->getLatencySamples());  // the settings may have changed it
                    return 0;
                });
                break;
            }
            case kPluginProgram: {
                const auto id = in.id();
                const int program = in.integer();
                auto plugin = plugins.get(id);
                on_message_thread([&] {
                    const Inside mark(id);
                    if (program < 0 || program >= plugin->getNumPrograms()) throw std::runtime_error("Unknown setting");
                    plugin->setCurrentProgram(program);
                    return 0;
                });
                break;
            }
            case kPluginParameters: {
                const auto id = in.id();
                auto plugin = plugins.get(id);
                const Inside mark(id);
                const auto wanted = in.count(16);
                for (size_t i = 0; i < wanted; ++i) {
                    const auto index = in.integer();
                    const double value = in.real();  // a negative one only asks
                    auto* p = plugin->getParameters()[index];
                    if (p && value >= 0) p->setValue(static_cast<float>(std::min(value, 1.0)));
                    out.put<double>(p ? p->getValue() : 0.0);
                }
                break;
            }
            case kPluginEditor: {
                const auto id = in.id();
                const bool open = in.flag();
                auto plugin = plugins.get(id);
                on_message_thread([&] {
                    const Inside mark(id);
                    if (!open) editors.erase(id);
                    else if (auto& window = editors[id]) window->toFront(true);
                    else window = std::make_unique<Editor>(*plugin, [this, id] {
                        juce::MessageManager::callAsync([this, id] { editors.erase(id); });
                    });
                    return 0;
                });
                break;
            }
            case kPluginDrop: {
                const auto id = in.id();
                std::shared_ptr<juce::AudioPluginInstance> gone;
                std::unique_ptr<Watch> watch;
                {
                    const std::scoped_lock guard(plugins.lock);
                    if (auto found = plugins.watches.find(id); found != plugins.watches.end()) watch = std::move(found->second), plugins.watches.erase(found);
                    if (auto found = plugins.loaded.find(id); found != plugins.loaded.end()) gone = found->second, plugins.loaded.erase(found);
                }
                on_message_thread([&] { editors.erase(id); watch.reset(); gone.reset(); return 0; });  // its library must not go while messages for it run
                break;
            }
            case kListen: {  // the output since a frame count, for the meters
                auto target = instance(in.id());
                const int64_t since = in.whole();
                const int64_t head = target->engine ? target->engine->scope_head.load(std::memory_order_acquire) : 0;
                const int64_t first = std::clamp<int64_t>(since, std::max<int64_t>(0, head - kScope / 2), head);
                out.put(head).put<int64_t>(2 * (head - first));
                for (int64_t i = first; i < head; ++i)
                    for (int c = 0; c < 2; ++c) out.put(target->engine->scope[2 * (i % kScope) + c].load(std::memory_order_relaxed));
                break;
            }
            case kInspect: { auto i = instance(in.id()); const auto node = in.id(); i->inspect(node, in.integer(), out); break; }
            case kAdvance: advance(in, out); break;
            case kPing: {  // begins with a click, without one it asks for what was heard
                Ping next;
                next.output = std::clamp(in.integer(), 0, 255), next.input = std::clamp(in.integer(), 0, 255);
                next.heard.resize(static_cast<size_t>(std::clamp<int64_t>(in.whole(), 0, 1 << 18)));
                next.click = in.list<float>();
                const bool begins = !next.click.empty();
                if (begins) next.at = 0;
                {
                    const juce::SpinLock::ScopedLockType guard(swap);
                    if (begins || ping.done) std::swap(ping, next);
                }
                if (begins || !next.done) next.heard.clear();
                out.put<int64_t>(static_cast<int64_t>(next.heard.size()));
                out.bytes(next.heard.data(), next.heard.size() * sizeof(float));
                break;
            }
            case kLatency: {
                const int kind = in.integer(), rate = in.integer(), option = in.integer();
                out.put<int64_t>(effect_latency(kind, rate, option));
                break;
            }
            default: throw std::runtime_error("Unknown request");
        }
        return out;
    }

    void render(Reader& in) {
        auto target = instance(in.id());
        const auto path = in.text();
        const int64_t skip = in.whole(), frames = in.whole();
        const int solo = in.integer();
        const int64_t transport_end = in.left ? in.whole() : -1;
        if (!target->engine || skip < 0 || frames < 0) throw std::runtime_error("Nothing to render");
        if (solo >= static_cast<int>(target->latest->tracks.size())) throw std::runtime_error("Unknown track");
        juce::FileOutputStream file(juce::File(juce::String::fromUTF8(path.c_str())));
        if (file.failedToOpen()) throw std::runtime_error("Cannot write " + path);
        file.setPosition(0), file.truncate();
        Engine& engine = *target->engine;
        engine.solo = solo;
        engine.transport_end = transport_end;
        // Ask after restoring the patch. A quiet gap can be followed by another echo,
        // so inspect the entire declared tail, clipping only excess silence at the end.
        int64_t limit = frames;
        if (transport_end >= 0 && transport_end <= frames) {
            const auto seconds = [](const Node* node) {
                const auto* hosted = dynamic_cast<const PluginNode*>(node);
                if (!hosted) return 0.0;
                const double tail = hosted->plugin->getTailLengthSeconds();
                return tail > 0 ? std::min(60.0, tail) : 0.0;
            };
            for (const auto& track : target->latest->tracks) {
                if (!track.plugin) continue;
                double tail = seconds(track.plugin);
                for (const auto& effect : track.effects) tail += seconds(effect.node);
                int64_t end = transport_end;
                if (track.events)
                    for (const auto& e : track.events->list) end = std::max(end, e.start + e.gate);
                limit = std::max(limit, std::min(frames, end) + static_cast<int64_t>(std::ceil(engine.rate * std::min(60.0, tail))));
            }
        }
        Pool helpers(helper_count(7), true, [] {});
        engine.pool = &helpers;
        std::vector<float> block(2 * 1024);
        int64_t keep = frames;
        for (int64_t done = -skip; done < limit;) {
            const int64_t n = done < 0 ? std::min<int64_t>(1024, -done) : std::min<int64_t>(1024, limit - done);
            engine.process(block.data(), n);
            if (done >= 0 && !file.write(block.data(), static_cast<size_t>(2 * n) * sizeof(float))) throw std::runtime_error("The disk is full");
            if (done + n > frames) {
                for (int64_t i = n - 1; i >= 0 && done + i >= frames; --i) {
                    if (std::max(std::abs(block[2 * i]), std::abs(block[2 * i + 1])) > 1.e-5f) {
                        keep = std::min(limit, done + i + 1 + engine.rate / 20);
                        break;
                    }
                }
            }
            done += n;
        }
        if (keep < limit && (!file.setPosition(keep * 8) || file.truncate().failed()))
            throw std::runtime_error("Cannot trim the rendered audio");
        file.flush();
    }

    // ------------------------------------------------------------------ message thread
    std::string list_devices() {
        juce::Array<juce::var> list;
        for (auto* type : devices.getAvailableDeviceTypes()) {
            type->scanForDevices();
            for (const bool input : {false, true}) {
                const auto names = type->getDeviceNames(input);
                const int standard = type->getDefaultDeviceIndex(input);
                for (int i = 0; i < names.size(); ++i) {
                    auto* entry = new juce::DynamicObject;
                    entry->setProperty("driver", type->getTypeName()), entry->setProperty("name", names[i]);
                    entry->setProperty("input", input), entry->setProperty("default", i == standard);
                    list.add(juce::var(entry));
                }
            }
        }
        return juce::JSON::toString(juce::var(list), true).toStdString();
    }

    // What a device offers. A driver such as ASIO allows one user, so an open device answers for itself.
    std::string describe(Reader& in, bool panel) {
        const auto driver = juce::String::fromUTF8(in.text().c_str()), name = juce::String::fromUTF8(in.text().c_str());
        const bool input = in.flag();
        auto* device = devices.getCurrentAudioDevice();
        std::unique_ptr<juce::AudioIODevice> owned;
        const auto setup = devices.getAudioDeviceSetup();
        if (!device || device->getTypeName() != driver || (input ? setup.inputDeviceName : setup.outputDeviceName) != name) {
            device = nullptr;
            for (auto* type : devices.getAvailableDeviceTypes())
                if (type->getTypeName() == driver) {
                    type->scanForDevices();
                    owned.reset(input ? type->createDevice({}, name) : type->createDevice(name, {}));
                    device = owned.get();
                }
        }
        if (!device) throw std::runtime_error("The device does not answer. Is it connected?");
        if (panel && !device->showControlPanel()) throw std::runtime_error("The driver has no control panel.");
        auto* result = new juce::DynamicObject;
        const juce::var value(result);
        juce::Array<juce::var> sizes;
        for (int s : device->getAvailableBufferSizes()) sizes.add(s);
        result->setProperty("channels", input ? device->getInputChannelNames() : device->getOutputChannelNames());
        result->setProperty("buffers", sizes), result->setProperty("panel", device->hasControlPanel());
        result->setProperty("standard", device->getDefaultBufferSize());
        return juce::JSON::toString(value, true).toStdString();
    }

    std::string open_device(Reader& in) {
        if (!pool) pool = std::make_unique<Pool>(helper_count(4), false, prefer_this_thread);
        const auto driver = juce::String::fromUTF8(in.text().c_str()), name = juce::String::fromUTF8(in.text().c_str());
        const auto input = juce::String::fromUTF8(in.text().c_str());
        const double rate = in.real();
        const int size = in.integer();
        const int first = in.integer();
        const bool wide = in.flag();  // every output, for hardware inserts
        {
            const std::scoped_lock guard(state);
            problem.clear();
        }
        auto* current = devices.getCurrentAudioDevice();
        const double open_rate = device_rate.exchange(0);
        stop_silent();
        if (driver == "Silent" || driver == "Manual") {
            devices.removeAudioCallback(this);
            devices.closeAudioDevice();
            const int block = size ? size : 256;
            all_outputs = wide, main_output = 0;
            device_lost = rate_changed = false;
            if (driver == "Silent") device_rate = rate, silence = true, silent = std::thread([this, rate, block] { run_silently(rate, block); });
            auto* answer = new juce::DynamicObject;
            const juce::var described(answer);
            answer->setProperty("driver", driver), answer->setProperty("name", driver), answer->setProperty("rate", rate);
            answer->setProperty("buffer", block), answer->setProperty("latency", 0), answer->setProperty("input_latency", 0);
            answer->setProperty("open_outputs", wide ? kManualOutputs : 2);
            return juce::JSON::toString(described, true).toStdString();
        }
        const bool same = current && current->isOpen() && (driver.isEmpty() || current->getTypeName() == driver) &&
            (name.isEmpty() || current->getName() == name) && current->getCurrentSampleRate() == rate &&
            (size == 0 || current->getCurrentBufferSizeSamples() == size) && first == first_output && wide == all_outputs &&
            devices.getAudioDeviceSetup().inputDeviceName == input && open_rate > 0 && !device_lost;
        if (rate == 0) {
            devices.removeAudioCallback(this);
            devices.closeAudioDevice();
        } else if (!same) {
            devices.removeAudioCallback(this);
            devices.closeAudioDevice();
            const auto& types = devices.getAvailableDeviceTypes();
            if (driver.isNotEmpty()) devices.setCurrentAudioDeviceType(driver, true);
            else if (types.size()) devices.setCurrentAudioDeviceType(types[0]->getTypeName(), true);
            juce::AudioDeviceManager::AudioDeviceSetup setup;
            if (auto* type = devices.getCurrentDeviceTypeObject()) {
                type->scanForDevices();
                const auto names = type->getDeviceNames(false);
                setup.outputDeviceName = name.isNotEmpty() ? name : names[type->getDefaultDeviceIndex(false)];
                if (name.isNotEmpty() && !names.contains(name)) throw std::runtime_error("Output unavailable: " + name.toStdString());
            }
            if (input.isNotEmpty()) setup.inputDeviceName = input, setup.inputChannels.setRange(0, 64, true);
            setup.sampleRate = rate, setup.bufferSize = size;
            setup.useDefaultInputChannels = setup.useDefaultOutputChannels = false;
            setup.outputChannels.setRange(wide ? 0 : first, wide ? 64 : 2, true);
            const auto error = devices.initialise(input.isEmpty() ? 0 : 64, 256, nullptr, false, {}, &setup);
            current = devices.getCurrentAudioDevice();
            if (error.isNotEmpty() || !current) throw std::runtime_error(error.isNotEmpty() ? error.toStdString() : "No audio output found");
            first_output = first, all_outputs = wide, main_output = wide ? first : 0;
            if (wide && main_output + 2 > current->getActiveOutputChannels().countNumberOfSetBits()) main_output = 0;
            devices.addAudioCallback(this);
        }
        if (rate != 0) {
            device_lost = rate_changed = false;
            if (auto* device = devices.getCurrentAudioDevice()) device_rate = device->getCurrentSampleRate();
        }
        auto* result = new juce::DynamicObject;
        const juce::var value(result);
        if (auto* device = devices.getCurrentAudioDevice()) {
            result->setProperty("driver", device->getTypeName()), result->setProperty("name", device->getName());
            result->setProperty("rate", device->getCurrentSampleRate()), result->setProperty("buffer", device->getCurrentBufferSizeSamples());
            result->setProperty("latency", device->getOutputLatencyInSamples());
            result->setProperty("input_latency", device->getInputLatencyInSamples()), result->setProperty("inputs", device->getInputChannelNames());
            result->setProperty("panel", device->hasControlPanel());
            result->setProperty("channels", device->getOutputChannelNames());
            juce::Array<juce::var> sizes, rates;
            for (int s : device->getAvailableBufferSizes()) sizes.add(s);
            for (double r : device->getAvailableSampleRates()) rates.add(r);
            result->setProperty("buffers", sizes), result->setProperty("rates", rates);
        }
        return juce::JSON::toString(value, true).toStdString();
    }

    std::string scan(const std::string& path) {
        juce::OwnedArray<juce::PluginDescription> found;
        vst3.findAllTypesForFile(found, juce::String::fromUTF8(path.c_str()));
        juce::Array<juce::var> list;
        for (auto* d : found) {
            auto* entry = new juce::DynamicObject;
            entry->setProperty("name", d->name), entry->setProperty("maker", d->manufacturerName);
            entry->setProperty("instrument", d->isInstrument), entry->setProperty("uid", juce::String::toHexString(d->uniqueId));
            entry->setProperty("category", d->category), entry->setProperty("version", d->version);
            list.add(juce::var(entry));
        }
        return juce::JSON::toString(juce::var(list), true).toStdString();
    }

    std::string load_plugin(Reader& in) {
        const auto id = in.id();
        const Inside mark(id);
        const auto path = juce::String::fromUTF8(in.text().c_str()), uid = juce::String::fromUTF8(in.text().c_str());
        const double rate = in.real();
        const bool offline = in.flag();
        juce::OwnedArray<juce::PluginDescription> found;
        juce::PluginDescription* wanted = nullptr;
        juce::String error;
        const auto create = [&](const juce::String& file) {
            found.clear(), wanted = nullptr;
            vst3.findAllTypesForFile(found, file);
            for (auto* d : found) if (!wanted || juce::String::toHexString(d->uniqueId) == uid) wanted = d;
            return wanted ? vst3.createInstanceFromDescription(*wanted, rate, kQuantum, error) : nullptr;
        };
        auto made = create(path);
        if (!found.isEmpty() && !made)  // The binary may write the name in another way than the description in its bundle.
            for (const auto& file : juce::File(path).getChildFile("Contents").findChildFiles(juce::File::findFiles, true, "*.vst3"))
                if (!made) made = create(file.getFullPathName());
        if (!wanted) throw std::runtime_error("No VST3 plug-in in " + path.toStdString());
        if (!made) throw std::runtime_error(error.toStdString());
        // The last graph that contains a plug-in may go on any thread, the plug-in itself only on this one.
        std::shared_ptr<juce::AudioPluginInstance> plugin(made.release(), [](juce::AudioPluginInstance* p) {
            if (juce::MessageManager::existsAndIsCurrentThread()) delete p;
            else juce::MessageManager::callAsync([p] { delete p; });
        });
        plugin->enableAllBuses();
        auto layout = plugin->getBusesLayout();
        for (auto* buses : {&layout.inputBuses, &layout.outputBuses})
            if (!buses->isEmpty()) buses->getReference(0) = juce::AudioChannelSet::stereo();
        if (layout != plugin->getBusesLayout() && plugin->checkBusesLayoutSupported(layout)) plugin->setBusesLayout(layout);
        plugin->setNonRealtime(offline);
        plugin->prepareToPlay(rate, kQuantum);
        auto* result = new juce::DynamicObject;
        const juce::var value(result);
        result->setProperty("name", plugin->getName()), result->setProperty("latency", plugin->getLatencySamples());
        result->setProperty("instrument", wanted->isInstrument);
        result->setProperty("sidechain", !wanted->isInstrument && plugin->getBusCount(true) > 1 && plugin->getChannelCountOfBus(true, 1) > 0);
        juce::Array<juce::var> programs;
        for (int i = 0, n = std::min(1024, plugin->getNumPrograms()); n > 1 && i < n; ++i) programs.add(plugin->getProgramName(i));
        result->setProperty("programs", programs);
        juce::Array<juce::var> outputs;  // as PluginNode counts them
        for (int i = 0; wanted->isInstrument && i < plugin->getBusCount(false); ++i)
            if (plugin->getChannelCountOfBus(false, i) > 0) outputs.add(plugin->getBus(false, i)->getName());
        result->setProperty("outputs", outputs);
        juce::Array<juce::var> parameters;
        for (auto* p : plugin->getParameters()) {
            auto* entry = new juce::DynamicObject;
            entry->setProperty("name", p->getName(100)), entry->setProperty("value", p->getValue());
            const auto* hosted = dynamic_cast<juce::HostedAudioProcessorParameter*>(p);
            entry->setProperty("id", hosted ? hosted->getParameterID() : juce::String(p->getParameterIndex()));
            entry->setProperty("automatable", p->isAutomatable());
            parameters.add(juce::var(entry));
        }
        result->setProperty("parameters", parameters);
        const std::scoped_lock guard(plugins.lock);
        if (!offline) plugins.watches[id] = std::make_unique<Watch>(plugin);
        plugins.loaded[id] = std::move(plugin);
        return juce::JSON::toString(value, true).toStdString();
    }

    // ------------------------------------------------------------------ threads
    void listen() {
        while (running) {
            uint32_t head[3];  // length, id, request
            if (!receive(head, sizeof(head)) || head[0] > kMaxMessage) break;
            auto body = std::make_shared<std::vector<uint8_t>>(head[0]);
            if (!receive(body->data(), body->size())) break;
            const auto id = head[1];
            const int request = static_cast<int>(head[2]);
            auto work = [this, body, id, request] {
                Writer answer;
                uint8_t status = 0;
                try {
                    Reader in(body->data(), body->size());
                    answer = handle(request, in);
                } catch (const std::exception& e) {
                    status = 1, answer = {};
                    answer.text(e.what());
                }
                if (id || status) send(id, status, answer.data);
            };
            if (request == kRender) std::thread(work).detach();  // a bounce does not hold up playback
            else work();
        }
        running = false;
        juce::MessageManager::callAsync([] { juce::MessageManager::getInstance()->stopDispatchLoop(); });
    }

    void send_input() {
        int64_t width;
        {
            const juce::SpinLock::ScopedLockType guard(swap);
            width = static_cast<int64_t>(input_channels.size());
        }
        if (!width) return;
        Stamp stamp{};
        bool any = false;
        while (stamps.pop(stamp)) any = true;
        const int64_t tail = take_tail.load(std::memory_order_relaxed), ready = take_head.load(std::memory_order_acquire) - tail;
        if (!any || ready <= 0 || ready % width) return;
        std::vector<float> block(static_cast<size_t>(ready));
        for (int64_t i = 0; i < ready; ++i) block[static_cast<size_t>(i)] = take[static_cast<size_t>((tail + i) % kInputFloats)];
        take_tail.store(tail + ready, std::memory_order_release);
        Writer out;
        out.put(stamp.input).put(stamp.timeline).put(stamp.rolling).put<int64_t>(lost.exchange(0)).put(width).put(ready);
        out.bytes(block.data(), block.size() * sizeof(float));
        send(0, 2, out.data);
    }

    void send_touches() {
        Writer out;
        {
            const std::scoped_lock guard(plugins.lock);
            for (auto& [id, watch] : plugins.watches)
                watch->collect([&, key = id](int what, int control, double value) {
                    out.put(key).put<int64_t>(what).put<int64_t>(control).put(value);
                });
        }
        if (!out.data.empty()) send(0, 4, out.data);
    }

    // Runs in place of a driver, so that the engine also works on machines without a sound card.
    void run_silently(double rate, int size) {
        prefer_this_thread();
        std::vector<float> left(static_cast<size_t>(size)), right(static_cast<size_t>(size));
        float* outputs[] = {left.data(), right.data()};
        auto due = std::chrono::steady_clock::now();
        while (silence) {
            exchange(nullptr, 0, outputs, 2, size);
            due += std::chrono::duration_cast<std::chrono::steady_clock::duration>(std::chrono::duration<double>(size / rate));
            std::this_thread::sleep_until(due);
        }
    }

    // The device "Manual" only runs on request, so that a test decides what is played and recorded when.
    void advance(Reader& in, Writer& out) {
        constexpr int kPart = 128;
        const auto frames = static_cast<int>(std::clamp<int64_t>(in.whole(), 0, 1 << 24));
        const int width = std::clamp(in.integer(), 0, 256);
        const auto sound = in.list<float>();
        if (sound.size() != static_cast<size_t>(width) * static_cast<size_t>(frames)) throw std::runtime_error("The input does not fit");
        std::vector<std::vector<float>> source(static_cast<size_t>(width), std::vector<float>(kPart));
        std::vector<const float*> inputs;
        for (auto& channel : source) inputs.push_back(channel.data());
        const int open = all_outputs ? kManualOutputs : 2;
        float played[kManualOutputs][kPart];
        float* outputs[kManualOutputs];
        for (int c = 0; c < kManualOutputs; ++c) outputs[c] = played[c];
        out.put<int64_t>(open * static_cast<int64_t>(frames));
        for (int done = 0; done < frames;) {
            const int n = std::min(kPart, frames - done);
            for (int c = 0; c < width; ++c)
                for (int i = 0; i < n; ++i) source[static_cast<size_t>(c)][static_cast<size_t>(i)] = sound[static_cast<size_t>((done + i) * width + c)];
            exchange(inputs.data(), width, outputs, open, n);
            for (int i = 0; i < n; ++i) for (int c = 0; c < open; ++c) out.put(played[c][i]);
            done += n;
            if (done % (64 * kPart) == 0) report_now(false);
        }
        report_now(false);
    }

    void stop_silent() {
        silence = false;
        if (silent.joinable()) silent.join();
    }

    void report() {
        uint64_t seen = 0;
        int still = 0;
        for (int tick = 0; running; ++tick) {
            std::this_thread::sleep_for(std::chrono::milliseconds(16));
            report_now(tick % 6 == 0);
            const uint64_t now = turns.load(std::memory_order_relaxed);
            still = now == seen && device_rate > 0 ? still + 1 : 0;  // ticks, because a sleeping computer is no fault
            seen = now;
            if (still >= 180 || (rate_changed && device_rate > 0)) still = 0, report_loss();
        }
    }

    void report_loss() {
        device_lost = true;
        device_rate = 0;
        Writer out;
        {
            const std::scoped_lock guard(state);
            out.text(rate_changed ? "The sample rate of the audio device was changed." :
                     problem.empty() ? "The audio device stopped responding." : "The audio device stopped: " + problem);
        }
        send(0, 3, out.data);
    }

    void report_now(bool ahead) {
        const std::scoped_lock turn(reporting);
        std::shared_ptr<Instance> now;
        uint64_t id;
        {
            const std::scoped_lock guard(state);
            now = reported, id = reported_id;
        }
        send_input();
        send_touches();
        if (!now || !now->engine) return;
        if (ahead) now->look_ahead();
        Reading reading{};
        now->engine->read(reading);
        auto* device = devices.getCurrentAudioDevice();
        reading.underruns = device ? static_cast<uint64_t>(std::max(0, device->getXRunCount())) : 0;
        reading.finished = stopped;
        Writer out;
        out.put(id);
        out.bytes(&reading, sizeof(reading));
        send(0, 0, out.data);
    }
};
} // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        std::cerr << "This program is started by Tapemouth." << std::endl;
        return 2;
    }
#if JUCE_WINDOWS
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX);  // a crash is reported by the application
#endif
    juce::SystemStats::setApplicationCrashHandler(report_crash);
    std::set_terminate([] { report_crash(nullptr); std::_Exit(3); });
    std::string token;
    std::getline(std::cin, token);
    juce::ScopedJuceInitialiser_GUI gui;
    Host host;
    if (!host.socket.connect("127.0.0.1", std::atoi(argv[1]), 5000)) return 1;
    Writer hello;
    hello.put(kMagic);
    hello.bytes(token.data(), token.size());
    host.socket.write(hello.data.data(), static_cast<int>(hello.data.size()));
    std::thread listener([&] { host.listen(); }), reporter([&] { host.report(); });
    juce::MessageManager::getInstance()->runDispatchLoop();
    host.running = false;
    host.stop_silent();
    host.devices.removeAudioCallback(&host);
    host.devices.closeAudioDevice();
    host.socket.close();
    listener.join(), reporter.join();
    host.editors.clear();
    std::cout.flush();
    std::_Exit(0);  // foreign plug-ins must not hold up the end
}

// The audio engine of Tapemouth. It runs as its own process: a crashing plug-in ends the sound, not the
// application, which starts the engine again and sends the project once more.
#include <fstream>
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
    kFeed, kFeedStop, kInput, kDescribe, kPanel, kListen, kAdvance, kSamples, kWavetableFile, kPluginProgram, kInspect,
    kRecordStart, kRecordStop, kPatch, kPerf, kPing
};
constexpr uint32_t kMagic = 0x41455247;
constexpr uint32_t kProtocolVersion = 5;
constexpr int kManualOutputs = 6;  // of the device "Manual" when all are open
constexpr size_t kMaxMessage = size_t(1) << 30;

struct HostView : juce::Component {
    static constexpr int kBarHeight = 28;
    juce::AudioPluginInstance& plugin;
    juce::DocumentWindow& window;
    juce::Component* editor = nullptr;
    juce::TextButton ab_button{"A"}, load_button{"Load…"}, save_button{"Save…"}, pin_button{"Pin"};
    juce::Label pdc_label;
    juce::MemoryBlock state_a, state_b;
    bool using_b = false;
    std::unique_ptr<juce::FileChooser> chooser;

    HostView(juce::AudioPluginInstance& p, juce::DocumentWindow& w, juce::Component* e)
        : plugin(p), window(w), editor(e) {
        plugin.getStateInformation(state_a);
        state_b = state_a;
        for (auto* b : {&ab_button, &load_button, &save_button, &pin_button}) {
            b->setColour(juce::TextButton::buttonColourId, juce::Colour(0xff2c2c30));
            b->setColour(juce::TextButton::textColourOffId, juce::Colour(0xffe0e0e4));
            addAndMakeVisible(*b);
        }
        pin_button.setClickingTogglesState(true);
        pin_button.setColour(juce::TextButton::buttonOnColourId, juce::Colour(0xff3a6ea5));
        pdc_label.setJustificationType(juce::Justification::centredRight);
        pdc_label.setColour(juce::Label::textColourId, juce::Colour(0xffa3a3a8));
        pdc_label.setFont(juce::FontOptions(11.5f));
        update_pdc();
        addAndMakeVisible(pdc_label);

        ab_button.onClick = [this] {
            if (using_b) {
                plugin.getStateInformation(state_b);
                if (state_a.getSize() > 0) plugin.setStateInformation(state_a.getData(), static_cast<int>(state_a.getSize()));
                using_b = false;
                ab_button.setButtonText("A");
            } else {
                plugin.getStateInformation(state_a);
                if (state_b.getSize() > 0) plugin.setStateInformation(state_b.getData(), static_cast<int>(state_b.getSize()));
                using_b = true;
                ab_button.setButtonText("B");
            }
            update_pdc();
        };
        load_button.onClick = [this] {
            chooser = std::make_unique<juce::FileChooser>("Load Preset", juce::File{}, "*.vstpreset;*.fxp;*.bin");
            chooser->launchAsync(juce::FileBrowserComponent::openMode | juce::FileBrowserComponent::canSelectFiles,
                [this](const juce::FileChooser& fc) {
                    const auto file = fc.getResult();
                    if (!file.existsAsFile()) return;
                    juce::MemoryBlock data;
                    if (file.loadFileAsData(data) && data.getSize() > 0) {
                        plugin.setStateInformation(data.getData(), static_cast<int>(data.getSize()));
                        update_pdc();
                    }
                });
        };
        save_button.onClick = [this] {
            chooser = std::make_unique<juce::FileChooser>("Save Preset", juce::File::getSpecialLocation(juce::File::userDocumentsDirectory)
                .getChildFile(plugin.getName() + ".vstpreset"), "*.vstpreset");
            chooser->launchAsync(juce::FileBrowserComponent::saveMode | juce::FileBrowserComponent::canSelectFiles
                | juce::FileBrowserComponent::warnAboutOverwriting,
                [this](const juce::FileChooser& fc) {
                    const auto file = fc.getResult();
                    if (file == juce::File{}) return;
                    juce::MemoryBlock data;
                    plugin.getStateInformation(data);
                    file.replaceWithData(data.getData(), data.getSize());
                });
        };
        pin_button.onClick = [this] {
            window.setAlwaysOnTop(pin_button.getToggleState());
        };

        addAndMakeVisible(editor);
        setSize(std::max(320, editor->getWidth()), editor->getHeight() + kBarHeight);
    }

    void update_pdc() {
        const int lat = plugin.getLatencySamples();
        const double sr = plugin.getSampleRate() > 0 ? plugin.getSampleRate() : 48000.0;
        const double ms = lat * 1000.0 / sr;
        pdc_label.setText(lat > 0 ? juce::String(lat) + " smp (" + juce::String(ms, 1) + " ms)" : "0 smp", juce::dontSendNotification);
    }

    void paint(juce::Graphics& g) override {
        g.fillAll(juce::Colour(0xff1e1e22));
        g.setColour(juce::Colour(0xff34343a));
        g.drawHorizontalLine(kBarHeight - 1, 0.f, static_cast<float>(getWidth()));
    }

    void resized() override {
        int x = 6;
        ab_button.setBounds(x, 4, 34, kBarHeight - 8); x += 40;
        load_button.setBounds(x, 4, 54, kBarHeight - 8); x += 60;
        save_button.setBounds(x, 4, 54, kBarHeight - 8); x += 60;
        pin_button.setBounds(getWidth() - 44, 4, 38, kBarHeight - 8);
        pdc_label.setBounds(x, 4, std::max(0, getWidth() - 50 - x), kBarHeight - 8);
        if (editor) editor->setBounds(0, kBarHeight, getWidth(), std::max(1, getHeight() - kBarHeight));
    }

    void childBoundsChanged(juce::Component* child) override {
        if (child == editor && editor != nullptr)
            setSize(std::max(320, editor->getWidth()), editor->getHeight() + kBarHeight);
    }
};

struct Editor : juce::DocumentWindow, juce::KeyListener {
    std::function<void()> closed;
    std::function<void(int64_t)> on_shortcut;
    Editor(juce::AudioPluginInstance& plugin, std::function<void()> done, std::function<void(int64_t)> shortcut = {})
        : DocumentWindow(plugin.getName(), juce::Colours::darkgrey, closeButton | minimiseButton),
          closed(std::move(done)), on_shortcut(std::move(shortcut)) {
        setUsingNativeTitleBar(true);
        auto* editor = plugin.hasEditor() ? plugin.createEditorAndMakeActive() : nullptr;
        if (!editor) editor = new juce::GenericAudioProcessorEditor(plugin);
        auto* host_view = new HostView(plugin, *this, editor);
        setContentOwned(host_view, true);
        setResizable(editor->isResizable(), false);
        setWantsKeyboardFocus(true);
        addKeyListener(this);
        editor->addKeyListener(this);
        centreWithSize(getWidth(), getHeight());
        setVisible(true);
        toFront(true);
    }
    ~Editor() override {
        removeKeyListener(this);
        if (auto* hv = dynamic_cast<HostView*>(getContentComponent()))
            if (hv->editor) hv->editor->removeKeyListener(this);
    }
    bool keyPressed(const juce::KeyPress& key, juce::Component*) override {
        if (!on_shortcut) return false;
        if (dynamic_cast<juce::TextEditor*>(juce::Component::getCurrentlyFocusedComponent()) != nullptr)
            return false;
        const auto mods = key.getModifiers();
        const int code = key.getKeyCode();
        if (code == juce::KeyPress::spaceKey && !mods.isCommandDown() && !mods.isCtrlDown()) { on_shortcut(0); return true; }
        if (!mods.isAnyModifierKeyDown() && (code == 'R' || code == 'r')) { on_shortcut(1); return true; }
        if (!mods.isAnyModifierKeyDown() && (code == 'C' || code == 'c')) { on_shortcut(2); return true; }
        if (mods.isCommandDown() || mods.isCtrlDown()) {
            if ((code == 'Z' || code == 'z') && !mods.isShiftDown()) { on_shortcut(3); return true; }
            if ((code == 'Y' || code == 'y') || ((code == 'Z' || code == 'z') && mods.isShiftDown())) { on_shortcut(4); return true; }
            if ((code == 'S' || code == 's') && !mods.isShiftDown()) { on_shortcut(5); return true; }
        }
        return false;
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

// Most of the processor so modern multi-core CPUs scale well, leaving headroom for OS and UI.
int helper_count(int most) {
    const auto wanted = juce::SystemStats::getEnvironmentVariable("AETHERFORGE_THREADS", {});
    if (wanted.isNotEmpty()) return std::clamp(wanted.getIntValue(), 0, 32);
    const int hw = static_cast<int>(std::thread::hardware_concurrency());
    return std::clamp(hw > 4 ? (hw * 3) / 4 - 1 : hw / 2 - 1, 0, most);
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

constexpr int64_t kFeedFrames = 1 << 16, kInputFloats = 1 << 24;

inline void write_u16_le(std::ostream& out, uint16_t v) {
    const char b[2] = {static_cast<char>(v & 0xff), static_cast<char>((v >> 8) & 0xff)};
    out.write(b, 2);
}

inline void write_u32_le(std::ostream& out, uint32_t v) {
    const char b[4] = {static_cast<char>(v & 0xff), static_cast<char>((v >> 8) & 0xff),
                       static_cast<char>((v >> 16) & 0xff), static_cast<char>((v >> 24) & 0xff)};
    out.write(b, 4);
}

inline void write_wav_header(std::ofstream& out, int rate, int channels, uint32_t data_bytes) {
    const auto block_align = static_cast<uint16_t>(channels * 3);
    const auto byte_rate = static_cast<uint32_t>(rate * block_align);
    out.write("RIFF", 4);
    write_u32_le(out, 36 + data_bytes);
    out.write("WAVEfmt ", 8);
    write_u32_le(out, 16);
    write_u16_le(out, 1);  // PCM
    write_u16_le(out, static_cast<uint16_t>(channels));
    write_u32_le(out, static_cast<uint32_t>(rate));
    write_u32_le(out, byte_rate);
    write_u16_le(out, block_align);
    write_u16_le(out, 24);
    out.write("data", 4);
    write_u32_le(out, data_bytes);
}

inline void encode_pcm24(const float* src, int count, std::vector<char>& dst) {
    dst.resize(static_cast<size_t>(count) * 3);
    for (int i = 0; i < count; ++i) {
        const float clamped = std::clamp(src[i], -1.0f, 1.0f);
        const auto v = static_cast<int32_t>(std::clamp<int64_t>(std::llround(static_cast<double>(clamped) * 8388607.0), -8388608, 8388607));
        dst[static_cast<size_t>(3 * i)] = static_cast<char>(v & 0xff);
        dst[static_cast<size_t>(3 * i + 1)] = static_cast<char>((v >> 8) & 0xff);
        dst[static_cast<size_t>(3 * i + 2)] = static_cast<char>((v >> 16) & 0xff);
    }
}

struct NativeTake {
    int rate = 48000;
    int64_t limit = 0;
    int64_t width = 0;
    std::vector<int> widths;
    std::vector<std::string> paths;
    std::vector<std::ofstream> files;
    std::vector<int64_t> file_bytes;
    std::vector<float> ring;
    std::atomic<int64_t> head{0}, tail{0}, frames_pushed{0}, frames_written{0};
    std::atomic<bool> stop_flag{false}, overflow_flag{false}, waiting{false}, has_begin{false};
    std::atomic<double> begin_seconds{0.0};
    std::atomic<float> peaks[64]{};
    std::mutex problem_lock;
    std::string problem;
    std::thread writer;
    bool finished = false;

    NativeTake(int hz, int64_t max_frames, bool wait_for_song, std::vector<std::string> targets, std::vector<int> track_widths,
               const std::vector<float>& preroll, double preroll_begin)
        : rate(hz), limit(max_frames), widths(std::move(track_widths)), paths(std::move(targets)),
          ring(static_cast<size_t>(kInputFloats), 0.f), waiting(wait_for_song) {
        if (paths.empty() || paths.size() != widths.size()) throw std::runtime_error("Invalid recording targets");
        for (const int w : widths) {
            if (w != 1 && w != 2) throw std::runtime_error("Recording track must be mono or stereo");
            width += w;
        }
        if (width <= 0 || width > 64) throw std::runtime_error("Too many recording channels");
        files.resize(paths.size());
        file_bytes.assign(paths.size(), 0);
        for (size_t i = 0; i < paths.size(); ++i) {
            const juce::File target(juce::String::fromUTF8(paths[i].c_str()));
#if JUCE_WINDOWS
            files[i].open(target.getFullPathName().toWideCharPointer(), std::ios::binary | std::ios::trunc);
#else
            files[i].open(target.getFullPathName().toRawUTF8(), std::ios::binary | std::ios::trunc);
#endif
            if (!files[i].is_open()) throw std::runtime_error("Cannot open " + paths[i]);
            write_wav_header(files[i], rate, widths[i], 0);
        }
        if (!preroll.empty() && preroll.size() % static_cast<size_t>(width) == 0) {
            const int64_t pf = static_cast<int64_t>(preroll.size()) / width;
            write_interleaved(preroll.data(), pf);
            frames_pushed.store(pf, std::memory_order_relaxed);
            waiting.store(false, std::memory_order_relaxed);
            begin_seconds.store(preroll_begin, std::memory_order_relaxed);
            has_begin.store(true, std::memory_order_release);
        }
        writer = std::thread([this] { writer_loop(); });
    }

    ~NativeTake() {
        try { finish(); } catch (...) {}
    }

    void set_problem(const std::string& msg) {
        const std::scoped_lock guard(problem_lock);
        if (problem.empty()) problem = msg;
    }

    std::string get_problem() {
        const std::scoped_lock guard(problem_lock);
        return problem;
    }

    void note_peak(int ch, float v) {
        if (ch < 0 || ch >= 64) return;
        float cur = peaks[ch].load(std::memory_order_relaxed);
        while (v > cur && !peaks[ch].compare_exchange_weak(cur, v, std::memory_order_relaxed)) {}
    }

    // Audio thread only: zero locks, zero allocations.
    void push_rt(const float* const* inputs, int input_count, const std::vector<int>& channels, int frames, int64_t song_frame, bool rolling) {
        const int64_t w = width;
        for (int i = 0; i < frames; ++i)
            for (int64_t c = 0; c < w; ++c) {
                const int from = channels[static_cast<size_t>(c)];
                const float sample = from < input_count ? inputs[from][i] : 0.f;
                note_peak(static_cast<int>(c), std::abs(sample));
            }
        if (waiting.load(std::memory_order_relaxed)) {
            if (!rolling) return;
            waiting.store(false, std::memory_order_relaxed);
            begin_seconds.store(static_cast<double>(song_frame) / rate, std::memory_order_relaxed);
            has_begin.store(true, std::memory_order_release);
        }
        const int64_t pushed = frames_pushed.load(std::memory_order_relaxed);
        if (pushed >= limit) return;
        const int64_t take_frames = std::min<int64_t>(frames, limit - pushed);
        const int64_t h = head.load(std::memory_order_relaxed);
        if (h + w * take_frames - tail.load(std::memory_order_acquire) > kInputFloats) {
            overflow_flag.store(true, std::memory_order_release);
            return;
        }
        for (int64_t i = 0; i < take_frames; ++i)
            for (int64_t c = 0; c < w; ++c) {
                const int from = channels[static_cast<size_t>(c)];
                const float sample = from < input_count ? inputs[from][i] : 0.f;
                ring[static_cast<size_t>((h + i * w + c) % kInputFloats)] = sample;
            }
        head.store(h + w * take_frames, std::memory_order_release);
        frames_pushed.store(pushed + take_frames, std::memory_order_release);
    }

    void write_interleaved(const float* data, int64_t frames) {
        if (frames <= 0) return;
        std::vector<float> slice;
        std::vector<char> encoded;
        int64_t ch_offset = 0;
        for (size_t t = 0; t < files.size(); ++t) {
            const int tw = widths[t];
            slice.resize(static_cast<size_t>(frames * tw));
            for (int64_t i = 0; i < frames; ++i)
                for (int c = 0; c < tw; ++c)
                    slice[static_cast<size_t>(i * tw + c)] = data[static_cast<size_t>(i * width + ch_offset + c)];
            encode_pcm24(slice.data(), static_cast<int>(frames * tw), encoded);
            files[t].write(encoded.data(), static_cast<std::streamsize>(encoded.size()));
            if (!files[t]) set_problem("The disk writer could not write the recording.");
            else file_bytes[t] += static_cast<int64_t>(encoded.size());
            ch_offset += tw;
        }
        frames_written.fetch_add(frames, std::memory_order_release);
    }

    void writer_loop() {
        std::vector<float> chunk;
        int64_t since_flush = 0;
        for (;;) {
            const int64_t t = tail.load(std::memory_order_relaxed);
            const int64_t h = head.load(std::memory_order_acquire);
            const int64_t avail = h - t;
            if (avail >= width) {
                const int64_t frames = std::min<int64_t>(avail / width, 4096);
                const int64_t count = frames * width;
                chunk.resize(static_cast<size_t>(count));
                for (int64_t i = 0; i < count; ++i) chunk[static_cast<size_t>(i)] = ring[static_cast<size_t>((t + i) % kInputFloats)];
                tail.store(t + count, std::memory_order_release);
                write_interleaved(chunk.data(), frames);
                since_flush += frames;
                if (since_flush >= rate) {
                    for (auto& f : files) f.flush();
                    since_flush = 0;
                }
                continue;
            }
            if (stop_flag.load(std::memory_order_acquire)) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
    }

    void finish() {
        if (finished) return;
        finished = true;
        stop_flag.store(true, std::memory_order_release);
        if (writer.joinable()) writer.join();
        if (overflow_flag.load(std::memory_order_acquire))
            set_problem("The input device reported dropped samples. Saved the recorded take.");
        for (size_t i = 0; i < files.size(); ++i) {
            if (!files[i].is_open()) continue;
            const auto data_bytes = static_cast<uint32_t>(std::min<int64_t>(file_bytes[i], UINT32_MAX - 36));
            files[i].seekp(4);
            write_u32_le(files[i], 36 + data_bytes);
            files[i].seekp(40);
            write_u32_le(files[i], data_bytes);
            files[i].flush();
            files[i].close();
        }
    }
};

// Immutable snapshot read lock-free by the audio thread. Old snapshots are reclaimed outside the audio thread
// once no callback active during the swap is still executing.
struct AudioBinding {
    std::shared_ptr<Instance> playing;
    std::vector<int> input_channels;
    std::vector<Monitor> monitors;
    std::shared_ptr<NativeTake> active_take;
    int first_output = 0;
};

struct Host : juce::AudioIODeviceCallback {
    juce::StreamingSocket socket;
    std::mutex writing, state, binding_lock;
    std::unique_ptr<Pool> pool;  // outlives the device
    juce::AudioDeviceManager devices;
    juce::VST3PluginFormat vst3;
    Recordings recordings;
    Plugins plugins;
    std::map<uint64_t, std::unique_ptr<Editor>> editors;
    std::map<uint64_t, std::shared_ptr<Instance>> instances;
    std::atomic<bool> running{true}, stopped{true};
    std::atomic<int> xruns{0};
    // Lock-free published binding for the audio thread (zero locks, zero silent drops in exchange()).
    std::atomic<const AudioBinding*> live_binding{nullptr};
    std::atomic<uint64_t> audio_active{0}, audio_epoch{0};
    struct Retired { std::unique_ptr<AudioBinding> binding; uint64_t epoch; };
    std::vector<Retired> retired;
    std::unique_ptr<AudioBinding> current_binding;
    uint64_t playing_id = 0, reported_id = 0;
    std::shared_ptr<Instance> reported;  // the same for the other threads, under `state`
    // Sound that the application computes while it plays, such as the instruments of the sound designer.
    std::vector<float> feed = std::vector<float>(2 * kFeedFrames);
    std::atomic<int64_t> feed_head{0}, feed_tail{0};
    std::atomic<bool> feed_reset{false};
    float feed_last[2]{};
    // Recording: the chosen inputs on their way to the application, which writes the files.
    std::vector<float> take = std::vector<float>(kInputFloats, 0.f);
    std::atomic<int64_t> take_head{0}, take_tail{0}, input_width{0};
    std::atomic<int> lost{0};
    std::shared_ptr<NativeTake> active_take;  // control/report thread mirror under binding_lock
    std::atomic<bool> recording_native{false};
    int64_t input_frames = 0;
    Fifo<Stamp, 1024> stamps;
    std::mutex reporting;  // one report at a time
    std::thread silent;  // stands in for a sound card on machines without one
    std::atomic<bool> silence{false};
    int first_output = 0;  // the pair of the mix on the device
    bool all_outputs = false;
    // A click that leaves through one output and is awaited at one input, to measure the way through a device.
    struct Ping {
        std::vector<float> click, heard;
        int output = 0, input = 0;
        int64_t at = -1;
        bool done = false;
    } ping;
    juce::SpinLock ping_lock;  // the audio thread only tries it
    std::vector<float> mix = std::vector<float>(2 * 16384);
    std::string problem;
    // A driver whose device was unplugged often just stops calling. The reports notice that.
    std::atomic<uint64_t> turns{0};
    std::atomic<double> device_rate{0};  // of the open device, 0 without one
    std::atomic<bool> rate_changed{false}, device_lost{false};

    template <typename Mutate>
    void update_binding(Mutate&& mutate, bool wait_drain = false) {
        std::vector<std::unique_ptr<AudioBinding>> garbage;
        {
            const std::scoped_lock guard(binding_lock);
            auto next = current_binding ? std::make_unique<AudioBinding>(*current_binding)
                                        : std::make_unique<AudioBinding>();
            mutate(*next);
            const AudioBinding* published = next.get();
            auto previous = std::move(current_binding);
            current_binding = std::move(next);
            live_binding.store(published, std::memory_order_release);
            const uint64_t snap = audio_epoch.load(std::memory_order_seq_cst);
            if (previous) retired.push_back({std::move(previous), snap});
            if (wait_drain) {
                for (int tries = 0; tries < 200; ++tries) {
                    if (audio_active.load(std::memory_order_seq_cst) == 0
                        || audio_epoch.load(std::memory_order_acquire) >= snap + 1) break;
                    std::this_thread::sleep_for(std::chrono::milliseconds(1));
                }
            }
            const bool idle = audio_active.load(std::memory_order_seq_cst) == 0;
            const uint64_t now_epoch = audio_epoch.load(std::memory_order_acquire);
            for (auto it = retired.begin(); it != retired.end();) {
                if (idle || now_epoch >= it->epoch + 2) {
                    garbage.push_back(std::move(it->binding));
                    it = retired.erase(it);
                } else ++it;
            }
        }
        garbage.clear();  // destroy outside binding_lock
    }

    // ------------------------------------------------------------------ audio thread
    void audioDeviceIOCallbackWithContext(const float* const* inputs, int input_count, float* const* outputs, int channels,
                                          int frames, const juce::AudioIODeviceCallbackContext&) override {
        exchange(inputs, input_count, outputs, channels, frames);
    }
    void exchange(const float* const* inputs, int input_count, float* const* outputs, int channels, int frames) {
        const auto begun = juce::Time::getHighResolutionTicks();
        turns.fetch_add(1, std::memory_order_relaxed);
        for (int c = 0; c < channels; ++c) if (outputs[c]) std::fill_n(outputs[c], frames, 0.f);
        audio_active.fetch_add(1, std::memory_order_seq_cst);
        const AudioBinding* binding = live_binding.load(std::memory_order_acquire);
        const std::shared_ptr<Instance>* playing_ptr = binding ? &binding->playing : nullptr;
        const int out_first = binding ? binding->first_output : 0;
        if (binding && !binding->input_channels.empty()) store_input(*binding, inputs, input_count, frames);
        const int main_l = (out_first + 1 < channels) ? out_first : 0;
        const int main_r = (out_first + 1 < channels) ? out_first + 1 : (channels > 1 ? 1 : 0);
        for (int done = 0; done < frames;) {
            const int n = std::min(frames - done, 16384);
            std::fill_n(mix.data(), 2 * n, 0.f);
            if (playing_ptr && *playing_ptr && (*playing_ptr)->engine) {
                Engine& engine = *(*playing_ptr)->engine;
                const float* from[256];
                const int count = std::min(input_count, 256);
                for (int c = 0; c < count; ++c) from[c] = inputs[c] + done;
                float* to[256];
                const int open = std::min(channels, 256);
                for (int c = 0; c < open; ++c) to[c] = outputs[c] ? outputs[c] + done : nullptr;
                engine.outputs = to, engine.output_count = open;
                engine.inputs = from, engine.input_count = count, engine.monitors = &binding->monitors, engine.pool = pool.get();
                engine.aux_outputs = outputs, engine.aux_channels = channels, engine.aux_offset = done;
                stopped = engine.process(mix.data(), n) || stopped;
                engine.inputs = nullptr, engine.aux_outputs = nullptr, engine.outputs = nullptr;
            }
            add_feed(n);
            for (int i = 0; i < n; ++i) {
                const float l = mix[2 * i], r = mix[2 * i + 1];
                if (channels == 1) outputs[0][done + i] += (l + r) / 2;
                else if (channels > 1) outputs[main_l][done + i] += l, outputs[main_r][done + i] += r;
            }
            for (int c = 0; c < channels; ++c)
                if (outputs[c])
                    for (int i = 0; i < n; ++i)
                        outputs[c][done + i] = std::clamp(outputs[c][done + i], -1.f, 1.f);
            done += n;
        }
        play_ping(inputs, input_count, outputs, channels, frames);
        if (playing_ptr && *playing_ptr && (*playing_ptr)->engine) {
            const double seconds = juce::Time::highResolutionTicksToSeconds(juce::Time::getHighResolutionTicks() - begun);
            const auto now = static_cast<float>(seconds * (*playing_ptr)->rate / frames);
            auto& load = (*playing_ptr)->engine->load;
            load.store(std::max(now, load.load(std::memory_order_relaxed) * 0.98f), std::memory_order_relaxed);
        }
        audio_active.fetch_sub(1, std::memory_order_acq_rel);
        audio_epoch.fetch_add(1, std::memory_order_release);
    }
    void play_ping(const float* const* inputs, int input_count, float* const* outputs, int channels, int frames) {
        const juce::SpinLock::ScopedTryLockType guard(ping_lock);
        if (!guard.isLocked() || ping.at < 0) return;
        const auto length = static_cast<int64_t>(ping.heard.size());
        for (int i = 0; i < frames && ping.at < length; ++i, ++ping.at) {
            if (ping.at < static_cast<int64_t>(ping.click.size()) && ping.output < channels && outputs[ping.output])
                outputs[ping.output][i] = std::clamp(outputs[ping.output][i] + ping.click[static_cast<size_t>(ping.at)], -1.f, 1.f);
            if (ping.input < input_count) ping.heard[static_cast<size_t>(ping.at)] = inputs[ping.input][i];
        }
        if (ping.at >= length) ping.at = -1, ping.done = true;
    }
    void add_feed(int n) {
        if (feed_reset.exchange(false, std::memory_order_acq_rel)) {
            feed_tail.store(feed_head.load(std::memory_order_acquire), std::memory_order_release);
            feed_last[0] = feed_last[1] = 0.f;
        }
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
    void store_input(const AudioBinding& binding, const float* const* inputs, int count, int frames) {
        const auto& channels = binding.input_channels;
        if (binding.active_take) {
            int64_t song_frame = 0;
            bool rolling = false;
            if (binding.playing && binding.playing->engine) {
                const auto& e = *binding.playing->engine;
                const Graph* upcoming = e.next ? e.next : e.pending.load(std::memory_order_acquire);
                if (upcoming && upcoming->playing && !e.cursor.playing) {
                    const int64_t start = upcoming->seek != e.current->seek ? upcoming->target : e.cursor.position;
                    const int64_t pre = upcoming->seek != e.current->seek ? upcoming->preroll : e.cursor.preroll;
                    song_frame = start - std::max<int64_t>(0, pre) - upcoming->latency;
                    rolling = true;
                } else {
                    song_frame = e.cursor.position - std::max<int64_t>(0, e.cursor.preroll) - e.current->latency;
                    rolling = e.cursor.playing;
                }
            }
            binding.active_take->push_rt(inputs, count, channels, frames, song_frame, rolling);
            return;
        }
        if (take.empty()) return;
        const auto width = static_cast<int64_t>(channels.size());
        const int64_t head = take_head.load(std::memory_order_relaxed);
        Stamp stamp{input_frames, 0, 0};
        if (binding.playing && binding.playing->engine) {
            const auto& e = *binding.playing->engine;
            stamp = {input_frames, e.cursor.position - std::max<int64_t>(0, e.cursor.preroll) - e.current->latency, e.cursor.playing};
        }
        input_frames += frames;
        if (head + width * frames - take_tail.load(std::memory_order_acquire) > kInputFloats) { ++lost; return; }
        for (int i = 0; i < frames; ++i)
            for (int64_t c = 0; c < width; ++c) {
                const int from = channels[static_cast<size_t>(c)];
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
        update_binding([&](AudioBinding& b) { b.playing = std::move(next); });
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
                feed_reset.store(true, std::memory_order_release);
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
                const int64_t width = static_cast<int64_t>(channels.size());
                update_binding([&](AudioBinding& b) {
                    b.input_channels = std::move(channels);
                    b.monitors = std::move(heard);
                }, true);
                input_width.store(width, std::memory_order_release);
                take_tail.store(take_head.load(std::memory_order_acquire), std::memory_order_release);
                lost = 0, input_frames = 0;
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
                    else window = std::make_unique<Editor>(
                        *plugin,
                        [this, id] { juce::MessageManager::callAsync([this, id] { editors.erase(id); }); },
                        [this](int64_t code) { Writer payload; payload.put<int64_t>(code); send(0, 6, payload.data); });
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
                    const juce::SpinLock::ScopedLockType guard(ping_lock);
                    if (begins || ping.done) std::swap(ping, next);
                }
                if (begins || !next.done) next.heard.clear();
                out.put<int64_t>(static_cast<int64_t>(next.heard.size()));
                out.bytes(next.heard.data(), next.heard.size() * sizeof(float));
                break;
            }
            case kRecordStart: {
                const int hz = in.integer();
                const int64_t limit = in.whole();
                const bool song = in.flag();
                std::vector<std::string> paths;
                for (auto n = in.count(8); n--;) paths.push_back(in.text());
                std::vector<int> widths;
                for (auto w : in.list<int64_t>()) widths.push_back(static_cast<int>(w));
                const double preroll_begin = in.real();
                const auto preroll = in.list<float>();
                auto created = std::make_shared<NativeTake>(hz, limit, song, std::move(paths), std::move(widths), preroll, preroll_begin);
                std::shared_ptr<NativeTake> previous;
                update_binding([&](AudioBinding& b) {
                    previous = std::move(active_take);
                    active_take = created;
                    b.active_take = created;
                }, true);
                recording_native.store(true, std::memory_order_release);
                if (previous) previous->finish();
                break;
            }
            case kRecordStop: {
                std::shared_ptr<NativeTake> finished_take;
                update_binding([&](AudioBinding& b) {
                    finished_take = std::move(active_take);
                    b.active_take.reset();
                }, true);
                recording_native.store(false, std::memory_order_release);
                if (!finished_take) {
                    out.put<int64_t>(0).put<int64_t>(0).put<double>(0.0).text("");
                } else {
                    finished_take->finish();
                    out.put<int64_t>(finished_take->frames_pushed.load(std::memory_order_acquire));
                    out.put<int64_t>(finished_take->has_begin.load(std::memory_order_acquire) ? 1 : 0);
                    out.put(finished_take->begin_seconds.load(std::memory_order_relaxed));
                    out.text(finished_take->get_problem());
                }
                break;
            }
            case kPatch: instance(in.id())->patch(in); break;
            case kPerf: {
                auto target = instance(in.id());
                auto* device = devices.getCurrentAudioDevice();
                const int64_t xrun_count = device ? static_cast<int64_t>(std::max(0, device->getXRunCount())) : 0;
                const float total = target->engine ? target->engine->load.load(std::memory_order_relaxed) : 0.f;
                const int64_t voices = target->engine ? target->engine->active_voices.load(std::memory_order_relaxed) : 0;
                size_t tc = 0, bc = 0;
                {
                    const std::scoped_lock guard(target->lock);
                    if (target->latest) tc = target->latest->tracks.size(), bc = target->latest->buses.size();
                }
                tc = std::min<size_t>(tc, kMaxTracks);
                bc = std::min<size_t>(bc, kMaxBuses);
                out.put(total).put<int64_t>(xrun_count).put<int64_t>(voices).put<int64_t>(static_cast<int64_t>(tc));
                for (size_t i = 0; i < tc; ++i)
                    out.put(target->engine ? target->engine->track_load[i].load(std::memory_order_relaxed) : 0.f);
                out.put<int64_t>(static_cast<int64_t>(bc));
                for (size_t i = 0; i < bc; ++i)
                    out.put(target->engine ? target->engine->bus_load[i].load(std::memory_order_relaxed) : 0.f);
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
        Pool helpers(helper_count(15), true, [] {});
        engine.pool = &helpers;
        std::vector<float> block(2 * 1024);
        int64_t keep = frames;
        for (int64_t done = -skip; done < limit;) {
            const int64_t n = done < 0 ? std::min<int64_t>(1024, -done) : std::min<int64_t>(1024, limit - done);
            target->prefetch(*target->latest, engine.cursor.position, n + 4096);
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
        if (!pool) pool = std::make_unique<Pool>(helper_count(15), false, prefer_this_thread);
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
            all_outputs = wide;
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
            setup.outputChannels.setRange(0, wide ? 64 : 32, true);
            const auto error = devices.initialise(input.isEmpty() ? 0 : 64, wide ? 64 : 32, nullptr, false, {}, &setup);
            current = devices.getCurrentAudioDevice();
            if (error.isNotEmpty() || !current) throw std::runtime_error(error.isNotEmpty() ? error.toStdString() : "No audio output found");
            first_output = first, all_outputs = wide;
            update_binding([&](AudioBinding& b) { b.first_output = first; });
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

    static void find_vst3_types(juce::VST3PluginFormat& format, juce::OwnedArray<juce::PluginDescription>& found,
                                const juce::String& path) {
        format.findAllTypesForFile(found, path);
#if JUCE_WINDOWS
        if (found.isEmpty() && !path.containsOnly("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:\\/._- ()")) {
            wchar_t short_buf[1024]{};
            const DWORD n = GetShortPathNameW(path.toWideCharPointer(), short_buf, 1024);
            if (n > 0 && n < 1024) {
                const juce::String short_path(short_buf);
                if (short_path != path) format.findAllTypesForFile(found, short_path);
            }
        }
#endif
    }

    std::string scan(const std::string& path) {
        juce::OwnedArray<juce::PluginDescription> found;
        find_vst3_types(vst3, found, juce::String::fromUTF8(path.c_str()));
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
            find_vst3_types(vst3, found, file);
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
        result->setProperty("midi", !wanted->isInstrument && plugin->acceptsMidi());
        juce::Array<juce::var> programs;
        for (int i = 0, n = std::min(1024, plugin->getNumPrograms()); n > 1 && i < n; ++i) programs.add(plugin->getProgramName(i));
        result->setProperty("programs", programs);
        juce::Array<juce::var> outputs, spare;  // as PluginNode counts them
        for (int i = 0; wanted->isInstrument && i < plugin->getBusCount(false); ++i) {
            if (plugin->getChannelCountOfBus(false, i) < 1) continue;
            if (i && !plugin->getBus(false, i)->isEnabledByDefault()) spare.add(outputs.size());
            outputs.add(plugin->getBus(false, i)->getName());
        }
        result->setProperty("outputs", outputs), result->setProperty("spare", spare);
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
        if (recording_native.load(std::memory_order_acquire)) {
            send_record_status();
            return;
        }
        const int64_t width = input_width.load(std::memory_order_acquire);
        if (!width || take.empty()) return;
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

    void send_record_status() {
        std::shared_ptr<NativeTake> take_copy;
        {
            const std::scoped_lock guard(binding_lock);
            take_copy = active_take;
        }
        if (!take_copy) return;
        const int64_t w = take_copy->width;
        Writer out;
        out.put<int64_t>(take_copy->frames_pushed.load(std::memory_order_acquire));
        out.put<int64_t>(take_copy->has_begin.load(std::memory_order_acquire) ? 1 : 0);
        out.put(take_copy->begin_seconds.load(std::memory_order_relaxed));
        out.put<int64_t>(take_copy->overflow_flag.load(std::memory_order_acquire) ? 1 : 0);
        out.text(take_copy->get_problem());
        out.put<int64_t>(w);
        for (int64_t c = 0; c < w; ++c) out.put(take_copy->peaks[static_cast<size_t>(c)].exchange(0.f, std::memory_order_relaxed));
        send(0, 5, out.data);
    }

    // The device "Manual" only runs on request, so that a test decides what is played and recorded when.
    void advance(Reader& in, Writer& out) {
        constexpr int kPart = 128;
        const auto frames = static_cast<int>(std::clamp<int64_t>(in.whole(), 0, 1 << 24));
        const int width = std::clamp(in.integer(), 0, 256);
        const auto sound = in.list<float>();
        if (sound.size() != static_cast<size_t>(width) * static_cast<size_t>(frames)) throw std::runtime_error("The input does not fit");
        const int out_channels = in.left ? std::clamp(in.integer(), 2, 32) : all_outputs ? kManualOutputs : 2;
        std::vector<std::vector<float>> source(static_cast<size_t>(width), std::vector<float>(kPart));
        std::vector<const float*> inputs;
        for (auto& channel : source) inputs.push_back(channel.data());
        std::vector<std::vector<float>> sink(static_cast<size_t>(out_channels), std::vector<float>(kPart));
        std::vector<float*> outputs;
        for (auto& channel : sink) outputs.push_back(channel.data());
        out.put<int64_t>(static_cast<int64_t>(out_channels) * static_cast<int64_t>(frames));
        for (int done = 0; done < frames;) {
            const int n = std::min(kPart, frames - done);
            std::shared_ptr<Instance> inst;
            std::shared_ptr<Graph> g;
            {
                const std::scoped_lock guard(state);
                inst = reported;
            }
            if (inst && inst->engine) {
                {
                    const std::scoped_lock guard(inst->lock);
                    g = inst->latest;
                }
                if (g) {
                    inst->prefetch(*g, inst->engine->cursor.position, n + 4096);
                    if (inst->engine->cursor.loop && inst->engine->cursor.position + n + 4096 >= inst->engine->cursor.last)
                        inst->prefetch(*g, inst->engine->cursor.first, n + 4096);
                }
            }
            for (int c = 0; c < width; ++c)
                for (int i = 0; i < n; ++i) source[static_cast<size_t>(c)][static_cast<size_t>(i)] = sound[static_cast<size_t>((done + i) * width + c)];
            exchange(inputs.data(), width, outputs.data(), out_channels, n);
            for (int i = 0; i < n; ++i)
                for (int c = 0; c < out_channels; ++c) out.put(sink[static_cast<size_t>(c)][static_cast<size_t>(i)]);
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
    hello.put(kMagic).put(kProtocolVersion);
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
    if (host.active_take) host.active_take->finish();
    host.editors.clear();
    std::cout.flush();
    std::_Exit(0);  // foreign plug-ins must not hold up the end
}

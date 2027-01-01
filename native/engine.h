// Transport, tracks, buses and stereo output. `process` runs on the audio thread: no allocation, no locks, no files.
#pragma once
#include <atomic>
#include <cfenv>
#include <chrono>
#include "inserts.h"
#include "pool.h"
#include "stream.h"
#include "synth.h"
#if defined(__SSE2__) || defined(_M_X64)
#include <xmmintrin.h>
#endif

constexpr int kMaxTracks = 256, kMaxBuses = 18, kVoices = kStringVoices, kLiveSamples = 32, kHeldKeys = 16;
constexpr int kLevels = 2 * (kMaxTracks + kMaxBuses);
constexpr int kScope = 65536;

struct Silence {  // decaying filters must not slow the processor down with denormal numbers
#if defined(__SSE2__) || defined(_M_X64)
    unsigned int before = _mm_getcsr();
    Silence() { _mm_setcsr(before | 0x8040); }
    ~Silence() { _mm_setcsr(before); }
#endif
};

struct PendingNote {
    int64_t end;
    int pitch;
    int channel = 1;
    int64_t touch = 0;
    const Events* events = nullptr;  // that `touch` belongs to; after an edit the note stays where it is
};

struct NoteSink {  // a hosted plug-in
    PendingNote pending[128]{};
    int waiting = 0;
    virtual ~NoteSink() = default;
    virtual void note(int offset, int pitch, double velocity, int channel = 1) = 0;  // velocity 0 ends the note
    virtual void wheel(int offset, double bend, int channel = 1) = 0;
    virtual void control(int offset, int number, double value, int channel = 1) = 0;  // a MIDI controller, 128 is the pressure of the channel
    virtual void poly_pressure(int /*offset*/, int /*note*/, double /*pressure*/, int /*channel*/ = 1) {}
    virtual void silence() = 0;
    virtual void touch(int /*offset*/, int /*channel*/, double /*bend*/, double /*pressure*/, double /*slide*/) {}
    virtual void zone(bool /*on*/) {}  // one channel for each note (MPE)
    virtual void read_output(int, int, float*, int) const {}
    virtual void clock(double /*bpm*/, double /*beat*/, const Meter&, double /*seconds*/, bool /*rolling*/) {}  // before each run
    virtual void turn(int /*control*/, double /*value*/) {}
    virtual void forward_midi_to(NoteSink&) const {}
    virtual void accept_midi(const void* /*midi_buffer*/) {}
};

struct LiveSample {
    std::shared_ptr<void> keep;
    const float* audio = nullptr;
    int64_t frames = 0, wait = 0, key = 0;
    double position = 0, gain = 0, right = 0, release = -1, level = 1;
    int pitch = -1;
    bool released = false, bends = false;
};

struct Command {  // for a wheel `gain` is the level, `key` the MIDI controller and `velocity` its value
    enum Type { NoteOn, NoteOff, AllOff, Wheel, SampleOn, PolyPressure, Touch } type = NoteOn;  // for a touch `depth` is the pressure, `gain` the slide
    Strip* strip = nullptr;
    int pitch = 0;
    int64_t key = 0, frames = 0, wait = 0;
    double velocity = 0, gain = 1, right = 1, release = -1, bend = 0, depth = 0;
    const float* audio = nullptr;
    uint64_t stops[2]{};
    int64_t articulation = -1;
};

struct Strip;

struct Monitor {  // an input that is heard through the inserts of a track
    std::shared_ptr<Strip> strip;
    int left, right;
    float gain;
};

struct Finger {  // what a live MPE note does on its own; the channel is that of a plug-in
    int64_t key = -1, order = 0;
    int channel = 0;
    double bend = 0, pressure = 0, slide = 0.5;
};
constexpr int kFingers = 32;

struct HeldKey {
    int64_t key;
    int pitch;
    double velocity, gain;
};

struct Strip {
    double rate;
    Ring output, key;  // after the fader for buses, before it for side chains
    Voice voices[kVoices];
    LiveSample samples[kLiveSamples];
    int keys = 0;
    HeldKey pressed[kHeldKeys]{};  // live, in the order of their arrival
    uint16_t strokes[128]{};       // live notes per key, for alternating recordings
    Finger fingers[kFingers]{};
    struct Member { int notes = 0; int64_t used = 0; } members[17]{};  // the channels of a plug-in with MPE, 2 to 16
    int64_t articulation = -1;     // chosen by a live key switch
    double last_pitch = -1;        // where a glide begins
    int64_t order = 0, quiet = 0;
    double left = 0, right = 0, bend = 0, depth = 0, to_bend = 0, to_depth = 0, wheel_phase = 0, loud = 1, to_loud = 1;
    std::atomic<uint64_t> live_gain_seq{0};
    std::atomic<double> live_left{1.0}, live_right{1.0};
    std::atomic<bool> live_gain_on{false};
    std::atomic<double> live_send[kMaxBuses]{};
    std::atomic<uint32_t> live_send_mask{0};
    float level = 1;  // fades the chain out and in when its effects are exchanged
    bool fresh = true;

    void set_live_send(int bus, double value) {
        if (bus < 0 || bus >= kMaxBuses) return;
        live_send[bus].store(value, std::memory_order_relaxed);
        live_send_mask.fetch_or(uint32_t(1) << bus, std::memory_order_release);
    }

    void clear_live_sends() {
        live_send_mask.store(0, std::memory_order_release);
    }

    void set_live_gain(double l, double r) {
        const auto seq = live_gain_seq.load(std::memory_order_relaxed);
        live_gain_seq.store(seq + 1, std::memory_order_release);
        live_left.store(l, std::memory_order_relaxed);
        live_right.store(r, std::memory_order_relaxed);
        live_gain_on.store(true, std::memory_order_relaxed);
        live_gain_seq.store(seq + 2, std::memory_order_release);
    }

    void clear_live_gain() {
        live_gain_on.store(false, std::memory_order_release);
    }

    bool read_live_gain(double& l, double& r) const {
        if (!live_gain_on.load(std::memory_order_acquire)) return false;
        const auto s1 = live_gain_seq.load(std::memory_order_acquire);
        if (s1 & 1) return false;
        const double ll = live_left.load(std::memory_order_relaxed);
        const double rr = live_right.load(std::memory_order_relaxed);
        std::atomic_thread_fence(std::memory_order_acquire);
        if (live_gain_seq.load(std::memory_order_relaxed) != s1) return false;
        l = ll, r = rr;
        return true;
    }

    std::shared_ptr<Strings> strings;  // belongs to the session, which makes it when a string is first needed

    explicit Strip(double rate) : rate(rate) {
        output.resize(kStripRing), key.resize(kStripRing);
        for (int i = 0; i < kVoices; ++i) voices[i].slot = i;
    }

    Finger* finger(int64_t id) {
        for (Finger& f : fingers) if (f.key == id) return &f;
        return nullptr;
    }
    Finger& new_finger(int64_t id) {
        Finger* f = finger(id);
        if (!f) f = std::min_element(std::begin(fingers), std::end(fingers), [](const Finger& a, const Finger& b) { return a.order < b.order; }), *f = {}, f->key = id;
        f->order = ++order;
        return *f;
    }
    // The channel with the fewest notes, and of those the one that has rested longest, so that a release keeps its bend.
    int member(bool mpe) {
        if (!mpe) return 1;
        int best = 2;
        for (int i = 3; i <= 16; ++i)
            if (std::pair(members[i].notes, members[i].used) < std::pair(members[best].notes, members[best].used)) best = i;
        ++members[best].notes, members[best].used = ++order;
        return best;
    }
    void leave(int channel) {
        members[channel].notes = std::max(0, members[channel].notes - 1), members[channel].used = ++order;
    }
    void hush(NoteSink& sink) {
        sink.silence();
        for (Member& m : members) m.notes = 0;
    }

    Voice& free_voice() {
        Voice* oldest = voices;  // one that is released goes before one that is held
        for (Voice& v : voices) {
            if (!v.active) return v;
            const bool done = v.age >= v.gate, other = oldest->age >= oldest->gate;
            if (done != other ? done : v.order < oldest->order) oldest = &v;
        }
        return *oldest;
    }
};

struct Reading {
    uint64_t version, calls, underruns;
    int64_t position, preroll, first, last, processed;
    int loop, finished, playing;
    float load, levels[kLevels];
};

inline double beat_at(const Graph& g, double seconds) {
    auto entry = std::upper_bound(g.tempos.begin() + 1, g.tempos.end(), seconds,
                                  [](double value, const Tempo& t) { return value < t.seconds; }) - 1;
    return entry->beat + (seconds - entry->seconds) * entry->bpm / 60.0;
}

inline double time_at(const Graph& g, double beat) {
    auto entry = std::upper_bound(g.tempos.begin() + 1, g.tempos.end(), beat,
                                  [](double value, const Tempo& t) { return value < t.beat; }) - 1;
    return entry->seconds + (beat - entry->beat) * 60.0 / entry->bpm;
}

inline int64_t rounded(double value) { return static_cast<int64_t>(std::nearbyint(value)); }

// Single producer (guarded by the session), single consumer.
template <typename T, int Size>
struct Fifo {
    T items[Size];
    std::atomic<unsigned> head{0}, tail{0};
    bool push(const T& item) {
        const unsigned h = head.load(std::memory_order_relaxed);
        if (h - tail.load(std::memory_order_acquire) == Size) return false;
        items[h % Size] = item;
        head.store(h + 1, std::memory_order_release);
        return true;
    }
    bool pop(T& item) {
        const unsigned t = tail.load(std::memory_order_relaxed);
        if (t == head.load(std::memory_order_acquire)) return false;
        item = items[t % Size];
        tail.store(t + 1, std::memory_order_release);
        return true;
    }
};

struct Engine {
    int rate;
    std::vector<float> accent, normal;
    const Graph* current;
    const Graph* next = nullptr;
    std::atomic<const Graph*> pending{nullptr};
    std::atomic<uint64_t> reached{0};
    Fifo<Command, 1024> commands;
    struct { int64_t position, preroll, first, last; bool loop, playing; } cursor;
    int64_t ghost = -1;       // where the timeline was before a jump
    int64_t transport_end = -1;  // offline only; keep processing note-offs, effects and latency compensation
    bool jumped = true;
    uint64_t calls = 0;
    int64_t processed = 0;
    std::atomic<uint64_t> underruns{0};
    std::atomic<float> load{0};
    std::atomic<float> track_load[kMaxTracks]{};
    std::atomic<float> bus_load[kMaxBuses]{};
    std::atomic<int> active_voices{0};
    float levels[kLevels]{}, peaks[kLevels]{};
    std::vector<std::array<double, 2 * kQuantum>> mixes = std::vector<std::array<double, 2 * kQuantum>>(kMaxBuses);
    Pool* pool = nullptr;      // helps with the channels
    float demand = 0;          // the work of all channels as a share of the time there is
    std::atomic<int64_t> busy{0};
    std::atomic<float> scope[2 * kScope]{};
    std::atomic<int64_t> scope_head{0};
    const std::vector<Monitor>* monitors = nullptr;
    const float* const* inputs = nullptr;
    int input_count = 0;
    float* const* outputs = nullptr;  // all channels of the device, for hardware inserts
    int output_count = 0;
    int64_t input_at = 0;
    float* const* aux_outputs = nullptr;
    int aux_channels = 0;
    int aux_offset = 0;
    int solo = -1;             // renders one track before its fader

    std::atomic<uint64_t> sequence{0};
    struct {
        std::atomic<uint64_t> version{0}, calls{0};
        std::atomic<int64_t> position{0}, preroll{0}, first{0}, last{0}, processed{0};
        std::atomic<int> loop{0}, finished{0}, playing{0};
        std::atomic<float> levels[kLevels]{};
    } report;

    Engine(int hz, std::vector<float> high, std::vector<float> low, const Graph* initial)
        : rate(hz), accent(std::move(high)), normal(std::move(low)), current(initial),
          cursor{initial->target, initial->preroll, initial->first, initial->last, initial->loop, initial->playing},
          demand(0.02f * static_cast<float>(initial->order.size())) {  // a first guess
        sine(0), Sinc::get();
        publish(false);
    }

    uint64_t send(const Graph* graph) {  // returns the version of a graph that was never used
        auto* skipped = pending.exchange(graph, std::memory_order_acq_rel);
        return skipped ? skipped->version : 0;
    }

    void read(Reading& r) const {
        for (;;) {
            const auto seq = sequence.load(std::memory_order_acquire);
            if (seq & 1) continue;
            r.version = report.version.load(std::memory_order_relaxed), r.calls = report.calls.load(std::memory_order_relaxed);
            r.position = report.position.load(std::memory_order_relaxed), r.preroll = report.preroll.load(std::memory_order_relaxed);
            r.first = report.first.load(std::memory_order_relaxed), r.last = report.last.load(std::memory_order_relaxed);
            r.processed = report.processed.load(std::memory_order_relaxed);
            r.loop = report.loop.load(std::memory_order_relaxed), r.finished = report.finished.load(std::memory_order_relaxed);
            r.playing = report.playing.load(std::memory_order_relaxed);
            for (int i = 0; i < kLevels; ++i) r.levels[i] = report.levels[i].load(std::memory_order_relaxed);
            std::atomic_thread_fence(std::memory_order_acquire);
            if (seq == sequence.load(std::memory_order_relaxed)) break;
        }
        r.underruns = underruns.load(std::memory_order_relaxed), r.load = load.load(std::memory_order_relaxed);
    }

    // Adds nothing to a block that is not playing except live notes and the tails of effects.
    bool process(float* output, int64_t frames) {
        const Silence denormals;
        if (!next) next = pending.exchange(nullptr, std::memory_order_acquire);
        Command command;
        while (commands.pop(command)) play(command);
        std::fill_n(peaks, kLevels, 0.f);
        input_at = 0;
        busy.store(0, std::memory_order_relaxed);
        const int helpers = pool ? pool->useful(demand) : 0;
        parallel = helpers > 0;
        if (parallel) pool->open(helpers);
        const int base_aux = aux_offset;
        for (int64_t done = 0; done < frames;) {
            const int n = step(output + 2 * done, static_cast<int>(std::min<int64_t>(kQuantum, frames - done)));
            done += n, input_at += n, aux_offset = base_aux + static_cast<int>(done);
        }
        aux_offset = base_aux;
        if (parallel) pool->close();
        const float needed = static_cast<float>(static_cast<double>(busy.load(std::memory_order_relaxed)) * 1e-9 * rate / static_cast<double>(std::max<int64_t>(1, frames)));
        demand = std::max(needed, demand + (needed - demand) * 0.02f);
        const auto decay = static_cast<float>(std::pow(0.03, static_cast<double>(frames) / rate));
        for (int i = 0; i < kLevels; ++i) levels[i] = std::max(levels[i] * decay, peaks[i]);
        ++calls, processed += frames;
        const Graph& g = *current;
        int voices = 0;
        for (const auto& t : g.tracks)
            for (const Voice& v : t.strip->voices)
                if (v.active) ++voices;
        active_voices.store(voices, std::memory_order_relaxed);
        const bool finished = cursor.playing && (cursor.loop ? cursor.last <= cursor.first :
                                                 !g.endless && cursor.position - g.latency >= cursor.last);
        publish(finished);
        return finished;
    }

private:
    bool parallel = false;

    template <typename Work>
    void each(const std::vector<int>& stage, const Work& work) {
        auto one = [&](int i) {
            const auto begun = std::chrono::steady_clock::now();
            work(stage[static_cast<size_t>(i)]);
            busy.fetch_add(std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - begun).count(), std::memory_order_relaxed);
        };
        const int count = static_cast<int>(stage.size());
        if (parallel && count > 1) pool->run(count, one);
        else for (int i = 0; i < count; ++i) one(i);
    }

    void publish(bool finished) {
        sequence.fetch_add(1, std::memory_order_acq_rel);
        report.version.store(current->version, std::memory_order_relaxed), report.calls.store(calls, std::memory_order_relaxed);
        report.position.store(cursor.position, std::memory_order_relaxed), report.preroll.store(cursor.preroll, std::memory_order_relaxed);
        report.first.store(cursor.first, std::memory_order_relaxed), report.last.store(cursor.last, std::memory_order_relaxed);
        report.processed.store(processed, std::memory_order_relaxed);
        report.loop.store(cursor.loop, std::memory_order_relaxed), report.finished.store(finished, std::memory_order_relaxed);
        report.playing.store(cursor.playing, std::memory_order_relaxed);
        for (int i = 0; i < kLevels; ++i) report.levels[i].store(levels[i], std::memory_order_relaxed);
        sequence.fetch_add(1, std::memory_order_release);
        reached.store(current->version, std::memory_order_release);
    }

    static const Channel* channel_of(const Graph& g, const Strip* strip) {
        for (const auto& t : g.tracks) if (t.strip == strip) return &t;
        for (const auto& b : g.buses) if (b.strip == strip) return &b;
        return nullptr;
    }

    // ------------------------------------------------------------------ transport
    void accept(const Graph& g) {
        const Graph& old = *current;
        if (old.mix != g.mix) {
            const bool same = old.tempos.size() == g.tempos.size() &&
                std::equal(old.tempos.begin(), old.tempos.end(), g.tempos.begin(), [](const Tempo& a, const Tempo& b) {
                    return a.beat == b.beat && a.seconds == b.seconds && a.bpm == b.bpm; });
            if (!same) {
                auto remap = [&](int64_t frame) {
                    return rounded(time_at(g, beat_at(old, static_cast<double>(frame) / rate)) * rate);
                };
                cursor.position = remap(cursor.position), cursor.first = remap(cursor.first), cursor.last = remap(cursor.last);
                jumped = true;
            }
            if (!cursor.loop) cursor.last = g.frames;
        }
        const auto before = cursor.position;
        if (old.cycle != g.cycle) {
            cursor.loop = g.loop;
            if (cursor.loop) cursor.first = g.first;
            cursor.last = cursor.loop ? g.last : g.frames;
        }
        if (cursor.loop && cursor.last > cursor.first && cursor.position >= cursor.last) cursor.position = cursor.first;
        if (old.seek != g.seek) {
            cursor.position = g.target, cursor.preroll = g.preroll;
            if (cursor.loop && cursor.position >= cursor.last) cursor.loop = false, cursor.last = g.frames;
        }
        if (cursor.playing != g.playing) {
            if (!g.playing) stop_notes(g, false), ghost = before;
            cursor.playing = g.playing, jumped = true;
        } else if (old.seek != g.seek || before != cursor.position) {
            if (cursor.playing) ghost = before, stop_notes(g, true);
            jumped = true;
        }
        auto clear_effects = [](const auto& self, const std::vector<Effect>& effects) -> void {
            for (const Effect& e : effects) {
                if (e.node) e.node->clear_live();
                self(self, e.children);
            }
        };
        for (const auto& t : g.tracks) {
            t.strip->clear_live_gain();
            t.strip->clear_live_sends();
            clear_effects(clear_effects, t.effects);
            const Channel* was = channel_of(old, t.strip);
            if (!was || was->structure != t.structure) t.strip->fresh = true;
            if (was && was->plugin != t.plugin) for (auto& m : t.strip->members) m.notes = 0;  // the new plug-in holds no note
            if (!was) {  // a channel that comes back must not go on with sounds from back then
                for (Voice& v : t.strip->voices) v.active = false;
                t.strip->keys = 0;
            }
            if (was && was->samples != t.samples)  // the old recordings are only kept for a moment
                for (Voice& v : t.strip->voices) if (v.active && v.zone) v.kill(rate);
            if (was && was->synth.articulation != t.synth.articulation) t.strip->articulation = -1;
        }
        for (const auto& b : g.buses) {
            b.strip->clear_live_gain();
            b.strip->clear_live_sends();
            clear_effects(clear_effects, b.effects);
            if (const Channel* was = channel_of(old, b.strip); !was || was->structure != b.structure) b.strip->fresh = true;
        }
        current = &g;
    }

    void stop_notes(const Graph& g, bool quickly) {
        for (const auto& t : g.tracks) {
            for (Voice& v : t.strip->voices)
                if (v.active && !v.live) quickly ? v.kill(rate) : v.release();
            if (auto* sink = dynamic_cast<NoteSink*>(t.plugin)) t.strip->hush(*sink);
            for (const Effect& e : t.effects)
                if (e.kind == kPlugin && e.midi >= 0)
                    if (auto* sink = dynamic_cast<NoteSink*>(e.node)) sink->silence();
        }
        for (const auto& b : g.buses)
            for (const Effect& e : b.effects)
                if (e.kind == kPlugin && e.midi >= 0)
                    if (auto* sink = dynamic_cast<NoteSink*>(e.node)) sink->silence();
    }

    // How a strip leaves the old graph: anything whose chain changes fades out before the exchange.
    bool leaves(const Channel& c) const {
        const Channel* will = channel_of(*next, c.strip);
        return !will || will->structure != c.structure;
    }

    int step(float* output, int limit) {
        if (next) {
            bool wait = false;
            for (const auto& t : current->tracks) wait |= t.strip->level > 0 && leaves(t);
            for (const auto& b : current->buses) wait |= b.strip->level > 0 && leaves(b);
            if (!wait) {
                const Graph* was = current;
                accept(*next);
                next = nullptr;
                return render(output, limit, was);
            }
        }
        return render(output, limit, nullptr);
    }

    int render(float* output, int limit, const Graph* was) {
        const Graph& g = *current;
        const bool before = cursor.playing && cursor.preroll > 0;
        const bool rolling = cursor.playing && !before;
        int n = limit;
        if (before) n = static_cast<int>(std::min<int64_t>(n, cursor.preroll));
        else if (rolling && cursor.loop && cursor.last > cursor.first) n = static_cast<int>(std::min<int64_t>(n, cursor.last - cursor.position));
        const int64_t position = cursor.position;
        if (transport_end > position && rolling)
            n = static_cast<int>(std::min<int64_t>(n, transport_end - position));
        for (size_t b = 0; b < g.buses.size(); ++b) std::fill_n(mixes[b].data(), 2 * n, 0.0);

        // Channels of a stage may run side by side. They are always added up in the same order.
        // Render a multi-output instrument exactly once before the individual strips read its buses.
        if (!g.split_instruments.empty()) each(g.split_instruments, [&](int row) {
            const auto& t = g.tracks[size_t(row)];
            float main[2 * kQuantum]{};
            plugin_notes(t, position, n, rolling, main);
        });
        for (const auto& stage : g.track_stages)
            each(stage, [&](int row) {
                const auto t0 = std::chrono::steady_clock::now();
                const Channel& t = g.tracks[static_cast<size_t>(row)];
                const Channel* old = was ? channel_of(*was, t.strip) : &t;
                float work[2 * kQuantum]{};
                bool heard = source(t, old, position, n, rolling, work);
                heard |= live(t, n, work);
                for (const Feed& f : t.feeds) {
                    const Ring& from = g.tracks[static_cast<size_t>(f.track)].strip->output;
                    for (int i = 0; i < n; ++i) {
                        const float* x = from.back(f.delay + n - 1 - i);
                        work[2 * i] += x[0], work[2 * i + 1] += x[1];
                    }
                    heard = true;
                }
                strip(g, t, work, n, position, heard, row);
                if (row >= 0 && row < kMaxTracks && n > 0) {
                    const float frac = static_cast<float>(std::chrono::duration_cast<std::chrono::nanoseconds>(
                        std::chrono::steady_clock::now() - t0).count() * 1e-9 * rate / n);
                    const float prev = track_load[row].load(std::memory_order_relaxed);
                    track_load[row].store(std::max(frac, prev * 0.92f), std::memory_order_relaxed);
                }
            });
        for (const int row : g.order) route(g.tracks[static_cast<size_t>(row)], n, static_cast<double>(position - g.tracks[static_cast<size_t>(row)].latency));
        for (const auto& stage : g.bus_stages) {
            each(stage, [&](int b) {
                const auto t0 = std::chrono::steady_clock::now();
                const auto at = static_cast<size_t>(b);
                float bus_work[2 * kQuantum];
                for (int i = 0; i < 2 * n; ++i) bus_work[i] = static_cast<float>(mixes[at][static_cast<size_t>(i)]);
                strip(g, g.buses[at], bus_work, n, position, true,
                      at + 1 == g.buses.size() ? static_cast<int>(g.tracks.size()) : kMaxTracks + 1 + b);
                for (int i = 0; i < 2 * n; ++i) mixes[at][static_cast<size_t>(i)] = static_cast<double>(bus_work[i]);
                if (b >= 0 && b < kMaxBuses && n > 0) {
                    const float frac = static_cast<float>(std::chrono::duration_cast<std::chrono::nanoseconds>(
                        std::chrono::steady_clock::now() - t0).count() * 1e-9 * rate / n);
                    const float prev = bus_load[b].load(std::memory_order_relaxed);
                    bus_load[b].store(std::max(frac, prev * 0.92f), std::memory_order_relaxed);
                }
            });
            for (const int b : stage) route(g.buses[static_cast<size_t>(b)], n, static_cast<double>(position - g.buses[static_cast<size_t>(b)].latency));
        }
        if (solo >= 0) {
            const Strip& s = *g.tracks[solo].strip;
            s.key.copy(output, n, 0);
        } else {
            finish(g, output, n, position, rolling);
            if (aux_outputs) {
                for (size_t bi = 0; bi + 1 < g.buses.size(); ++bi) {
                    const int pair = g.buses[bi].output_pair;
                    if (pair >= 0 && pair + 1 < aux_channels && aux_outputs[pair] && aux_outputs[pair + 1]) {
                        const double* mix = mixes[bi].data();
                        for (int i = 0; i < n; ++i) {
                            aux_outputs[pair][aux_offset + i] += static_cast<float>(mix[2 * i]);
                            aux_outputs[pair + 1][aux_offset + i] += static_cast<float>(mix[2 * i + 1]);
                        }
                    }
                }
            }
        }
        if ((before || (rolling && g.click))) clicks(position - cursor.preroll - g.latency, n, output);
        const int64_t at = scope_head.load(std::memory_order_relaxed);
        for (int i = 0; i < n; ++i)
            for (int c = 0; c < 2; ++c) scope[2 * ((at + i) % kScope) + c].store(output[2 * i + c], std::memory_order_relaxed);
        scope_head.store(at + n, std::memory_order_release);

        ghost = -1, jumped = false;
        if (before) {
            cursor.preroll -= n;
            jumped = cursor.preroll == 0;
        } else if (rolling) {
            cursor.position += n;
            if (cursor.loop && cursor.position == cursor.last && cursor.last > cursor.first) {
                ghost = cursor.last, cursor.position = cursor.first, jumped = true;
                stop_notes(g, false);
            }
        }
        return n;
    }

    // ------------------------------------------------------------------ sources
    static double fade(double length, double at, double power) {
        const double x = std::clamp(at / length, 0.0, 1.0);
        return power == 1 ? x : std::pow(x, power);
    }

    static inline float cubic_interp(float y0, float y1, float y2, float y3, double t) {
        const double a = -0.5 * y0 + 1.5 * y1 - 1.5 * y2 + 0.5 * y3;
        const double b = y0 - 2.5 * y1 + 2.0 * y2 - 0.5 * y3;
        const double c = -0.5 * y0 + 0.5 * y2;
        return static_cast<float>(((a * t + b) * t + c) * t + y1);
    }

    // Recordings are a function of the timeline position, so a jump or an edit can fade between two readings.
    // `slope` 0 plays them plainly, 1 fades in and -1 out; `reference` leaves notes alone that begin after it.
    bool recordings(const Channel& t, int64_t position, int n, int slope, int64_t reference, float* out) const {
        if (!t.events) return false;
        const auto& list = t.events->list;
        const auto end = std::lower_bound(list.begin(), list.end(), position + n, [](const Event& e, int64_t at) { return e.start < at; });
        auto e = std::upper_bound(list.begin(), end, position, [](int64_t at, const Event& e) { return at < e.reach; });
        bool heard = false;
        for (; e != end; ++e) {
            const int64_t first = std::max(position, e->start), last = std::min(position + n, e->start + e->frames);
            if ((!e->audio && !e->stream) || first >= last || (slope < 0 && e->start >= reference)) continue;
            heard = true;
            const int64_t at = first - e->start, count = last - first;
            float* y = out + 2 * (first - position);
            const auto level_l = static_cast<float>(e->left * t.synth.gain), level_r = static_cast<float>(e->right * t.synth.gain);
            const bool fading = slope && !(slope > 0 && e->start >= reference);
            const bool plain = !fading && (!e->in_length || e->in_at + at >= e->in_length) &&
                (!e->out_length || e->out_at - (at + count) >= e->out_length) && at + count <= e->frames - e->cut;
            const double speed = e->rate > 0 ? e->rate : 1.0;
            if (e->stretch_mode == 1 && speed != 1.0) {
                // Allocation-free 2x-overlapping Hann WSOLA with bounded phase-alignment search.
                constexpr int64_t kGrain = 4096, kHop = 2048, kSearch = 128, kCmp = 64;
                const int64_t src_len = e->source_frames > 0 ? e->source_frames : e->frames;
                const int64_t g_min = (at / kHop) - 1;
                const int64_t g_max = (at + count - 1) / kHop;
                float accum[2 * kQuantum]{};
                float gscratch[2 * kQuantum];
                float ref_buf[kCmp];
                float cand_buf[kCmp];
                auto read_mono = [&](int64_t idx) -> float {
                    if (idx < 0 || idx >= src_len) return 0.f;
                    if (e->audio) return 0.5f * (e->audio[2 * idx] + e->audio[2 * idx + 1]);
                    float tmp[2]{};
                    e->stream->read_rt(e->stream_offset + idx, tmp, 1);
                    return 0.5f * (tmp[0] + tmp[1]);
                };
                for (int64_t g = g_min; g <= g_max; ++g) {
                    const int64_t g_start = g * kHop;
                    const int64_t k0 = std::max<int64_t>(at, g_start);
                    const int64_t k1 = std::min<int64_t>(at + count, g_start + kGrain);
                    if (k0 >= k1) continue;
                    int64_t src_nominal = rounded(static_cast<double>(g_start) * speed);
                    int64_t best_shift = 0;
                    if (g > 0 && e->audio && src_nominal > kSearch && src_nominal + kSearch + kCmp < src_len) {
                        const int64_t prev_tail = rounded(static_cast<double>((g - 1) * kHop) * speed) + kHop;
                        if (prev_tail >= 0 && prev_tail + kCmp < src_len) {
                            for (int64_t m = 0; m < kCmp; ++m) ref_buf[m] = read_mono(prev_tail + m);
                            double best_corr = -1e30;
                            for (int64_t s = -kSearch; s <= kSearch; s += 4) {
                                double corr = 0.0;
                                for (int64_t m = 0; m < kCmp; m += 2) {
                                    cand_buf[m] = read_mono(src_nominal + s + m);
                                    corr += static_cast<double>(ref_buf[m]) * static_cast<double>(cand_buf[m]);
                                }
                                if (corr > best_corr) { best_corr = corr; best_shift = s; }
                            }
                        }
                    }
                    const int64_t len = k1 - k0;
                    const int64_t src_base = src_nominal + best_shift + (k0 - g_start);
                    if (e->stream) {
                        e->stream->read_rt(e->stream_offset + src_base, gscratch, len);
                    }
                    for (int64_t j = 0; j < len; ++j) {
                        const int64_t out_i = (k0 - at) + j;
                        const int64_t off = (k0 + j) - g_start;
                        const float w = static_cast<float>(0.5 - 0.5 * sine(static_cast<double>(off) / static_cast<double>(kGrain) + 0.25));
                        const int64_t sidx = src_base + j;
                        if (sidx >= 0 && sidx < src_len) {
                            const float sl = e->audio ? e->audio[2 * sidx] : gscratch[2 * j];
                            const float sr = e->audio ? e->audio[2 * sidx + 1] : gscratch[2 * j + 1];
                            accum[2 * out_i] += sl * w;
                            accum[2 * out_i + 1] += sr * w;
                        }
                    }
                }
                for (int64_t i = 0; i < count; ++i) {
                    if (plain) {
                        y[2 * i] += accum[2 * i] * level_l;
                        y[2 * i + 1] += accum[2 * i + 1] * level_r;
                        continue;
                    }
                    double gain = 1;
                    const auto k = static_cast<double>(at + i);
                    if (e->in_length) gain *= fade(e->in_length, e->in_at + k, e->in_power);
                    if (e->out_length) gain *= fade(e->out_length, e->out_at - k, e->out_power);
                    if (const int64_t left = e->frames - 1 - (at + i); e->cut && left < e->cut)
                        gain *= e->cut > 1 ? static_cast<double>(left) / static_cast<double>(e->cut - 1) : 0;
                    if (fading) {
                        const double p = static_cast<double>(first - position + i) / n;
                        gain *= slope > 0 ? p : 1 - p;
                    }
                    y[2 * i] += static_cast<float>(accum[2 * i] * gain * level_l);
                    y[2 * i + 1] += static_cast<float>(accum[2 * i + 1] * gain * level_r);
                }
                continue;
            }
            if (speed != 1.0) {
                float scratch[2 * (4 * kQuantum + 12)];
                const int64_t src_len = e->source_frames > 0 ? e->source_frames : e->frames;
                const double p0 = static_cast<double>(at) * speed;
                const double p1 = static_cast<double>(at + count - 1) * speed;
                const int64_t win_lo = std::max<int64_t>(0, static_cast<int64_t>(std::floor(p0)) - 1);
                const int64_t win_hi = std::min<int64_t>(src_len - 1, static_cast<int64_t>(std::floor(p1)) + 2);
                if (win_lo > win_hi) continue;
                const int64_t span = win_hi - win_lo + 1;
                if (e->stream) {
                    if (span > 4 * kQuantum + 12) continue;
                    e->stream->read_rt(e->stream_offset + win_lo, scratch, span);
                }
                auto sample_at = [&](int64_t idx, int ch) -> float {
                    const int64_t c = std::clamp(idx, win_lo, win_hi);
                    return e->audio ? e->audio[2 * c + ch] : scratch[2 * (c - win_lo) + ch];
                };
                for (int64_t i = 0; i < count; ++i) {
                    const double pos = static_cast<double>(at + i) * speed;
                    if (pos < 0 || pos >= static_cast<double>(src_len)) continue;
                    const int64_t base = static_cast<int64_t>(std::floor(pos));
                    const double frac = pos - static_cast<double>(base);
                    const float l = cubic_interp(sample_at(base - 1, 0), sample_at(base, 0), sample_at(base + 1, 0), sample_at(base + 2, 0), frac);
                    const float r = cubic_interp(sample_at(base - 1, 1), sample_at(base, 1), sample_at(base + 1, 1), sample_at(base + 2, 1), frac);
                    if (plain) {
                        y[2 * i] += l * level_l, y[2 * i + 1] += r * level_r;
                        continue;
                    }
                    double gain = 1;
                    const auto k = static_cast<double>(at + i);
                    if (e->in_length) gain *= fade(e->in_length, e->in_at + k, e->in_power);
                    if (e->out_length) gain *= fade(e->out_length, e->out_at - k, e->out_power);
                    if (const int64_t left = e->frames - 1 - (at + i); e->cut && left < e->cut)
                        gain *= e->cut > 1 ? static_cast<double>(left) / static_cast<double>(e->cut - 1) : 0;
                    if (fading) {
                        const double p = static_cast<double>(first - position + i) / n;
                        gain *= slope > 0 ? p : 1 - p;
                    }
                    y[2 * i] += static_cast<float>(l * gain * level_l), y[2 * i + 1] += static_cast<float>(r * gain * level_r);
                }
                continue;
            }
            float scratch[2 * kQuantum];
            const float* x = nullptr;
            if (e->audio) {
                x = e->audio + 2 * at;
            } else {
                e->stream->read_rt(e->stream_offset + at, scratch, count);
                x = scratch;
            }
            if (plain) {
                for (int64_t i = 0; i < count; ++i) y[2 * i] += x[2 * i] * level_l, y[2 * i + 1] += x[2 * i + 1] * level_r;
                continue;
            }
            for (int64_t i = 0; i < count; ++i) {
                double gain = 1;
                const auto k = static_cast<double>(at + i);
                if (e->in_length) gain *= fade(e->in_length, e->in_at + k, e->in_power);
                if (e->out_length) gain *= fade(e->out_length, e->out_at - k, e->out_power);
                if (const int64_t left = e->frames - 1 - (at + i); e->cut && left < e->cut)
                    gain *= e->cut > 1 ? static_cast<double>(left) / static_cast<double>(e->cut - 1) : 0;
                if (fading) {
                    const double p = static_cast<double>(first - position + i) / n;
                    gain *= slope > 0 ? p : 1 - p;
                }
                y[2 * i] += static_cast<float>(x[2 * i] * gain * level_l), y[2 * i + 1] += static_cast<float>(x[2 * i + 1] * gain * level_r);
            }
        }
        return heard;
    }

    bool source(const Channel& t, const Channel* old, int64_t position, int n, bool rolling, float* out) {
        if (t.pad_source) {
            if (auto* source = dynamic_cast<const NoteSink*>(t.pad_source)) source->read_output(t.pad_bus, t.pad_rest, out, n);
            return true;
        }
        bool heard = false;
        if (ghost >= 0 && old) heard |= recordings(*old, ghost, n, -1, ghost, out);
        if (rolling) {
            const bool edited = old && old->events != t.events && ghost < 0 && !jumped;
            if (edited) {
                heard |= recordings(*old, position, n, -1, position, out);
                heard |= recordings(t, position, n, 1, position, out);
            } else {
                heard |= recordings(t, position, n, jumped ? 1 : 0, position, out);
            }
        }
        if (t.split) return heard;
        if (t.source == 1 && t.events && rolling) start_notes(t, position, n);
        if (t.source == 2) return plugin_notes(t, position, n, rolling, out) || heard;
        Strip& s = *t.strip;
        for (Voice& v : s.voices) {
            if (!v.active || v.live) continue;
            heard = true;
            double from = 0, to = 0, wheel = 0;
            const Curve* level = nullptr;
            if (v.control && t.events && v.control <= static_cast<int64_t>(t.events->controls.size()) && rolling) {
                const Control& c = t.events->controls[static_cast<size_t>(v.control - 1)];
                const bool shakes = t.synth.wheel_vibrato != 0;
                from = bend_of(c, static_cast<double>(position), shakes), to = bend_of(c, static_cast<double>(position + n), shakes);
                if (!c.depth.empty()) wheel = curve_at(c.depth, static_cast<double>(position + n));
                if (!c.level.empty()) level = &c.level;
            }
            double swell0 = 1, swell1 = 1;
            if (v.touch) {
                const double first = static_cast<double>(position), last = first + n;
                double bend = v.leaned, pressure = v.pressed, slide = 0.5 + v.bright / kTouchBright;
                if (rolling && v.events == t.events.get()) {  // after an edit or a stop the note stays where it is
                    const Control& c = t.events->controls[static_cast<size_t>(v.touch - 1)];
                    const double at = v.primed ? last : first + std::clamp(static_cast<double>(-v.age), 0.0, static_cast<double>(n));
                    if (!c.bend.empty()) bend = curve_at(c.bend, at);
                    if (!c.depth.empty()) pressure = curve_at(c.depth, at);
                    if (!c.level.empty()) slide = curve_at(c.level, at);
                }
                touch(t, v, bend, pressure, slide, kWheelHz * first / rate, kWheelHz * last / rate, from, to, wheel, swell0, swell1);
            }
            const int skip = static_cast<int>(std::min<int64_t>(n, std::max<int64_t>(0, -v.age)));
            v.age += skip;
            if (skip >= n) continue;
            if (!level && swell0 == 1 && swell1 == 1) { v.render(t, rate, out + 2 * skip, n - skip, from, to, wheel); continue; }
            float own[2 * kQuantum]{};
            v.render(t, rate, own + 2 * skip, n - skip, from, to, wheel);
            const double level0 = level ? curve_at(*level, static_cast<double>(position)) : 1, level1 = level ? curve_at(*level, static_cast<double>(position + n)) : 1;
            add_scaled(own, n, level0 * swell0, level1 * swell1, out);
        }
        return heard;
    }

    // Moves a voice to where its own finger is: pitch, pressure as the wheel and a swell, slide as brightness.
    void touch(const Channel& t, Voice& v, double bend, double pressure, double slide, double phase0, double phase1, double& from, double& to, double& wheel,
               double& swell0, double& swell1) const {
        if (!v.primed) v.leaned = bend, v.pressed = pressure;
        const double shake = t.synth.wheel_vibrato == 0 ? 0 : kWheelDepth;
        from += v.leaned + shake * v.pressed * sine(phase0), to += bend + shake * pressure * sine(phase1);
        swell0 = 1 + kTouchSwell * v.pressed, swell1 = 1 + kTouchSwell * pressure;
        wheel = std::min(1.0, wheel + pressure);
        v.leaned = bend, v.pressed = pressure, v.bright = kTouchBright * (slide - 0.5);
    }

    static void add_scaled(const float* x, int n, double from, double to, float* out) {
        for (int i = 0; i < n; ++i) {
            const auto gain = static_cast<float>(from + (to - from) * i / n);
            out[2 * i] += x[2 * i] * gain, out[2 * i + 1] += x[2 * i + 1] * gain;
        }
    }

    double bend_of(const Control& c, double frame, bool shakes) const {
        double b = c.bend.empty() ? 0 : curve_at(c.bend, frame);
        if (shakes && !c.depth.empty()) b += kWheelDepth * curve_at(c.depth, frame) * sine(kWheelHz * (frame - static_cast<double>(c.origin)) / rate);
        return b;
    }

    void follow(const Channel& t, const PendingNote& note, NoteSink& sink, int offset, double frame) const {
        if (!note.touch) { sink.touch(offset, note.channel, 0, 0, 0.5); return; }
        const Control& c = t.events->controls[static_cast<size_t>(note.touch - 1)];
        sink.touch(offset, note.channel, c.bend.empty() ? 0 : curve_at(c.bend, frame) / kTouchRange, c.depth.empty() ? 0 : curve_at(c.depth, frame),
                   c.level.empty() ? 0.5 : curve_at(c.level, frame));
    }

    void start_notes(const Channel& t, int64_t position, int n) {
        const auto& list = t.events->list;
        const auto end = std::lower_bound(list.begin(), list.end(), position + n, [](const Event& e, int64_t at) { return e.start < at; });
        auto e = jumped ? std::upper_bound(list.begin(), end, position, [](int64_t at, const Event& e) { return at < e.reach; })
                        : std::lower_bound(list.begin(), end, position, [](const Event& e, int64_t at) { return e.start < at; });
        for (; e != end; ++e) {
            const int64_t age = position - e->start;
            if (e->audio || e->stream || age >= e->gate) continue;
            Start note;
            note.pitch = static_cast<int>(e->pitch), note.velocity = e->velocity, note.gain = e->left, note.gate = e->gate, note.age = age;
            // Extend built-in synth/sampler note release when CC 64 (sustain pedal) is held at note-off.
            if (e->control && t.events && e->control <= static_cast<int64_t>(t.events->controls.size())) {
                const Control& ctrl = t.events->controls[static_cast<size_t>(e->control - 1)];
                for (const auto& [number, curve] : ctrl.raw) {
                    if (number == 64 && !curve.empty()) {
                        const double end_frame = static_cast<double>(e->start + e->gate);
                        if (curve_at(curve, end_frame) >= 0.5) {
                            for (const Point& pt : curve) {
                                if (pt.frame > end_frame && pt.value < 0.5) {
                                    note.gate = std::min<int64_t>(static_cast<int64_t>(pt.frame - e->start), e->gate + 60 * int64_t(rate));
                                    break;
                                }
                            }
                        }
                        break;
                    }
                }
            }
            note.turn = e->turn, note.control = e->control, note.articulation = e->articulation, note.tied = e->tied != 0, note.touch = e->touch;
            note.chance = static_cast<uint32_t>(e->start);
            start(t, note);
        }
    }

    struct Start {
        int pitch = 60;
        double velocity = 0, gain = 0;
        int64_t gate = 0, age = 0, turn = 0, key = 0, control = 0, articulation = -1, touch = 0;
        bool live = false, tied = false;
        uint32_t chance = 0;
    };

    // A note of the instrument: a voice for its oscillators and one for every recording that belongs to it.
    void start(const Channel& t, const Start& note) {
        Strip& s = *t.strip;
        const Synth& synth = t.synth;
        const int64_t first = s.order;
        double from = -1;
        if (!is(synth.mode, kPoly)) {
            const int64_t wait = std::max<int64_t>(0, -note.age);
            for (Voice& v : s.voices) {
                if (!v.active || v.live != note.live || v.ringing || v.cut >= 0) continue;
                const bool held = v.live ? v.age < v.gate : v.age + wait <= v.gate;
                if (held) from = v.pitch + v.slide(rate, synth.glide, v.age);
                if (is(synth.mode, kLegato) && note.tied && held && !v.zone && note.age <= 0) {
                    v.turn_at = v.age + wait, v.turn_to = note.pitch - v.pitch, v.turn_gate = note.gate >= kHeld ? kHeld : v.turn_at + note.gate;
                    v.gate = std::max(v.gate, v.turn_at), v.key = note.key, v.control = note.control, v.touch = note.touch, v.events = t.events.get();
                    s.last_pitch = note.pitch;
                    if (!t.samples) return;
                } else {
                    if (note.live) v.kill(rate, v.zone ? 0.02 : 0.005);
                    else v.gate = std::min(v.gate, v.age + wait), v.cut = v.age < 0 ? 0 : wait + static_cast<int64_t>(0.005 * rate), v.cut_length = static_cast<int64_t>(0.005 * rate);
                }
            }
        }
        if (synth.glide <= 0 || (is(synth.mode, kLegato) && !note.tied)) from = note.pitch;
        else if (from < 0) from = s.last_pitch < 0 ? note.pitch : s.last_pitch;
        s.last_pitch = note.pitch;
        const int64_t elapsed = std::max<int64_t>(0, note.age);
        auto prepare = [&](double velocity, double gain, int64_t gate) -> Voice& {
            Voice& v = s.free_voice();
            v.begin(note.pitch, velocity, gain, gate, elapsed, rate, note.chance ^ static_cast<uint32_t>(s.order + 1));
            v.age = note.age, v.live = note.live, v.key = note.key, v.control = note.control, v.touch = note.touch, v.events = t.events.get(), v.order = ++s.order;
            v.slide_from = from - note.pitch;
            return v;
        };
        if (!t.samples || synth.layer > 0) prepare(note.velocity, note.gain * (t.samples ? synth.layer : 1), note.gate);
        if (!t.samples) return;
        const int velocity = std::clamp(static_cast<int>(std::nearbyint(note.velocity * 127)), 1, 127);
        const int64_t style = note.articulation >= 0 ? note.articulation : s.articulation >= 0 && note.live ? s.articulation : static_cast<int64_t>(synth.articulation);
        for (const int index : t.samples->keys[note.pitch]) {
            const Zone& z = t.samples->zones[static_cast<size_t>(index)];
            const bool ends = note.gate < kHeld && z.on_release != 0;
            if (!z.plays(note.pitch, velocity, note.turn, style, ends)) continue;
            if (ends && synth.grains != 0) continue;
            const bool whole = ends || (synth.grains == 0 && (is(z.loop, kOneShot) || synth.one_shot != 0));
            const double fall = ends ? from_db(-z.fall * static_cast<double>(note.gate) / rate) : 1;
            Voice& v = prepare(note.velocity, z.level(velocity) * fall, whole ? kHeld : note.gate);
            v.ringing = whole, v.length = z.release, v.granular = synth.grains != 0;
            if (ends) v.age = note.age - note.gate, v.slide_from = 0;
            v.sample(z, rate);
            if (z.group != 0)
                for (Voice& other : s.voices)
                    if (other.active && other.zone && other.order <= first && other.zone->stopped_by == z.group) other.kill(rate, 0.03);
        }
    }

    // The sounds of a live key that comes up, such as the damper of a piano.
    void lift(const Channel& t, int pitch, double velocity, int64_t held) {
        if (!t.samples || t.synth.grains != 0) return;
        Strip& s = *t.strip;
        const int struck = std::clamp(static_cast<int>(std::nearbyint(velocity * 127)), 1, 127);
        const int64_t style = s.articulation >= 0 ? s.articulation : static_cast<int64_t>(t.synth.articulation);
        for (const int index : t.samples->keys[pitch]) {
            const Zone& z = t.samples->zones[static_cast<size_t>(index)];
            if (!z.plays(pitch, struck, s.strokes[pitch], style, true)) continue;
            Voice& v = s.free_voice();
            v.begin(pitch, velocity, z.level(struck) * from_db(-z.fall * static_cast<double>(held) / rate), kHeld, 0, rate, static_cast<uint32_t>(s.order));
            v.live = v.ringing = true, v.key = -1, v.order = ++s.order, v.length = z.release;
            v.sample(z, rate);
        }
    }

    // Tells a plug-in where on the timeline its next block lies and moves its automated controls there.
    void prepare(NoteSink& sink, const std::vector<Steer>& steers, double frame, bool rolling) const {
        const double seconds = frame / rate, beat = beat_at(*current, seconds);
        const auto tempo = std::upper_bound(current->tempos.begin() + 1, current->tempos.end(), seconds,
                                            [](double value, const Tempo& entry) { return value < entry.seconds; }) - 1;
        const auto meter = std::upper_bound(current->meters.begin() + 1, current->meters.end(), beat,
                                            [](double value, const Meter& entry) { return value < entry.beat; }) - 1;
        sink.clock(tempo->bpm, beat, *meter, seconds, rolling);
        for (const Steer& s : steers) sink.turn(s.control, curve_at(s.curve, frame));
    }

    // Feeds timeline notes, pitch bend and controllers of `src` to a hosted plug-in.
    // With `own` the plug-in is the instrument of `src`, and with MPE each of its notes gets a channel.
    void feed_plugin_midi(NoteSink& sink, const Channel& src, int64_t position, int n, bool rolling, Strip* own = nullptr) const {
        if (!rolling) return;
        const bool mpe = own && src.mpe;
        for (int i = 0; i < sink.waiting;) {
            if (sink.pending[i].end < position + n) {
                sink.note(static_cast<int>(std::max<int64_t>(0, sink.pending[i].end - position)),
                          sink.pending[i].pitch, 0, sink.pending[i].channel);
                if (mpe) own->leave(sink.pending[i].channel);
                sink.pending[i] = sink.pending[--sink.waiting];
            } else ++i;
        }
        if (!src.events) return;
        const double at = static_cast<double>(position);
        const int ch = mpe ? 1 : std::clamp(src.midi_channel, 1, 16);
        const auto active = [&](const Control& c, const Curve& curve) {
            return !curve.empty() && at + n > static_cast<double>(c.origin) && at <= curve.back().frame + kQuantum;
        };
        for (const Control& c : src.events->controls) {
            if (c.single) continue;
            if (active(c, c.bend)) sink.wheel(0, curve_at(c.bend, at) / kBendRange, ch);
            for (const auto& [number, curve] : c.raw)
                if (active(c, curve)) sink.control(0, number, curve_at(curve, at), ch);
        }
        const auto& list = src.events->list;
        const auto end = std::lower_bound(list.begin(), list.end(), position + n, [](const Event& e, int64_t f) { return e.start < f; });
        auto e = jumped ? std::upper_bound(list.begin(), end, position, [](int64_t f, const Event& e) { return f < e.reach; })
                        : std::lower_bound(list.begin(), end, position, [](const Event& e, int64_t f) { return e.start < f; });
        for (; e != end; ++e) {
            const int64_t age = position - e->start;
            if (e->audio || e->stream || age >= e->gate || sink.waiting == 128) continue;
            const int offset = static_cast<int>(std::max<int64_t>(0, -age));
            const PendingNote note{e->start + e->gate, static_cast<int>(e->pitch), mpe ? own->member(true) : ch, e->touch, src.events.get()};
            if (mpe) follow(src, note, sink, offset, static_cast<double>(position + offset));
            sink.note(offset, note.pitch, e->velocity, note.channel);
            sink.pending[sink.waiting++] = note;
        }
        for (int i = 0; mpe && i < sink.waiting; ++i)
            if (const PendingNote& note = sink.pending[i]; note.touch && note.events == src.events.get() && note.end - position > n)
                follow(src, note, sink, n - 1, static_cast<double>(position + n));
    }

    static bool steers_moving(const std::vector<Steer>& steers, double frame, int n) {
        if (steers.empty() || n <= kBlock) return false;
        for (const Steer& s : steers) {
            if (curve_at(s.curve, frame) != curve_at(s.curve, frame + n)) return true;
        }
        return false;
    }

    bool plugin_notes(const Channel& t, int64_t position, int n, bool rolling, float* out) {
        auto* sink = dynamic_cast<NoteSink*>(t.plugin);
        if (!t.plugin || !sink) return false;
        const bool active_roll = rolling && (transport_end < 0 || position < transport_end);
        sink->zone(t.mpe);
        // The strips of the pads read the outputs of one whole run.
        const bool subblock = active_roll && !t.split && steers_moving(t.steers, static_cast<double>(position), n);
        if (!subblock) {
            feed_plugin_midi(*sink, t, position, n, rolling, t.strip);
            prepare(*sink, t.steers, static_cast<double>(position), active_roll);
            float sound[2 * kQuantum]{};
            t.plugin->run(sound, n, nullptr);
            for (int i = 0; i < 2 * n; ++i) out[i] += static_cast<float>(sound[i] * t.synth.gain);
            return true;
        }
        for (int done = 0; done < n;) {
            const int chunk = std::min(kBlock, n - done);
            const int64_t sub_pos = position + done;
            const bool sub_roll = rolling && (transport_end < 0 || sub_pos < transport_end);
            feed_plugin_midi(*sink, t, sub_pos, chunk, rolling, t.strip);
            prepare(*sink, t.steers, static_cast<double>(sub_pos), sub_roll);
            float sound[2 * kBlock]{};
            t.plugin->run(sound, chunk, nullptr);
            for (int i = 0; i < 2 * chunk; ++i) out[2 * done + i] += static_cast<float>(sound[i] * t.synth.gain);
            done += chunk;
        }
        return true;
    }

    // ------------------------------------------------------------------ live notes
    void forward_live(const Command& c, int channel) {
        auto send = [&](NoteSink& sink) {
            if (c.type == Command::Wheel)
                c.key > 0 && c.key <= 128 ? sink.control(0, static_cast<int>(c.key), c.velocity, channel)
                                          : sink.wheel(0, c.bend / kBendRange, channel);
            else if (c.type == Command::PolyPressure)
                sink.poly_pressure(0, c.pitch, c.velocity, channel);
            else if (c.type == Command::NoteOn)
                sink.note(0, c.pitch, c.velocity, channel);
            else
                c.type == Command::AllOff ? sink.silence() : sink.note(0, c.pitch, 0, channel);
        };
        for (const auto& t : current->tracks)
            for (const Effect& e : t.effects)
                if (e.kind == kPlugin && e.midi >= 0 && current->tracks[static_cast<size_t>(e.midi)].strip == c.strip)
                    if (auto* sink = dynamic_cast<NoteSink*>(e.node)) send(*sink);
        for (const auto& b : current->buses)
            for (const Effect& e : b.effects)
                if (e.kind == kPlugin && e.midi >= 0 && current->tracks[static_cast<size_t>(e.midi)].strip == c.strip)
                    if (auto* sink = dynamic_cast<NoteSink*>(e.node)) send(*sink);
    }

    void play(const Command& c) {
        const Channel* t = channel_of(*current, c.strip);
        if (!t) return;
        Strip& s = *c.strip;
        const int ch = t->mpe ? 1 : std::clamp(t->midi_channel, 1, 16);
        auto* sink = t->source == 2 ? dynamic_cast<NoteSink*>(t->plugin) : nullptr;
        if (c.type != Command::SampleOn && c.type != Command::Touch) forward_live(c, std::clamp(t->midi_channel, 1, 16));
        if (c.type == Command::Wheel) {
            s.to_bend = c.bend, s.to_depth = c.depth, s.to_loud = c.gain;
            if (sink) c.key > 0 && c.key <= 128 ? sink->control(0, static_cast<int>(c.key), c.velocity, ch) : sink->wheel(0, c.bend / kBendRange, ch);
        } else if (c.type == Command::Touch) {
            Finger& f = s.new_finger(c.key);
            f.bend = c.bend, f.pressure = c.depth, f.slide = c.gain;
            if (sink && t->mpe && f.channel) sink->touch(0, f.channel, f.bend / kTouchRange, f.pressure, f.slide);
        } else if (c.type == Command::PolyPressure) {
            if (sink) sink->poly_pressure(0, c.pitch, c.velocity, ch);
            for (Voice& v : s.voices)
                if (v.active && v.live && v.pitch == c.pitch) v.pressure = std::clamp(c.velocity, 0.0, 1.0);
        } else if (c.type == Command::NoteOn) {
            if (sink) {
                if (t->mpe) {
                    sink->zone(true);
                    Finger& f = s.new_finger(c.key);
                    if (f.channel) s.leave(f.channel);
                    f.channel = s.member(true);
                    sink->touch(0, f.channel, f.bend / kTouchRange, f.pressure, f.slide);
                    sink->note(0, c.pitch, c.velocity, f.channel);
                } else sink->note(0, c.pitch, c.velocity, ch);
                return;
            }
            if (c.articulation >= 0) { s.articulation = c.articulation; return; }  // a key switch
            Start note;
            note.pitch = c.pitch, note.velocity = c.velocity, note.gain = c.gain, note.gate = c.frames > 0 ? c.frames : kHeld, note.age = -c.wait;
            note.live = true, note.key = c.key, note.turn = s.strokes[c.pitch]++, note.tied = s.keys > 0;
            note.chance = static_cast<uint32_t>(processed);
            if (note.gate >= kHeld) {
                if (s.keys == kHeldKeys) std::copy(s.pressed + 1, s.pressed + kHeldKeys, s.pressed), --s.keys;
                s.pressed[s.keys++] = {c.key, c.pitch, c.velocity, c.gain};
            }
            start(*t, note);
        } else if (c.type == Command::SampleOn) {
            for (LiveSample& other : s.samples)
                if (other.audio && other.pitch >= 0 && (c.stops[other.pitch / 64] >> (other.pitch % 64) & 1)) other.released = true, other.release = 0.025;
            LiveSample* free = s.samples;
            for (LiveSample& x : s.samples) {
                if (!x.audio) { free = &x; break; }
                if (x.position > free->position) free = &x;
            }
            free->audio = c.audio, free->frames = c.frames, free->wait = c.wait, free->key = c.key, free->position = 0;
            free->gain = c.gain, free->right = c.right, free->release = c.release, free->level = 1, free->pitch = c.pitch, free->released = false;
            free->bends = c.release >= 0;
        } else {
            if (c.type == Command::AllOff) s.keys = 0;
            const HeldKey* back = nullptr;  // with one voice the key pressed before sounds again
            for (int i = 0; i < s.keys; ++i)
                if (s.pressed[i].key == c.key) {
                    const bool top = i == s.keys - 1;
                    std::copy(s.pressed + i + 1, s.pressed + s.keys, s.pressed + i), --s.keys;
                    if (top && s.keys && !is(t->synth.mode, kPoly)) back = &s.pressed[s.keys - 1];
                    break;
                }
            if (back) {
                Start note;
                note.pitch = back->pitch, note.velocity = back->velocity, note.gain = back->gain, note.gate = kHeld, note.key = back->key;
                note.live = note.tied = true, note.turn = s.strokes[back->pitch]++, note.chance = static_cast<uint32_t>(processed);
                start(*t, note);
            }
            bool lifted = false;
            for (Voice& v : s.voices) {
                if (!v.active || !v.live || !(c.type == Command::AllOff || v.key == c.key) || (v.ringing && c.type != Command::AllOff)) continue;
                if (!lifted && c.type == Command::NoteOff && v.age < v.gate && v.age > 0) lift(*t, v.pitch, v.level, v.age), lifted = true;
                v.release();
            }
            for (LiveSample& x : s.samples)
                if (x.audio && (c.type == Command::AllOff || x.key == c.key)) {
                    if (x.wait > 0 && c.type == Command::AllOff) x.audio = nullptr;
                    else if (x.release >= 0) x.released = true;
                }
            if (sink && c.type == Command::AllOff) s.hush(*sink);
            else if (sink) {
                Finger* f = s.finger(c.key);
                const int own = f ? std::exchange(f->channel, 0) : 0;
                sink->note(0, c.pitch, 0, own ? own : ch);
                if (own) s.leave(own);
            }
            if (c.type == Command::AllOff) for (Finger& f : s.fingers) f = {};
        }
    }

    bool live(const Channel& t, int n, float* out) {
        Strip& s = *t.strip;
        const double b0 = s.bend, d0 = s.depth, p0 = s.wheel_phase;
        s.bend = s.to_bend, s.depth = s.to_depth, s.wheel_phase += kWheelHz * n / rate;
        s.wheel_phase -= std::floor(s.wheel_phase);
        const double before = std::exchange(s.loud, s.to_loud);
        const bool quieter = before != 1 || s.loud != 1;
        float own[2 * kQuantum]{};
        float* const played = quieter ? own : out;
        const double shake = t.source == 1 && t.synth.wheel_vibrato == 0 ? 0 : kWheelDepth;
        const double from = b0 + shake * d0 * sine(p0), to = s.bend + shake * s.depth * sine(s.wheel_phase);
        bool heard = false;
        if (monitors && inputs)
            for (const Monitor& m : *monitors) {
                if (m.strip.get() != t.strip || m.left >= input_count || m.right >= input_count) continue;
                heard = true;
                const float *l = inputs[m.left] + input_at, *r = inputs[m.right] + input_at;
                for (int i = 0; i < n; ++i) out[2 * i] += l[i] * m.gain, out[2 * i + 1] += r[i] * m.gain;
            }
        for (Voice& v : s.voices) {
            if (!v.active || !v.live) continue;
            heard = true;
            const int skip = static_cast<int>(std::min<int64_t>(n, std::max<int64_t>(0, -v.age)));
            v.age += skip;
            if (skip >= n) continue;
            const Finger* f = s.finger(v.key);
            if (!f && v.leaned == 0 && v.pressed == 0 && v.bright == 0) { v.render(t, rate, played + 2 * skip, n - skip, from, to, s.depth); continue; }
            double a = from, b = to, wheel = s.depth, swell0 = 1, swell1 = 1;
            touch(t, v, f ? f->bend : v.leaned, f ? f->pressure : v.pressed, f ? f->slide : 0.5 + v.bright / kTouchBright, p0, p0 + kWheelHz * n / rate,
                  a, b, wheel, swell0, swell1);
            float alone[2 * kQuantum]{};
            v.render(t, rate, alone + 2 * skip, n - skip, a, b, wheel);
            add_scaled(alone, n, swell0, swell1, played);
        }
        if (quieter) add_scaled(own, n, before, s.loud, out);
        for (LiveSample& x : s.samples) {
            if (!x.audio) continue;
            heard = true;
            const int skip = static_cast<int>(std::min<int64_t>(n, x.wait));
            x.wait -= skip;
            const double speed = x.bends && (from != 0 || to != 0) ? std::exp2((from + to) / 24) : 1;
            const double fall = x.released ? std::exp(-5 / (rate * std::max(0.01, x.release))) : 1;
            for (int i = skip; i < n; ++i) {
                const auto at = static_cast<int64_t>(x.position);
                if (at + 1 >= x.frames || x.level < 1e-4) { x.audio = nullptr; break; }
                const auto part = static_cast<float>(x.position - static_cast<double>(at));
                const float* a = x.audio + 2 * at;
                const float gains[] = {static_cast<float>(x.gain * x.level * t.synth.gain), static_cast<float>(x.right * x.level * t.synth.gain)};
                for (int c = 0; c < 2; ++c) out[2 * i + c] += (a[c] + (a[2 + c] - a[c]) * part) * gains[c];
                x.position += speed, x.level *= fall;
            }
        }
        return heard;
    }

    // ------------------------------------------------------------------ mixer
    void strip(const Graph& g, const Channel& t, float* data, int n, int64_t position, bool heard, int meter) {
        Strip& s = *t.strip;
        const bool leaving = next && leaves(t);
        // A chain that has heard nothing for ten seconds rests, unless an insert receives MIDI.
        s.quiet = heard && peak(data, n) > 0 ? 0 : s.quiet + n;
        bool has_midi_effect = false;
        for (const Effect& e : t.effects) has_midi_effect |= e.midi >= 0;
        const bool sleeping = !has_midi_effect && s.quiet > 10 * rate;
        double frame = static_cast<double>(position - t.latency);
        if (t.pre_gain != 1.0) {
            const auto pg = static_cast<float>(t.pre_gain);
            for (int i = 0; i < 2 * n; ++i) data[i] *= pg;
        }
        if (!sleeping) {
            const NoteSink* prev_midi = nullptr;
            for (const Effect& e : t.effects) {
                const float* key = nullptr;
                float keys[2 * kQuantum];
                if (e.key >= 0) g.tracks[e.key].strip->key.copy(keys, n, e.key_delay), key = keys;
                if (e.kind == kPlugin) {
                    if (auto* sink = dynamic_cast<NoteSink*>(e.node)) {
                        if (prev_midi) prev_midi->forward_midi_to(*sink);
                        const bool is_rolling = cursor.playing && cursor.preroll <= 0;
                        const bool active_roll = is_rolling && (transport_end < 0 || position < transport_end);
                        const double eff_frame = frame - e.delay;
                        const bool subblock = active_roll && steers_moving(e.steers, eff_frame, n);
                        if (subblock) {
                            for (int done = 0; done < n;) {
                                const int chunk = std::min(kBlock, n - done);
                                const double sub_frame = eff_frame + done;
                                prepare(*sink, e.steers, sub_frame, true);
                                if (e.midi >= 0 && e.midi < static_cast<int>(g.tracks.size()))
                                    feed_plugin_midi(*sink, g.tracks[static_cast<size_t>(e.midi)], rounded(sub_frame), chunk, is_rolling);
                                run_effect(e, data + 2 * done, chunk, frame + done, jumped && done == 0, key ? key + 2 * done : nullptr);
                                done += chunk;
                            }
                        } else {
                            prepare(*sink, e.steers, eff_frame, active_roll);
                            if (e.midi >= 0 && e.midi < static_cast<int>(g.tracks.size()))
                                feed_plugin_midi(*sink, g.tracks[static_cast<size_t>(e.midi)], rounded(eff_frame), n, is_rolling);
                            run_effect(e, data, n, frame, jumped, key);
                        }
                        prev_midi = sink;
                        frame -= e.latency + e.delay;
                        continue;
                    }
                }
                if (e.kind == kHardware) static_cast<HardwareNode*>(e.node)->ports = {inputs, outputs, input_count, output_count, input_at};
                run_effect(e, data, n, frame, jumped, key);
                frame -= e.latency + e.delay;
            }
        }
        for (int i = 0; i < n; ++i) s.key.push(data + 2 * i);
        const float level_to = leaving ? 0.f : 1.f, level_from = s.level;
        s.level = level_to;
        double target_left = t.left, target_right = t.right;
        if (s.live_gain_on.load(std::memory_order_acquire)) {
            if (!s.read_live_gain(target_left, target_right)) {
                target_left = s.left;
                target_right = s.right;
            }
        }
        if (s.fresh) s.left = target_left, s.right = target_right, s.fresh = false;
        const double left0 = s.left, right0 = s.right;
        const double smooth = 1 - std::exp(-n / (0.004 * rate));
        s.left = std::abs(target_left - left0) < 1e-6 ? target_left : left0 + (target_left - left0) * smooth;
        s.right = std::abs(target_right - right0) < 1e-6 ? target_right : right0 + (target_right - right0) * smooth;
        float peak_l = 0, peak_r = 0;
        const bool curved = !t.volume.empty() || !t.pan.empty();
        for (int first = 0; first < n;) {
            const int count = curved ? std::min(kBlock, n - first) : n;
            double a0 = 1, a1 = 1, b0 = 1, b1 = 1;
            if (curved) {
                fader(t, frame + first, a0, b0);
                fader(t, frame + first + count, a1, b1);
            }
            for (int i = 0; i < count; ++i) {
                const double p = static_cast<double>(first + i) / n, q = static_cast<double>(i) / count;
                const double level = level_from + (level_to - level_from) * p;
                float* x = data + 2 * (first + i);
                x[0] = static_cast<float>(x[0] * (left0 + (s.left - left0) * p) * (a0 + (a1 - a0) * q) * level);
                x[1] = static_cast<float>(x[1] * (right0 + (s.right - right0) * p) * (b0 + (b1 - b0) * q) * level);
                peak_l = std::max(peak_l, std::abs(x[0])), peak_r = std::max(peak_r, std::abs(x[1]));
            }
            first += count;
        }
        peaks[2 * meter] = std::max(peaks[2 * meter], peak_l), peaks[2 * meter + 1] = std::max(peaks[2 * meter + 1], peak_r);
        for (int i = 0; i < n; ++i) s.output.push(data + 2 * i);
    }

    void route(const Channel& t, int n, double frame) {
        const Strip& s = *t.strip;
        const uint32_t send_mask = s.live_send_mask.load(std::memory_order_acquire);
        for (const Route& r : t.routes) {
            double* mix = mixes[r.bus].data();
            const double level = (send_mask & (uint32_t(1) << r.bus))
                ? s.live_send[r.bus].load(std::memory_order_relaxed)
                : (!r.level_curve.empty() ? std::clamp(curve_at(r.level_curve, frame), 0.0, 2.0) : r.level);
            for (int i = 0; i < n; ++i) {
                const float* x = (r.early ? s.key : s.output).back(r.delay + n - 1 - i);
                mix[2 * i] += static_cast<double>(x[0]) * level;
                mix[2 * i + 1] += static_cast<double>(x[1]) * level;
            }
        }
    }

    static float peak(const float* data, int n) {
        float top = 0;
        for (int i = 0; i < 2 * n; ++i) top = std::max(top, std::abs(data[i]));
        return top;
    }

    static void fader(const Channel& t, double frame, double& left, double& right) {
        const double gain = t.volume.empty() ? 1 : from_db(curve_at(t.volume, frame));
        left = right = gain;
        if (t.pan.empty()) return;
        const double angle = (curve_at(t.pan, frame) + 1) * kPi / 4;
        left *= std::min(1.0, std::sqrt(2.0) * std::cos(angle)), right *= std::min(1.0, std::sqrt(2.0) * std::sin(angle));
    }

    void finish(const Graph& g, float* output, int n, int64_t position, bool rolling) {
        const double* mix = mixes[g.buses.size() - 1].data();
        const int64_t start = position - g.latency;
        for (int i = 0; i < n; ++i) {
            const int64_t frame = start + i;
            double gain = 1;
            if (rolling && frame < g.fade_in) gain *= std::max(0.0, static_cast<double>(frame) / static_cast<double>(g.fade_in));
            if (rolling && g.fade_out && frame >= g.frames - g.fade_out)
                gain *= std::max(0.0, static_cast<double>(g.frames - 1 - frame) / static_cast<double>(g.fade_out));
            if (g.mono_master) {
                const float m = static_cast<float>(0.5 * (mix[2 * i] + mix[2 * i + 1]) * gain);
                output[2 * i] = m, output[2 * i + 1] = m;
            } else {
                output[2 * i] = static_cast<float>(mix[2 * i] * gain), output[2 * i + 1] = static_cast<float>(mix[2 * i + 1] * gain);
            }
        }
    }

    void clicks(int64_t start, int frames, float* output) const {
        const Graph& g = *current;
        const auto length = static_cast<int64_t>(accent.size());
        const double left = beat_at(g, static_cast<double>(start - length - 1) / rate);
        const double right = beat_at(g, static_cast<double>(start + frames + 1) / rate);
        auto section = std::upper_bound(g.meters.begin() + 1, g.meters.end(), left,
                                        [](double beat, const Meter& m) { return beat < m.beat; }) - 1;
        for (; section < g.meters.end() && section->beat <= std::max(0.0, right); ++section) {
            auto pulse = static_cast<int64_t>(std::floor((left - section->beat) / section->step));
            if (section != g.meters.begin()) pulse = std::max<int64_t>(0, pulse);
            for (;; ++pulse) {
                const double beat = section->beat + static_cast<double>(pulse) * section->step;
                if (beat > right || (section + 1 < g.meters.end() && beat >= section[1].beat)) break;
                const auto onset = rounded(time_at(g, beat) * rate);
                const float* sound = (pulse % static_cast<int64_t>(section->count) == 0 ? accent : normal).data();
                const auto stop = std::min(start + frames, onset + length);
                for (auto k = std::max(start, onset); k < stop; ++k)
                    for (int c = 0; c < 2; ++c) output[(k - start) * 2 + c] += sound[k - onset];
            }
        }
    }
};

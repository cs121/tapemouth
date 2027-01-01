// The playback graph. It is built outside the audio thread and never changes once it is published.
// Nodes and strips carry the state that survives a graph change; only the audio thread writes to them.
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <memory>
#include <vector>

struct StreamReader;

constexpr int kMaxEffectDelay = 32000;
constexpr int kHeldRing = 32768;      // > kMaxEffectDelay
constexpr int kMaxRouteDelay = 65000;
constexpr int kStripRing = 65536;     // > kMaxRouteDelay + kQuantum (128)

struct Point {
    double frame, value;
};
using Curve = std::vector<Point>;

struct Param {
    double value = 0;
    Curve curve;
};

struct Ir;
struct Node;
struct Strip;
struct Strings;
struct SampleMap;
struct Wavetable;

// The automation of one control of a hosted plug-in, from 0 to 1.
struct Steer {
    int control;
    Curve curve;
};

struct IrStep {
    double frame;
    const Ir* ir;
};

// One insert. `delay` holds the signal back until the key track has caught up, `key_delay` holds the key back.
struct Effect {
    int kind = 0, key = -1, delay = 0, key_delay = 0, latency = 0, midi = -1;
    Node* node = nullptr;
    std::vector<Param> params;
    Param mix;
    std::vector<IrStep> irs;
    std::vector<Effect> children;
    std::vector<Steer> steers;
};

// Something that sounds at a place on the timeline: a pass of a region, a drum stroke, or without audio a note for the
// instrument or plug-in. `reach` is the latest end of this and all earlier events. `turn` counts the strokes of a key,
// `tied` continues the note before, `touch` is the Control that belongs to this note alone.
struct WireEvent {
    int64_t start, frames, gate, reach;
    const float* audio;
    double left, right, velocity;
    double in_length, in_at, in_power, out_length, out_at, out_power;
    int64_t cut, pitch, turn, control, articulation, tied, touch;
    double rate;
    int64_t source_frames;
    int64_t stretch_mode;  // 0 = normal/tape varispeed, 1 = real-time pitch-preserving Hann OLA
};
static_assert(sizeof(WireEvent) == 24 * 8);

struct Event : WireEvent {
    const StreamReader* stream = nullptr;
    int64_t stream_offset = 0;
};

// Pitch bend in semitones, wheel depth, level, and the controllers of a plug-in during one pass of a MIDI region.
// For a single note (MPE) `depth` is the pressure and `level` the slide, both from 0 to 1.
struct Control {
    int64_t origin = 0;
    bool single = false;  // belongs to one note and not to the channel
    Curve bend, depth, level;
    std::vector<std::pair<int, Curve>> raw;  // by MIDI number, 128 is the pressure of the channel
};

struct Events {
    std::vector<Event> list;
    std::vector<Control> controls;
    std::vector<std::shared_ptr<void>> keep;  // mapped files
};

constexpr int kModulations = 8;

struct Modulation {
    double source, target, amount;
};

struct Synth {  // the settings of an instrument in the order of SYNTH_FIELDS in audio/engine_graph.py
    double osc1, osc2, voices, osc_mix, osc2_pitch, detune, width, sub, noise, fm, fm_ratio, fm_decay, cutoff, resonance;
    double env_amount, filter_decay, vibrato, vibrato_rate, drive, attack, decay, sustain, release;
    double shape1, shape2, warp1, warp2, warp_mode1, warp_mode2, filter1, filter2, cutoff2, resonance2, parallel;
    double key_track, velocity_track, filter_attack, filter_sustain, filter_release;
    double lfo1_shape, lfo1_rate, lfo1_fade, lfo2_shape, lfo2_rate, lfo2_fade, mode, glide, layer, articulation, one_shot;
    double grains, grain_size, grain_spray, grain_speed, morph;
    Modulation modulations[kModulations];
    double wheel_vibrato, gain;
};
enum { kSynthFields = sizeof(Synth) / sizeof(double) };

struct Route {
    int bus, delay;
    double level;
    bool early;  // taken before the fader
    Curve level_curve;
};

struct Feed {  // a track that arrives in another one, such as a drum in its kit
    int track, delay;
};

struct Channel {
    Strip* strip = nullptr;
    uint64_t structure = 0;
    std::shared_ptr<const Events> events;
    int source = 0;  // 0 plays recordings only, 1 the synthesizer and the sampler, 2 a plug-in
    int midi_channel = 1;
    int output_pair = -1;  // hardware stereo output pair index for buses, or -1 for Stereo Out
    Synth synth{};
    const Wavetable* tables[2]{};
    const SampleMap* samples = nullptr;
    Strings* strings = nullptr;
    Node* plugin = nullptr;
    bool mpe = false;  // the plug-in gets every note on a channel of its own
    Node* pad_source = nullptr;
    int pad_bus = 0, pad_rest = 0;  // the output it plays, and from where on it takes those without a strip
    bool split = false;
    std::vector<Steer> steers;  // of the plug-in instrument
    std::vector<Effect> effects;
    std::vector<Route> routes;
    std::vector<Feed> feeds;
    int64_t latency = 0;  // of the signal that arrives here
    double left = 1, right = 1, pre_gain = 1;
    Curve volume, pan;
};

struct Tempo {
    double beat, seconds, bpm;
};

struct Meter {
    double beat, step, count;
};

struct Graph {
    uint64_t version = 0, mix = 0, seek = 0, cycle = 0;
    int64_t frames = 0, target = 0, first = 0, last = 0, fade_in = 0, fade_out = 0, latency = 0, preroll = 0;
    bool loop = false, endless = false, click = false, playing = false, mono_master = false;
    std::vector<Tempo> tempos;
    std::vector<Meter> meters;
    std::vector<Channel> tracks, buses;  // the last bus is the stereo output
    std::vector<int> order;
    std::vector<int> split_instruments;
    std::vector<std::vector<int>> track_stages, bus_stages;  // channels of one stage do not need each other
    double master = 1;
    std::vector<std::shared_ptr<void>> keep;

    // Tracks wait for the tracks that drive their side chains, buses for the buses that feed them.
    void arrange() {
        std::vector<int> level(tracks.size(), -1);
        bool sorted = true;
        for (const int row : order) {
            int at = 0;
            auto after = [&](int source) {
                if (source < 0) return;
                sorted &= level[static_cast<size_t>(source)] >= 0;
                at = std::max(at, level[static_cast<size_t>(source)] + 1);
            };
            for (const Effect& e : tracks[static_cast<size_t>(row)].effects) after(e.key);
            for (const Feed& f : tracks[static_cast<size_t>(row)].feeds) after(f.track);
            level[static_cast<size_t>(row)] = at;
        }
        for (size_t i = 0; i < order.size(); ++i) place(track_stages, sorted ? level[static_cast<size_t>(order[i])] : static_cast<int>(i), order[i]);
        std::vector<int> depth(buses.size(), 0);
        // Arbitrary bus-to-bus topological ordering (handles any bus index feeding any other non-cyclic bus).
        for (size_t pass = 0; pass < buses.size(); ++pass) {
            bool changed = false;
            for (size_t b = 0; b < buses.size(); ++b) {
                for (const Route& r : buses[b].routes) {
                    if (r.bus >= 0 && r.bus < static_cast<int>(buses.size()) && r.bus != static_cast<int>(b)) {
                        const int want = depth[b] + 1;
                        if (want > depth[static_cast<size_t>(r.bus)]) {
                            depth[static_cast<size_t>(r.bus)] = want;
                            changed = true;
                        }
                    }
                }
            }
            if (!changed) break;
        }
        for (size_t b = 0; b < buses.size(); ++b) place(bus_stages, depth[b], static_cast<int>(b));
    }

private:
    static void place(std::vector<std::vector<int>>& stages, int level, int channel) {
        if (stages.size() <= static_cast<size_t>(level)) stages.resize(static_cast<size_t>(level) + 1);
        stages[static_cast<size_t>(level)].push_back(channel);
    }
};

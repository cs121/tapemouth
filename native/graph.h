// The playback graph. It is built outside the audio thread and never changes once it is published.
// Nodes and strips carry the state that survives a graph change; only the audio thread writes to them.
#pragma once
#include <array>
#include <cstdint>
#include <memory>
#include <vector>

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

struct IrStep {
    double frame;
    const Ir* ir;
};

// One insert. `delay` holds the signal back until the key track has caught up, `key_delay` holds the key back.
struct Effect {
    int kind = 0, key = -1, delay = 0, key_delay = 0, latency = 0;
    Node* node = nullptr;
    std::vector<Param> params;
    Param mix;
    std::vector<IrStep> irs;
    std::vector<Effect> children;
};

// Something that sounds at a place on the timeline: a pass of a region, a drum stroke, a sampler note, or without
// audio a note for the synthesizer or plug-in. `reach` is the latest end of this and all earlier events.
struct Event {
    int64_t start, frames, gate, reach;
    const float* audio;
    double left, right, velocity;
    double in_length, in_at, in_power, out_length, out_at, out_power;
    int64_t cut, pitch, envelope, control;
};
static_assert(sizeof(Event) == 18 * 8);

// Pitch bend in semitones, wheel depth, and the raw wheel values for plug-ins during one pass of a MIDI region.
struct Control {
    int64_t origin = 0;
    Curve bend, depth;
};

struct Events {
    std::vector<Event> list;
    std::vector<Control> controls;
    std::vector<std::shared_ptr<void>> keep;  // mapped files
};

struct Synth {
    double osc1, osc2, voices, osc_mix, osc2_pitch, detune, width, sub, noise, fm, fm_ratio, fm_decay, cutoff, resonance;
    double env_amount, filter_decay, vibrato, vibrato_rate, drive, attack, decay, sustain, release, gain;
};
enum { kSynthFields = sizeof(Synth) / sizeof(double) };

struct Route {
    int bus, delay;
    double level;
};

struct Channel {
    Strip* strip = nullptr;
    uint64_t structure = 0;
    std::shared_ptr<const Events> events;
    int source = 0;  // 0 plays recordings only, 1 the synthesizer, 2 a plug-in
    Synth synth{};
    Node* plugin = nullptr;
    std::vector<Effect> effects;
    std::vector<Route> routes;
    int64_t latency = 0;  // of the signal that arrives here
    double left = 1, right = 1;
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
    bool loop = false, endless = false, click = false, playing = false;
    std::vector<Tempo> tempos;
    std::vector<Meter> meters;
    std::vector<Channel> tracks, buses;  // the last bus is the stereo output
    std::vector<int> order;
    double master = 1;
    std::vector<std::shared_ptr<void>> keep;
};

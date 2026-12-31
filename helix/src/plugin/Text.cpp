#include "Text.h"
#include "audio/Tempo.h"

namespace helix {
namespace {
constexpr std::array waves{"Sine", "Triangle", "Saw", "Square", "Pulse"};
constexpr std::array filters{"Low pass", "Band pass", "High pass"};
enum class Unit { percent, signedPercent, semitones, cents, hertz, seconds, factor };
struct Quantity { double value; Unit unit; };

// The same mappings as Synth.cpp. All of them rise with x.
Quantity quantity(size_t i, float x) {
    if (i >= count) return {200.*x - 100, Unit::signedPercent};
    if (i < cutoff && i%5 == pitch) return {std::round(48*x) - 24., Unit::semitones};
    if (i < cutoff && i%5 == fine) return {100.*x - 50, Unit::cents};
    switch (i) {
        case cutoff: return {36*std::exp2(8.9*x), Unit::hertz};
        case attack: return {.002*std::exp2(11.*x), Unit::seconds};
        case decay: return {.02*std::exp2(8.*x), Unit::seconds};
        case release: return {.012*std::exp2(10.*x), Unit::seconds};
        case rate: return {.035*std::exp2(9.*x), Unit::hertz};
        case timeEcho: return {.055 + .59*x, Unit::seconds};
        case ratio: return {.5*std::exp2(4.*x), Unit::factor};
        case pan: return {200.*x - 100, Unit::signedPercent};
        case syncSweep: return {36.*x, Unit::semitones};
        default: return {100.*x, Unit::percent};
    }
}
bool isWave(size_t i) { return i < cutoff && i%5 == wave; }
}

juce::String display(size_t i, float x, float bpm) {
    if (isWave(i)) return waves[static_cast<size_t>(juce::roundToInt(4*x))];
    if (i == mode) return filters[static_cast<size_t>(x < .25f ? 0 : x > .75f ? 2 : 1)];
    const auto q = quantity(i, x);
    if (bpm > 0 && (i == rate || i == timeEcho))
        return tempo::nearest(i == rate ? 1/q.value : q.value, bpm).name;
    const int whole = juce::roundToInt(q.value);
    const auto sign = q.value > .5 ? "+" : "";
    switch (q.unit) {
        case Unit::semitones: return sign + juce::String(whole) + " st";
        case Unit::cents: return sign + juce::String(whole) + " ct";
        case Unit::hertz: return q.value >= 1000 ? juce::String(q.value/1000, 2) + " kHz"
                               : q.value >= 30 ? juce::String(whole) + " Hz" : juce::String(q.value, 2) + " Hz";
        case Unit::seconds: return q.value < 1 ? juce::String(juce::roundToInt(1000*q.value)) + " ms" : juce::String(q.value, 2) + " s";
        case Unit::factor: return juce::String(q.value, 2) + " x";
        case Unit::signedPercent: return sign + juce::String(whole) + " %";
        case Unit::percent: break;
    }
    return juce::String(whole) + " %";
}

float parse(size_t i, const juce::String& typed) {
    const auto s = typed.trim().toLowerCase().replaceCharacter(',', '.');
    const auto named = [&s](const auto& list) {
        for (size_t k = 0; k < list.size(); ++k)
            if (s == juce::String(list[k]).toLowerCase()) return static_cast<float>(k)/static_cast<float>(list.size()-1);
        return -1.f;
    };
    if (float x = isWave(i) ? named(waves) : i == mode ? named(filters) : -1.f; x >= 0) return x;
    double wanted = s.retainCharacters("0123456789.-").getDoubleValue();
    const auto unit = quantity(i, 0).unit;
    if (unit == Unit::hertz && s.contains("k")) wanted *= 1000;
    if (unit == Unit::seconds && s.contains("ms")) wanted /= 1000;
    double low = 0, high = 1;
    for (int n = 0; n < 30; ++n) {
        const double middle = .5*(low + high);
        (quantity(i, static_cast<float>(middle)).value < wanted ? low : high) = middle;
    }
    return juce::jlimit(0.f, 1.f, static_cast<float>(high));
}

const char* help(size_t i) {
    if (i < cutoff) {
        static constexpr const char* oscillator[]{
            "Waveform. It morphs from sine through triangle, saw and square to a narrow pulse.",
            "Volume of this oscillator in the mix.", "Tuning in semitones.", "Fine tuning in cents. Small differences between oscillators beat.",
            "Pulse width, audible from square upwards."};
        return oscillator[i%5];
    }
    static constexpr const char* genes[]{
        "Cutoff frequency of the filter.", "Emphasis at the cutoff frequency.", "Morphs from low pass through band pass to high pass.",
        "How far the envelope opens the filter.", "Adds noise in front of the filter.", "Blends from the oscillators to five additive partials.",
        "Strength of the upper partials.", "Spreads the partials apart, from harmonic to bell-like.",
        "Time to full level.", "Time down to the sustain level.", "Level while the key is held.", "Fade-out after the key is released.",
        "Extra punch at the start of a note.", "Drops the pitch into the note, for drums and zaps.",
        "Speed of the LFO. Tempo sync locks it to note values.", "How far the LFO moves the filter.", "How far the LFO moves the pitch.",
        "LFO shape from sine to almost square.", "Amount of phase modulation: metallic and vocal overtones.",
        "Frequency of the modulator against the note.", "The last modulator modulates itself, from smooth to noisy.",
        "Modulators in a row or side by side.",
        "Length of a grain.", "Grains per second.", "How far back in the sound the grains start.", "Random pitch of each grain.",
        "Random timing and position of the grains.", "Blends from the direct sound to the grain cloud.",
        "Spreads the voices between left and right.", "Position between left and right.", "The LFO moves the sound sideways.",
        "Volume of the stereo echo.", "Time between two echoes. Tempo sync locks it to note values.", "How often the echo repeats.",
        "Darkens every repeat.", "Delays the right echo against the left.",
        "Saturation of the whole sound.", "Blends in a darker copy of each voice.", "Multiplies the sound with noise.",
        "Slow pitch drift.", "Nervous random pitch.", "Closes the filter and dulls the sound like worn tape.",
        "How much the key velocity changes the volume.", "Overall volume.",
        "Oscillator B starts anew with every cycle of A: hard, vocal overtones. Set its colour with B Tune.",
        "How far the envelope raises oscillator B while it is synced to A.",
        "The LFO moves the pulse width, audible from square upwards. A and C move against B and D.",
        "Steepness of the filter, from 12 to 24 dB per octave."};
    static_assert(std::size(genes) == count - cutoff);
    static constexpr const char* macros[]{
        "Brighter or darker.", "Stable and electronic, or drifting.", "Drive and noise.", "Fast attack, impact and drive.",
        "More slow movement.", "Pulls partials and oscillators out of tune.", "Less warmth, more edge.", "Thicker: more oscillators and partials.",
        "Random movement of grains, pitch and filter.", "Echo, width and longer release.", "Clean, granular and modulated.", "Stretched partials and phase modulation."};
    static_assert(std::size(macros) == macroCount);
    return i < count ? genes[i - cutoff] : macros[i - count];
}
}

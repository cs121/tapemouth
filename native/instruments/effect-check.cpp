// Runs one effect without a host: presets, window, timing, and what each of them promises. Exit code 1 on a broken promise.
#include "check.h"
#include "pitch.h"
#include <chrono>

namespace {
using Audio = juce::AudioBuffer<float>;

// Something like a voice: pulses through three formants, slightly out of tune, with vibrato, pauses and hiss.
Audio voice(double seconds, std::initializer_list<double> hertz, double noteLength = 0.8, double vibrato = 0.25, bool words = true) {
    Audio out(4, int(seconds * rate));
    out.clear();
    Random random{77};
    double phase = 0;
    float state[3][2]{};
    float last = 0;
    for (int i = 0; i < out.getNumSamples(); ++i) {
        const double t = i / rate, in = std::fmod(t, noteLength);
        const double hz = hertz.begin()[size_t(t / noteLength) % hertz.size()] * std::exp2(vibrato * std::sin(2 * std::numbers::pi * 5.3 * t) / 12);
        phase += hz / rate;
        float pulse = 0;
        if (phase >= 1) phase -= 1, pulse = 1;
        const double open = words ? std::clamp(std::min(in / 0.03, (noteLength - 0.12 - in) / 0.05), 0., 1.) : 1.;
        const float hiss = random.bipolar();
        float x = pulse * float(open) * 9 + 0.01f * hiss * float(open), y = 0;
        const double places[] = {620, 1180, 2650}, widths[] = {80, 110, 170}, gains[] = {1, 0.6, 0.35};
        for (int f = 0; f < 3; ++f) {
            const double r = std::exp(-std::numbers::pi * widths[f] / rate), a = 2 * r * std::cos(2 * std::numbers::pi * places[f] / rate);
            const float now = float((1 - r) * x + a * state[f][0] - r * r * state[f][1]);
            state[f][1] = state[f][0], state[f][0] = now;
            y += now * float(gains[f]);
        }
        if (words && in > noteLength - 0.1) y += 0.05f * (hiss - last);
        last = hiss;
        for (int c = 0; c < 2; ++c) out.setSample(c, i, 0.8f * y);
    }
    const float peak = out.getMagnitude(0, out.getNumSamples());
    out.applyGain(0.35f / peak);
    return out;
}
Audio noise(double seconds, float level, uint32_t seed = 5) {  // pink, a little different left and right
    Audio out(4, int(seconds * rate));
    out.clear();
    Random random{seed};
    float b[2][3]{};
    for (int i = 0; i < out.getNumSamples(); ++i) {
        const float both = random.bipolar();
        for (int c = 0; c < 2; ++c) {
            const float w = 0.8f * both + 0.4f * random.bipolar();
            b[c][0] = 0.99765f * b[c][0] + w * 0.0990460f;
            b[c][1] = 0.96300f * b[c][1] + w * 0.2965164f;
            b[c][2] = 0.57000f * b[c][2] + w * 1.0526913f;
            out.setSample(c, i, level * (b[c][0] + b[c][1] + b[c][2] + w * 0.1848f));
        }
    }
    return out;
}
void addTone(Audio& to, double hz, float level, int first = 0) {
    for (int c = first; c < first + 2; ++c) for (int i = 0; i < to.getNumSamples(); ++i) to.addSample(c, i, level * float(std::sin(2 * std::numbers::pi * hz * i / rate)));
}
Audio later(const Audio& in, int by) {
    Audio out(2, in.getNumSamples());
    out.clear();
    for (int c = 0; c < 2; ++c) if (by < in.getNumSamples()) out.copyFrom(c, by, in, c, 0, in.getNumSamples() - by);
    return out;
}
float band(const Audio& b, int from, int n, double low, double high) {  // level between two frequencies
    double x1[2][4]{}, sum = 0;
    const auto pass = [&](double x, int stage, double hz, bool top) {
        const double w = std::tan(std::numbers::pi * hz / rate), k = std::numbers::sqrt2, a = 1 / (1 + w * (w + k));
        auto& s = x1[top ? 1 : 0];
        double &p = s[2 * stage], &q = s[2 * stage + 1];
        const double v3 = x - q, v1 = a * p + w * a * v3, v2 = q + w * a * p + w * w * a * v3;
        p = 2 * v1 - p, q = 2 * v2 - q;
        return top ? v2 : x - k * v1 - v2;
    };
    for (int i = -9600; i < n; ++i) {
        double x = b.getSample(0, from + i);
        for (int stage = 0; stage < 2; ++stage) x = pass(pass(x, stage, low, false), stage, high, true);
        if (i >= 0) sum += x * x;
    }
    return float(std::sqrt(sum / n));
}
float probe(const Audio& b, int from, int n, double low, double high) {  // the same for a narrow region, without its surroundings
    double sum = 0;
    for (int i = 0; i < 24; ++i) { const double t = tone(b, from, n, low + (high - low) * (i + 0.5) / 24); sum += t * t; }
    return float(std::sqrt(sum));
}
float pitchOf(const Audio& b, int from, int n) {  // middle of all measurements
    PitchFinder finder;
    finder.prepare(float(rate));
    std::vector<float> all;
    for (int i = 0; i < n; ++i) if (finder.push(b.getSample(0, from + i)) && finder.clarity > 0.7f && i > 4800) all.push_back(midiOf(finder.hertz));
    if (all.size() < 5) return -1;
    std::nth_element(all.begin(), all.begin() + int(all.size() / 2), all.end());
    return all[all.size() / 2];
}
} // namespace

int main(int argc, char** argv) {
    std::setvbuf(stdout, nullptr, _IONBF, 0);  // a crash must not swallow the lines before it
    const juce::ScopedJuceInitialiser_GUI gui;
    auto synth = make();
    std::printf("%s, %d parameters\n", synth->title.toRawUTF8(), int(synth->controls.size()));
    auto song = voice(4, {220 * 1.02, 246.94 * 0.985, 261.63, 196 * 1.015, 164.81});
    {
        const auto bed = noise(4, 0.02f);
        for (int c = 0; c < 2; ++c) song.addFrom(c, 0, bed, c, 0, song.getNumSamples());
        const auto other = voice(4, {130.8, 146.8}, 0.55);
        for (int c = 0; c < 2; ++c) song.copyFrom(2 + c, 0, other, c, 0, song.getNumSamples());
    }
    const auto run = [&](Instrument& s, const Audio& in, int block = 128, Host* host = nullptr, const std::vector<Event>& events = {}) {
        return render(s, events, in.getNumSamples() / rate, block, host, true, &in);
    };
    const auto stereo = [](Audio a) { a.setSize(2, a.getNumSamples(), true); return a; };

    if (argc == 3) {  // <number of a preset> <picture.png>
        synth->apply(synth->presets().at(size_t(std::atoi(argv[1]))));
        const std::unique_ptr<juce::AudioProcessorEditor> window(synth->createEditor());
        Host host;
        run(*synth, song, 128, &host);
        for (int i = 0; i < 30; ++i) for (auto* c : window->getChildComponent(0)->getChildren()) if (auto* d = dynamic_cast<Display*>(c)) d->refresh();
        const auto image = window->createComponentSnapshot(window->getLocalBounds(), true, 1.f);
        juce::MemoryOutputStream png;
        return juce::PNGImageFormat().writeImageToStream(image, png) && juce::File::getCurrentWorkingDirectory().getChildFile(argv[2]).replaceWithData(png.getData(), png.getDataSize()) ? 0 : 1;
    }

    if (argc > 3) {  // <number of a preset> <sound.wav> <input.wav at 48 kHz> <key:start:length>...
        synth->apply(synth->presets().at(size_t(std::atoi(argv[1]))));
        const std::unique_ptr<juce::AudioFormatReader> reader(juce::WavAudioFormat().createReaderFor(juce::File::getCurrentWorkingDirectory().getChildFile(argv[3]).createInputStream().release(), true));
        if (!reader) return 1;
        Audio in(4, int(reader->lengthInSamples));
        in.clear();
        reader->read(&in, 0, in.getNumSamples(), 0, true, true);
        Host host;
        return save(run(*synth, in, 128, &host, played(argc - 4, argv + 4)), argv[2]);
    }

    checkParameters(*synth);
    for (const auto& preset : synth->presets()) {
        for (const auto& [id, value] : preset.values) {
            const auto* p = synth->find(id);
            check(p && value >= p->range.start && value <= p->range.end, juce::String(preset.name) + ": " + id + " = " + juce::String(value));
        }
        if (failures) break;
        synth->apply(preset);
        Host host;
        const auto sound = stereo(run(*synth, song, 128, &host));
        float jump = 0;
        for (int i = 1; i < sound.getNumSamples(); ++i) jump = std::max(jump, std::abs(sound.getSample(0, i) - sound.getSample(0, i - 1)));
        double both = 0, mid = 0;
        for (int i = 0; i < sound.getNumSamples(); ++i) {
            const double l = sound.getSample(0, i), r = sound.getSample(1, i);
            both += (l * l + r * r) / 2, mid += (l + r) * (l + r) / 4;
        }
        const double mono = 10 * std::log10((mid + 1.e-12) / (both + 1.e-12)), change = db(loudest(sound)) - db(loudest(stereo(song)));
        std::printf("  %-44s peak %6.1f dB   against the input %5.1f dB   step %.3f   mono %5.1f dB\n", preset.name, db(sound.getMagnitude(0, sound.getNumSamples())), change, jump, mono);
        check(sane(sound), juce::String(preset.name) + " stays finite and within full scale");
        check(mono > -4.5, juce::String(preset.name) + " survives in mono");
        check(change < 7 && change > (synth->find("room") ? -20 : -7), juce::String(preset.name) + " keeps the loudness");
    }
    checkEditor(*synth);

    const Preset still{"Check/Still", {}};
    synth->apply(still);
    const auto plain = run(*synth, song);
    const int latency = synth->getLatencySamples();
    std::printf("  latency %.1f ms\n", 1000 * latency / rate);
    for (int block : {37, 480, 1024}) { auto other = make(); check(difference(plain, run(*other, song, block)) < 1.e-6f, "blocks of " + juce::String(block)); }
    check(difference(plain, run(*synth, song)) < 1.e-6f, "a restart sounds the same");
    synth->apply({"Check/Dry", {{"mix", 0}}});
    check(difference(later(song, latency), run(*synth, song)) < 1.e-6f, "without the effect the input comes through, as late as reported");
    {
        Audio copy(song);
        copy.setSize(synth->getTotalNumInputChannels(), copy.getNumSamples(), true);
        juce::MidiBuffer none;
        synth->prepareToPlay(rate, copy.getNumSamples());
        synth->processBlockBypassed(copy, none);
        check(difference(later(song, latency), copy) == 0, "switched off");
    }
    {
        Audio nothing(4, int(rate));
        nothing.clear();
        synth->apply(still);
        check(run(*synth, nothing).getMagnitude(0, int(rate)) < 1.e-5f, "silence stays silent");
        Audio hot(song);
        hot.applyGain(20);
        const auto loud_ = run(*synth, hot);
        for (int i = 0; i < loud_.getNumSamples(); ++i) if (!std::isfinite(loud_.getSample(0, i))) { check(false, "far too loud input"); break; }
        Audio broken(song);
        broken.setSample(0, 4800, std::numeric_limits<float>::quiet_NaN());
        broken.setSample(1, 4810, std::numeric_limits<float>::infinity());
        check(sane(stereo(run(*synth, broken))), "a broken sample does no lasting harm");
    }
    {   // extremes of the modulation
        std::vector<Control*> movable;
        for (auto& c : synth->controls) if (c.movable()) movable.push_back(&c);
        check(movable.size() > 6, "dials to move");
        juce::Random dice(7);
        Audio brief(4, int(0.6 * rate));
        for (int c = 0; c < 4; ++c) brief.copyFrom(c, 0, song, c, 0, brief.getNumSamples());
        for (int round = 0; round < 30; ++round) {
            synth->apply(still);
            for (auto& c : synth->controls) if (!c.parameter->look.motion && dice.nextInt(3) == 0) c.parameter->setValueNotifyingHost(dice.nextFloat());
            for (int n = 0; n < Motion::slots; ++n) {
                const auto id = "mod" + juce::String(n + 1);
                setTo(*synth, id + "Source", float(1 + dice.nextInt(Motion::count - 1)));
                setTo(*synth, id + "Target", float(movable[size_t(dice.nextInt(int(movable.size())))]->code));
                setTo(*synth, id + "Amount", dice.nextBool() ? 1.f : -1.f);
            }
            setTo(*synth, "curve1Length", 1);
            Host host;
            const auto wild = run(*synth, brief, 64, &host, chord({40, 47, 52}, 0.3));
            bool good = true;
            for (int c = 0; c < 2; ++c) for (int i = 0; i < wild.getNumSamples(); ++i) good &= std::abs(wild.getSample(c, i)) < 24;
            check(good, "extreme settings, round " + juce::String(round) + ": " + juce::String(wild.getMagnitude(0, wild.getNumSamples())));
        }
        synth->apply(still);
        check(difference(plain, run(*synth, song)) < 1.e-6f, "back to the plain sound");
    }
    {   // state
        synth->apply(synth->presets().back());
        synth->namePreset("Mine");
        juce::MemoryBlock state, again;
        synth->getStateInformation(state);
        auto other = make();
        other->setStateInformation(state.getData(), int(state.getSize()));
        other->getStateInformation(again);
        check(state == again && other->presetName() == "Mine", "state round trip");
        for (size_t cut = 0; cut < state.getSize(); cut += 7) make()->setStateInformation(state.getData(), int(cut));
    }

    if (synth->find("human")) {  // Voice Tuner
        const auto sung = voice(3, {220 * std::exp2(0.4 / 12)}, 3, 0, false);  // 40 cents too high
        const auto tuned = [&](Values values, const std::vector<Event>& events = {}) {
            values.insert(values.begin(), {{"speed", 0}, {"human", 0}});
            synth->apply({"Check/Tune", values});
            const auto out = run(*synth, sung, 128, nullptr, events);
            return pitchOf(out, 24000, 96000);
        };
        const float before = pitchOf(sung, 24000, 96000);
        const std::pair<const char*, std::pair<float, float>> results[] = {
            {"corrected", {tuned({}), 57}}, {"half", {tuned({{"amount", 0.5}}), 57.2f}}, {"off", {tuned({{"amount", 0}}), 57.4f}},
            {"in E flat minor", {tuned({{"key", 3}, {"scale", 7}}), 58}}, {"an octave up", {tuned({{"shift", 12}}), 69}}, {"a fifth down", {tuned({{"shift", -7}}), 50}},
            {"to a held key", {tuned({}, chord({59}, 3)), 59}}, {"other throat, same note", {tuned({{"formant", 5}}), 57}}};
        std::printf("  sung %.2f", before);
        for (const auto& [name, r] : results) {
            std::printf(", %s %.2f", name, r.first);
            check(std::abs(r.first - r.second) < 0.06f, juce::String("voice ") + name + ": " + juce::String(r.first, 2) + " instead of " + juce::String(r.second, 2));
        }
        std::printf("\n");
        synth->apply({"Check/Leap", {{"speed", 0}, {"human", 0}}});
        for (const float second : {69.f, 45.f, 67.f, 47.f, 76.f}) {  // leaps without a pause, sung 30 cents beside: the new note counts, not the old one
            const auto leap = voice(4, {hertzOf(57.3f), hertzOf(second + 0.3f)}, 1, 0, false);
            const auto out = run(*synth, leap);
            const float first = pitchOf(out, 24000, 20000), next = pitchOf(out, 60000, 30000), back = pitchOf(out, 108000, 30000);
            std::printf("  leap to %.0f: %.2f %.2f %.2f\n", second, first, next, back);
            check(std::abs(first - 57) < 0.1f && std::abs(next - second) < 0.1f && std::abs(back - 57) < 0.1f, "large leaps are followed");
        }
        synth->apply({"Check/Voices", {{"scale", 1}, {"speed", 0}, {"human", 0}, {"voice1Level", 1}, {"width", 0}}});
        const auto two = run(*synth, sung);
        check(tone(two, 48000, 65536, 261.63) > 0.1f * tone(two, 48000, 65536, 220), "a third in C major above A: " + juce::String(tone(two, 48000, 65536, 261.63)) + " " + juce::String(tone(two, 48000, 65536, 220)));
        // The formants stay where they are when the pitch moves.
        synth->apply({"Check/Up", {{"speed", 0}, {"human", 0}, {"shift", 5}}});
        const auto up = run(*synth, sung);
        const float was = band(sung, 48000, 48000, 500, 750) / band(sung, 48000, 48000, 1500, 2200), is = band(up, 48000, 48000, 500, 750) / band(up, 48000, 48000, 1500, 2200);
        check(std::abs(db(was) - db(is)) < 7, "the character stays: " + juce::String(db(was)) + " and " + juce::String(db(is)) + " dB");
        const auto hiss = noise(2, 0.05f);
        const auto after = run(*synth, hiss);
        check(std::abs(db(loud(after, 24000, 48000)) - db(loud(hiss, 24000, 48000))) < 1.5f, "breath and consonants keep their loudness: " + juce::String(db(loud(after, 24000, 48000)) - db(loud(hiss, 24000, 48000))));
    }
    if (synth->find("consonants")) {  // Chord Vocoder
        const auto sung = voice(3, {220}, 3, 0, false);
        synth->apply({"Check/Keys", {{"detune", 0}, {"glide", 0}, {"air", 0}, {"consonants", 0}}});
        const auto played = run(*synth, sung, 128, nullptr, chord({50, 57, 65}, 3));
        for (int k : {50, 57, 65}) {
            float hit = 0, beside = 0;
            for (int h = 1; h < 9; ++h) hit += tone(played, 48000, 65536, hertzOf(float(k)) * h), beside += tone(played, 48000, 65536, hertzOf(float(k) + 0.5f) * h);
            check(hit > 5 * beside, "held note " + juce::String(k) + ": " + juce::String(hit) + " beside " + juce::String(beside));
        }
        synth->apply({"Check/Follow", {{"detune", 0}, {"glide", 0}, {"air", 0}, {"consonants", 0}, {"octave", 0}, {"chord", 0}, {"mix", 1}}});
        const auto melody = voice(4, {220, 261.63}, 2, 0, false);
        const auto followed = run(*synth, melody);
        const float first = pitchOf(followed, 48000, 40000), second = pitchOf(followed, 48000 * 3, 40000);
        check(std::abs(first - 57) < 0.1f && std::abs(second - 60) < 0.1f, "the chord follows the melody: " + juce::String(first) + " " + juce::String(second));
        // The vowel is heard: loud where the voice is loud.
        const float formant = band(played, 48000, 48000, 550, 700) / band(played, 48000, 48000, 1700, 2100);
        check(formant > 2, "vowels stay: " + juce::String(formant));
        synth->apply({"Check/Waves", {{"detune", 0.5f}, {"waves", 7}, {"glide", 0}, {"consonants", 0}, {"octave", 0}, {"chord", 0}}});
        const float dense = pitchOf(run(*synth, sung), 48000, 65536);
        check(std::abs(dense - 57) < 0.1f, "seven waves stay in tune: " + juce::String(dense));
        synth->apply({"Check/Sub", {{"detune", 0}, {"glide", 0}, {"consonants", 0}, {"octave", 0}, {"chord", 0}}});
        const float without = tone(run(*synth, sung), 48000, 65536, 110);
        setTo(*synth, "sub", 1);
        const auto deep = run(*synth, sung);
        check(tone(deep, 48000, 65536, 110) > 20 * without && tone(deep, 48000, 65536, 110) > 0.02f, "sub: " + juce::String(tone(deep, 48000, 65536, 110)) + " without " + juce::String(without));
        Audio nobody(4, 48000);
        nobody.clear();
        check(run(*synth, nobody).getMagnitude(0, 48000) < 1.e-4f, "the sub waits for the voice");
        synth->apply({"Check/Drive", {{"consonants", 0}}});
        const float clean = loudest(run(*synth, sung));
        for (float x : {0.05f, 0.3f, 0.6f, 1.f}) {
            setTo(*synth, "drive", x);
            const auto driven = run(*synth, sung);
            const float change = db(loudest(driven)) - db(clean);
            std::printf("  drive %.2f: %+.1f dB\n", x, change);
            check(std::abs(change) < 4 && driven.getMagnitude(0, driven.getNumSamples()) <= 1, "drive keeps the loudness");
        }
        Audio keyed(sung);
        keyed.clear(2, 0, keyed.getNumSamples()), keyed.clear(3, 0, keyed.getNumSamples());
        synth->apply({"Check/Chain", {{"carrier", 1}, {"consonants", 0}}});
        check(run(*synth, keyed).getMagnitude(0, keyed.getNumSamples()) < 0.001f, "nothing without the side chain");
        const auto other = voice(3, {146.83}, 3, 0, false);
        for (int c = 0; c < 2; ++c) keyed.copyFrom(2 + c, 0, other, c, 0, keyed.getNumSamples());
        check(std::abs(pitchOf(run(*synth, keyed), 48000, 48000) - 50) < 0.1f, "speaks with the side chain");
        synth->apply({"Check/Scale", {{"detune", 0}, {"glide", 0}, {"air", 0}, {"consonants", 0}, {"octave", 0}, {"chord", 0}}});
        run(*synth, sung);
        setTo(*synth, "scale", 6);  // five notes instead of seven, and nobody sings on
        auto breath = noise(1, 0.1f);
        const auto stayed = render(*synth, {}, 1, 128, nullptr, false, &breath);
        check(tone(stayed, 12000, 32768, 220) > 3 * tone(stayed, 12000, 32768, hertzOf(79)), "the chord stays when the scale changes: " + juce::String(tone(stayed, 12000, 32768, 220)) + " " + juce::String(tone(stayed, 12000, 32768, hertzOf(79))));
        synth->apply({"Check/Freeze", {{"consonants", 0}}});
        Audio stops(sung);
        for (int c = 0; c < 2; ++c) stops.clear(c, 48000, stops.getNumSamples() - 48000);
        Audio head(4, 48000), tail(4, 96000);
        tail.clear();
        for (int c = 0; c < 4; ++c) head.copyFrom(c, 0, stops, c, 0, 48000);
        run(*synth, head);
        setTo(*synth, "freeze", 1);
        const auto held = render(*synth, {}, 2, 128, nullptr, false, &tail);
        check(loud(held, 72000, 19200) > 0.3f * loud(head, 24000, 19200), "a frozen vowel goes on");
    }
    if (synth->find("wild")) {  // Beat Bender
        const auto pattern = [&](int action, int cut, Values more = {}) {
            for (int i = 1; i <= 16; ++i) more.emplace_back("step" + juce::String(i), i % 2 ? 0 : action), more.emplace_back("cuts" + juce::String(i), cut);
            more.emplace_back("fade", 0), more.emplace_back("soft", 0);
            synth->apply({"Check/Pattern", more});
            Host host;  // 120 BPM: a sixteenth is 6000 samples
            return run(*synth, song, 128, &host);
        };
        check(difference(stereo(song), pattern(0, 1)) == 0, "steps that play are untouched");
        const auto apart = [&](const Audio& out, int at, int from, int n, int way = 1) {
            float most = 0;
            for (int i = 200; i < n - 200; ++i) most = std::max(most, std::abs(out.getSample(0, at + i) - song.getSample(0, from + way * i)));
            return most;
        };
        const auto repeated = pattern(1, 2);  // three cuts
        for (int k = 0; k < 3; ++k) check(apart(repeated, 18000 + 2000 * k, 18000, 2000) < 1.e-3f, "piece " + juce::String(k + 1) + " of a repeat: " + juce::String(apart(repeated, 18000 + 2000 * k, 18000, 2000)));
        check(apart(repeated, 24000, 24000, 6000) == 0, "the step after a repeat plays");
        check(apart(pattern(3, 1), 18000, 17999, 6000, -1) < 1.e-3f, "reverse plays the step before backwards");
        check(apart(pattern(6, 1), 42000, 42000 - 24000, 6000) < 1.e-3f, "one beat back");
        check(pattern(8, 1).getMagnitude(0, 18200, 5600) < 1.e-5f, "mute");
        {   // A pure tone shows every click: nowhere may it move much faster than the tone itself does.
            Audio hum(4, 192000);
            hum.clear();
            addTone(hum, 110, 0.5f);
            const auto fastest = [](const Audio& b) { float most = 0; for (int i = 1; i < b.getNumSamples(); ++i) most = std::max(most, std::abs(b.getSample(0, i) - b.getSample(0, i - 1))); return most; };
            const auto rough = [&] { Host host; return fastest(run(*synth, hum, 128, &host)) / fastest(hum); };
            for (const float soft : {0.2f, 0.5f, 1.f}) {
                float worst = 0;
                for (int action : {1, 2, 3, 6, 7}) for (int cut : {1, 3, 6}) {
                    Values v{{"soft", soft}, {"fade", 0}, {"wild", 0.3f}};
                    for (int i = 1; i <= 16; ++i) v.emplace_back("step" + juce::String(i), i % 3 ? action : 0), v.emplace_back("cuts" + juce::String(i), cut);
                    synth->apply({"Check/Clicks", v});
                    worst = std::max(worst, rough());
                }
                std::printf("  soft %.1f: steepest place %.1f times the tone\n", soft, worst);
                check(worst < 3, "no clicks");
            }
        }
        const auto wild = pattern(0, 1, {{"wild", 1}}), again = pattern(0, 1, {{"wild", 1}}), other = pattern(0, 1, {{"wild", 1}, {"seed", 2}});
        check(difference(wild, again) == 0 && difference(wild, other) > 0.01f && difference(wild, stereo(song)) > 0.01f, "surprises repeat with the same number");
        synth->apply(synth->presets().back());
        Host host;
        const auto live = run(*synth, song, 128, &host, {{24000, juce::MidiMessage::noteOn(1, 44, 0.8f)}, {48000, juce::MidiMessage::noteOff(1, 44)}});
        check(live.getMagnitude(0, 26000, 21000) < 1.e-5f && apart(live, 54000, 54000, 12000) == 0, "a held key mutes, letting go plays on");
    }
    if (synth->find("sharp")) {  // Resonance Tamer
        auto music = noise(4, 0.05f);
        const auto clean = music;
        addTone(music, 2600, 0.12f);
        synth->apply({"Check/Ring", {{"depth", 1}}});
        const auto out = run(*synth, music);
        const float less = db(tone(out, 96000, 65536, 2600)) - db(tone(music, 96000, 65536, 2600));
        const float low = db(band(out, 96000, 48000, 200, 1200)) - db(band(music, 96000, 48000, 200, 1200)), high = db(band(out, 96000, 48000, 5000, 9000)) - db(band(music, 96000, 48000, 5000, 9000));
        std::printf("  whistle %.1f dB, below %.1f dB, above %.1f dB\n", less, low, high);
        check(less < -9, "a whistle is turned down");
        check(std::abs(low) < 1 && std::abs(high) < 1, "the rest stays");
        const auto quiet = run(*synth, clean);
        const float change = db(loud(quiet, 96000, 48000)) - db(loud(clean, 96000, 48000));
        check(std::abs(change) < 1, "noise without a whistle stays: " + juce::String(change));
        synth->apply({"Check/Listen", {{"depth", 1}, {"listen", 1}}});
        auto taken = run(*synth, music);
        for (int c = 0; c < 2; ++c) taken.addFrom(c, 0, out, c, 0, out.getNumSamples());
        check(difference(taken, later(music, latency)) < 1.e-4f, "what is heard with Listen is what is missing");
        synth->apply({"Check/Range", {{"depth", 1}, {"low", 4000}}});
        check(std::abs(db(tone(run(*synth, music), 96000, 65536, 2600)) - db(tone(music, 96000, 65536, 2600))) < 0.6f, "outside the range nothing happens");
    }
    if (synth->find("room")) {  // Track Unmasker
        auto music = noise(4, 0.05f);
        synth->apply({"Check/None", {}});
        check(difference(run(*synth, music), later(music, latency)) < 1.e-4f, "without a side chain the track is untouched");
        for (int c = 0; c < 2; ++c) music.copyFrom(2 + c, 0, music, c, 0, music.getNumSamples());
        check(difference(run(*synth, music), later(music, latency)) < 1.e-4f, "a track does not make room for itself");
        for (int c = 0; c < 2; ++c) music.clear(2 + c, 0, music.getNumSamples());
        addTone(music, 1000, 0.08f, 2);
        const auto out = run(*synth, music);
        const float covered = db(probe(out, 96000, 48000, 970, 1030)) - db(probe(music, 96000, 48000, 970, 1030)), below = db(band(out, 96000, 48000, 150, 500)) - db(band(music, 96000, 48000, 150, 500)),
                    above = db(band(out, 96000, 48000, 3000, 8000)) - db(band(music, 96000, 48000, 3000, 8000));
        synth->apply({"Check/Duck", {{"mode", 1}, {"depth", 12}, {"sides", 1}}});
        const auto ducked = run(*synth, music);
        const float cut = db(probe(ducked, 96000, 48000, 970, 1030)) - db(probe(music, 96000, 48000, 970, 1030));
        std::printf("  unmask %.1f dB, below %.1f dB, above %.1f dB, duck %.1f dB\n", covered, below, above, cut);
        check(covered < -1.5f && cut < -7, "makes room at the frequency of the other track");
        check(std::abs(below) < 0.6f && std::abs(above) < 0.6f, "the rest stays");
        // A loud other track is not covered: nothing to do.
        auto free = noise(4, 0.002f);
        addTone(free, 1000, 0.3f, 2);
        synth->apply({"Check/Free", {}});
        check(std::abs(db(band(run(*synth, free), 96000, 48000, 950, 1050)) - db(band(free, 96000, 48000, 950, 1050))) < 0.6f, "a track that is not in the way stays");
    }

    for (double hz : {48000., 96000., 192000.}) {
        synth->apply(synth->presets()[1]);
        synth->setRateAndBufferSizeDetails(hz, 64);
        synth->prepareToPlay(hz, 64);
        Audio part(synth->getTotalNumInputChannels(), 64);
        double worst = 0, sum = 0;
        const int blocks = int(2 * hz / 64);
        for (int i = 0; i < blocks; ++i) {
            for (int c = 0; c < part.getNumChannels(); ++c) part.copyFrom(c, 0, song, c, i * 64 % (song.getNumSamples() - 64), 64);
            juce::MidiBuffer none;
            const auto start = std::chrono::steady_clock::now();
            synth->processBlock(part, none);
            const double took = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
            sum += took, worst = std::max(worst, took);
        }
        std::printf("  %3.0f kHz: %.1f %% of the time, longest block %.0f %%\n", hz / 1000, 100 * sum * hz / (blocks * 64.), 100 * worst * hz / 64);
        check(sum * hz / (blocks * 64.) < 0.5, "fast enough at " + juce::String(hz));
    }
    std::printf(failures ? "%d FAILED\n" : "all checks passed\n", failures);
    return failures ? 1 : 0;
}

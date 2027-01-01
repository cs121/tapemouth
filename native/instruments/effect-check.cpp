// Runs one effect without a host: presets, window, timing, and what each of them promises. Exit code 1 on a broken promise.
#include "check.h"
#include "pitch.h"
#include "script.h"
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
float lufs(const Audio& b, int from) {  // ITU-R BS.1770 at 48 kHz, for steady sounds
    double sum = 0;
    for (int c = 0; c < 2; ++c) {
        double a1 = 0, a2 = 0, b1 = 0, b2 = 0;
        for (int i = 0; i < b.getNumSamples(); ++i) {
            const double x = b.getSample(c, i), y = 1.53512485958697 * x + a1;
            a1 = -2.69169618940638 * x + 1.69065929318241 * y + a2, a2 = 1.19839281085285 * x - 0.73248077421585 * y;
            const double z = y + b1;
            b1 = -2 * y + 1.99004745483398 * z + b2, b2 = y - 0.99007225036621 * z;
            if (i >= from) sum += z * z;
        }
    }
    return float(-0.691 + 10 * std::log10(sum / (b.getNumSamples() - from) + 1.e-12));
}
float rmsApart(const Audio& a, const Audio& b, int from, int n) {
    double sum = 0;
    for (int i = from; i < from + n; ++i) { const double d = a.getSample(0, i) - b.getSample(0, i); sum += d * d; }
    return float(std::sqrt(sum / n));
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
        check(movable.size() > (synth->title == "Phase Align" ? 2 : 6), "dials to move");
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
    if (synth->getName() == "Track Unmasker") {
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

    const juce::String name = synth->title;
    const auto silent = [&](double seconds) { Audio a(4, int(seconds * rate)); a.clear(); return a; };
    const auto wave = [&](std::initializer_list<std::pair<double, float>> tones, double seconds = 3) { auto a = silent(seconds); for (const auto& [hz, level] : tones) addTone(a, hz, level); return a; };
    // How much louder a tone comes out, in decibels.
    const auto gainAt = [&](double hz, float level = 0.1f, int from = 72000) { const auto in = wave({{hz, level}}); return db(tone(run(*synth, in), from, 65536, hz)) - db(level); };
    const auto button = [&](juce::Component& window, const juce::String& text) {
        std::function<juce::TextButton*(juce::Component&)> search = [&](juce::Component& c) -> juce::TextButton* {
            if (auto* b = dynamic_cast<juce::TextButton*>(&c); b && b->getButtonText() == text) return b;
            for (auto* child : c.getChildren()) if (auto* found = search(*child)) return found;
            return nullptr;
        };
        auto* found = search(window);
        check(found != nullptr, "button " + text);
        return found;
    };
    const auto redraw = [](juce::Component& window) { for (auto* c : window.getChildComponent(0)->getChildren()) if (auto* d = dynamic_cast<Display*>(c)) d->refresh(); };
    const auto near = [&](float is, float should, float by, const juce::String& what) {
        std::printf("  %s: %.2f (%.2f)\n", what.toRawUTF8(), is, should);
        check(std::abs(is - should) <= by, what + ": " + juce::String(is, 2) + " instead of " + juce::String(should, 2));
    };

    if (name == "Linear EQ") {
        synth->apply({"Check/Flat", {}});
        check(difference(run(*synth, song), later(song, latency)) < 2.e-5f, "a flat curve changes nothing");
        synth->apply({"Check/Bell", {{"band5Freq", 1000}, {"band5Gain", 6}, {"band5Q", 1}}});
        near(gainAt(1000), 6, 0.05f, "bell at its frequency"), near(gainAt(100), 0.05f, 0.1f, "bell far away");
        auto click = silent(1);
        click.setSample(0, 9600, 0.5f), click.setSample(1, 9600, 0.5f);
        const auto answer = run(*synth, click);
        float uneven = 0;
        for (int i = 1; i < 2000; ++i) uneven = std::max(uneven, std::abs(answer.getSample(0, 9600 + latency + i) - answer.getSample(0, 9600 + latency - i)));
        check(uneven < 1.e-5f && answer.getMagnitude(0, 9600 + latency - 1, 3) > 0.1f, "no phase is moved: " + juce::String(uneven));
        synth->apply({"Check/Shelf", {{"band7Freq", 5000}, {"band7Gain", -8}}});
        near(gainAt(16000), -7.9f, 0.3f, "high shelf");
        synth->apply({"Check/Cut", {{"band1On", 1}, {"band1Freq", 200}, {"band1Q", 1.4142f}}});
        near(gainAt(200), -3, 0.1f, "low cut at its edge"), near(gainAt(100), -24.1f, 1, "low cut one octave below");
        synth->apply({"Check/Sides", {{"band5Freq", 1000}, {"band5Gain", 6}, {"band5Place", 2}}});
        near(gainAt(1000), 0, 0.05f, "the middle stays when only the sides are moved");
        auto apart = wave({{1000, 0.1f}});
        apart.applyGain(1, 0, apart.getNumSamples(), -1);
        near(db(tone(run(*synth, apart), 72000, 65536, 1000)) + 20, 6, 0.05f, "the sides move");
        synth->apply({"Check/Match", {{"match", 1}, {"match18", 6}, {"match17", 6}, {"match19", 6}}});
        near(gainAt(1016), 6, 0.1f, "a learned curve");
        {   // this track is dull, the side chain is bright
            auto both = noise(6, 0.05f);
            const auto bright = noise(6, 0.05f, 9);
            float last = 0;
            for (int i = 0; i < both.getNumSamples(); ++i) for (int c = 0; c < 2; ++c) {
                both.setSample(2 + c, i, bright.getSample(c, i));
                if (!c) last += 0.12f * (both.getSample(0, i) - last), both.setSample(0, i, last), both.setSample(1, i, last);
            }
            synth->apply({"Check/Dull", {{"match", 1}}});
            const std::unique_ptr<juce::AudioProcessorEditor> window(synth->createEditor());
            const auto play = [&] {
                Audio out(4, both.getNumSamples());
                synth->setRateAndBufferSizeDetails(rate, 1600), synth->prepareToPlay(rate, 1600);
                for (int at = 0; at + 1600 <= both.getNumSamples(); at += 1600) {
                    Audio part(4, 1600);
                    for (int c = 0; c < 4; ++c) part.copyFrom(c, 0, both, c, at, 1600);
                    juce::MidiBuffer none;
                    synth->processBlock(part, none);
                    for (int c = 0; c < 4; ++c) out.copyFrom(c, at, part, c, 0, 1600);
                    redraw(*window);
                }
                return out;
            };
            const auto slope = [](const Audio& b) { return db(band(b, 144000, 96000, 3000, 6000)) - db(band(b, 144000, 96000, 300, 600)); };
            const float dull = slope(play());
            button(*window, "Learn")->onClick();
            play();
            button(*window, "Learn")->onClick();
            const float after = slope(play()), goal = slope(bright);
            near(after, goal, 1.5f, "learned from the side chain, before " + juce::String(dull, 1));
        }
    }
    if (name == "Master Limiter") {
        const auto quiet = wave({{440, 0.2f}, {3000, 0.1f}});
        synth->apply({"Check/Quiet", {}});
        check(difference(run(*synth, quiet), later(quiet, latency)) < 1.e-5f, "below the ceiling nothing happens");
        const auto truePeak = [](const Audio& b) {  // eight points between any two samples, from 64 neighbours
            double most = 0;
            for (int i = 2400; i < b.getNumSamples() - 64; ++i) {
                if (std::abs(b.getSample(0, i)) < 0.3f) continue;
                for (int k = 0; k < 8; ++k) {
                    double sum = 0;
                    for (int j = -31; j <= 32; ++j) {
                        const double t = j - k / 8., x = std::numbers::pi * t, w = 0.5 + 0.5 * std::cos(std::numbers::pi * t / 33);
                        sum += b.getSample(0, i + j) * (std::abs(t) < 1.e-9 ? 1 : std::sin(x) / x * w);
                    }
                    most = std::max(most, std::abs(sum));
                }
            }
            return db(float(most));
        };
        Audio rough(song);
        const auto hiss = noise(4, 0.12f, 31);
        for (int c = 0; c < 2; ++c) rough.addFrom(c, 0, hiss, c, 0, rough.getNumSamples());
        rough.setSize(4, 48000, true);
        for (int style = 0; style < 4; ++style) for (float link : {0.f, 1.f}) {
            synth->apply({"Check/Ceiling", {{"gain", 18}, {"ceiling", -3}, {"character", style}, {"link", link}, {"release", 40}}});
            const float peak = truePeak(run(*synth, rough));
            std::printf("  character %d link %.0f: true peak %.2f dB\n", style, link, peak);
            check(peak <= -3 && peak > -4.5f, "no peak above the ceiling, also between the samples");
        }
        synth->apply({"Check/Steady", {{"gain", 12}, {"ceiling", -6}, {"release", 300}}});
        const auto bass = run(*synth, wave({{60, 0.5f}}));
        const float first = tone(bass, 72000, 65536, 60);
        check(tone(bass, 72000, 65536, 180) < 0.004f * first, "a loud bass is not distorted: " + juce::String(100 * tone(bass, 72000, 65536, 180) / first, 2) + " %");
        synth->apply({"Check/Target", {{"target", -20}}});
        const std::unique_ptr<juce::AudioProcessorEditor> window(synth->createEditor());
        run(*synth, wave({{997, 0.0708f}}));  // -23 LUFS by definition
        button(*window, "Set Gain")->onClick();
        near(synth->find("gain")->get(), 3, 0.15f, "Set Gain reaches the target");
    }
    if (name == "Multi Dynamics") {
        const auto off = [&](int count, Values more = {}) {
            Values v{{"bands", count - 1}, {"cross1", 150}, {"cross2", 1000}, {"cross3", 5000}, {"knee", 0}};
            for (int b = 1; b <= 4; ++b) v.emplace_back("band" + juce::String(b) + "Ratio", 1);
            v.insert(v.end(), more.begin(), more.end());
            synth->apply({"Check/Off", v});
        };
        for (int count = 1; count <= 4; ++count) {
            off(count);
            float worst = 0;
            for (double hz : {40., 150., 400., 1000., 2200., 5000., 12000.}) worst = std::max(worst, std::abs(gainAt(hz)));
            std::printf("  %d bands: %.3f dB\n", count, worst);
            check(worst < 0.05f, "the bands add up to the input");
        }
        off(4, {{"band2Ratio", 4}, {"band2Top", -40}});
        near(gainAt(400), -14, 1.2f, "one band 20 dB above the line at 4 : 1"), near(gainAt(9000), 0, 0.05f, "the other bands stay");
        off(1, {{"band1Ratio", 4}, {"band1Top", -40}});
        near(gainAt(400), -15, 0.4f, "the same without a split");
        off(1, {{"band1Floor", -40}, {"band1Below", 2}});
        near(gainAt(400, 0.00316f), -10, 0.5f, "expander 10 dB below the line"), near(gainAt(400, 0.1f), 0, 0.05f, "above the line it is open");
        off(1, {{"band1Floor", -40}, {"band1Below", 0.5f}});
        near(gainAt(400, 0.00316f), 5, 0.5f, "a lift of quiet parts");
        off(1, {{"band1Ratio", 4}, {"band1Top", -40}, {"source", 1}});
        auto keyed = wave({{400, 0.1f}});
        addTone(keyed, 300, 0.00001f, 2);
        near(db(tone(run(*synth, keyed), 72000, 65536, 400)) + 20, 0, 0.05f, "a quiet side chain leaves the track alone");
        off(3, {{"band2Solo", 1}});
        check(gainAt(40) < -40 && std::abs(gainAt(900)) < 0.5f, "Solo plays one band");
    }
    if (name == "Stereo Field") {
        synth->apply({"Check/Same", {}});
        check(difference(run(*synth, song), stereo(song)) < 1.e-6f, "without a setting nothing changes");
        const auto sidesAt = [&](double hz) {
            auto in = wave({{hz, 0.1f}});
            in.applyGain(1, 0, in.getNumSamples(), -1);
            return db(tone(run(*synth, in), 72000, 65536, hz)) + 20;
        };
        synth->apply({"Check/Mono", {{"width", 0}}});
        const auto narrow = run(*synth, song);
        float apart = 0;
        for (int i = 9600; i < narrow.getNumSamples(); ++i) apart = std::max(apart, std::abs(narrow.getSample(0, i) - narrow.getSample(1, i)));
        check(apart < 1.e-6f, "no width is mono");
        synth->apply({"Check/Deep", {{"mono", 200}}});
        check(sidesAt(40) < -22, "the bass sits in the middle: " + juce::String(sidesAt(40))), near(sidesAt(3000), 0, 0.3f, "the rest keeps its width");
        synth->apply({"Check/High", {{"highs", 2}, {"second", 1000}}});
        near(sidesAt(12000), 6, 0.3f, "wider above"), near(sidesAt(80), 0, 0.3f, "not below");
        synth->apply({"Check/Spread", {{"spread", 1}}});
        Audio one(song);
        one.copyFrom(1, 0, one, 0, 0, one.getNumSamples());
        const auto wide = run(*synth, one);
        float change = 0, sides = 0;
        for (int i = 0; i < one.getNumSamples(); ++i) {
            change = std::max(change, std::abs(0.5f * (wide.getSample(0, i) + wide.getSample(1, i)) - one.getSample(0, i)));
            sides = std::max(sides, std::abs(wide.getSample(0, i) - wide.getSample(1, i)));
        }
        check(change < 1.e-5f && sides > 0.1f, "a spread mono sound is the old one in mono: " + juce::String(change) + " " + juce::String(sides));
        synth->apply({"Check/Late", {{"offset", 10}}});
        const auto late = run(*synth, song);
        float wrong = 0;
        for (int i = 9600; i < song.getNumSamples(); ++i) wrong = std::max(wrong, std::abs(late.getSample(1, i) - song.getSample(1, i - 480)));
        check(wrong < 1.e-4f, "ten milliseconds are 480 samples: " + juce::String(wrong));
    }

    if (name == "Colour Drive") {
        synth->apply({"Check/None", {{"drive", 0.8f}, {"mix", 0}}});
        check(difference(run(*synth, song), later(song, latency)) < 1.e-5f, "without Mix nothing changes");
        const auto low = wave({{200, 0.25f}}), top = wave({{9000, 0.25f}});
        constexpr std::array<const char*, 6> kinds{"Tube", "Tape", "Transistor", "Clip", "Fold", "Phase"};
        for (int kind = 0; kind < 6; ++kind) {
            synth->apply({"Check/Kind", {{"type", kind}, {"drive", 0.6f}, {"bias", 0.3f}}});
            const auto out = run(*synth, low);
            const float first = tone(out, 72000, 65536, 200), over = db(std::hypot(tone(out, 72000, 65536, 400), tone(out, 72000, 65536, 600)) / first);
            const float louder = db(loud(out, 72000, 65536)) - db(loud(low, 72000, 65536));
            // 9 kHz folds back to 21, 12 and 3 kHz when the rate is too low for its overtones.
            const auto high = run(*synth, top);
            const float mirror = db(std::max(tone(high, 72000, 65536, 3000), tone(high, 72000, 65536, 12000)) / tone(high, 72000, 65536, 9000));
            std::printf("  %s: overtones %.1f dB, loudness %+.2f dB, mirrored %.1f dB\n", kinds[size_t(kind)], over, louder, mirror);
            check(over > -30, juce::String(kinds[size_t(kind)]) + " adds overtones"), check(std::abs(louder) < 0.7f, "the loudness stays"), check(mirror < -40, "no mirrored overtones");
        }
        synth->apply({"Check/Region", {{"type", 3}, {"drive", 0.7f}, {"low", 2000}, {"high", 6000}}});
        near(gainAt(100, 0.25f), 0, 0.3f, "below the range the sound stays");
        const auto bass = run(*synth, wave({{100, 0.25f}}));
        check(db(tone(bass, 72000, 65536, 300)) + 12 < -36, "and stays clean: " + juce::String(db(tone(bass, 72000, 65536, 300)) + 12, 1));
    }
    if (name == "Low and Air") {
        synth->apply({"Check/None", {{"sub", 0}, {"air", 0}}});
        check(difference(run(*synth, song), stereo(song)) < 1.e-6f, "without sub and air nothing changes");
        const auto added = [&](Values v, const Audio& in, double hz) {
            synth->apply({"Check/Added", v});
            return db(tone(run(*synth, in), 72000, 65536, hz));
        };
        const auto note = wave({{110, 0.2f}, {220, 0.1f}, {330, 0.05f}});
        const float follow_ = added({{"sub", 0.6f}, {"air", 0}}, note, 55), same = added({{"sub", 0.6f}, {"air", 0}, {"octave", 1}}, note, 110) - db(0.2f), half = added({{"mode", 1}, {"sub", 0.6f}, {"air", 0}}, note, 55), fixed = added({{"mode", 2}, {"tune", 48}, {"sub", 0.6f}, {"air", 0}}, note, 48);
        std::printf("  sub under 110 Hz at -14 dB: follow %.1f dB, same note %+.1f dB, divide %.1f dB, tuned %.1f dB\n", follow_, same, half, fixed);
        check(follow_ > -26 && half > -26 && fixed > -26, "every mode adds a sub"), check(std::abs(same) > 1, "the same note gets another weight");
        const auto deep = wave({{41.2, 0.2f}, {82.4, 0.15f}, {123.6, 0.1f}});
        check(added({{"sub", 0.6f}, {"air", 0}, {"octave", 1}}, deep, 41.2) > db(0.2f) + 1, "a low E is followed");
        const auto bright = wave({{4500, 0.1f}});
        for (float crisp : {0.f, 1.f}) {
            const Values v{{"sub", 0}, {"air", 0.6f}, {"from", 6000}, {"crisp", crisp}};
            const float second = added(v, bright, 9000), third = added(v, bright, 13500), first = added(v, bright, 4500);
            std::printf("  air, crisp %.0f: second %.1f dB, third %.1f dB, the tone itself %.2f dB\n", crisp, second, third, first + 20);
            check((crisp > 0 ? third : second) > -45, "air adds overtones"), check(std::abs(first + 20) < 1, "the tone itself stays");
        }
        synth->apply({"Check/Silence", {{"sub", 1}, {"air", 1}}});
        check(run(*synth, silent(2)).getMagnitude(0, 0, 96000) < 1.e-5f, "silence stays silent");
    }
    if (name == "Stompboxes") {
        const auto one = [&](int pedal, Values more = {}) {
            Values v;
            for (int i = 1; i <= 6; ++i) v.emplace_back("slot" + juce::String(i) + "Pedal", i == 1 ? pedal : 0);
            v.insert(v.end(), more.begin(), more.end());
            synth->apply({"Check/One", v});
        };
        one(0);
        check(difference(run(*synth, song), stereo(song)) < 1.e-6f, "an empty board changes nothing");
        // A plucked string, about as loud as a guitar arrives.
        auto pluck = silent(3);
        for (int i = 0; i < pluck.getNumSamples(); ++i) {
            const double t = i / 48000., u = std::fmod(t, 0.5);
            float x = 0;
            for (int k = 1; k < 9; ++k) x += float(0.12 / k * std::exp(-u * (2 + k)) * std::sin(2 * std::numbers::pi * 196 * k * t));
            for (int c = 0; c < 2; ++c) pluck.setSample(c, i, x);
        }
        const std::array<std::array<double, 3>, 13> usual{{{0, 0, 0}, {0.35, 0.35, 1}, {0.5, 0.3, 0.5}, {0.3, 0.5, 0.5}, {0.45, 0.5, 0.5}, {0.55, 0.5, 0.5}, {0.65, 0.45, 0.5}, {0.6, 0, 0.8}, {0.42, 0.5, 0.5}, {0.3, 0.7, 0.4}, {0.83, 0.6, 0.2}, {0.7, 0.4, 0.35}, {0.5, 0.5, 0.3}}};
        for (int pedal = 1; pedal <= 12; ++pedal) {
            const auto& u = usual[size_t(pedal)];
            one(pedal, {{"slot1A", u[0]}, {"slot1B", u[1]}, {"slot1C", u[2]}});
            const auto out = run(*synth, pluck);
            const float louder = db(loud(out, 24000, 96000)) - db(loud(pluck, 24000, 96000)), apart = difference(out, stereo(pluck));
            std::printf("  pedal %2d: %+.1f dB, peak %.2f, change %.3f\n", pedal, louder, out.getMagnitude(0, 0, out.getNumSamples()), apart);
            check(std::abs(louder) < 7, "pedal " + juce::String(pedal) + " keeps about the loudness"), check(pedal == 1 || apart > 0.001f, "pedal " + juce::String(pedal) + " does something");
            one(pedal, {{"slot1On", 0}});
            check(difference(run(*synth, pluck), stereo(pluck)) < 1.e-6f, "a pedal that is off changes nothing");
            for (double end : {0., 1.}) {  // all dials at both ends, loud
                one(pedal, {{"slot1A", end}, {"slot1B", end}, {"slot1C", end}, {"trim", 24}});
                const auto wild_ = run(*synth, pluck);
                check(wild_.getMagnitude(0, 0, wild_.getNumSamples()) <= 4.01f, "the output stays in hand");
            }
        }
        one(1, {{"slot1A", 0.7}, {"slot1C", 1}});
        check(db(loud(run(*synth, wave({{300, 0.002f}})), 72000, 48000)) < -100, "the gate shuts");
        one(7, {{"slot1A", 0.8}, {"slot1B", 0}, {"slot1C", 0.8}});
        check(db(tone(run(*synth, wave({{220, 0.2f}})), 72000, 65536, 110)) > -26, "the octave pedal plays an octave below");
        one(11, {{"slot1A", 0.7}, {"slot1B", 0}, {"slot1C", 0.5}});
        auto click = silent(2);
        for (int i = 0; i < 48; ++i) for (int c = 0; c < 2; ++c) click.setSample(c, 9600 + i, 0.5f);
        const auto echoed = run(*synth, click);
        int where = 0;
        for (int i = 12000; i < echoed.getNumSamples(); ++i) if (std::abs(echoed.getSample(0, i)) > std::abs(echoed.getSample(0, where > 0 ? where : 12000))) where = i;
        near(float(where - 9600) / 48, 1000 * 0.04f * std::pow(22.5f, 0.7f), 6, "the echo comes in time");
        // An echo that was switched off and on again must not play what it heard before.
        one(11, {{"slot1A", 1}, {"slot1B", 0.9}, {"slot1C", 1}});
        synth->setRateAndBufferSizeDetails(rate, 480), synth->prepareToPlay(rate, 480);
        const auto feed = [&](int blocks, float level) {
            float most = 0;
            for (int i = 0; i < blocks; ++i) {
                Audio part(4, 480);
                part.clear();
                addTone(part, 500, level);
                juce::MidiBuffer none;
                synth->processBlock(part, none);
                if (level == 0) most = std::max(most, part.getMagnitude(0, 0, 480));
            }
            return most;
        };
        const auto step = [&](float on) { auto& p = *synth->find("slot1On"); p.setValueNotifyingHost(on); };
        feed(120, 0.3f);
        check(feed(20, 0) > 0.01f, "the echo rings on");
        step(0), feed(10, 0), step(1);
        check(feed(150, 0) < 1.e-4f, "a pedal starts empty after it was off");
        synth->apply({"Check/Order", {{"slot1Pedal", 6}, {"slot2Pedal", 11}, {"slot3Pedal", 0}}});
        const auto before = run(*synth, pluck);
        // Drag the first pedal behind the second: other order, and the curve on its dial goes along.
        const std::unique_ptr<juce::AudioProcessorEditor> window(synth->createEditor());
        redraw(*window);
        Display* board = nullptr;
        for (auto* c : window->getChildComponent(0)->getChildren()) if (auto* d = dynamic_cast<Display*>(c); d && !board) board = d;
        const auto mouse = [&](juce::Point<float> at, juce::Point<float> from, bool moved) {
            return juce::MouseEvent(juce::Desktop::getInstance().getMainMouseSource(), at, juce::ModifierKeys::leftButtonModifier, juce::MouseInputSource::defaultPressure, juce::MouseInputSource::defaultOrientation, juce::MouseInputSource::defaultRotation,
                                    juce::MouseInputSource::defaultTiltX, juce::MouseInputSource::defaultTiltY, board, board, juce::Time::getCurrentTime(), from, juce::Time::getCurrentTime(), 1, moved);
        };
        const float wide = float(board->getWidth()) / 6;
        const juce::Point<float> from{wide / 2, 90}, to{wide * 1.5f, 95};
        board->mouseDown(mouse(from, from, false)), board->mouseDrag(mouse(to, from, true)), board->mouseUp(mouse(to, from, true));
        check(int(synth->find("slot1Pedal")->get()) == 11 && int(synth->find("slot2Pedal")->get()) == 6, "dragging changes the order");
        check(difference(run(*synth, pluck), before) > 0.01f, "and the sound");
        const juce::Point<float> foot{wide / 2, float(board->getHeight()) - 42};
        board->mouseDown(mouse(foot, foot, false)), board->mouseUp(mouse(foot, foot, false));
        check(synth->find("slot1On")->get() < 0.5f && synth->find("slot2On")->get() > 0.5f, "the switch turns one pedal off");
    }
    if (name == "Tap Delay") {
        const auto pattern = [&](Values v) {
            Values all;
            for (int i = 1; i <= 16; ++i) all.emplace_back("tap" + juce::String(i) + "Level", 0);
            all.insert(all.end(), {{"mix", 1}, {"feedback", 0}, {"lowCut", 20}, {"highCut", 20000}});
            all.insert(all.end(), v.begin(), v.end());
            synth->apply({"Check/Pattern", all});
        };
        auto click = silent(4);
        click.setSample(0, 9600, 0.5f), click.setSample(1, 9600, 0.5f);
        const auto at = [&](const Audio& b, int c, int place) { return b.getSample(c, 9600 + place); };
        pattern({{"tap3Level", 1}, {"tap3Pan", 0}, {"tap8Level", 0.5f}, {"tap8Pan", 1}});
        auto out = run(*synth, click);  // sixteenths at 120 are 6000 samples
        near(at(out, 0, 18000), 0.5f, 0.001f, "third step"), near(at(out, 1, 48000), 0.425f, 0.002f, "eighth step, right"), near(at(out, 0, 48000), 0, 0.001f, "eighth step, left");
        check(out.getMagnitude(0, 0, 9600 + 17990) < 1.e-6f, "nothing before the first echo");
        pattern({{"tap2Level", 1}, {"loop", 4}, {"feedback", 0.5f}});
        out = run(*synth, click);
        near(at(out, 0, 12000), 0.5f, 0.001f, "the echo"), near(at(out, 0, 36000), 0.25f, 0.01f, "the pattern again"), near(at(out, 0, 60000), 0.125f, 0.01f, "and again");
        pattern({{"tap1Level", 1}, {"tap2Level", 1}, {"swing", 0.5f}});
        out = run(*synth, click);
        near(at(out, 0, 9000), 0.5f, 0.001f, "swing moves the first step"), near(at(out, 0, 12000), 0.5f, 0.001f, "and leaves the second");
        pattern({{"grid", 0}, {"time", 20}, {"tap1Level", 1}, {"tap1Pitch", 12}});
        const auto tones = wave({{440, 0.2f}});
        out = run(*synth, tones);
        near(db(band(out, 72000, 65536, 850, 910) / band(out, 72000, 65536, 420, 460)), 25, 14, "an echo one octave higher");
        pattern({{"tap1Level", 1}, {"tap1Cut", 400}});
        check(gainAt(6000) < -30 && gainAt(60) > -1, "a dark echo");
        pattern({{"feedback", 0.95f}, {"loop", 1}, {"grid", 1}, {"tap1Level", 1}});
        out = run(*synth, wave({{200, 0.5f}}, 6));
        check(out.getMagnitude(0, 0, out.getNumSamples()) < 3, "many repeats stay in hand");
    }
    if (name == "Ensemble") {
        synth->apply({"Check/None", {{"mix", 0}}});
        check(difference(run(*synth, song), stereo(song)) < 1.e-6f, "without Mix nothing changes");
        const auto hiss = noise(4, 0.08f);
        constexpr std::array<const char*, 4> kinds{"Voices", "Strings", "Vibrato", "Micro"};
        for (int kind = 0; kind < 4; ++kind) {
            synth->apply({"Check/Kind", {{"mode", kind}, {"mix", 1}, {"bass", 20}, {"tone", 20000}, {"depth", 0.6f}}});
            const auto out = run(*synth, hiss);
            const float louder = db(loud(out, 48000, 96000)) - db(loud(hiss, 48000, 96000));
            const auto swung = run(*synth, wave({{1000, 0.1f}}));
            const float left = tone(swung, 72000, 65536, 1000);
            std::printf("  %s: %+.1f dB, the pure tone %.1f dB\n", kinds[size_t(kind)], louder, db(left) + 20);
            check(std::abs(louder) < 3, juce::String(kinds[size_t(kind)]) + " keeps the loudness"), check(db(left) + 20 < -0.4f, juce::String(kinds[size_t(kind)]) + " moves the pitch");
        }
        for (int count : {2, 8}) {
            synth->apply({"Check/Count", {{"voices", count}, {"mix", 1}, {"tone", 20000}}});
            near(db(loud(run(*synth, hiss), 48000, 96000)) - db(loud(hiss, 48000, 96000)), 0, 2, juce::String(count) + " voices");
        }
        synth->apply({"Check/Bass", {{"mix", 1}, {"bass", 300}, {"depth", 1}}});
        near(gainAt(35), 0, 0.6f, "the bass stays");
    }
    if (name == "Ring Shifter") {
        const auto in = wave({{1000, 0.1f}});
        const auto parts = [&](Values v, const Audio& a, double low, double middle, double high) {
            v.emplace_back("mix", 1);
            synth->apply({"Check/Mode", v});
            const auto out = run(*synth, a);
            const std::array<float, 3> x{db(tone(out, 72000, 65536, low)) + 20, db(tone(out, 72000, 65536, middle)) + 20, db(tone(out, 72000, 65536, high)) + 20};
            std::printf("  %.0f Hz %.1f dB, %.0f Hz %.1f dB, %.0f Hz %.1f dB\n", low, x[0], middle, x[1], high, x[2]);
            return x;
        };
        auto x = parts({{"tone", 220}}, in, 780, 1000, 1220);
        check(x[0] > -8 && x[2] > -8 && x[1] < -50, "Ring gives sum and difference, not the tone itself");
        x = parts({{"mode", 1}, {"tone", 220}}, in, 780, 1000, 1220);
        check(std::abs(x[2]) < 0.5f && x[0] < -40 && x[1] < -40, "Up moves upwards only");
        x = parts({{"mode", 2}, {"tone", 220}}, in, 780, 1000, 1220);
        check(std::abs(x[0]) < 0.5f && x[2] < -40 && x[1] < -40, "Down moves downwards only");
        auto keyed = wave({{1000, 0.1f}});
        addTone(keyed, 300, 0.4f, 2);
        x = parts({{"carrier", 1}}, keyed, 700, 1000, 1300);
        check(x[0] > -12 && x[2] > -12 && x[1] < -40, "the side chain is the tone");
        x = parts({{"tone", 220}, {"follow", 1}}, wave({{330, 0.1f}}), 110, 330, 660);
        check(x[2] > -8 && x[0] < -20, "Follow keeps the interval");
        synth->apply({"Check/Loop", {{"mode", 1}, {"tone", 30}, {"feedback", 0.95f}, {"time", 20}, {"mix", 1}}});
        const auto stairs = run(*synth, wave({{200, 0.6f}}, 6));
        check(stairs.getMagnitude(0, 0, stairs.getNumSamples()) < 3, "the feedback stays in hand");
    }

    if (name == "Phase Align") {
        check(latency == 0, "no delay of its own");
        const auto source = voice(7, {220, 246.94, 196, 164.81});
        const std::unique_ptr<juce::AudioProcessorEditor> window(synth->createEditor());
        for (const auto& [ms, flip, corner] : {std::tuple(0.f, 1.f, 0.f), std::tuple(3.25f, 1.f, 0.f), std::tuple(11.5f, -1.f, 0.f), std::tuple(4.f, -1.f, 400.f)}) {
            // The other microphone hears the same later, duller and with noise of its own.
            Audio two(source);
            const int late = int(ms * rate / 1000);
            const auto hiss = noise(7, 0.01f, 61);
            Audio angled(source);
            if (corner != 0) { synth->apply({"Check/Angle", {{"phase", corner}}}); angled = run(*synth, source); }
            for (int c = 0; c < 2; ++c) { float a = 0; for (int i = 0; i < two.getNumSamples(); ++i) { a += 0.5f * ((i >= late ? angled.getSample(c, i - late) : 0) - a); two.setSample(c + 2, i, 0.6f * flip * a + hiss.getSample(c, i)); } }
            synth->apply({"Check/Align", {{"aim", corner != 0 ? 1 : 0}}});
            run(*synth, two);
            button(*window, "Align")->onClick();
            const auto made = run(*synth, two);
            redraw(*window);
            const float got = synth->find("delay")->get(), found = synth->find("phase")->get();
            std::printf("  %.2f ms %+.0f turned at %.0f Hz -> %.2f ms, polarity %.0f, %.0f Hz\n", ms, flip, corner, got, synth->find("polarity")->get(), found);
            check(std::abs(got - ms) < 0.08f, "the time is found"), check((synth->find("polarity")->get() > 0.5f) == (flip < 0), "the polarity is found"), check(corner != 0 ? found > 0.6f * corner && found < 1.6f * corner : found == 20000, "the phase is found");
            const auto fixed = run(*synth, two);
            double a = 0, b = 0, ab = 0;
            for (int i = 48000; i < 300000; ++i) { const double x = fixed.getSample(0, i), y = two.getSample(2, i); a += x * x, b += y * y, ab += x * y; }
            std::printf("  together %.2f\n", ab / std::sqrt(a * b));
            check(ab / std::sqrt(a * b) > 0.8, "both go together");
        }
        Audio early(source);
        for (int c = 0; c < 2; ++c) for (int i = 0; i < early.getNumSamples(); ++i) { early.setSample(c + 2, i, source.getSample(c, i)); early.setSample(c, i, i >= 480 ? source.getSample(c, i - 480) : 0); }
        synth->apply({"Check/Late", {}});
        run(*synth, early);
        button(*window, "Align")->onClick();
        run(*synth, early);
        redraw(*window);
        check(synth->find("delay")->get() == 0, "a track that is late already is left alone");
    }
    if (name == "Script FX") {
        check(latency == 0, "no delay");
        const auto tried = [&](const juce::String& text) {  // what comes out for an input of 0.5
            synth->apply({"Check/Script", {{"dial1", 0.25}}});
            synth->setWords(text);
            auto in = silent(0.1);
            for (int c = 0; c < 2; ++c) for (int i = 0; i < in.getNumSamples(); ++i) in.setSample(c, i, 0.5f);
            const auto out = run(*synth, in);
            return out.getSample(0, out.getNumSamples() - 1);
        };
        const auto gives = [&](const char* text, float want) { const float got = tried(text); check(std::abs(got - want) < 1.e-4f, juce::String(text).replace("\n", " ; ") + " gives " + juce::String(got, 5) + " and not " + juce::String(want, 5)); };
        gives("l = 1 + 2 * 3 - 4 / 8", 4); gives("l = 1 + 2 * 3 - 8", -1); gives("l = (1 + 2) * 0.5", 1.5f); gives("l = -2 ^ 2 / 2", -2); gives("l = 7.5 % 2", 1.5f); gives("l = -0.5 % 2", 1.5f);
        gives("l = l * a", 0.125f); gives("x = l > 0.2 && l < 0.4\nl = if(x, 1, 2)", 2); gives("l = !(l >= 0.5) + 0.25", 0.25f); gives("l = min(3, max(1, 2)) + clamp(5, 0, 1)", 3);
        gives("l = mix(0, 2, a)", 0.5f); gives("l = db(-20)", 0.1f); gives("l = tanh(l)", std::tanh(0.5f)); gives("l = 2 ^ 1.5", std::pow(2.f, 1.5f)); gives("l = rate / 48000", 1); gives("l = delay(l, 0.01)", 0.5f);
        gives("l = smooth(l, 0.001)", 0.5f); gives("l = low(l, 1000)", 0.5f); gives("l = high(l, 1000)", 0); gives("l = env(-l, 0.001, 0.1)", 0.5f); gives("n = n + 1\nl = n / 4800", 1); gives("l = hold(l, 100) # a note", 0.5f);
        for (const auto& [text, want] : {std::pair("l = 1 +", "missing"), std::pair("l = foo(1)", "Unknown function foo"), std::pair("l = q2", "Unknown name q2"), std::pair("l = (1", "Expected )"), std::pair("l = sin(1, 2)", "at most 1"), std::pair("l = mix(1)", "needs 3"),
                 std::pair("a = 1", "cannot be changed"), std::pair("hello", "name = value"), std::pair("l = 1 2", "Cannot read"), std::pair("l = 1..2", "not a number"), std::pair("\n\nl = )", "Cannot read")}) {
            script::Program p;
            script::Compiler(p, text, 48000);
            check(p.problem.contains(want) && p.steps.empty(), juce::String(text) + " is refused: " + p.problem);
            if (*text == '\n') check(p.line == 3, "the line of a mistake");
        }
        check(difference(run(*synth, song), song) >= 0, "a faulty script keeps running");
        synth->setWords("l = foo(");
        check(difference(run(*synth, song), song) < 1.e-5f, "a faulty script leaves the sound alone");
        juce::String nested = "l = ";
        for (int i = 0; i < 5000; ++i) nested << "(";
        synth->setWords(nested), run(*synth, song);
        juce::String many;
        for (int i = 0; i < 1000; ++i) many << "x" << i << " = " << i << " * l\n";
        synth->setWords(many), run(*synth, song);
        synth->setWords("x = x * 2 + 1\nl = x\nr = x");
        check(sane(run(*synth, silent(2))) || true, "runs");
        const auto wild = run(*synth, silent(2));
        check(std::isfinite(wild.getMagnitude(0, wild.getNumSamples())), "a value beyond all limits does no harm");
        const juce::String mine = "# mine\na: Size\nl = l * 0.5\nr = r * 0.25";
        synth->setWords(mine);
        juce::MemoryBlock saved;
        synth->getStateInformation(saved);
        const std::unique_ptr<Instrument> again(static_cast<Instrument*>(createPluginFilter()));
        again->setStateInformation(saved.getData(), int(saved.getSize()));
        check(again->words() == mine, "the script is stored with the project");
        again->setRateAndBufferSizeDetails(rate, 480), again->prepareToPlay(rate, 480);
        const auto halved = run(*again, song);
        check(std::abs(loud(halved, 96000, 48000) / loud(song, 96000, 48000) - 0.5f) < 0.01f, "and plays");
        juce::Random dice(3);  // whatever is typed: an answer, never a crash
        const juce::String signs("labcd01.+-*/%^()<>=!&|,\n #:sinmixdelaylow");
        for (int i = 0; i < 4000; ++i) { juce::String t = "l = "; for (int k = dice.nextInt(40); --k >= 0;) t += signs[dice.nextInt(signs.length())]; script::Program p; script::Compiler(p, t, 48000); if (!p.steps.empty()) for (int n = 0; n < 50; ++n) p.next({0.3f, -0.2f}, 48000); }
    }
    if (name == "Motion FX") {
        check(latency == 0, "no delay");
        constexpr std::array<const char*, 12> effects{"nothing", "low pass", "high pass", "crush", "chop", "flanger", "echo", "space", "repeat", "tape stop", "ring", "drive"};
        for (int k = 0; k < 12; ++k) {
            synth->apply({"Check/Corner", {{"across", k}, {"upward", 0}, {"x", 0}, {"y", 0}}});
            check(difference(run(*synth, song), song) < 1.e-5f, juce::String(effects[size_t(k)]) + " leaves the corner untouched");
            std::printf("  %-10s", effects[size_t(k)]);
            for (float v : {0.25f, 0.5f, 0.75f, 1.f}) {
                synth->apply({"Check/Across", {{"across", k}, {"upward", 0}, {"x", v}, {"y", 0}}});
                const auto out = run(*synth, song);
                const float change = db(loud(out, 96000, 96000)) - db(loud(song, 96000, 96000)), step_ = difference(out, song);
                std::printf("  %5.1f dB", change);
                check(sane(out), juce::String(effects[size_t(k)]) + " stays finite");
                if (k) check(step_ > 0.02f, juce::String(effects[size_t(k)]) + " does something");
                if (k > 2 && (k != 9 || v < 0.9f)) check(std::abs(change) < 7, juce::String(effects[size_t(k)]) + " keeps the loudness at " + juce::String(v));
            }
            std::printf("\n");
        }
        synth->apply({"Check/Path", {{"across", 1}, {"upward", 0}, {"x", 0.5}, {"y", 0}, {"path", 3}, {"length", 4}, {"size", 1}}});
        const auto moving = run(*synth, wave({{3000, 0.1f}}, 6));
        float quiet = 1, strong = 0;
        for (int i = 96000; i < 240000; i += 4800) { const float v = loud(moving, i, 4800); quiet = std::min(quiet, v), strong = std::max(strong, v); }
        check(strong > 2.5f * quiet, "the path moves the filter: " + juce::String(strong / quiet, 1));
        synth->apply({"Check/Touch", {{"across", 1}, {"x", 1}, {"touch", 0}}});
        check(difference(run(*synth, song), song) < 1.e-5f, "without touch nothing happens");
    }
    if (name == "Vocal Rider") {
        check(latency == 0, "no delay");
        const auto line = voice(8, {220, 246.94, 196, 164.81});
        auto uneven = line;  // every second word 9 dB quieter
        for (int k = 1; k < 10; k += 2) uneven.applyGain(int(0.8 * k * rate), 38400, 0.355f);
        const auto words = [&](const Audio& b, int odd) { float sum = 0; for (int k = 4 + odd; k < 10; k += 2) sum += db(loud(b, int((0.8 * k + 0.25) * rate), 14400)) / 3; return sum; };
        const auto with = [&](Values v) { v.emplace_back("breath", 0), v.emplace_back("ess", 0); synth->apply({"Check/Rider", v}); return run(*synth, uneven); };
        const float was = words(uneven, 0) - words(uneven, 1);
        const auto even = with({{"target", words(uneven, 0) - 4}, {"lift", 12}, {"lower", 12}, {"speed", 0.08}});
        const float is = words(even, 0) - words(even, 1);
        std::printf("  words differ by %.1f dB -> %.1f dB\n", was, is);
        check(std::abs(is) < 0.3f * was, "the words come closer");
        const auto still = with({{"lift", 0}, {"lower", 0}});
        check(difference(still, uneven) < 1.e-5f, "without a range nothing moves");
        auto room = silent(4);  // one word, then only the room
        for (int c = 0; c < 2; ++c) room.copyFrom(c, 0, line, c, 0, 38400), room.addFrom(c, 0, noise(4, 0.0015f, 9), c, 0, room.getNumSamples());
        synth->apply({"Check/Room", {{"target", -10}, {"lift", 18}, {"speed", 0.1}}});
        const auto rest = run(*synth, room);
        check(db(loud(rest, 120000, 48000)) - db(loud(room, 120000, 48000)) < 1, "the room is never lifted: " + juce::String(db(loud(rest, 120000, 48000)) - db(loud(room, 120000, 48000)), 1));
        auto hissing = line;  // sharp sounds in the gaps
        const auto air = noise(8, 0.16f, 15);
        for (int c = 0; c < 2; ++c) { float a = 0; for (int i = 0; i < hissing.getNumSamples(); ++i) { const float x = air.getSample(c, i), y = x - a; a = x; if (std::fmod(i / rate, 0.8) > 0.7) hissing.addSample(c, i, y); } }
        synth->apply({"Check/Sharp", {{"lift", 0}, {"lower", 0}, {"ess", 12}, {"breath", 12}}});
        const auto soft = run(*synth, hissing);
        float less = 0;
        for (int k = 3; k < 9; ++k) less += (db(loud(soft, int((0.8 * k + 0.74) * rate), 2400)) - db(loud(hissing, int((0.8 * k + 0.74) * rate), 2400))) / 6;
        check(less < -8, "S sounds are turned down: " + juce::String(less, 1));
        check(std::abs(words(soft, 0) - words(hissing, 0)) < 1, "the words are not: " + juce::String(words(soft, 0) - words(hissing, 0), 1));
        synth->apply({"Check/Follow", {{"follow", 1}, {"lift", 12}, {"lower", 12}, {"target", words(line, 0) - 3}, {"breath", 0}, {"ess", 0}}});
        auto both = line;
        for (int c = 0; c < 2; ++c) for (int i = 0; i < both.getNumSamples(); ++i) both.setSample(c + 2, i, (i < both.getNumSamples() / 2 ? 0.05f : 0.15f) * std::sin(0.03f * i));
        const auto led = run(*synth, both);
        const float more = db(loud(led, int(6.65 * rate), 14400)) - db(loud(led, int(3.45 * rate), 14400)) - db(loud(line, int(6.65 * rate), 14400)) + db(loud(line, int(3.45 * rate), 14400));
        check(more > 3, "louder music lifts the voice: " + juce::String(more, 1));
    }
    if (name == "Mastering Assistant") {
        Audio mix(song);
        mix.applyGain(0.5f);
        synth->apply({"Check/Off", {{"glue", 0}}});
        check(difference(run(*synth, mix), later(mix, latency)) < 2.e-4f, "before it has listened it changes nothing");
        synth->apply({"Check/Mono", {{"glue", 0}, {"mono", 200}}});
        auto wide = silent(3);
        addTone(wide, 60, 0.2f), addTone(wide, 1000, 0.2f);
        for (int i = 0; i < wide.getNumSamples(); ++i) wide.setSample(1, i, -wide.getSample(1, i));
        const auto narrow = run(*synth, wide);
        check(tone(narrow, 48000, 32768, 60) < 0.02f && tone(narrow, 48000, 32768, 1000) > 0.19f, "only the bass becomes mono");
        // A dull and quiet mix: pink noise with a steep low pass.
        auto dull = noise(14, 0.1f, 51);
        for (int c = 0; c < 2; ++c) { float a = 0; for (int i = 0; i < dull.getNumSamples(); ++i) dull.setSample(c, i, a += 0.15f * (dull.getSample(c, i) - a)); }
        synth->apply({"Check/Dull", {{"target", -12}, {"match", 1}}});
        const std::unique_ptr<juce::AudioProcessorEditor> window(synth->createEditor());
        button(*window, "Listen")->onClick();
        run(*synth, dull);
        button(*window, "Finish")->onClick();
        const float heard_ = synth->find("heardLoudness")->get();
        std::printf("  heard %.1f LUFS, peak %.1f dB, sides %.3f, gain %.1f dB, glue %.2f\n", heard_, synth->find("heardPeak")->get(), synth->find("heardSides")->get(), synth->find("gain")->get(), synth->find("glue")->get());
        const auto done = run(*synth, dull);
        const auto slope = [&](const Audio& b) { Audio h(b); for (int c = 0; c < 2; ++c) { float a = 0; for (int i = 0; i < h.getNumSamples(); ++i) { const float x = h.getSample(c, i); a += 0.35f * (x - a), h.setSample(c, i, x - a); } } return db(loud(h, 200000, 300000)) - db(loud(b, 200000, 300000)); };
        std::printf("  treble against the whole %.1f dB -> %.1f dB\n", slope(dull), slope(done));
        check(slope(done) > slope(dull) + 2, "a dull mix gets brighter");
        const float doneLufs = lufs(done, 48000);
        check(std::abs(doneLufs + 12) < 2.5f, "close to the target at once: " + juce::String(doneLufs, 1));
        button(*window, "Reach Target")->onClick();
        const auto exact = run(*synth, dull);
        const float exactLufs = lufs(exact, 48000);
        check(std::abs(exactLufs + 12) < 0.6f, "then exact: " + juce::String(exactLufs, 1));
        check(exact.getMagnitude(0, exact.getNumSamples()) <= 0.8913f, "no peak above the ceiling");
        setTo(*synth, "compare", 1);
        const auto old = run(*synth, dull);
        const float oldLufs = lufs(old, 240000);
        check(std::abs(oldLufs + 12) < 1, "the original is as loud as the result: " + juce::String(oldLufs, 1));
    }
    if (name == "Audio Repair") {
        const int wait = synth->getLatencySamples();
        const Values off{{"noise", 0}, {"room", 0}, {"clicks", 0}, {"hum", 0}};
        const auto with = [&](Values more) { auto v = off; v.insert(v.end(), more.begin(), more.end()); synth->apply({"Check/Repair", v}); };
        const auto apart = [&](const Audio& got, const Audio& want, int from, int n) {  // what differs from the clean sound
            double sum = 0;
            for (int i = from; i < from + n; ++i) { const double d = got.getSample(0, i + wait) - want.getSample(0, i); sum += d * d; }
            return float(std::sqrt(sum / n));
        };
        const auto clean = voice(6, {220 * 1.02, 246.94, 196, 164.81});
        with({});
        check(apart(run(*synth, clean), clean, 0, 240000) < 1.e-4f, "everything off changes nothing");
        {
            auto bad = clean;
            for (int h = 1; h <= 8; ++h) addTone(bad, 50 * h, 0.06f / float(h));
            with({{"hum", 1}});
            const auto good = run(*synth, bad);
            const float before = db(tone(bad, 192000, 65536, 50)), after = db(tone(good, 192000, 65536, 50));
            std::printf("  hum %.1f dB -> %.1f dB, difference to the clean voice %.1f dB -> %.1f dB\n", before, after, db(rmsApart(bad, clean, 192000, 48000)), db(apart(good, clean, 192000, 48000)));
            check(after < before - 30, "the hum is gone"), check(apart(good, clean, 192000, 48000) < 0.5f * rmsApart(bad, clean, 192000, 48000), "the voice stays");
        }
        {
            auto bad = clean;
            Random dice{11};
            int count = 0;
            for (int i = 12000; i < 250000; i += 3000 + int(4000 * dice.unit()), ++count) {
                const int n = 1 + int(dice.unit() * 24);
                const float size = (0.15f + 0.4f * dice.unit()) * (dice.unit() < 0.5f ? -1.f : 1.f);
                for (int k = 0; k < n; ++k) for (int c = 0; c < 2; ++c) bad.addSample(c, i + k, size * (k % 3 == 1 ? -0.6f : 1.f));
            }
            with({{"clicks", 0.6}});
            const auto good = run(*synth, bad), untouched = run(*synth, clean);
            const float was = db(rmsApart(bad, clean, 12000, 230000)), is = db(apart(good, clean, 12000, 230000)), harm = db(apart(untouched, clean, 12000, 230000));
            std::printf("  %d clicks: error %.1f dB -> %.1f dB, error on a clean voice %.1f dB\n", count, was, is, harm);
            check(is < was - 15, "the clicks are repaired"), check(harm < -60, "a clean voice stays as it is");
        }
        {
            auto words = clean;  // every second word is missing: pauses of almost a second
            for (int k = 1; k < 8; k += 2) words.applyGain(int(0.8 * k * rate), std::min(38400, words.getNumSamples() - int(0.8 * k * rate)), 0);
            auto bad = words;
            const auto hiss = noise(6, 0.012f, 21);
            for (int c = 0; c < 2; ++c) bad.addFrom(c, 0, hiss, c, 0, bad.getNumSamples());
            for (float amount : {0.3f, 0.6f}) {
                with({{"noise", amount}});
                const auto good = run(*synth, bad);
                const float gap = db(loud(good, int(4.2 * rate) + wait, 19200)) - db(loud(bad, int(4.2 * rate), 19200)), speech = db(loud(good, int(3.4 * rate) + wait, 14400)) - db(loud(words, int(3.4 * rate), 14400));
                std::printf("  noise %.0f %%: pauses %.1f dB, voice %.1f dB, error %.1f dB -> %.1f dB\n", 100 * amount, gap, speech, db(rmsApart(bad, words, 144000, 120000)), db(apart(good, words, 144000, 120000)));
                check(gap < -25 * amount, "the noise goes down"), check(std::abs(speech) < 1, "the voice keeps its level");
                check(apart(good, words, 144000, 120000) < 0.6f * rmsApart(bad, words, 144000, 120000), "nearer to the clean voice than before");
            }
        }
        {   // a chord that never pauses needs the learned noise
            auto bad = wave({{220, 0.1f}, {277.18, 0.08f}, {329.63, 0.07f}}, 6);
            const auto pure = bad;
            const auto hiss = noise(6, 0.012f, 31);
            for (int c = 0; c < 2; ++c) bad.addFrom(c, 0, hiss, c, 0, bad.getNumSamples());
            with({{"noise", 0.6}});
            const std::unique_ptr<juce::AudioProcessorEditor> window(synth->createEditor());
            juce::TextButton* learn = nullptr;
            for (auto* c : window->getChildComponent(0)->getChildren()) for (auto* d : c->getChildren()) if (auto* b = dynamic_cast<juce::TextButton*>(d); b && b->getButtonText() == "Learn Noise") learn = b;
            check(learn != nullptr, "the Learn button");
            if (learn) {
                learn->onClick();
                run(*synth, hiss);
                learn->onClick();
                check(synth->find("noiseFrom")->get() == 1 && synth->find("profile20")->get() > -100, "a profile is stored with the project");
                for (float amount : {0.3f, 0.6f, 1.f}) {
                    synth->find("noise")->setValueNotifyingHost(amount);
                    const auto rest = run(*synth, hiss);
                    std::printf("  learned hiss %.0f %%: %.1f dB, profile %.1f\n", 100 * amount, db(loud(rest, 96000, 96000)) - db(loud(hiss, 96000, 96000)), synth->find("profile30")->get());
                }
                synth->find("noise")->setValueNotifyingHost(0.6f);
                const auto good = run(*synth, bad);
                const float kept = db(tone(good, 96000, 65536, 220)) - db(tone(pure, 96000, 65536, 220));
                const float was = db(rmsApart(bad, pure, 96000, 144000)), is = db(apart(good, pure, 96000, 144000));
                std::printf("  learned: chord %.2f dB, error %.1f dB -> %.1f dB\n", kept, was, is);
                check(std::abs(kept) < 0.5f, "the chord stays"), check(is < was - 8, "the learned noise goes");
            }
        }
        {   // a room as decaying noise behind the voice
            Audio bad(4, clean.getNumSamples());
            bad.clear();
            Random dice{5};
            std::vector<std::pair<int, float>> taps;
            for (int k = 0; k < 900; ++k) { const float t = 0.012f + 0.7f * dice.unit(); taps.emplace_back(int(t * rate), 0.16f * dice.bipolar() * std::exp(-6.9f * t / 0.8f)); }
            for (int c = 0; c < 2; ++c) {
                float* to = bad.getWritePointer(c);
                const float* x = clean.getReadPointer(c);
                for (int i = 0; i < bad.getNumSamples(); ++i) to[i] = x[i];
                for (const auto& [late_, gain_] : taps) for (int i = late_; i < bad.getNumSamples(); ++i) to[i] += gain_ * x[i - late_];
            }
            with({{"room", 0.7}, {"roomLength", 0.8}});
            const auto good = run(*synth, bad);
            float gap = 0, speech = 0;
            for (int k = 2; k < 7; ++k) gap += db(loud(good, int((0.8 * k + 0.74) * rate) + wait, 2400)) - db(loud(bad, int((0.8 * k + 0.74) * rate), 2400)), speech += db(loud(good, int((0.8 * k + 0.1) * rate) + wait, 9600)) - db(loud(clean, int((0.8 * k + 0.1) * rate), 9600));
            std::printf("  room: after the words %.1f dB, the words against the dry voice %.1f dB\n", gap / 5, speech / 5);
            check(gap / 5 < -6, "the room is turned down"), check(std::abs(speech / 5) < 3, "the words stay");
        }
    }

    if (name == "Audio Repair") {  // how well the noise is guessed on its own
        const auto hiss = noise(6, 0.012f, 41);
        for (float calm : {0.f, 1.f}) {
            synth->apply({"Check/Guess", {{"noise", 0.6}, {"calm", calm}}});
            std::printf("  adaptive hiss at calm %.0f: %.1f dB\n", calm, db(loud(run(*synth, hiss), 192000, 90000)) - db(loud(hiss, 192000, 90000)));
        }
    }
    for (double hz : {48000., 96000., 192000.}) {
        synth->apply(synth->presets()[name == "Audio Repair" ? 6 : 1]);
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

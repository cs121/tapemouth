#include "instrument.h"

namespace tapemouth {

// ---------------------------------------------------------------------- parameters
Parameter::Parameter(const juce::String& id, const juce::String& name, float low, float high, float start, Look l)
    : AudioParameterFloat({id, 1}, name, {low, high, l.step, l.skew}, juce::NormalisableRange<float>(low, high, l.step).snapToLegalValue(start),
                          juce::AudioParameterFloatAttributes().withAutomatable(l.automate)),
      look(std::move(l)), label(look.label ? juce::String(look.label) : name), initial(get()) {}  // exactly what comes back from a project

int Parameter::getNumSteps() const {
    return stepped() ? juce::roundToInt((range.end - range.start) / range.interval) + 1 : juce::AudioProcessor::getDefaultNumParameterSteps();
}

juce::String Parameter::text(float v) const {
    if (look.text) return look.text(v);
    if (isChoice()) return look.choices[juce::roundToInt(v - range.start)];
    const juce::String unit(look.unit);
    if (unit == "Hz") return v >= 1000 ? juce::String(v / 1000, 2) + " kHz" : juce::String(v, v < 10 ? 2 : v < 300 && look.step < 1 ? 1 : 0) + " Hz";
    if (unit == "s") return v < 1 ? juce::String(juce::roundToInt(v * 1000)) + " ms" : juce::String(v, 2) + " s";
    if (unit == "ms") return juce::String(juce::roundToInt(v)) + " ms";
    if (unit.isEmpty() && look.step < 1) return juce::String(juce::roundToInt(v * 100)) + " %";
    auto number = look.step >= 1 ? juce::String(juce::roundToInt(v)) : juce::String(v, look.step < 0.1f ? 2 : 1);
    if (range.start < 0 && v > 0) number = "+" + number;
    return unit.isEmpty() ? number : number + " " + unit;
}

float Parameter::parse(const juce::String& typed) const {
    const auto s = typed.trim().toLowerCase().replaceCharacter(',', '.');
    for (int i = 0; i < look.choices.size(); ++i) if (look.choices[i].toLowerCase() == s) return range.start + float(i);
    float v = s.retainCharacters("0123456789.-").getFloatValue();
    const juce::String unit(look.unit);
    if (unit == "Hz" && s.contains("k")) v *= 1000;
    if (unit == "s" && s.contains("ms")) v /= 1000;
    if (unit.isEmpty() && look.step < 1 && !isChoice()) v /= 100;
    return std::clamp(v, range.start, range.end);
}

juce::String noteName(float midi) {
    static const char* names[] = {"C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"};
    const int note = juce::roundToInt(midi), cents = juce::roundToInt(100 * (midi - float(note)));
    if (note < 0 || note > 135) return {};
    return names[note % 12] + juce::String(note / 12 - 1) + (cents ? (cents > 0 ? " +" : " ") + juce::String(cents) + " ct" : juce::String());
}

Instrument::Instrument(juce::String name, int g, int v, int padOutputs, Role r)
    : AudioProcessor([padOutputs, r] {
          auto buses = BusesProperties().withOutput("Output", juce::AudioChannelSet::stereo(), true);
          if (r.effect) buses.addBus(true, "Input", juce::AudioChannelSet::stereo(), true);
          if (r.key) buses.addBus(true, "Side Chain", juce::AudioChannelSet::stereo(), true);
          for (int i = 1; i <= padOutputs; ++i)
              buses.addBus(false, "Pad " + juce::String(i), juce::AudioChannelSet::stereo(), false);
          return buses;
      }()),
      title(std::move(name)), role(r), groups(g), variants(v),
      level(r.effect ? knob("level", "Output", -24, 12, 0, {.step = 0.1f, .unit = "dB", .help = "Loudness of the output.", .smooth = false})
                     : knob("level", "Level", 0, 1, 0.8f, {.help = "Loudness of the instrument.", .smooth = false})) {
    if (r.effect) mix = &knob("mix", "Mix", 0, 1, r.mix, {.help = "0 % is the untouched input, 100 % only the effect."});
}

juce::String Instrument::sourceName(int source) const {
    static const juce::StringArray played{"Off", "Curve 1", "Curve 2", "Velocity", "Key", "Wheel", "Pressure", "Random"};
    static const juce::StringArray followed{"Off", "Curve 1", "Curve 2", "Level", "Side Chain", "Wheel", "Pressure", "Random"};
    return (role.effect ? followed : played)[source];
}

const float& Instrument::knob(const juce::String& id, const juce::String& name, float low, float high, float initial, Look look) {
    if (!look.choices.isEmpty()) look.step = 1, look.smooth = false;
    auto* p = new Parameter(id, name, low, high, initial, std::move(look));
    addParameter(p);
    controls.push_back({.parameter = p, .value = initial, .code = Control::codeOf(id)});
    return controls.back().value;
}

void Instrument::addMotion() {
    static const float pi = std::numbers::pi_v<float>;
    for (int k = 0; k < Motion::curves; ++k) {
        auto& c = motion.curve[size_t(k)];
        const auto id = "curve" + juce::String(k + 1), name = "Curve " + juce::String(k + 1);
        c.length = &knob(id + "Length", name + " Length", 0, 8, k ? 3.f : 5.f, {.label = "Length", .help = "One pass of the curve in note values of the host tempo. Free uses Rate.",
                         .choices = {"Free", "1/16", "1/8", "1/4", "1/2", "1 bar", "2 bars", "4 bars", "8 bars"}, .automate = false, .motion = true});
        c.mode = &knob(id + "Mode", name + " Mode", 0, 2, 0, {.label = "Mode", .help = role.effect ? "Loop runs with the song. Restart begins again with every attack of the input. Once plays a single time per attack."
                                                                                         : "Loop runs with the song. Restart begins again with every note. Once plays a single time per note, like an envelope.",
                       .choices = {"Loop", "Restart", "Once"}, .automate = false, .motion = true});
        c.rate = &knob(id + "Rate", name + " Rate", 0.02f, 20, 1, {.skew = 0.35f, .label = "Rate", .unit = "Hz", .help = "Speed of the curve while Length is Free.", .motion = true});
        c.smooth = &knob(id + "Smooth", name + " Smooth", 0, 1, 1, {.label = "Smooth", .help = "0 % jumps from step to step, 100 % glides.", .motion = true});
        for (int i = 0; i < Motion::points; ++i) {
            const float x = float(i) / Motion::points;
            c.point[size_t(i)] = &knob(id + "Point" + juce::String(i + 1), name + " Point " + juce::String(i + 1), 0, 1, k ? 1 - x : 0.5f - 0.5f * std::cos(2 * pi * x),
                                       {.help = "Height of one point of the drawn curve.", .smooth = false, .automate = false, .motion = true});
        }
    }
    for (int n = 0; n < Motion::slots; ++n) {
        auto& s = motion.slot[size_t(n)];
        const auto id = "mod" + juce::String(n + 1), name = "Modulation " + juce::String(n + 1);
        s.source = &knob(id + "Source", name + " Source", 0, Motion::count - 1, 0, {.help = "What moves the dial.",
                         .choices = {"Off", "Curve 1", "Curve 2", sourceName(Motion::velocity), sourceName(Motion::key), "Wheel", "Pressure", "Random"}, .automate = false, .motion = true});
        s.target = &knob(id + "Target", name + " Target", 0, 65535, 0, {.step = 1, .help = "Code of the dial that is moved.", .smooth = false, .automate = false, .motion = true});
        s.amount = &knob(id + "Amount", name + " Amount", -1, 1, 0, {.help = "How far the dial is moved, as a part of its whole turn.", .motion = true});
    }
}

Parameter* Instrument::find(const juce::String& id) const {
    for (auto& c : controls) if (c.parameter->paramID == id) return c.parameter;
    return nullptr;
}

// ---------------------------------------------------------------------- audio thread
void Instrument::prepareToPlay(double sampleRate, int) {
    rate = float(sampleRate);
    smoothing = 1 - std::exp(-float(kTick) / (0.012f * rate));
    falling = std::exp(-1 / (0.25f * rate));
    stolen.fall = cut.fall = std::exp(-1 / (0.002f * rate));
    clock = 0;
    tick(true);  // reverbs take over their targets without a ramp when they are prepared
    prepare();
    if (role.effect) dry.assign(size_t(getLatencySamples()) + 1, {});
    {
        const juce::ScopedLock lock(edits);
        if (current.prepared) publish(current);  // rebuild rate-dependent data before playback
    }
    reset();
    tick(true);
    loudness = role.effect ? juce::Decibels::decibelsToGain(level) : level;
}

void Instrument::reset() {
    silence();
    stolen.rest = cut.rest = out = {};
    down.reset();
    pedalled.reset();
    pedal = false;
    bend = bendTarget = 1;
    wheel = wheelTarget = 0;
    fresh = true;
    serial = 0;
    random = {};
    motion.random = {};
    motion.now = motion.aim = {};
    for (auto& c : motion.curve) c.phase = 0;
    std::fill(dry.begin(), dry.end(), Stereo{});
    dryAt = 0;
    heard = {};
    soon = lately = 0;
    sinceAttack = 0;
}

Stereo Instrument::delayed(Stereo x) {
    dry[dryAt] = x;
    dryAt = dryAt + 1 < dry.size() ? dryAt + 1 : 0;
    return dry[dryAt];
}

// How loud the input and the side chain are, and where something begins: that moves dials and restarts curves.
void Instrument::follow(const float* left, const float* right, int offset, int frames) {
    float peaks[2]{};
    for (int i = 0; i < frames; ++i) {
        peaks[0] = std::max({peaks[0], std::abs(left[i]), std::abs(right[i])});
        if (key[0]) peaks[1] = std::max({peaks[1], std::abs(key[0][offset + i]), std::abs(key[1][offset + i])});
    }
    const float time = float(frames) / rate, fall = std::exp(-time / 0.12f);
    for (size_t i = 0; i < 2; ++i) {
        heard[i] = std::max(peaks[i], heard[i] * fall);
        motion.aim[i ? Motion::key : Motion::velocity] = std::clamp(1 + juce::Decibels::gainToDecibels(heard[i], -100.f) / 60, 0.f, 1.f);
    }
    soon = std::max(peaks[0], soon * std::exp(-time / 0.02f));
    lately += (soon - lately) * (1 - std::exp(-time / 0.06f));
    sinceAttack = std::min(sinceAttack + frames, 1 << 20);
    if (soon > 0.003f && soon > 1.8f * lately && float(sinceAttack) > 0.08f * rate) {
        sinceAttack = 0;
        motion.aim[Motion::chance] = motion.random.bipolar();
        for (auto& c : motion.curve) if (c.mode && int(*c.mode) != Motion::loop) c.phase = 0;
    }
}

void Instrument::processBlockBypassed(juce::AudioBuffer<float>& audio, juce::MidiBuffer& midi) {
    midi.clear();
    if (!role.effect || dry.empty() || audio.getNumChannels() < 2) { if (!role.effect) audio.clear(); return; }
    auto *left = audio.getWritePointer(0), *right = audio.getWritePointer(1);
    for (int i = 0; i < audio.getNumSamples(); ++i) {
        const auto x = delayed({left[i], right[i]});
        left[i] = x.left, right[i] = x.right;
    }
}

void Instrument::tick(bool snap) {
    for (auto& c : controls) {
        const float target = c.parameter->get();
        const float gap = target - c.base;
        if (snap || !c.parameter->look.smooth || std::abs(gap) < 1.e-4f * (c.parameter->range.end - c.parameter->range.start)) c.base = target;
        else c.base += smoothing * gap;
        c.value = c.base;
    }
    bend += smoothing * (bendTarget - bend);
    wheel += smoothing * (wheelTarget - wheel);
    if (std::abs(bendTarget - bend) < 1.e-5f) bend = bendTarget;
    move(snap);
    control();
}

void Instrument::move(bool snap) {
    auto& m = motion;
    if (!m.slot[0].source) return;
    bool used = false;
    for (auto& s : m.slot) used |= *s.source > 0 && *s.amount != 0;
    m.aim[Motion::wheel] = wheelTarget;
    for (int k = 0; k < Motion::curves; ++k) {
        auto& c = m.curve[size_t(k)];
        const int length = int(*c.length), mode = int(*c.mode);
        static constexpr double beats[] = {0, 0.25, 0.5, 1, 2};
        const double turn = length < 5 ? beats[length] : transport.bar * double(1 << (length - 5));
        if (length && mode == Motion::loop && transport.playing) {
            const double x = transport.ppq / turn;
            c.phase = x - std::floor(x);
        } else if (!snap) {
            c.phase += kTick / double(rate) * (length ? (transport.bpm > 0 ? transport.bpm : 120.) / (60 * turn) : double(*c.rate));
            c.phase = mode == Motion::once ? std::min(1., c.phase) : c.phase - std::floor(c.phase);
        }
        c.shown.store(float(c.phase), std::memory_order_relaxed);
        if (!used) continue;
        std::array<float, Motion::points> p;
        for (size_t i = 0; i < p.size(); ++i) p[i] = *c.point[i];
        m.aim[size_t(Motion::curve1 + k)] = Motion::Curve::at(c.phase, *c.smooth, mode != Motion::once, p);
    }
    const float lag = snap ? 1.f : 1 - std::exp(-float(kTick) / (0.003f * rate));  // corners must not click
    for (size_t i = 0; i < m.now.size(); ++i) m.now[i] += lag * (m.aim[i] - m.now[i]);
    for (auto& s : m.slot) {
        if (const int code = int(*s.target); code != s.code) {
            s.code = code;
            s.control = nullptr;
            for (auto& c : controls) if (c.code == code && c.movable()) s.control = &c;
        }
        const float moved = s.control ? *s.amount * m.now[size_t(*s.source)] : 0;
        s.shown.store(moved, std::memory_order_relaxed);
        if (moved != 0) s.control->offset += moved;
    }
    for (auto& s : m.slot) if (s.control && s.control->offset != 0) {
        auto& c = *s.control;
        const auto& range = c.parameter->range;
        c.value = range.convertFrom0to1(std::clamp(range.convertTo0to1(std::clamp(c.base, range.start, range.end)) + c.offset, 0.f, 1.f));
        c.offset = 0;
    }
}

void Instrument::on(int key, float velocity) {
    motion.aim[Motion::velocity] = velocity;
    motion.aim[Motion::key] = std::clamp(float(key - 60) / 36, -1.f, 1.f);
    motion.aim[Motion::chance] = motion.random.bipolar();
    for (auto& c : motion.curve) if (c.mode && int(*c.mode) != Motion::loop) c.phase = 0;
    if (fresh && active() == 0) tick(true);  // nothing sounds: start with the exact settings
    fresh = false;
    down.set(size_t(key));
    pedalled.reset(size_t(key));
    note(key, velocity);
}

void Instrument::off(int key) {
    if (!down.test(size_t(key))) return;
    down.reset(size_t(key));
    if (pedal) pedalled.set(size_t(key));
    else note(key, 0);
}

void Instrument::allOff() {
    for (int key = 0; key < 128; ++key) if (down.test(size_t(key)) || pedalled.test(size_t(key))) note(key, 0);
    down.reset();
    pedalled.reset();
}

void Instrument::readTransport() {
    transport.bpm = 0;
    transport.playing = false;
    transport.bar = 4;
    if (auto* head = getPlayHead())
        if (const auto position = head->getPosition()) {
            transport.bpm = position->getBpm().orFallback(0);
            if (!(transport.bpm >= 10 && transport.bpm <= 1000)) transport.bpm = 0;
            if (const auto meter = position->getTimeSignature(); meter && meter->numerator > 0 && meter->denominator > 0)
                transport.bar = 4.0 * meter->numerator / meter->denominator;
            const auto ppq = position->getPpqPosition();
            transport.playing = position->getIsPlaying() && ppq.hasValue() && transport.bpm > 0 && std::isfinite(*ppq);
            transport.ppq = transport.playing ? *ppq : 0;
        }
}

void Instrument::processBlock(juce::AudioBuffer<float>& audio, juce::MidiBuffer& midi) {
    juce::ScopedNoDenormals noDenormals;
    if (!role.effect) audio.clear();
    if (audio.getNumChannels() < 2 || (role.effect && dry.empty())) return;
    if (role.effect)  // a broken value from another plug-in would stay in the filters for ever
        for (int c = 0; c < audio.getNumChannels(); ++c)
            for (auto *x = audio.getWritePointer(c), *end = x + audio.getNumSamples(); x < end; ++x) if (!std::isfinite(*x)) *x = 0;
    key[0] = key[1] = nullptr;
    if (role.key && getBusCount(true) > 1)
        if (const int n = getChannelCountOfBus(true, 1); n > 0 && getChannelIndexInProcessBlockBuffer(true, 1, n - 1) < audio.getNumChannels()) {
            key[0] = audio.getReadPointer(getChannelIndexInProcessBlockBuffer(true, 1, 0));
            key[1] = audio.getReadPointer(getChannelIndexInProcessBlockBuffer(true, 1, n - 1));
            // Some hosts hand over the track itself while no other one is chosen. That is no side chain.
            if (std::equal(key[0], key[0] + audio.getNumSamples(), audio.getReadPointer(0)) && std::equal(key[1], key[1] + audio.getNumSamples(), audio.getReadPointer(1))) key[0] = key[1] = nullptr;
        }
    if (pending.load() & dirty) {
        const auto last = out;
        reset();
        cut.add(last);
        reading = pending.exchange(reading) & ~dirty;
    }
    readTransport();
    if (role.effect && fresh) {  // the project's settings arrive after the start: begin with them instead of gliding there
        fresh = false;
        tick(true);
        loudness = juce::Decibels::decibelsToGain(level);
    }
    beginBlock(audio);
    if (touched.exchange(false))
        for (int key = 0; key < 128; ++key) {
            const float velocity = touch[size_t(key)].exchange(0);
            if (velocity > 0) on(key, velocity);
            else if (velocity < 0) off(key);
        }
    auto* left = audio.getWritePointer(0);
    auto* right = audio.getWritePointer(1);
    int offset = 0;
    const float slew = 1 / (0.005f * rate);
    float peak = meter.load(std::memory_order_relaxed);
    const auto until = [&](int end) {
        while (offset < end) {
            if (clock % kTick == 0) tick(false);
            const int n = std::min(end - offset, kTick - int(clock % kTick));
            blockOffset = offset;
            std::array<Stereo, kTick> before;
            if (role.effect) {
                follow(left + offset, right + offset, offset, n);
                for (int i = 0; i < n; ++i) before[size_t(i)] = delayed({left[offset + i], right[offset + i]});
            }
            render(left + offset, right + offset, n);
            const float target = role.effect ? juce::Decibels::decibelsToGain(level) : level;
            if (role.effect) {
                const float wet = *mix;
                const bool difference = onlyDifference && *onlyDifference > 0.5f;
                for (int i = 0; i < n; ++i) {
                    loudness += std::clamp(target - loudness, -4 * slew, 4 * slew);
                    const auto input = before[size_t(i)], rest = cut.next();
                    const auto one = [&](float x, float y) { return (difference ? x - y : x + wet * (y - x)) * loudness; };
                    out = {one(input.left, left[offset + i]) + rest.left, one(input.right, right[offset + i]) + rest.right};
                    left[offset + i] = out.left, right[offset + i] = out.right;
                    peak = std::max({peak * falling, std::abs(out.left), std::abs(out.right)});
                }
            } else
            for (int i = offset; i < offset + n; ++i) {
                loudness += std::clamp(target - loudness, -slew, slew);
                const auto rest = cut.next();
                const auto limit = [](float x) {  // transparent up to 0.8, then bends towards 1
                    const float a = std::abs(x);
                    return a <= 0.8f ? x : std::copysign(0.8f + 0.2f * (a - 0.8f) / (a - 0.6f), x);
                };
                out = {limit(left[i] * loudness + rest.left), limit(right[i] * loudness + rest.right)};
                left[i] = out.left;
                right[i] = out.right;
                for (int c = 2; c < audio.getNumChannels(); ++c) {
                    auto& x = audio.getWritePointer(c)[i];
                    x = limit(x * loudness);
                }
                peak = std::max({peak * falling, std::abs(out.left), std::abs(out.right)});
            }
            offset += n;
            clock += unsigned(n);
            transport.ppq += n * transport.bpm / (60 * double(rate));
        }
    };
    for (const auto event : midi) {
        const bool pressed = event.numBytes == 2 && (event.data[0] & 0xf0) == 0xd0;
        if ((event.numBytes != 3 && !pressed) || event.samplePosition >= audio.getNumSamples()) continue;
        until(std::max(offset, event.samplePosition));
        const int a = event.data[1] & 127, b = pressed ? 0 : event.data[2] & 127;
        switch (event.data[0] & 0xf0) {
            case 0x90: if (b) on(a, float(b) / 127); else off(a); break;
            case 0x80: off(a); break;
            case 0xb0:
                if (a == 1) wheelTarget = float(b) / 127;
                if (a == 64 || a == 121) {
                    pedal = a == 64 && b >= 64;
                    if (!pedal) for (int key = 0; key < 128; ++key) if (pedalled.test(size_t(key))) note(key, 0);
                    if (!pedal) pedalled.reset();
                }
                if (a == 121) wheelTarget = 0, bendTarget = 1, motion.aim[Motion::pressure] = 0;
                if (a == 123) allOff();
                if (a == 120) { const auto last = out; reset(); cut.add(last); }
                break;
            case 0xd0: motion.aim[Motion::pressure] = float(a) / 127; break;
            case 0xe0: bendTarget = ratio(float(a + 128 * b - 8192) / 4096); break;
        }
    }
    until(audio.getNumSamples());
    midi.clear();
    if (active() == 0 && peak < 1.e-4f) fresh = true;
    meter.store(peak, std::memory_order_relaxed);
    sounding.store(active(), std::memory_order_relaxed);
    for (size_t word = 0; word < 2; ++word) {
        uint64_t bits = 0;
        for (size_t i = 0; i < 64; ++i) bits |= uint64_t(down.test(64 * word + i) || pedalled.test(64 * word + i)) << i;
        lit[word].store(bits, std::memory_order_relaxed);
    }
}

// ---------------------------------------------------------------------- recordings
// Embed PCM, never paths. Reserve room for the VST3 wrapper and the project's base64 encoding.
constexpr int maxBytes = 12 * 1024 * 1024;

int Bank::bytes() const {
    int total = 0;
    for (auto& s : slots) if (s) total += s->bytes();
    return total;
}

bool Bank::same(const Bank& other) const {
    for (size_t i = 0; i < slots.size(); ++i) {
        const auto &a = slots[i], &b = other.slots[i];
        if (a == b) continue;
        if (!a || !b || a->rate != b->rate || a->size() != b->size() || a->name != b->name
            || a->data.getNumChannels() != b->data.getNumChannels()) return false;
        for (int c = 0; c < a->data.getNumChannels(); ++c)
            if (!std::equal(a->data.getReadPointer(c), a->data.getReadPointer(c) + a->size(), b->data.getReadPointer(c))) return false;
    }
    return true;
}

void Instrument::publish(const Bank& bank) {
    current = bank;
    current.prepared = prepareBank(current);
    banks[size_t(writing)] = current;
    writing = pending.exchange(writing | dirty) & ~dirty;
    ++bankRevision;
}

SamplePtr Instrument::load(const juce::File& file, juce::String& problem) {
    juce::AudioFormatManager formats;
    formats.registerBasicFormats();
    std::unique_ptr<juce::AudioFormatReader> reader(formats.createReaderFor(file));
    if (!reader || reader->numChannels < 1 || reader->numChannels > 2
        || !(reader->sampleRate >= 8000 && reader->sampleRate <= 192000)
        || reader->lengthInSamples < 2 || reader->lengthInSamples > reader->sampleRate * 30) {
        problem = "Use mono or stereo WAV, AIFF or FLAC up to 30 seconds.";
        return {};
    }
    auto s = std::make_shared<Sample>();
    s->name = file.getFileName().substring(0, 100);
    s->rate = int(reader->sampleRate);
    s->data.setSize(int(reader->numChannels), int(reader->lengthInSamples));
    if (!reader->read(&s->data, 0, s->size(), 0, true, true)) {
        problem = "Could not read " + s->name;
        return {};
    }
    for (int c = 0; c < s->data.getNumChannels(); ++c) {
        auto* p = s->data.getWritePointer(c);
        for (int i = 0; i < s->size(); ++i)
            p[i] = std::isfinite(p[i]) ? std::round(std::clamp(p[i], -1.f, 32767.f / 32768) * 32768) / 32768 : 0;
    }
    return s;
}

juce::String Instrument::replace(int group, const juce::Array<juce::File>& files) {
    if (group < 0 || group >= groups) return "Invalid sample slot.";
    if (files.size() > capacity(group)) return "Choose at most " + juce::String(capacity(group)) + " files.";
    const juce::ScopedLock lock(edits);
    Bank bank = current;
    int slot = group * variants;
    for (int i = 0; i < variants; ++i) bank.slots[size_t(slot + i)].reset();
    for (auto& file : files) {
        juce::String problem;
        auto s = load(file, problem);
        if (!s) return problem;
        if (bank.bytes() + s->bytes() > maxBytes) return "Sample bank exceeds 12 MiB of 16-bit audio.";
        bank.slots[size_t(slot++)] = std::move(s);
    }
    publish(bank);
    updateHostDisplay(ChangeDetails().withNonParameterStateChanged(true));
    return {};
}

// Cut a loop at its onsets and put one piece on each pad. Without clear onsets the pieces have equal lengths.
juce::String Instrument::slice(const juce::File& file) {
    juce::String problem;
    const auto loop = load(file, problem);
    if (!loop) return problem;
    const int size = loop->size(), hop = std::max(1, loop->rate / 200), hops = size / hop;
    if (hops < 2 * groups) return "The loop is too short to slice.";
    std::vector<float> energy(size_t(hops), 0.f), rise(size_t(hops), 0.f);
    for (int c = 0; c < loop->data.getNumChannels(); ++c) {
        const auto* p = loop->data.getReadPointer(c);
        float before = 0;
        for (int i = 0; i < hops * hop; ++i) {
            const float edge = p[i] - 0.9f * before;
            before = p[i];
            energy[size_t(i / hop)] += edge * edge;
        }
    }
    const float loudest = *std::max_element(energy.begin(), energy.end());
    if (loudest <= 0) return "The loop is silent.";
    for (int i = 1; i < hops; ++i) {
        const float floor = loudest * 1.e-4f, now = energy[size_t(i)], past = std::max(energy[size_t(i - 1)], i > 1 ? energy[size_t(i - 2)] : 0.f);
        rise[size_t(i)] = std::max(0.f, std::log((now + floor) / (past + floor)));
    }
    std::vector<int> order(static_cast<size_t>(hops)), marks{0};
    for (int i = 0; i < hops; ++i) order[size_t(i)] = i;
    std::stable_sort(order.begin(), order.end(), [&](int a, int b) { return rise[size_t(a)] > rise[size_t(b)]; });
    for (const int i : order) {
        if (int(marks.size()) == groups || rise[size_t(i)] < 1.1f) break;
        if (std::all_of(marks.begin(), marks.end(), [&](int m) { return std::abs(m - i) >= 12; })) marks.push_back(i);
    }
    const bool even = marks.size() < 4;
    if (even) {
        marks.clear();
        for (int i = 0; i < groups; ++i) marks.push_back(int(int64_t(hops) * i / groups));
    }
    std::sort(marks.begin(), marks.end());
    const juce::ScopedLock lock(edits);
    Bank bank;
    for (size_t k = 0; k < marks.size(); ++k) {
        const int first = std::max(0, marks[k] * hop - (even || k == 0 ? 0 : hop / 2));
        const int last = k + 1 < marks.size() ? marks[k + 1] * hop - (even ? 0 : hop / 2) : size;
        auto part = std::make_shared<Sample>();
        part->name = juce::String(int(k) + 1) + " " + loop->name.substring(0, 90);
        part->rate = loop->rate;
        part->data.setSize(loop->data.getNumChannels(), last - first);
        const int fade = std::min(part->size() / 4, loop->rate / 500);
        for (int c = 0; c < part->data.getNumChannels(); ++c) part->data.copyFrom(c, 0, loop->data, c, first, last - first);
        part->data.applyGainRamp(part->size() - fade, fade, 1, 0);
        for (int c = 0; c < part->data.getNumChannels(); ++c) {  // the same 16-bit grid as a loaded file
            auto* p = part->data.getWritePointer(c);
            for (int i = 0; i < part->size(); ++i) p[i] = std::round(p[i] * 32768) / 32768;
        }
        bank.slots[k * size_t(variants)] = std::move(part);
    }
    if (bank.bytes() > maxBytes) return "Sample bank exceeds 12 MiB of 16-bit audio.";
    publish(bank);
    updateHostDisplay(ChangeDetails().withNonParameterStateChanged(true));
    return juce::String(int(marks.size())) + (even ? " equal slices" : " slices at the onsets") + " on pads 1-" + juce::String(int(marks.size()));
}

// ---------------------------------------------------------------------- kits
namespace {
enum Role { kick, rim, snare, clap, tom, closed, open, perc, crash, ride, roles, unusable = -1 };
constexpr Role kRoles[16] = {kick, rim, snare, clap, snare, tom, closed, tom, closed, tom, open, perc, tom, crash, perc, ride};

// The name tells most of it. Otherwise length and spectrum decide.
Role roleOf(const juce::File& file) {
    const auto name = file.getFileNameWithoutExtension().toLowerCase();
    if (name.contains("loop") || name.contains("bpm")) return unusable;
    const std::pair<const char*, Role> words[] = {
        {"kick", kick}, {"bassdrum", kick}, {"bass drum", kick}, {"rim", rim}, {"sidestick", rim}, {"snare", snare}, {"clap", clap}, {"snap", clap},
        {"openhat", open}, {"open hat", open}, {"open_hat", open}, {"hat open", open}, {"hihat open", open}, {"ohh", open}, {"hat_open", open}, {"hihat_open", open},
        {"hat", closed}, {"chh", closed}, {"hh", closed}, {"tom", tom}, {"crash", crash}, {"cymbal", crash}, {"splash", crash}, {"china", crash}, {"ride", ride},
        {"perc", perc}, {"conga", perc}, {"bongo", perc}, {"cowbell", perc}, {"shaker", perc}, {"tamb", perc}, {"clave", perc}, {"wood", perc}, {"block", perc}};
    for (const auto& [word, role] : words) if (name.contains(word)) return role;
    const auto first = name.retainCharacters("abcdefghijklmnopqrstuvwxyz").substring(0, 2);
    if (first == "bd") return kick;
    if (first == "sd") return snare;
    if (first == "oh") return open;

    juce::AudioFormatManager formats;
    formats.registerBasicFormats();
    std::unique_ptr<juce::AudioFormatReader> reader(formats.createReaderFor(file));
    if (!reader || reader->sampleRate < 8000 || reader->numChannels < 1) return unusable;
    const auto hz = float(reader->sampleRate);
    const int size = int(std::min<juce::int64>(reader->lengthInSamples, juce::int64(1.5f * hz)));
    if (size < 64) return unusable;
    juce::AudioBuffer<float> sound(1, size);
    if (!reader->read(&sound, 0, size, 0, true, false)) return unusable;
    const auto* x = sound.getReadPointer(0);
    const float peak = sound.getMagnitude(0, size), slow = 1 - std::exp(-tau * 150 / hz), fast = 1 - std::exp(-tau * std::min(0.4f, 5000 / hz));
    if (peak < 1.e-4f) return unusable;
    float low = 0, lower = 0, high = 0;
    double all = 0, deep = 0, bright = 0;
    int last = 0, crossings = 0;
    for (int i = 0; i < size; ++i) {
        low += slow * (x[i] - low);
        lower += slow * (low - lower);
        high += fast * (x[i] - high);
        all += x[i] * x[i];
        deep += lower * lower;
        bright += (x[i] - high) * (x[i] - high);
        if (std::abs(x[i]) > 0.03f * peak) last = i;
        if (i && (x[i] > 0) != (x[i - 1] > 0)) ++crossings;
    }
    const float seconds = float(last) / hz, bass = float(deep / all), air = float(bright / all), rate = float(crossings) * hz / float(2 * size);
    if (bass > 0.3f) return seconds < 1.2f ? kick : unusable;
    if (air > 0.35f) return seconds < 0.16f ? closed : seconds < 0.7f ? open : crash;
    if (seconds < 0.06f) return rim;
    if (rate < 500) return tom;
    return rate > 1800 ? snare : perc;
}
}

std::array<juce::File, 16> Instrument::choose(const juce::File& folder, uint32_t seed, const std::atomic<bool>& stop, int& found) {
    std::vector<juce::File> files;
    for (const auto& entry : juce::RangedDirectoryIterator(folder, true, "*.wav;*.aif;*.aiff;*.flac", juce::File::findFiles, juce::File::FollowSymlinks::no)) {
        if (stop || files.size() >= 20000) break;
        if (entry.getFileSize() < 4 * 1024 * 1024) files.push_back(entry.getFile());  // longer ones are loops
    }
    std::sort(files.begin(), files.end());  // the order of a disk is not the same everywhere
    Random random{seed | 1};
    for (size_t i = files.size(); i > 1; --i) std::swap(files[i - 1], files[std::min(i - 1, size_t(random.unit() * float(i)))]);
    std::array<std::vector<juce::File>, roles> byRole;
    std::array<int, roles> wanted{};
    for (auto role : kRoles) ++wanted[size_t(role)];
    found = 0;
    for (size_t i = 0; i < files.size() && i < 1500 && !stop; ++i) {
        bool complete = true;
        for (size_t r = 0; r < roles; ++r) complete &= int(byRole[r].size()) >= wanted[r];
        if (complete) break;
        ++found;
        if (const auto role = roleOf(files[i]); role != unusable) byRole[size_t(role)].push_back(files[i]);
    }
    std::array<juce::File, 16> kit;
    for (size_t pad = 0; pad < 16; ++pad) {
        auto& list = byRole[size_t(kRoles[pad])];
        if (list.empty()) continue;
        kit[pad] = list.back();
        list.pop_back();
    }
    return kit;
}

juce::String Instrument::fill(const std::array<juce::File, 16>& kit) {
    Bank bank;
    int count = 0;
    for (size_t pad = 0; pad < kit.size() && int(pad) < groups; ++pad) {
        if (kit[pad] == juce::File{}) continue;
        juce::String problem;
        auto s = load(kit[pad], problem);
        if (!s || bank.bytes() + s->bytes() > maxBytes) continue;
        bank.slots[pad * size_t(variants)] = std::move(s);
        ++count;
    }
    if (!count) return "No drum sounds found in this folder.";
    const juce::ScopedLock lock(edits);
    publish(bank);
    updateHostDisplay(ChangeDetails().withNonParameterStateChanged(true));
    return "New kit with " + juce::String(count) + " recordings. Open the button again for another one.";
}

SamplePtr Instrument::shown(int group) {
    if (groups) {
        const juce::ScopedLock lock(edits);
        if (const auto& s = current.slots[size_t(group * variants)]) return s;
    }
    return builtin(group);
}

juce::String Instrument::describe(int group) {
    const juce::ScopedLock lock(edits);
    const auto base = size_t(group * variants);
    if (!groups || !current.slots[base]) {
        const auto s = builtin(group);
        return s ? s->name : "Built-in";
    }
    int count = 1;
    while (count < variants && current.slots[base + size_t(count)]) ++count;
    return current.slots[base]->name + (count > 1 ? "  +" + juce::String(count - 1) : "");
}

// ---------------------------------------------------------------------- presets and state
void Instrument::apply(const Preset& wanted) {
    for (auto& c : controls) {
        double value = c.parameter->initial;
        for (const auto& [id, v] : wanted.values) if (id == c.parameter->paramID) value = v;
        if (float(value) == c.parameter->get()) continue;
        c.parameter->beginChangeGesture();
        c.parameter->setValueNotifyingHost(c.parameter->convertTo0to1(float(value)));
        c.parameter->endChangeGesture();
    }
    setWords(juce::String::fromUTF8(wanted.words));
    namePreset(juce::String(wanted.name).fromLastOccurrenceOf("/", false, false));
}

juce::String Instrument::presetName() { const juce::ScopedLock lock(edits); return preset; }
void Instrument::namePreset(const juce::String& name) {
    { const juce::ScopedLock lock(edits); preset = name.substring(0, 80); }
    updateHostDisplay(ChangeDetails().withNonParameterStateChanged(true));
}

void Instrument::getStateInformation(juce::MemoryBlock& block) {
    const juce::ScopedLock lock(edits);
    juce::MemoryOutputStream stream(block, false);
    stream.writeString("Tapemouth/1/" + title);
    stream.writeInt(int(controls.size()));
    for (const auto& c : controls) {
        stream.writeString(c.parameter->paramID);
        stream.writeFloat(c.parameter->get());
    }
    for (int i = 0; i < groups * variants; ++i) {
        if (const auto& s = current.slots[size_t(i)]) {
            stream.writeInt(i);
            stream.writeString(s->name);
            stream.writeInt(s->rate);
            stream.writeInt(s->data.getNumChannels());
            stream.writeInt(s->size());
            for (int c = 0; c < s->data.getNumChannels(); ++c) {
                const auto* samples = s->data.getReadPointer(c);
                for (int f = 0; f < s->size(); ++f) stream.writeShort(short(samples[f] * 32768));
            }
        }
    }
    stream.writeInt(-1);
    stream.writeString(preset);  // readers before the preset menu stop at -1
    if (const auto more = words(); more.isNotEmpty()) stream.writeString(more);
}

void Instrument::setStateInformation(const void* data, int bytes) {
    if (bytes <= 0 || bytes > maxBytes + 100000) return;
    juce::MemoryInputStream in(data, size_t(bytes), false);
    if (in.readString() != "Tapemouth/1/" + title) return;
    const int count = in.readInt();
    if (count < 0 || count > 512) return;
    std::vector<std::pair<Parameter*, float>> values;
    for (auto& c : controls) values.emplace_back(c.parameter, std::isnan(c.parameter->look.legacy) ? c.parameter->initial : c.parameter->look.legacy);
    for (int i = 0; i < count; ++i) {
        const auto id = in.readString();
        const float value = in.readFloat();
        if (!std::isfinite(value)) return;
        for (auto& [p, v] : values) if (id == p->paramID) v = value;
    }
    Bank bank;
    for (;;) {
        if (in.getNumBytesRemaining() < 4) return;
        const int index = in.readInt();
        if (index == -1) break;
        if (index < 0 || index >= groups * variants || index % variants >= capacity(index / variants)
            || bank.slots[size_t(index)]) return;
        auto s = std::make_shared<Sample>();
        s->name = in.readString().substring(0, 100);
        s->rate = in.readInt();
        const int channels = in.readInt(), frames = in.readInt();
        if (s->rate < 8000 || s->rate > 192000 || channels < 1 || channels > 2
            || frames < 2 || frames > 30 * s->rate || in.getNumBytesRemaining() < int64_t(frames) * channels * 2
            || bank.bytes() + frames * channels * 2 > maxBytes) return;
        s->data.setSize(channels, frames);
        for (int c = 0; c < channels; ++c) {
            auto* samples = s->data.getWritePointer(c);
            for (int f = 0; f < frames; ++f) samples[f] = float(in.readShort()) / 32768;
        }
        bank.slots[size_t(index)] = std::move(s);
    }
    const juce::ScopedLock lock(edits);
    preset = in.getNumBytesRemaining() > 0 ? in.readString().substring(0, 80) : juce::String();
    auto told = in.getNumBytesRemaining() > 0 ? in.readString() : juce::String();
    if (count == 0)  // nothing but a name: the sound of that name that comes with the plug-in
        for (const auto& known : presets()) if (juce::String(known.name).fromLastOccurrenceOf("/", false, false) == preset) {
            for (auto& [p, v] : values) v = p->initial;  // not what an old project would mean
            for (const auto& [id, wanted] : known.values) for (auto& [p, v] : values) if (id == p->paramID) v = float(wanted);
            told = juce::String::fromUTF8(known.words);
        }
    setWords(told);
    for (auto [p, value] : values) p->AudioParameterFloat::operator=(std::clamp(value, p->range.start, p->range.end));
    if (!bank.same(current)) publish(bank);  // notes ring on when only settings change
}

} // namespace tapemouth

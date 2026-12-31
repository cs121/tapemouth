#include "instrument.h"

namespace tapemouth {

// ---------------------------------------------------------------------- parameters
Parameter::Parameter(const juce::String& id, const juce::String& name, float low, float high, float start, Look l)
    : AudioParameterFloat({id, 1}, name, {low, high, l.step, l.skew}, start), look(std::move(l)),
      label(look.label ? juce::String(look.label) : name), initial(start) {}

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

Instrument::Instrument(juce::String name, int g, int v, int padOutputs)
    : AudioProcessor([padOutputs] {
          auto buses = BusesProperties().withOutput("Output", juce::AudioChannelSet::stereo(), true);
          for (int i = 1; i <= padOutputs; ++i)
              buses.addBus(false, "Pad " + juce::String(i), juce::AudioChannelSet::stereo(), false);
          return buses;
      }()),
      title(std::move(name)), groups(g), variants(v),
      level(knob("level", "Level", 0, 1, 0.8f, {.help = "Loudness of the instrument.", .smooth = false})) {}

const float& Instrument::knob(const juce::String& id, const juce::String& name, float low, float high, float initial, Look look) {
    if (!look.choices.isEmpty()) look.step = 1, look.smooth = false;
    auto* p = new Parameter(id, name, low, high, initial, std::move(look));
    addParameter(p);
    controls.push_back({p, initial});
    return controls.back().value;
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
    {
        const juce::ScopedLock lock(edits);
        if (current.prepared) publish(current);  // rebuild rate-dependent data before playback
    }
    reset();
    tick(true);
    loudness = level;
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
}

void Instrument::tick(bool snap) {
    for (auto& c : controls) {
        const float target = c.parameter->get();
        const float gap = target - c.value;
        if (snap || !c.parameter->look.smooth || std::abs(gap) < 1.e-4f * (c.parameter->range.end - c.parameter->range.start)) c.value = target;
        else c.value += smoothing * gap;
    }
    bend += smoothing * (bendTarget - bend);
    wheel += smoothing * (wheelTarget - wheel);
    if (std::abs(bendTarget - bend) < 1.e-5f) bend = bendTarget;
    control();
}

void Instrument::on(int key, float velocity) {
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
    audio.clear();
    if (audio.getNumChannels() < 2) return;
    if (pending.load() & dirty) {
        const auto last = out;
        reset();
        cut.add(last);
        reading = pending.exchange(reading) & ~dirty;
    }
    readTransport();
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
            render(left + offset, right + offset, n);
            const float target = level;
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
        if (event.numBytes != 3 || event.samplePosition >= audio.getNumSamples()) continue;
        until(std::max(offset, event.samplePosition));
        const int a = event.data[1] & 127, b = event.data[2] & 127;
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
                if (a == 121) wheelTarget = 0, bendTarget = 1;
                if (a == 123) allOff();
                if (a == 120) { const auto last = out; reset(); cut.add(last); }
                break;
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

SamplePtr Instrument::load(const juce::File& file, juce::String& problem) const {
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
    for (auto [p, value] : values) p->AudioParameterFloat::operator=(std::clamp(value, p->range.start, p->range.end));
    if (!bank.same(current)) publish(bank);  // notes ring on when only settings change
}

} // namespace tapemouth

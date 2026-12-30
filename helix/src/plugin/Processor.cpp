#include "Processor.h"
#include "Text.h"
#include <bit>

namespace helix {
static_assert(std::atomic<uint32_t>::is_always_lock_free && std::atomic<float>::is_always_lock_free
              && std::atomic<int>::is_always_lock_free);

Processor::Processor() : AudioProcessor(BusesProperties().withOutput("Output", juce::AudioChannelSet::stereo(), true)),
                         metadata(generate(2, 7103)) {
    for (size_t i = 0; i < total; ++i) {
        auto& p = params[i];
        auto name = juce::String(i < count ? families[familyOf(i)].name : "Macro") + " / " + p.name;
        controls[i] = new juce::AudioParameterFloat({p.id, 1}, name,
            juce::NormalisableRange<float>(0.f, 1.f), metadata.values[i], juce::AudioParameterFloatAttributes()
                .withStringFromValueFunction([i](float v, int) { return display(i, v); })
                .withValueFromStringFunction([i](const juce::String& s) { return parse(i, s); }));
        addParameter(controls[i]);
    }
    addParameter(sync = new juce::AudioParameterBool({"tempoSync", 1}, "Tempo Sync", true));
}

bool Processor::isBusesLayoutSupported(const BusesLayout& layout) const {
    return layout.getMainOutputChannelSet() == juce::AudioChannelSet::stereo()
           && layout.getMainInputChannelSet().isDisabled();
}

Values Processor::readValues() const noexcept {
    Values v;
    for (size_t i = 0; i < total; ++i) v[i] = unit(controls[i]->get(), params[i].initial);
    return v;
}

Genome Processor::snapshot() const {
    std::lock_guard lock(stateMutex);
    auto g = metadata;
    g.values = readValues();
    return g;
}

void Processor::apply(const Genome& g, bool notify) {
    std::lock_guard lock(stateMutex);
    revision.fetch_add(1);
    metadata = g;
    for (size_t i = 0; i < total; ++i) {
        auto& control = *controls[i];
        float v = unit(g.values[i], params[i].initial);
        if (v == control.get()) continue;
        if (notify) control.beginChangeGesture();
        control.setValueNotifyingHost(v);
        if (notify) control.endChangeGesture();
    }
    revision.fetch_add(1);
}

Session Processor::session() const {
    std::lock_guard lock(stateMutex);
    auto s = kept;
    s.sync = sync->get();
    return s;
}
void Processor::change(const std::function<void(Session&)>& edit) {
    {
        std::lock_guard lock(stateMutex);
        edit(kept);
    }
    updateHostDisplay(ChangeDetails().withNonParameterStateChanged(true));
}

void Processor::getStateInformation(juce::MemoryBlock& block) {
    auto xml = encode(snapshot(), session());
    block.replaceAll(xml.toRawUTF8(), xml.getNumBytesAsUTF8());
}
void Processor::setStateInformation(const void* data, int size) {
    auto g = decode(data, size);
    if (!g) return;
    apply(*g, false);
    auto next = decodeSession(data, size);
    *sync = next.sync;
    std::lock_guard lock(stateMutex);
    kept = std::move(next);
}

void Processor::prepareToPlay(double sr, int) {
    previousKeys = 0;
    held.store(0);
    synth.prepare(sr, readValues());
    audition.prepare(sr);
}

void Processor::processBlock(juce::AudioBuffer<float>& buffer, juce::MidiBuffer& midi) {
    juce::ScopedNoDenormals noDenormals;
    buffer.clear();
    if (buffer.getNumChannels() < 2) { midi.clear(); return; }
    const unsigned start = revision.load();
    if ((start & 1u) == 0) {
        auto next = readValues();
        if (start == revision.load()) synth.set(next);
    }
    float bpm = 0;
    if (sync->get())
        if (auto* head = getPlayHead())
            if (auto position = head->getPosition()) bpm = static_cast<float>(position->getBpm().orFallback(0));
    if (!(bpm >= 20 && bpm <= 999)) bpm = 0;
    tempo.store(bpm, std::memory_order_relaxed);
    synth.tempo(bpm);
    audition.tempo(bpm);
    const auto now = keyboard.load(std::memory_order_relaxed);
    for (auto changed = now ^ previousKeys; changed; changed &= changed - 1) {
        int key = std::countr_zero(changed);
        synth.midi((now & (1u << key)) ? 0x9f : 0x8f, 48 + key, 100);
    }
    previousKeys = now;
    auto* l = buffer.getWritePointer(0);
    auto* r = buffer.getWritePointer(1);
    int at = 0;
    auto keys = held.load(std::memory_order_relaxed);
    for (auto event : midi) {
        // Read short messages in place. Copying a SysEx into a MidiMessage may allocate.
        if (event.numBytes < 2 || event.data[0] >= 0xf0) continue;
        const int stop = std::clamp(event.samplePosition, at, buffer.getNumSamples());
        synth.render(l + at, r + at, stop - at);
        at = stop;
        int status = event.data[0], note = event.data[1] & 127;
        int value = event.numBytes >= 3 ? event.data[2] & 127 : 0;
        synth.midi(status, note, value);
        int type = status >> 4;
        if ((type == 8 || type == 9) && note >= 48 && note < 80) {
            uint32_t bit = 1u << (note - 48);
            keys = type == 9 && value ? keys | bit : keys & ~bit;
        }
        if (type == 11 && (note == 120 || note == 123)) keys = 0;
    }
    synth.render(l + at, r + at, buffer.getNumSamples() - at);
    midi.clear();
    held.store(keys, std::memory_order_relaxed);
    float peak=synth.peak();
    if (isNonRealtime()) audition.reset();
    else peak=std::max(peak,audition.mixInto(l,r,buffer.getNumSamples()));
    meter.store(peak, std::memory_order_relaxed);
    voices.store(synth.activeVoices(), std::memory_order_relaxed);
}
}
juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new helix::Processor; }

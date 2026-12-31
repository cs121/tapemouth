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
        if (i < firstGenes || i >= count) addParameter(controls[i]);
    }
    addParameter(sync = new juce::AudioParameterBool({"tempoSync", 1}, "Tempo Sync", true));
    addParameter(morphOn=new juce::AudioParameterBool({"morphOn",1},"Morph Enabled",false));
    auto axis=[this](const char* id,const char* name) {
        auto* p=new juce::AudioParameterFloat({id,1},name,juce::NormalisableRange<float>(0,1),0.f);
        addParameter(p);
        return p;
    };
    morphX=axis("morphX","Morph X");
    morphY=axis("morphY","Morph Y");
    morphMotion=axis("morphMotion","Morph Motion");
    // Behind everything else, so that the order known to a host stays the same.
    for (size_t i = firstGenes; i < count; ++i) addParameter(controls[i]);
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
    writeGenome(g,notify);
    revision.fetch_add(1);
}

void Processor::writeGenome(const Genome& g,bool notify) {
    metadata = g;
    for (size_t i = 0; i < total; ++i) {
        auto& control = *controls[i];
        float v = unit(g.values[i], params[i].initial);
        if (v == control.get()) continue;
        if (notify) control.beginChangeGesture();
        control.setValueNotifyingHost(v);
        if (notify) control.endChangeGesture();
    }
}

Session Processor::session() const {
    std::lock_guard lock(stateMutex);
    auto s = kept;
    s.sync = sync->get();
    s.morph.enabled=morphOn->get();
    s.morph.x=unit(morphX->get(),0);
    s.morph.y=unit(morphY->get(),0);
    s.morph.motion=unit(morphMotion->get(),0);
    return s;
}

XY Processor::morphPosition() const noexcept {
    return orbit(morphX->get(),morphY->get(),morphMotion->get(),shownPhase.load());
}

Genome Processor::blended() const {
    std::lock_guard lock(stateMutex);
    auto a=snapshot();
    const auto& corners=kept.morph.corners;
    if (!morphOn->get() || !corners[0]) return a;
    MorphGrid map;
    map.assign(corners);
    auto pos=morphPosition();
    a.values=map.blend(a.values,pos);
    a.parentA=a.seed;
    a.parentB=corners[0]->seed;
    Random r{a.seed};
    for (const auto& g:corners) if (g) { r.state^=g->seed; r.next(); }
    r.state^=static_cast<uint32_t>(pos.x*65535) | (static_cast<uint32_t>(pos.y*65535)<<16);
    a.seed=r.next();
    return a;
}
void Processor::change(const std::function<void(Session&)>& edit) {
    {
        std::lock_guard lock(stateMutex);
        auto previous=kept.morph.corners;
        edit(kept);
        if (previous!=kept.morph.corners) mailbox.publish(kept.morph.corners);
    }
    updateHostDisplay(ChangeDetails().withNonParameterStateChanged(true));
}

void Processor::getStateInformation(juce::MemoryBlock& block) {
    std::lock_guard lock(stateMutex);
    auto xml = encode(snapshot(),session());
    block.replaceAll(xml.toRawUTF8(), xml.getNumBytesAsUTF8());
}
void Processor::setStateInformation(const void* data, int size) {
    auto g = decode(data, size);
    if (!g) return;
    auto next = decodeSession(data, size);
    std::lock_guard lock(stateMutex);
    revision.fetch_add(1);
    writeGenome(*g,false);
    *sync = next.sync;
    mailbox.publish(next.morph.corners);
    morphX->setValueNotifyingHost(next.morph.x);
    morphY->setValueNotifyingHost(next.morph.y);
    morphMotion->setValueNotifyingHost(next.morph.motion);
    *morphOn=next.morph.enabled;
    kept = std::move(next);
    revision.fetch_add(1);
}

void Processor::prepareToPlay(double sr, int) {
    previousKeys = 0;
    held.store(0);
    rateHz=std::isfinite(sr) ? std::clamp(sr,8000.,384000.) : 48000.;
    morphPhase=0;
    morphTick=0;
    shownPhase.store(0);
    live=readValues();
    mailbox.read(seenGrid,grid);
    auto start=morphOn->get() ? grid.blend(live,morphPosition()) : live;
    synth.prepare(sr,start);
    audition.prepare(sr);
}

void Processor::processBlock(juce::AudioBuffer<float>& buffer, juce::MidiBuffer& midi) {
    juce::ScopedNoDenormals noDenormals;
    buffer.clear();
    if (buffer.getNumChannels() < 2) { midi.clear(); return; }
    const unsigned start=revision.load();
    bool stable=(start&1u)==0;
    const auto x=unit(morphX->get(),0),y=unit(morphY->get(),0);
    const float depth=unit(morphMotion->get(),0);
    bool enabled=morphOn->get();
    if (stable) {
        auto next=readValues();
        mailbox.read(seenGrid,grid);
        stable=start==revision.load();
        if (stable) live=next;
    }
    enabled=enabled && (grid.mask&1u) && stable;
    float bpm = 0;
    if (sync->get() || (enabled && depth>0))
        if (auto* head = getPlayHead())
            if (auto position = head->getPosition()) {
                bpm = static_cast<float>(position->getBpm().orFallback(0));
                if (enabled && depth>0 && position->getIsPlaying())
                    if (auto ppq=position->getPpqPosition(); ppq && std::isfinite(*ppq))
                        morphPhase=*ppq/8-std::floor(*ppq/8);
            }
    if (!(bpm >= 20 && bpm <= 999)) bpm = 0;
    const double phaseStep=(bpm>0 ? bpm : 120.)/(480.*rateHz);
    if (!sync->get()) bpm=0;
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
    if (stable && (!enabled || depth==0)) {
        synth.set(enabled ? grid.blend(live,{x,y}) : live);
        morphTick=0;
    }
    auto renderTo=[&](int end) {
        while (at<end) {
            int n=end-at;
            if (enabled && depth>0) {
                if (morphTick==0) {
                    shownPhase.store(static_cast<float>(morphPhase),std::memory_order_relaxed);
                    synth.set(grid.blend(live,orbit(x,y,depth,morphPhase)));
                    morphTick=32;
                }
                n=std::min(n,morphTick);
                morphTick-=n;
                morphPhase+=n*phaseStep;
                morphPhase-=std::floor(morphPhase);
            }
            synth.render(l+at,r+at,n);
            at+=n;
        }
    };
    auto keys = held.load(std::memory_order_relaxed);
    for (auto event : midi) {
        // Read short messages in place. Copying a SysEx into a MidiMessage may allocate.
        if (event.numBytes < 2 || event.data[0] >= 0xf0) continue;
        const int stop = std::clamp(event.samplePosition, at, buffer.getNumSamples());
        renderTo(stop);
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
    renderTo(buffer.getNumSamples());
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

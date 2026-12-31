#pragma once
#include "audio/Synth.h"
#include "audio/Audition.h"
#include "presets/State.h"
#include "ui/Lab.h"
#include <juce_audio_processors/juce_audio_processors.h>
#include <mutex>

namespace helix {
class Processor final : public juce::AudioProcessor {
public:
    Processor();
    void prepareToPlay(double, int) override;
    void releaseResources() override {}
    void reset() override { synth.reset(); audition.reset(); morphPhase=0; morphTick=0; }
    void processBlock(juce::AudioBuffer<float>&, juce::MidiBuffer&) override;
    bool isBusesLayoutSupported(const BusesLayout&) const override;
    bool acceptsMidi() const override { return true; }
    bool producesMidi() const override { return false; }
    const juce::String getName() const override { return "HELIX"; }
    double getTailLengthSeconds() const override { return 45.; }
    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram(int) override {}
    const juce::String getProgramName(int) override { return "Current Genome"; }
    void changeProgramName(int, const juce::String&) override {}
    void getStateInformation(juce::MemoryBlock&) override;
    void setStateInformation(const void*, int) override;
    bool hasEditor() const override { return true; }
    juce::AudioProcessorEditor* createEditor() override;

    // Saved with the project besides the sound. Any thread.
    Session session() const;
    void change(const std::function<void(Session&)>&);

    // Message thread only. It outlives the window, not the project.
    std::vector<Genome> undo, redo;
    Lab lab;

    Genome snapshot() const;
    Genome blended() const;
    XY morphPosition() const noexcept;
    void apply(const Genome&, bool notify);
    juce::AudioParameterFloat& parameter(size_t i) const { return *controls[i]; }
    std::atomic<uint32_t> keyboard{0}, held{0};
    std::atomic<float> meter{0};
    std::atomic<int> voices{0};
    std::atomic<float> tempo{0};  // of the host, 0 while LFO and echo run free
    juce::AudioParameterBool* sync = nullptr;
    juce::AudioParameterBool* morphOn = nullptr;
    juce::AudioParameterFloat *morphX=nullptr, *morphY=nullptr, *morphMotion=nullptr;
    Audition audition;
private:
    Values readValues() const noexcept;
    void writeGenome(const Genome&,bool);
    MorphMailbox mailbox;
    MorphGrid grid;
    unsigned seenGrid=0;
    Values live{};
    double morphPhase=0, rateHz=48000;
    std::atomic<float> shownPhase{0};
    int morphTick=0;
    std::array<juce::AudioParameterFloat*, total> controls{};
    mutable std::recursive_mutex stateMutex;
    Genome metadata;
    Session kept;
    std::atomic<unsigned> revision{0};
    Synth synth;
    uint32_t previousKeys = 0;
};
}

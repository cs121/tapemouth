// Two tiny plug-ins for the tests: a gain that reports latency, and an instrument that holds a constant level.
#include <juce_audio_processors/juce_audio_processors.h>

struct TestPlugin : juce::AudioProcessor {
    static constexpr int kDelay = 64;
    juce::AudioParameterFloat *level, *crash;
    std::vector<float> delayed = std::vector<float>(2 * kDelay);
    int at = 0, held = 0;

    TestPlugin() : AudioProcessor(TEST_INSTRUMENT
            ? BusesProperties().withOutput("Output", juce::AudioChannelSet::stereo())
            : BusesProperties().withInput("Input", juce::AudioChannelSet::stereo()).withOutput("Output", juce::AudioChannelSet::stereo())) {
        addParameter(crash = new juce::AudioParameterFloat({"crash", 1}, "Crash", 0.f, 1.f, 0.f));
        addParameter(level = new juce::AudioParameterFloat({"level", 1}, "Level", 0.f, 1.f, 0.5f));
    }
    void prepareToPlay(double, int) override {
        std::fill(delayed.begin(), delayed.end(), 0.f);
        if (!TEST_INSTRUMENT) setLatencySamples(kDelay);
    }
    void processBlock(juce::AudioBuffer<float>& audio, juce::MidiBuffer& notes) override {
        if (crash->get() > 0.5f) *static_cast<volatile int*>(nullptr) = 1;  // for the tests of the crash report
        auto next = notes.cbegin();
        for (int i = 0; i < audio.getNumSamples(); ++i) {
            for (; next != notes.cend() && (*next).samplePosition <= i; ++next) {
                const auto message = (*next).getMessage();
                if (message.isNoteOn()) ++held;
                else if (message.isNoteOff()) held = std::max(0, held - 1);
                else if (message.isAllNotesOff() || message.isAllSoundOff()) held = 0;
            }
            for (int c = 0; c < 2; ++c) {
                auto& sample = audio.getWritePointer(c)[i];
                if (TEST_INSTRUMENT) sample = held ? level->get() : 0.f;
                else sample = std::exchange(delayed[static_cast<size_t>(2 * at + c)], sample) * level->get();
            }
            at = (at + 1) % kDelay;
        }
    }
    void getStateInformation(juce::MemoryBlock& data) override {
        const float value = level->get();
        data.replaceAll(&value, sizeof(value));
    }
    void setStateInformation(const void* data, int size) override {
        if (size == static_cast<int>(sizeof(float))) {
            float value;
            std::memcpy(&value, data, sizeof(value));
            *level = value;
        }
    }
    void releaseResources() override {}
    juce::AudioProcessorEditor* createEditor() override { return new juce::GenericAudioProcessorEditor(*this); }
    bool hasEditor() const override { return true; }
    const juce::String getName() const override { return JucePlugin_Name; }
    bool acceptsMidi() const override { return TEST_INSTRUMENT; }
    bool producesMidi() const override { return false; }
    double getTailLengthSeconds() const override { return 0; }
    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram(int) override {}
    const juce::String getProgramName(int) override { return {}; }
    void changeProgramName(int, const juce::String&) override {}
};

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new TestPlugin; }

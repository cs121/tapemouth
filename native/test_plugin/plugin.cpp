// Two tiny plug-ins for the tests: a gain that reports latency and adds its side chain, and an instrument that holds a
// constant level, from C5 on through its second output. A third one, which it leaves off, repeats the first. The switches stand for what plug-ins do on their own.
#include <juce_audio_processors/juce_audio_processors.h>

struct TestPlugin : juce::AudioProcessor, juce::AudioProcessorParameter::Listener {
    static constexpr int kDelay = 64;
    juce::AudioParameterFloat *level, *crash, *clock, *late, *hand, *keyed, *channel;
    std::vector<float> delayed = std::vector<float>(2 * kDelay);
    int at = 0, held = 0, high = 0;
    struct Member { int keys = 0; float bend = 0, pressure = 0, slide = 0; } members[17];  // MPE: channel 2 to 16
    bool mpe = false;
    int chosen = 0;
    float loud = 1, wheel = 0, pressed = 0;  // expression, modulation wheel and channel pressure

    TestPlugin() : AudioProcessor(TEST_INSTRUMENT
            ? BusesProperties().withOutput("Output", juce::AudioChannelSet::stereo()).withOutput("High", juce::AudioChannelSet::stereo())
                               .withOutput("Copy", juce::AudioChannelSet::stereo(), false)
            : BusesProperties().withInput("Input", juce::AudioChannelSet::stereo()).withOutput("Output", juce::AudioChannelSet::stereo())
                               .withInput("Key", juce::AudioChannelSet::mono())) {
        addParameter(crash = new juce::AudioParameterFloat({"crash", 1}, "Crash", 0.f, 1.f, 0.f));
        addParameter(level = new juce::AudioParameterFloat({"level", 1}, "Level", 0.f, 1.f, 0.5f));
        addParameter(clock = new juce::AudioParameterFloat({"clock", 1}, "Clock", 0.f, 1.f, 0.f));  // plays the tempo
        addParameter(late = new juce::AudioParameterFloat({"late", 1}, "Late", 0.f, 1.f, 0.f));  // needs more time
        addParameter(hand = new juce::AudioParameterFloat({"hand", 1}, "Hand", 0.f, 1.f, 0.f));  // moves the level
        addParameter(keyed = new juce::AudioParameterFloat({"keyed", 1}, "Keyed", 0.f, 1.f, 0.f));  // lets the side chain in
        addParameter(channel = new juce::AudioParameterFloat({"channel", 1}, "Channel", 0.f, 16.f, 0.f));  // 0 accepts all MIDI channels
        late->addListener(this), hand->addListener(this);
    }
    ~TestPlugin() override { late->removeListener(this), hand->removeListener(this); }
    void parameterValueChanged(int index, float value) override {
        juce::MessageManager::callAsync([this, index, value] {
            if (index == late->getParameterIndex()) setLatencySamples(value > 0.5f ? 2 * kDelay : kDelay);
            else if (value > 0.f) level->beginChangeGesture(), level->setValueNotifyingHost(value), level->endChangeGesture();
        });
    }
    void parameterGestureChanged(int, bool) override {}
    void prepareToPlay(double, int) override {
        std::fill(delayed.begin(), delayed.end(), 0.f);
        if (!TEST_INSTRUMENT) setLatencySamples(kDelay);
    }
    void processBlock(juce::AudioBuffer<float>& audio, juce::MidiBuffer& notes) override {
        if (crash->get() > 0.5f) *static_cast<volatile int*>(nullptr) = 1;  // for the tests of the crash report
        const auto position = getPlayHead() ? getPlayHead()->getPosition() : juce::Optional<juce::AudioPlayHead::PositionInfo>();
        const float beat = position && position->getBpm() ? static_cast<float>(*position->getBpm() / 1000) : 0.f;
        const float* key = !TEST_INSTRUMENT && getBusCount(true) > 1 && getChannelCountOfBus(true, 1) ? getBusBuffer(audio, true, 1).getReadPointer(0) : nullptr;
        auto next = notes.cbegin();
        for (int i = 0; i < audio.getNumSamples(); ++i) {
            for (; next != notes.cend() && (*next).samplePosition <= i; ++next) {
                const auto message = (*next).getMessage();
                const int filter_channel = static_cast<int>(std::lround(channel->get()));
                int& keys = message.getNoteNumber() < 72 ? held : high;
                if (message.isControllerOfType(100)) chosen = message.getControllerValue();
                else if (message.isControllerOfType(6) && chosen == 6 && message.getChannel() == 1) mpe = message.getControllerValue() > 0;
                if (Member& m = members[message.getChannel()]; mpe && message.getChannel() > 1) {
                    if (message.isNoteOnOrOff()) m.keys = message.isNoteOn() ? 1 : 0;
                    else if (message.isPitchWheel()) m.bend = static_cast<float>(message.getPitchWheelValue() - 8192) / 8192 * 48;
                    else if (message.isChannelPressure()) m.pressure = static_cast<float>(message.getChannelPressureValue()) / 127;
                    else if (message.isControllerOfType(74)) m.slide = static_cast<float>(message.getControllerValue()) / 127;
                    else if (message.isAllNotesOff()) m.keys = 0;
                    continue;
                }
                if (message.isPitchWheel()) members[1].bend = static_cast<float>(message.getPitchWheelValue() - 8192) / 8192 * 2;
                else if (message.isNoteOn() && (!filter_channel || message.getChannel() == filter_channel)) ++keys;
                else if (message.isNoteOff() && (!filter_channel || message.getChannel() == filter_channel)) keys = std::max(0, keys - 1);
                else if (message.isControllerOfType(11)) loud = static_cast<float>(message.getControllerValue()) / 127;
                else if (message.isControllerOfType(1)) wheel = static_cast<float>(message.getControllerValue()) / 127;
                else if (message.isChannelPressure()) pressed = static_cast<float>(message.getChannelPressureValue()) / 127;
                else if (message.isAllNotesOff() || message.isAllSoundOff()) held = high = 0;
            }
            const float added = key && keyed->get() > 0.5f ? key[i] : 0.f;
            for (int c = 0; c < 2; ++c) {
                auto& sample = audio.getWritePointer(c)[i];
                if (TEST_INSTRUMENT) sample = held ? level->get() * loud * (1 + wheel - pressed / 2) : 0.f;
                else sample = std::exchange(delayed[static_cast<size_t>(2 * at + c)], sample) * level->get() + added;
                if (mpe) {  // left the notes and their semitones with those of the common wheel, right pressure and slide
                    sample = c == 0 ? 0.01f * members[1].bend : 0.f;
                    for (const Member& m : members) if (m.keys) sample += c == 0 ? 0.1f + 0.01f * m.bend : 0.2f * m.pressure + 0.1f * m.slide;
                }
                if (clock->get() > 0.5f) sample = beat;
                if (TEST_INSTRUMENT && audio.getNumChannels() > 3) audio.getWritePointer(2 + c)[i] = high ? level->get() / 2 : 0.f;
                if (TEST_INSTRUMENT && audio.getNumChannels() > 5) audio.getWritePointer(4 + c)[i] = sample;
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

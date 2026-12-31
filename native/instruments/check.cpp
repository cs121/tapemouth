// Runs one instrument without a host: presets, state, tempo, timing. Exit code 1 on the first broken promise.
#include "editor.h"
#include <cstdio>

using namespace tapemouth;
juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter();

namespace {
int failures = 0;
void check(bool ok, const juce::String& what) {
    if (!ok) ++failures, std::printf("FAILED  %s\n", what.toRawUTF8());
}
struct Host final : juce::AudioPlayHead {
    double bpm = 120, seconds = 0;
    bool playing = true;
    juce::Optional<PositionInfo> getPosition() const override {
        PositionInfo info;
        info.setBpm(bpm);
        info.setPpqPosition(seconds * bpm / 60);
        info.setIsPlaying(playing);
        return info;
    }
};
struct Event { int at; juce::MidiMessage message; };
constexpr double rate = 48000;

juce::AudioBuffer<float> render(Instrument& synth, const std::vector<Event>& events, double seconds, int block = 128, Host* host = nullptr, bool restart = true) {
    synth.setPlayHead(host);
    if (restart) synth.setRateAndBufferSizeDetails(rate, block), synth.prepareToPlay(rate, block);
    juce::AudioBuffer<float> all(2, int(seconds * rate));
    all.clear();
    for (int done = 0; done < all.getNumSamples();) {
        const int n = std::min(block, all.getNumSamples() - done);
        juce::MidiBuffer midi;
        for (const auto& e : events) if (e.at >= done && e.at < done + n) midi.addEvent(e.message, e.at - done);
        juce::AudioBuffer<float> part(all.getArrayOfWritePointers(), 2, done, n);
        synth.processBlock(part, midi);
        done += n;
        if (host && host->playing) host->seconds += n / rate;
    }
    synth.setPlayHead(nullptr);
    return all;
}
std::vector<Event> chord(std::initializer_list<int> keys, double length) {
    std::vector<Event> events;
    for (int key : keys) events.push_back({0, juce::MidiMessage::noteOn(1, key, 0.8f)});
    for (int key : keys) events.push_back({int(length * rate), juce::MidiMessage::noteOff(1, key)});
    return events;
}
float db(float x) { return juce::Decibels::gainToDecibels(x, -120.f); }
float loud(const juce::AudioBuffer<float>& b, int from, int n) { return std::max(b.getRMSLevel(0, from, n), b.getRMSLevel(1, from, n)); }
float loudest(const juce::AudioBuffer<float>& b) {
    float most = 0;
    for (int i = 0; i + 19200 <= b.getNumSamples(); i += 4800) most = std::max(most, loud(b, i, 19200));
    return most;
}
float difference(const juce::AudioBuffer<float>& a, const juce::AudioBuffer<float>& b) {
    float most = 0;
    for (int c = 0; c < 2; ++c) for (int i = 0; i < a.getNumSamples(); ++i) most = std::max(most, std::abs(a.getSample(c, i) - b.getSample(c, i)));
    return most;
}
bool sane(const juce::AudioBuffer<float>& b) {
    for (int c = 0; c < 2; ++c) for (int i = 0; i < b.getNumSamples(); ++i) if (!(std::abs(b.getSample(c, i)) <= 1.f)) return false;
    return true;
}
// Presses the buttons of the window and looks for controls that overlap or cut off their names.
void checkEditor(Instrument& synth) {
    const auto values = [&] { std::vector<float> all; for (auto& c : synth.controls) all.push_back(c.parameter->get()); return all; };
    synth.apply(synth.presets().front());
    const std::unique_ptr<juce::AudioProcessorEditor> window(synth.createEditor());
    auto* canvas = window->getChildComponent(0);
    const auto press = [&](const juce::String& name) {
        for (auto* c : canvas->getChildren())
            if (auto* b = dynamic_cast<juce::TextButton*>(c); b && b->getButtonText() == name) { b->onClick(); return; }
        check(false, "button " + name);
    };
    const auto start = values();
    press(">");
    const auto second = values();
    check(second != start, "the next preset changes something");
    press("Vary");
    const auto varied = values();
    check(varied != second, "Vary changes something");
    press("Undo");
    check(values() == second, "Undo after Vary");
    press("Undo");
    check(values() == start, "Undo after a preset");
    press("Redo");
    press("Redo");
    check(values() == varied, "Redo");
    press("<");
    if (synth.groups) press("Clear");
    const auto children = canvas->getChildren();
    for (int i = 0; i < children.size(); ++i) {
        const auto box = children[i]->getBounds();
        check(canvas->getLocalBounds().contains(box) && !box.isEmpty(), "inside the window: " + children[i]->getTitle() + box.toString());
        for (int j = 0; j < i; ++j)
            check(!box.reduced(1).intersects(children[j]->getBounds().reduced(1)), "overlap at " + box.toString() + " and " + children[j]->getBounds().toString());
        if (const auto* field = dynamic_cast<Field*>(children[i])) {
            const bool strip = box.getWidth() > 2 * box.getHeight();
            const juce::Font font(juce::FontOptions(strip ? 12.f : 13.f, strip ? juce::Font::plain : juce::Font::bold));
            const float wide = juce::GlyphArrangement::getStringWidth(font, field->parameter->label);
            check(wide <= float(strip ? box.getWidth() - box.getHeight() : box.getWidth()) * 1.2f, "room for the name " + field->parameter->label);
        }
    }
    for (float zoom : {0.6f, 1.7f}) {
        window->setSize(juce::roundToInt(float(canvas->getWidth()) * zoom), juce::roundToInt(float(canvas->getHeight()) * zoom));
        check(window->createComponentSnapshot(window->getLocalBounds()).isValid(), "draws at other sizes");
    }
}
std::unique_ptr<Instrument> make() { return std::unique_ptr<Instrument>(static_cast<Instrument*>(createPluginFilter())); }
} // namespace

int main() {
    const juce::ScopedJuceInitialiser_GUI gui;
    auto synth = make();
    const bool drums = synth->groups == 16;
    const auto music = drums ? chord({60}, 3.5) : chord({45, 52, 57}, 3);
    std::printf("%s, %d parameters\n", synth->title.toRawUTF8(), int(synth->controls.size()));

    juce::StringArray ids, names;
    for (auto& c : synth->controls) {
        const auto& p = *c.parameter;
        check(ids.addIfNotAlreadyThere(p.paramID), "unique id " + p.paramID);
        check(names.addIfNotAlreadyThere(p.getName(100)), "unique name " + p.getName(100));
        check(juce::String(p.look.help).isNotEmpty(), "help for " + p.paramID);
        for (float at : {0.f, 0.31f, 0.5f, 0.77f, 1.f}) {
            const float v = p.range.snapToLegalValue(p.range.convertFrom0to1(at));
            if (!p.look.text || p.isChoice()) check(std::abs(p.parse(p.text(v)) - v) <= 0.011f * (p.range.end - p.range.start), p.paramID + " reads back " + p.text(v));
        }
    }

    for (const auto& preset : synth->presets()) {
        for (const auto& [id, value] : preset.values) {
            const auto* p = synth->find(id);
            check(p && value >= p->range.start && value <= p->range.end, juce::String(preset.name) + ": " + id + " = " + juce::String(value));
        }
        if (failures) break;
        synth->apply(preset);
        const auto sound = render(*synth, music, 4);
        float jump = 0;
        for (int i = 1; i < sound.getNumSamples(); ++i) jump = std::max(jump, std::abs(sound.getSample(0, i) - sound.getSample(0, i - 1)));
        std::printf("  %-34s peak %6.1f dB   loudest 0.4 s %6.1f dB   step %.3f\n", preset.name, db(sound.getMagnitude(0, sound.getNumSamples())), db(loudest(sound)), jump);
        check(sane(sound), juce::String(preset.name) + " stays finite and within full scale");
        if (!juce::String(preset.name).contains("MIDI only")) check(db(sound.getMagnitude(0, sound.getNumSamples())) > -20 && db(loudest(sound)) > -40, juce::String(preset.name) + " is audible");
    }

    checkEditor(*synth);

    if (synth->find("textureMode")) {
        const auto play = [&](const Preset& patch) {
            synth->apply(patch);
            return render(*synth, chord({45}, 1.8), 2, 64);
        };
        const auto partial = play({"Test/Partial", {{"overtone", 0.5}, {"texture", 0}, {"activity", 0}}});
        const auto legacy = play({"Test/Legacy", {{"overtone", 0}, {"texture", 0.95}, {"textureMode", 0}, {"activity", 0}}});
        const auto cloud = play({"Test/Cloud", {{"overtone", 0}, {"texture", 0.95}, {"activity", 0}}});
        check(difference(partial, legacy) < 1.e-6f, "classic texture recalls the original partial");
        check(difference(partial, cloud) > 0.002f, "cloud and overtone are independent");
        const auto muted = play({"Test/Mute", {{"padLevel", 0}, {"texture", 0}, {"callLevel", 0}}});
        check(muted.getMagnitude(0, muted.getNumSamples()) == 0, "all layers muted");
        const auto dust = play({"Test/Dust", {{"padLevel", 0}, {"texture", 1}, {"callLevel", 0}}});
        check(loudest(dust) > 0.002f, "texture plays alone");
        const Preset calls{"Test/Calls", {{"padLevel", 0}, {"texture", 0}, {"probability", 1}, {"width", 0},
            {"call1Pan", -1}, {"hall", 0}, {"granular", 1}, {"seed", 217}}};
        const auto left = play(calls);
        check(loudest(left) > 0.002f && left.getRMSLevel(1, 0, left.getNumSamples()) == 0, "individual call panning");
        check(difference(left, play(calls)) < 1.e-6f, "seeded call repeats");
        auto changed = calls;
        changed.values.back().second = 218;
        check(difference(left, play(changed)) > 0.001f, "changing seed changes the calls");
        changed.values.emplace_back("call1Weight", 0);
        check(loudest(play(changed)) == 0, "zero weight excludes the call");
        const auto relaxed = play({"Test/Calm", {{"scene", 0}, {"morph", 1}}});
        const auto swarm = play({"Test/Swarm", {{"scene", 2}, {"morph", 1}}});
        check(difference(relaxed, swarm) > 0.01f, "scene morph changes the sound");
        check(difference(play({"Test/Low", {}}), play({"Test/High", {{"tension", 1}}})) > 0.01f, "tension works");
    }

    // The block size of the host must not change the sound.
    synth = make();
    const auto whole = render(*synth, music, 4, 480);
    for (int block : {37, 1024}) { auto other = make(); check(difference(whole, render(*other, music, 4, block)) < 1.e-6f, "blocks of " + juce::String(block)); }
    check(difference(whole, render(*synth, music, 4, 480)) < 1.e-6f, "a restart sounds the same");

    // Sustain pedal, all sound off.
    if (!drums) {
        auto held = chord({57}, 0.3);
        held.insert(held.begin(), {0, juce::MidiMessage::controllerEvent(1, 64, 127)});
        synth->apply({"Check/Pedal", {{"duration", 5}, {"ring", 0}, {"damping", 0}, {"release", 0.05f}}});
        const auto pedal = render(*synth, held, 1.2), dry = render(*synth, chord({57}, 0.3), 1.2);
        check(loud(pedal, 40000, 9600) > 3 * loud(dry, 40000, 9600), "the pedal holds notes");
    }
    synth = make();
    render(*synth, {{0, juce::MidiMessage::noteOn(1, 45, 0.8f)}}, 1);
    const auto off = render(*synth, {{0, juce::MidiMessage::allSoundOff(1)}}, 0.5, 128, nullptr, false);
    check(off.getMagnitude(9600, 9600) < 1.e-3f, "all sound off is silent");

    // State: values, name, notes that keep ringing, damaged data.
    const auto all = synth->presets();
    synth->apply(all.back());
    synth->namePreset("Mine");
    juce::MemoryBlock state, again;
    synth->getStateInformation(state);
    auto other = make();
    other->setStateInformation(state.getData(), int(state.getSize()));
    other->getStateInformation(again);
    check(state == again && other->presetName() == "Mine", "state round trip");
    for (size_t cut = 0; cut < state.getSize(); cut += 7) make()->setStateInformation(state.getData(), int(cut));
    synth = make();
    const int key = drums ? 49 : 45;
    const auto before = render(*synth, {{0, juce::MidiMessage::noteOn(1, key, 0.8f)}}, 0.5);
    synth->getStateInformation(state);
    synth->setStateInformation(state.getData(), int(state.getSize()));
    check(loud(render(*synth, {}, 0.2, 128, nullptr, false), 0, 9600) > 0.05f * loud(before, 14400, 9600), "notes ring on while settings load");

    // Tempo: the pattern starts with the bar of the host and follows its speed.
    if (drums) {
        synth->apply({"Check/Clock", {{"run", 1}, {"pad1Hits", 4}, {"pad3Hits", 0}, {"pad7Hits", 0}}});
        for (double bpm : {90., 150.}) {
            Host host;
            host.bpm = bpm;
            const int first = synth->hits[0].load();
            render(*synth, {}, 8 * 60 / bpm - 0.05, 128, &host);
            check(synth->hits[0].load() - first == 8, "eight beats at " + juce::String(bpm) + " BPM, not " + juce::String(synth->hits[0].load() - first));
            host.playing = false;
            const int stopped = synth->hits[0].load();
            render(*synth, {}, 2, 128, &host, false);
            check(synth->hits[0].load() == stopped, "stops with the host");
        }
    } else if (synth->find("bars")) {
        Host host;
        host.seconds = 3;  // beat 6 of 16
        render(*synth, chord({45}, 9), 1, 128, &host);
        check(std::abs(synth->shownPhase.load() - 0.5f) < 0.01f, "the cycle sits on the bars of the host");
    }
    std::printf(failures ? "%d FAILED\n" : "all checks passed\n", failures);
    return failures ? 1 : 0;
}

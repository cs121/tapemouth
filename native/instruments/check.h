// Shared by the checks of the instruments and the effects.
#pragma once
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

juce::AudioBuffer<float> render(Instrument& synth, const std::vector<Event>& events, double seconds, int block = 128, Host* host = nullptr, bool restart = true,
                                const juce::AudioBuffer<float>* input = nullptr) {  // of an effect, with the side chain in channels 3 and 4
    synth.setPlayHead(host);
    if (restart) synth.setRateAndBufferSizeDetails(rate, block), synth.prepareToPlay(rate, block);
    juce::AudioBuffer<float> all(std::max(2, synth.getTotalNumInputChannels()), int(seconds * rate));
    all.clear();
    if (input) for (int c = 0; c < std::min(all.getNumChannels(), input->getNumChannels()); ++c) all.copyFrom(c, 0, *input, c, 0, std::min(all.getNumSamples(), input->getNumSamples()));
    for (int done = 0; done < all.getNumSamples();) {
        const int n = std::min(block, all.getNumSamples() - done);
        juce::MidiBuffer midi;
        for (const auto& e : events) if (e.at >= done && e.at < done + n) midi.addEvent(e.message, e.at - done);
        juce::AudioBuffer<float> part(all.getArrayOfWritePointers(), all.getNumChannels(), done, n);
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
int save(const juce::AudioBuffer<float>& sound, const char* name) {  // the exit code of the program
    const auto file = juce::File::getCurrentWorkingDirectory().getChildFile(name);
    file.deleteFile();
    std::unique_ptr<juce::OutputStream> stream(file.createOutputStream());
    auto writer = juce::WavAudioFormat().createWriterFor(stream, juce::AudioFormatWriterOptions{}.withSampleRate(rate).withNumChannels(2).withBitsPerSample(24));
    return writer && writer->writeFromAudioSampleBuffer(sound, 0, sound.getNumSamples()) ? 0 : 1;
}
std::vector<Event> played(int count, char** texts) {  // <key:start:length[:velocity]>...
    std::vector<Event> events;
    for (int i = 0; i < count; ++i) {
        const auto part = juce::StringArray::fromTokens(texts[i], ":", "");
        const double at = part[1].getDoubleValue();
        events.push_back({int(at * rate), juce::MidiMessage::noteOn(1, part[0].getIntValue(), part.size() > 3 ? part[3].getFloatValue() : 0.8f)});
        events.push_back({int((at + part[2].getDoubleValue()) * rate), juce::MidiMessage::noteOff(1, part[0].getIntValue())});
    }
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
    auto& editor = dynamic_cast<Editor&>(*window);
    for (const bool open : {!editor.modulated(), editor.modulated()}) for (int page = 1; page <= std::max(1, editor.pages); ++page) {
    editor.modulation(open);
    if (editor.pages) editor.turn(page);
    juce::Array<juce::Component*> children;
    for (auto* c : canvas->getChildren()) if (c->isVisible()) children.add(c);
    check(window->createComponentSnapshot(window->getLocalBounds()).isValid(), "draws page " + juce::String(page));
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
    }
    for (float zoom : {0.6f, 1.7f}) {
        window->setSize(juce::roundToInt(float(canvas->getWidth()) * zoom), juce::roundToInt(float(canvas->getHeight()) * zoom));
        check(window->createComponentSnapshot(window->getLocalBounds()).isValid(), "draws at other sizes");
    }
}
void checkParameters(Instrument& synth) {
    juce::StringArray ids, names;
    for (auto& c : synth.controls) {
        const auto& p = *c.parameter;
        check(ids.addIfNotAlreadyThere(p.paramID), "unique id " + p.paramID);
        check(names.addIfNotAlreadyThere(p.getName(100)), "unique name " + p.getName(100));
        check(juce::String(p.look.help).isNotEmpty(), "help for " + p.paramID);
        for (float at : {0.f, 0.31f, 0.5f, 0.77f, 1.f}) {
            const float v = p.range.snapToLegalValue(p.range.convertFrom0to1(at));
            if (!p.look.text || p.isChoice()) check(std::abs(p.parse(p.text(v)) - v) <= 0.011f * (p.range.end - p.range.start), p.paramID + " reads back " + p.text(v));
        }
    }
}
void setTo(Instrument& synth, const juce::String& id, float value) {
    auto* p = synth.find(id);
    if (!p) { check(false, "parameter " + id); return; }
    p->setValueNotifyingHost(p->convertTo0to1(value));
}
float tone(const juce::AudioBuffer<float>& b, int from, int n, double hz) {  // level of one frequency
    double re = 0, im = 0;
    for (int i = 0; i < n; ++i) {
        const double at = 2 * std::numbers::pi * hz * i / rate, x = b.getSample(0, from + i) * (1 - std::cos(2 * std::numbers::pi * i / n));
        re += x * std::cos(at), im += x * std::sin(at);
    }
    return float(2 * std::hypot(re, im) / n);
}
void write(const juce::File& file, const std::vector<float>& x) {
    file.deleteFile();
    std::unique_ptr<juce::OutputStream> stream(file.createOutputStream());
    auto writer = juce::WavAudioFormat().createWriterFor(stream, juce::AudioFormatWriterOptions{}.withSampleRate(rate).withNumChannels(1).withBitsPerSample(24));
    const float* data[]{x.data()};
    check(writer && writer->writeFromFloatArrays(data, 1, int(x.size())), "write " + file.getFileName());
}
std::unique_ptr<Instrument> make() { return std::unique_ptr<Instrument>(static_cast<Instrument*>(createPluginFilter())); }
} // namespace

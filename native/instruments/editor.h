#pragma once
#include "instrument.h"

namespace tapemouth {

// One palette for the family, shared with HELIX.
constexpr uint32_t kBack = 0xff0a1015, kPanel = 0xff101a21, kField = 0xff0c141a, kLine = 0xff25343d, kText = 0xffedf5f5, kQuiet = 0xff99afb9,
                   kCyan = 0xff60e3da, kAmber = 0xffffc274, kMint = 0xff90e3a8, kViolet = 0xffb3a5ee, kBlue = 0xff80baf1;

class Editor;

// A drawing that follows the sound.
class Display : public juce::Component {
public:
    explicit Display(Editor& e) : editor(e) {}
    virtual void refresh() = 0;  // 30 times a second
    virtual void padChanged() {}
    juce::String help;
protected:
    void field(juce::Graphics& g) const {
        g.setColour(juce::Colour(kField));
        g.fillRoundedRectangle(getLocalBounds().toFloat(), 6);
        g.setColour(juce::Colour(kLine));
        g.drawRoundedRectangle(getLocalBounds().toFloat().reduced(0.5f), 6, 1);
    }
    Editor& editor;
};

class Style final : public juce::LookAndFeel_V4 {
public:
    Style();
    void drawButtonBackground(juce::Graphics&, juce::Button&, const juce::Colour&, bool, bool) override;
    void drawComboBox(juce::Graphics&, int, int, bool, int, int, int, int, juce::ComboBox&) override;
    juce::Font getComboBoxFont(juce::ComboBox&) override { return juce::FontOptions(14.f, juce::Font::bold); }
    juce::Font getTextButtonFont(juce::TextButton&, int) override { return juce::FontOptions(14.f, juce::Font::bold); }
    void positionComboBoxText(juce::ComboBox&, juce::Label&) override;
};

// A dial, a switch or a menu, whatever its parameter needs. Label above, value below.
class Field final : public juce::Component {
public:
    Field(Editor&, juce::String id, uint32_t colour);
    void bind(int pad);
    void refresh();
    void resized() override;
    void paint(juce::Graphics&) override;
    void mouseDown(const juce::MouseEvent&) override;
    void mouseDoubleClick(const juce::MouseEvent&) override;
    const juce::String id;
    Parameter* parameter = nullptr;
private:
    void set(float value);
    void type();
    struct Dial final : juce::Slider {
        juce::Colour colour;
        bool centred = false;
        std::function<void()> secondary;
        void paint(juce::Graphics&) override;
        void mouseDown(const juce::MouseEvent& e) override {
            if (e.mods.isPopupMenu()) { if (secondary) secondary(); } else Slider::mouseDown(e);
        }
    };
    Editor& editor;
    const juce::Colour colour;
    Dial dial;
    juce::TextButton toggle;
    juce::ComboBox menu;
    std::unique_ptr<juce::TextEditor> entry;
    juce::String shown;
};

class Editor final : public juce::AudioProcessorEditor, private juce::Timer, public juce::FileDragAndDropTarget {
public:
    explicit Editor(Instrument&);
    ~Editor() override;
    void paint(juce::Graphics& g) override { g.fillAll(juce::Colour(kBack)); }
    void resized() override;
    bool keyPressed(const juce::KeyPress&) override;
    bool isInterestedInFileDrag(const juce::StringArray&) override { return synth.groups > 0; }
    void filesDropped(const juce::StringArray&, int, int) override;

    // For the layout of an instrument
    void show(std::unique_ptr<Display>, juce::Rectangle<int>);
    void wave(juce::Rectangle<int>, int group, juce::String start, juce::String end);  // group -1: the chosen pad
    void samplePicker(juce::Rectangle<int>, int group, const juce::String& label, const juce::String& hint);
    void lane(juce::Rectangle<int>, juce::String rhythm, juce::String depth, uint32_t colour);  // with dials if it has a depth or a title
    void envelope(juce::Rectangle<int>, std::array<juce::String, 5>);
    void cloud(juce::Rectangle<int>);
    void pads(juce::Rectangle<int>);

    void choose(int pad);
    Parameter* find(const juce::String& id) const { return synth.find(id.replace("#", juce::String(pad + 1))); }
    Field& field(const juce::String& id, uint32_t colour, juce::Rectangle<int>);
    void setFiles(int group, const juce::Array<juce::File>&);
    void remember();
    void tell(const juce::String&);
    void edit(Parameter&, float value);  // one complete gesture
    Instrument& synth;
    int pad = 0;
private:
    struct Canvas final : juce::Component {
        Editor& editor;
        explicit Canvas(Editor& e) : editor(e) {}
        void paint(juce::Graphics&) override;
    };
    using Values = std::vector<float>;
    void timerCallback() override;
    Values values() const;
    void restore(const Values&);
    void history(bool forward);
    void presetMenu();
    void step(int by);
    void vary();
    void browse(bool slices, int group = -1);
    int fileGroup() const { return synth.groups == 16 ? pad : 0; }
    void presetFile(bool save);
    juce::SharedResourcePointer<Style> style;
    const Design design;
    const std::vector<Preset> factory;
    Canvas canvas;
    juce::TextButton previous{"<"}, name, next{">"}, varied{"Vary"}, undoButton{"Undo"}, redoButton{"Redo"}, load{"Load..."}, clear{"Clear"}, slicer{"Slice Loop..."};
    std::deque<Field> fields;
    std::vector<std::unique_ptr<Display>> drawings;
    std::vector<std::pair<juce::Rectangle<int>, uint32_t>> strips;
    std::vector<Values> undo, redo;
    std::unique_ptr<juce::FileChooser> chooser;
    juce::String status, hint;
    int statusTicks = 0;
    float shownMeter = 0;
    int shownVoices = 0;
};

} // namespace tapemouth

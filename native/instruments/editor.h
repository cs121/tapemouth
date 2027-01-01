#pragma once
#include "instrument.h"
#include <thread>

namespace tapemouth {

// One palette for the family, shared with HELIX.
constexpr uint32_t kBack = 0xff0a1015, kPanel = 0xff101a21, kField = 0xff0c141a, kLine = 0xff25343d, kText = 0xffedf5f5, kQuiet = 0xff99afb9,
                   kCyan = 0xff60e3da, kAmber = 0xffffc274, kMint = 0xff90e3a8, kViolet = 0xffb3a5ee, kBlue = 0xff80baf1;

class Editor;

void write(juce::Graphics&, juce::Rectangle<int>, const juce::String&, float size, juce::Colour, int align = juce::Justification::centred, bool bold = false);

// Name and colour of everything that can move a dial.
struct SourceLook { const char* name; uint32_t colour; };
constexpr std::array<SourceLook, Motion::count> kSources{{{"Off", kQuiet}, {"Curve 1", kMint}, {"Curve 2", kViolet}, {"Velocity", kAmber},
    {"Key", kBlue}, {"Wheel", kCyan}, {"Pressure", 0xffff9d8a}, {"Random", 0xffd9e07a}}};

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
    void recolour(uint32_t c) { colour = juce::Colour(c), dial.colour = colour; }
    void aim(bool on) { if (aimed != on) aimed = on, repaint(); }
    bool movable() const { return target && target->movable(); }
    bool inLine() const { return getWidth() > 2 * getHeight() && !parameter->isChoice() && !parameter->isToggle(); }  // dial, then label above value
    const juce::String id;
    Parameter* parameter = nullptr;
    Control* target = nullptr;
    juce::String caption;  // instead of the name, where it depends on another setting
    std::function<juce::String(float)> reading;  // the same for the value
private:
    void set(float value);
    void type();
    void menuAt();
    struct Dial final : juce::Slider {
        juce::Colour colour;
        bool centred = false, moved = false;
        float amount = 0, now = 0;  // reach and present place of the modulation, in turns of the dial
        juce::Colour source;
        std::function<void()> secondary;
        void paint(juce::Graphics&) override;
        void mouseDown(const juce::MouseEvent& e) override {
            if (e.mods.isPopupMenu()) { if (secondary) secondary(); } else Slider::mouseDown(e);
        }
    };
    // The small dot beside a dial that is moved. Drag it to change how far.
    struct Grip final : juce::Component {
        Field& field;
        int slot = -1;
        float from = 0;
        explicit Grip(Field& f) : field(f) { setMouseCursor(juce::MouseCursor::UpDownResizeCursor); }
        void paint(juce::Graphics&) override;
        void mouseDown(const juce::MouseEvent&) override;
        void mouseDrag(const juce::MouseEvent&) override;
        void mouseUp(const juce::MouseEvent&) override;
    };
    Editor& editor;
    juce::Colour colour;
    Dial dial;
    Grip grip{*this};
    bool aimed = false;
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
    bool isInterestedInFileDrag(const juce::StringArray& files) override { return synth.groups > 0 || isBank(files); }
    void filesDropped(const juce::StringArray&, int, int) override;

    // For the layout of an instrument
    void show(std::unique_ptr<Display>, juce::Rectangle<int>);
    void wave(juce::Rectangle<int>, int group, juce::String start, juce::String end);  // group -1: the chosen pad
    void samplePicker(juce::Rectangle<int>, int group, const juce::String& label, const juce::String& hint);
    void lane(juce::Rectangle<int>, juce::String rhythm, juce::String depth, uint32_t colour);  // with dials if it has a depth or a title
    void envelope(juce::Rectangle<int>, std::array<juce::String, 5>);
    void cloud(juce::Rectangle<int>);
    void pads(juce::Rectangle<int>);
    void on(int page) { placing = page; }  // where the next parts belong, 0 for always
    void tabs(juce::Rectangle<int>, std::vector<const char*> names);  // one for each page

    void turn(int page);
    void modulation(bool open);
    bool modulated() const { return synth.motionShown.load() > 0; }

    void choose(int pad);
    Parameter* find(const juce::String& id) const { return synth.find(id.replace("#", juce::String(pad + 1))); }
    Field& field(const juce::String& id, uint32_t colour, juce::Rectangle<int>);
    void setFiles(int group, const juce::Array<juce::File>&);
    void remember();
    void tell(const juce::String&);
    void edit(Parameter&, float value);  // one complete gesture
    void connect(int source, Field&);
    void disconnect(int slot);
    void drag(int source, juce::Point<int> onScreen, bool drop);  // a source on its way to a dial
    enum Part { source, reach, aim };
    Parameter& slot(int n, Part what) const { return *slots[size_t(n)][size_t(what)]; }
    int connections(int source) const;
    bool offers(int source) const;  // whether this plug-in ever hears from it
    Instrument& synth;
    int pad = 0, page = 1, pages = 0;
private:
    struct Canvas final : juce::Component {
        Editor& editor;
        explicit Canvas(Editor& e) : editor(e) {}
        void paint(juce::Graphics&) override;
        void paintOverChildren(juce::Graphics&) override;
    };
    struct Values { std::vector<float> dials; juce::String words; };
    void timerCallback() override;
    Values values() const;
    void restore(const Values&);
    void history(bool forward);
    void presetMenu();
    void step(int by);
    void vary();
    void browse(bool slices, int group = -1);
    void kitMenu();
    void findKit(const juce::File& folder);
    int fileGroup() const { return synth.groups == 16 ? pad : 0; }
    void presetFile(bool save);
    bool isBank(const juce::StringArray& files) const { return files.size() == 1 && synth.bankPattern().isNotEmpty() && juce::File(files[0]).hasFileExtension(synth.bankPattern().fromLastOccurrenceOf(".", false, false)); }
    void openBank(const juce::File&);
    void bankMenu();
    juce::SharedResourcePointer<Style> style;
    const Design design;
    std::array<std::array<Parameter*, 3>, Motion::slots> slots{};
    static constexpr int kMotion = 118;  // the modulation below everything else
    int tall() const { return design.height + (modulated() ? kMotion : 0); }
    void place(juce::Component&);
    void fit(float zoom);
    const std::vector<Preset> factory;
    juce::String bankName;
    std::vector<std::pair<juce::String, std::vector<std::pair<juce::String, double>>>> bank;  // of another instrument, opened last
    Canvas canvas;
    juce::TextButton previous{"<"}, name, next{">"}, varied{"Vary"}, undoButton{"Undo"}, redoButton{"Redo"}, load{"Load..."}, clear{"Clear"}, slicer{"Slice Loop..."}, kits{"Kit from Folder..."}, motionButton{"Motion"};
    Display* motions = nullptr;
    std::vector<std::pair<juce::Component*, int>> placed;  // with the page they belong to
    int placing = 0;
    std::deque<Field> fields;
    std::vector<std::unique_ptr<Display>> drawings;
    std::vector<std::pair<juce::Rectangle<int>, uint32_t>> strips;
    std::vector<Values> undo, redo;
    std::unique_ptr<juce::FileChooser> chooser;
    juce::String status, hint;
    int statusTicks = 0;
    int carried = 0;  // the source that is being dragged
    juce::Point<int> carriedTo;
    // Listens through a folder without holding up the window. The thread ends before what it writes to.
    struct Search {
        std::array<juce::File, 16> kit;
        int heard = 0;
        std::atomic<bool> stop{false}, ready{false};
        std::thread worker;
        ~Search() { stop = true; if (worker.joinable()) worker.join(); }
    };
    std::unique_ptr<Search> search;
    float shownMeter = 0;
    int shownVoices = 0;
};

} // namespace tapemouth

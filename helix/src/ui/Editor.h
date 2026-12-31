#pragma once
#include "plugin/Processor.h"
#include <optional>

namespace helix {
class Editor final : public juce::AudioProcessorEditor, public juce::FileDragAndDropTarget, private juce::Timer {
public:
    explicit Editor(Processor&);
    ~Editor() override;
    void paint(juce::Graphics&) override;
    void mouseDown(const juce::MouseEvent&) override;
    void mouseDrag(const juce::MouseEvent&) override;
    void mouseUp(const juce::MouseEvent&) override;
    void mouseMove(const juce::MouseEvent&) override;
    void mouseExit(const juce::MouseEvent&) override;
    void mouseWheelMove(const juce::MouseEvent&,const juce::MouseWheelDetails&) override;
    bool keyPressed(const juce::KeyPress&) override;
    bool keyStateChanged(bool) override;
    void focusLost(FocusChangeType) override;
    bool isInterestedInFileDrag(const juce::StringArray&) override;
    void filesDropped(const juce::StringArray&,int,int) override;
    void growFrom(const juce::File&);
private:
    using Point = juce::Point<float>;
    using Rect = juce::Rectangle<float>;
    void timerCallback() override;
    void drawDNA(juce::Graphics&);
    void drawPanel(juce::Graphics&);
    void drawKeyboard(juce::Graphics&);
    void drawLab(juce::Graphics&);
    void drawMorph(juce::Graphics&);
    void morphAction(Point);
    void dragMorph(Point);
    void chooseCorner(int);
    void enableMorph(bool);
    void labAction(Point);
    void generateChildren();
    void labHistory();
    void sampleMenu();
    void chooseSample();
    void grow(std::shared_ptr<const Recording>);
    void listen(const Genome&,int);
    void chooseFile(bool save);
    void crossMenu();
    void soundMenu();
    void favourite(const Genome&);
    void store(const Genome&);
    void step(int by);
    juce::String soundName() const;
    juce::String hintAt(Point) const;
    void commit(Genome);
    void remember();
    void history(bool forward);
    void select(size_t);
    void play(int key);
    void gestureEnd();
    void setAmount(float x);
    int keyAt(Point) const;
    size_t dialAt(Point) const;
    Point local(Point p) const;
    Processor& synth;
    Lab& lab;
    Genome current;
    std::vector<Genome>& undo;
    std::vector<Genome>& redo;
    std::optional<Genome> donor;
    std::vector<Genome> favourites;  // copies of what the project keeps, refreshed by the timer
    std::unique_ptr<juce::FileChooser> chooser;
    std::array<Rect, total> dials{};
    Locks changed;
    size_t selected = cutoff, edit = total;
    int page = 0, oscillator = 0;
    float amount = .32f, from = 0, angle = 0, radius = 1, initialAngle = 0;
    bool localScope = false, rotating = false, playing = false, sliding = false;
    uint32_t mouseKey = 0, computerKeys = 0;
    juce::String status, hint;
    float shownTempo = 0;
    int wheelTicks = 0;
    bool morphOpen=false, padDrag=false, motionDrag=false;
    int refresh=0;
    int statusTicks = 0;
    void announce(const juce::String&);
};
}

#include "editor.h"

namespace tapemouth {
namespace {
using juce::Colour;
using juce::Justification;
using juce::Rectangle;
constexpr int kTitle = 26, kRow = 88;

void write(juce::Graphics& g, Rectangle<int> at, const juce::String& s, float size, Colour c, int align = Justification::centred, bool bold = false) {
    g.setFont(juce::FontOptions(size, bold ? juce::Font::bold : juce::Font::plain));
    g.setColour(c);
    g.drawFittedText(s, at, Justification(align), 1, 0.8f);
}

// ---------------------------------------------------------------------- drawings
class Wave final : public Display {
    Instrument& synth;
    const int group;
    const juce::String startId, endId;
    SamplePtr seen;
    std::vector<float> peaks;
    float start = 0, end = 1, playing = -1, reverse = 0;
    int dragging = 0;
    int slot() const { return group < 0 ? editor.pad : group; }
public:
    Wave(Editor& e, int g, juce::String a, juce::String b) : Display(e), synth(e.synth), group(g), startId(a), endId(b) {
        help = startId.isEmpty() ? "Recordings of this instrument. Drop WAV, AIFF or FLAC files here."
             : endId.isEmpty() ? "Drag to move the start. Drop WAV, AIFF or FLAC files here."
                               : "Drag the edges to choose the part that is used. Drop a WAV, AIFF or FLAC file here.";
    }
    void refresh() override {
        const auto now = synth.shown(slot());
        const float a = startId.isEmpty() ? 0 : editor.find(startId)->get(), b = endId.isEmpty() ? 1 : editor.find(endId)->get();
        const float phase = group < 0 ? -1 : synth.shownPhase.load();
        if (now == seen && a == start && b == end && phase == playing) return;
        if (now != seen) {
            seen = now;
            peaks.assign(size_t(std::max(1, getWidth() / 2)), 0.f);
            if (seen) for (size_t i = 0; i < peaks.size(); ++i) {
                const int first = int(int64_t(seen->size()) * int64_t(i) / int64_t(peaks.size()));
                const int last = std::max(first + 1, int(int64_t(seen->size()) * int64_t(i + 1) / int64_t(peaks.size())));
                peaks[i] = seen->data.getMagnitude(first, std::min(last, seen->size()) - first);
            }
        }
        start = a, end = b, playing = phase;
        repaint();
    }
    void paint(juce::Graphics& g) override {
        field(g);
        const float middle = float(getHeight()) / 2, tall = middle - 8;
        for (size_t i = 0; i < peaks.size(); ++i) {
            const float at = float(i) / float(peaks.size()), h = std::max(0.7f, tall * std::min(1.f, peaks[i]));
            g.setColour(Colour(kCyan).withAlpha(at >= start && at <= end ? 0.8f : 0.18f));
            g.fillRect(float(2 * i), middle - h, 1.3f, 2 * h);
        }
        g.setColour(Colour(kText));
        for (const float at : {startId.isEmpty() ? -1.f : start, endId.isEmpty() ? -1.f : end})
            if (at >= 0) {
                const float x = std::clamp(at * float(getWidth()), 1.f, float(getWidth()) - 3);
                g.fillRect(x, 4.f, 2.f, float(getHeight()) - 8);
                g.fillEllipse(x - 3, 2, 8, 8);
            }
        if (playing >= 0) {
            g.setColour(Colour(kAmber));
            g.fillRect((start + (end - start) * playing) * float(getWidth()), 4.f, 1.6f, float(getHeight()) - 8);
        }
        g.setColour(Colour(kField).withAlpha(0.8f));
        g.fillRoundedRectangle(getLocalBounds().toFloat().reduced(2).removeFromBottom(24), 5);
        write(g, getLocalBounds().reduced(10, 6), synth.describe(slot()), 13, Colour(kText), Justification::bottomLeft, true);
        if (seen) write(g, getLocalBounds().reduced(10, 6), juce::String(double(seen->size()) / seen->rate, 2) + " s", 13, Colour(kQuiet), Justification::bottomRight);
    }
    void mouseDown(const juce::MouseEvent& e) override {
        if (startId.isEmpty()) return;
        const float x = e.position.x / float(getWidth());
        dragging = endId.isEmpty() || std::abs(x - start) < std::abs(x - end) ? 1 : 2;
        editor.remember();
        editor.find(dragging == 1 ? startId : endId)->beginChangeGesture();
        mouseDrag(e);
    }
    void mouseDrag(const juce::MouseEvent& e) override {
        if (!dragging) return;
        const float x = std::clamp(e.position.x / float(getWidth()), 0.f, 1.f);
        auto* p = editor.find(dragging == 1 ? startId : endId);
        const float v = dragging == 1 ? std::min(x, endId.isEmpty() ? 0.99f : end - 0.01f) : std::max(x, start + 0.01f);
        p->setValueNotifyingHost(p->convertTo0to1(std::clamp(v, p->range.start, p->range.end)));
    }
    void mouseUp(const juce::MouseEvent&) override {
        if (dragging) editor.find(dragging == 1 ? startId : endId)->endChangeGesture();
        dragging = 0;
    }
};

class Lane final : public Display {
    const juce::String id;
    const Colour colour;
    int count = 0, hits = 0, rotate = 0, at = -1, from = 0;
    bool dragging = false;
public:
    Lane(Editor& e, juce::String rhythm, uint32_t c) : Display(e), id(std::move(rhythm)), colour(c) {
        help = "The pattern. Drag sideways to rotate it, turn the wheel to add or remove hits.";
    }
    void refresh() override {
        const int n = int(editor.find(id + "Steps")->get()), h = int(editor.find(id + "Hits")->get()), r = int(editor.find(id + "Rotate")->get());
        const float phase = editor.synth.shownPhase.load();
        const int now = phase < 0 ? -1 : std::min(n - 1, int(phase * float(n)));
        if (n == count && h == hits && r == rotate && now == at) return;
        count = n, hits = h, rotate = r, at = now;
        repaint();
    }
    void paint(juce::Graphics& g) override {
        const auto order = Rhythm::pattern(std::max(1, count), hits, rotate);
        const float dx = float(getWidth()) / float(std::max(1, count)), gap = std::min(4.f, dx * 0.2f);
        for (int i = 0; i < count; ++i) {
            const Rectangle<float> cell(float(i) * dx + gap / 2, 0, dx - gap, float(getHeight()));
            const bool on = order[size_t(i)] >= 0;
            g.setColour(on ? colour.withAlpha(i == at ? 1.f : 0.75f) : Colour(kLine).withAlpha(i == at ? 1.f : 0.6f));
            g.fillRoundedRectangle(cell.reduced(0, on ? 0.f : float(getHeight()) * 0.22f), 3);
            if (i == at) { g.setColour(Colour(kText)); g.drawRoundedRectangle(cell.reduced(0.7f), 3, 1.4f); }
        }
    }
    void mouseDown(const juce::MouseEvent&) override {
        dragging = true;
        from = rotate;
        editor.remember();
        editor.find(id + "Rotate")->beginChangeGesture();
    }
    void mouseDrag(const juce::MouseEvent& e) override {
        const int moved = juce::roundToInt(float(e.getDistanceFromDragStartX()) * float(count) / float(getWidth()));
        auto* p = editor.find(id + "Rotate");
        p->setValueNotifyingHost(p->convertTo0to1(float(((from + moved) % count + count) % count)));
    }
    void mouseUp(const juce::MouseEvent&) override {
        if (dragging) editor.find(id + "Rotate")->endChangeGesture();
        dragging = false;
    }
    void mouseWheelMove(const juce::MouseEvent&, const juce::MouseWheelDetails& wheel) override {
        if (wheel.deltaY != 0) editor.edit(*editor.find(id + "Hits"), float(std::clamp(hits + (wheel.deltaY > 0 ? 1 : -1), 0, count)));
    }
};

class Envelope final : public Display {
    const std::array<juce::String, 5> ids;
    std::array<float, 5> known{};
public:
    Envelope(Editor& e, std::array<juce::String, 5> names) : Display(e), ids(std::move(names)) { help = "Loudness of a note over time: attack, hold, decay, sustain and release."; }
    void refresh() override {
        std::array<float, 5> now;
        for (size_t i = 0; i < 5; ++i) now[i] = editor.find(ids[i])->get();
        if (now != known) known = now, repaint();
    }
    void paint(juce::Graphics& g) override {
        field(g);
        const auto area = getLocalBounds().toFloat().reduced(12, 12);
        const auto [a, h, d, s, r] = known;
        const float widths[] = {std::sqrt(a), std::sqrt(h), std::sqrt(d), 0.8f, std::sqrt(r)};
        const float unit = area.getWidth() / std::max(4.5f, widths[0] + widths[1] + widths[2] + widths[3] + widths[4]);
        juce::Path line;
        float x = area.getX();
        const float floor = area.getBottom(), top = area.getY(), rest = floor - area.getHeight() * s;
        line.startNewSubPath(x, floor);
        std::array<juce::Point<float>, 4> knots;
        line.lineTo(x += widths[0] * unit, top); knots[0] = {x, top};
        line.lineTo(x += widths[1] * unit, top); knots[1] = {x, top};
        line.lineTo(x += widths[2] * unit, rest); knots[2] = {x, rest};
        line.lineTo(x += widths[3] * unit, rest); knots[3] = {x, rest};
        line.lineTo(x += widths[4] * unit, floor);
        juce::Path fill(line);
        fill.closeSubPath();
        g.setColour(Colour(kMint).withAlpha(0.14f));
        g.fillPath(fill);
        g.setColour(Colour(kMint));
        g.strokePath(line, juce::PathStrokeType(2.f, juce::PathStrokeType::curved));
        for (auto p : knots) g.fillEllipse(p.x - 3, p.y - 3, 6, 6);
    }
};

// A picture of the grain settings: length, density, scatter and stereo width.
class Cloud final : public Display {
    struct Dot { float x, y, age, life, length; };
    std::vector<Dot> dots;
    juce::Random random;
    float due = 0;
    double phase = 0;
public:
    explicit Cloud(Editor& e) : Display(e) {
        help = "A picture of the grains: their length, density, scatter in the source and stereo position.";
        for (int i = 0; i < 40; ++i) advance();
    }
    void advance() {
        const auto value = [&](const char* id) { return editor.find(id)->get(); };
        const float size = value("grainSize") / 1000, width = value("pan"), scatter = std::min(1.f, value("spray") / 4);
        const float now = editor.synth.shownPhase.load();
        phase = now >= 0 ? double(now) : std::fmod(phase + 0.004, 1.0);
        for (due += value("density") / 30; due >= 1; --due) {
            if (dots.size() > 160) break;
            const float x = float(phase) + scatter * (2 * random.nextFloat() - 1);
            dots.push_back({x - std::floor(x), 0.5f + 0.46f * width * (2 * random.nextFloat() - 1), 0, std::max(0.034f, size), 0.012f + 0.16f * size});
        }
        due = std::min(due, 1.f);
        for (auto& d : dots) d.age += 1 / 30.f;
        std::erase_if(dots, [](const Dot& d) { return d.age >= d.life; });
    }
    void refresh() override {
        if (editor.synth.sounding.load() == 0) return;
        advance();
        repaint();
    }
    void paint(juce::Graphics& g) override {
        field(g);
        const auto area = getLocalBounds().toFloat().reduced(10, 10);
        for (const auto& d : dots) {
            const float open = std::sin(juce::MathConstants<float>::pi * std::clamp(d.age / d.life + 0.02f, 0.f, 1.f));
            g.setColour(Colour(kViolet).withAlpha(0.12f + 0.75f * open));
            const float w = std::max(3.f, d.length * area.getWidth());
            const float x = std::min(area.getX() + d.x * area.getWidth(), area.getRight() - w);
            g.fillRoundedRectangle(x, area.getY() + d.y * area.getHeight() - 2, w, 4, 2);
        }
    }
};

class Pads final : public Display {
    std::array<int, 16> known{};
    std::array<float, 16> flash{};
    std::array<juce::String, 16> names;
    int down = -1, ticks = 0;
public:
    explicit Pads(Editor& e) : Display(e) {
        help = "Click a pad to play and edit it. Drop up to eight files on it, they take turns. MIDI notes 36 to 51.";
        for (size_t i = 0; i < 16; ++i) known[i] = editor.synth.hits[i].load();
    }
    Rectangle<int> cell(int pad) const {
        const int w = getWidth() / 4, h = getHeight() / 4;
        return {pad % 4 * w, getHeight() - (pad / 4 + 1) * h, w, h};
    }
    int at(juce::Point<int> p) const {
        for (int i = 0; i < 16; ++i) if (cell(i).contains(p)) return i;
        return -1;
    }
    void padChanged() override { repaint(); }
    void refresh() override {
        bool changed = false;
        for (size_t i = 0; i < 16; ++i) {
            const int now = editor.synth.hits[i].load();
            if (now != known[i]) known[i] = now, flash[i] = 1;
            changed |= flash[i] > 0;
            flash[i] = flash[i] < 0.04f ? 0 : flash[i] * 0.8f;
        }
        if (ticks++ % 8 == 0) for (int i = 0; i < 16; ++i)
            if (auto now = editor.synth.describe(i); now != names[size_t(i)]) names[size_t(i)] = now, changed = true;
        if (changed || ticks % 8 == 0) repaint();
    }
    void paint(juce::Graphics& g) override {
        for (int i = 0; i < 16; ++i) {
            const auto id = "pad" + juce::String(i + 1);
            const auto box = cell(i).reduced(4).toFloat();
            const bool chosen = editor.pad == i;
            g.setColour(Colour(kPanel).interpolatedWith(Colour(kCyan), 0.65f * flash[size_t(i)] + (chosen ? 0.16f : 0.f)));
            g.fillRoundedRectangle(box, 8);
            g.setColour(chosen ? Colour(kCyan) : Colour(kLine).brighter(0.15f));
            g.drawRoundedRectangle(box.reduced(0.7f), 8, chosen ? 2.f : 1.f);
            const auto inner = box.toNearestInt().reduced(10, 7);
            write(g, inner, juce::String(i + 1), 12, Colour(kQuiet), Justification::topLeft, true);
            const int choke = int(editor.synth.find(id + "Choke")->get());
            write(g, inner, choke ? "Choke " + juce::String(choke) : noteName(float(36 + i)), 12, choke ? Colour(kAmber) : Colour(kQuiet), Justification::topRight);
            write(g, inner.translated(0, -2), names[size_t(i)], 14, Colour(kText), Justification::centred, true);
            const int steps = int(editor.synth.find(id + "Steps")->get()), hits = int(editor.synth.find(id + "Hits")->get());
            if (hits == 0) continue;
            const auto order = Rhythm::pattern(steps, hits, int(editor.synth.find(id + "Rotate")->get()));
            const float dx = float(inner.getWidth()) / float(steps);
            for (int k = 0; k < steps; ++k) {
                g.setColour(order[size_t(k)] >= 0 ? Colour(kMint) : Colour(kLine).brighter(0.1f));
                g.fillRect(float(inner.getX()) + float(k) * dx, float(inner.getBottom()) - 4, std::max(1.f, dx - 1.2f), 4.f);
            }
        }
    }
    void mouseDown(const juce::MouseEvent& e) override {
        const int pad = at(e.getPosition());
        if (pad < 0) return;
        editor.choose(pad);
        if (e.mods.isPopupMenu()) return;
        down = pad;
        editor.synth.press(36 + pad, 0.85f);
    }
    void mouseUp(const juce::MouseEvent&) override {
        if (down >= 0) editor.synth.press(36 + down, -1);
        down = -1;
    }
};

class Keyboard final : public Display {
    static constexpr int first = 36, whites = 29;
    int down = -1;
    std::bitset<128> lit;
    static int white(int i) { constexpr int steps[] = {0, 2, 4, 5, 7, 9, 11}; return first + 12 * (i / 7) + steps[i % 7]; }
    float wide() const { return float(getWidth()) / whites; }
    int at(juce::Point<float> p) const {
        if (!getLocalBounds().toFloat().contains(p)) return -1;
        const float x = p.x / wide();
        const int edge = juce::roundToInt(x);
        if (p.y < float(getHeight()) * 0.6f && edge > 0 && edge < whites && white(edge) - white(edge - 1) == 2 && std::abs(x - float(edge)) < 0.3f) return white(edge) - 1;
        return white(std::clamp(int(x), 0, whites - 1));
    }
    void play(int key, float velocity) {
        if (key == down) return;
        if (down >= 0) editor.synth.press(down, -1);
        down = key;
        if (down >= 0) editor.synth.press(down, velocity);
    }
public:
    explicit Keyboard(Editor& e) : Display(e) { help = "Click to play. Lower on a key is louder."; }
    void refresh() override {
        std::bitset<128> now;
        for (int k = 0; k < 128; ++k) now[size_t(k)] = editor.synth.isDown(k);
        if (now != lit) lit = now, repaint();
    }
    void paint(juce::Graphics& g) override {
        const float w = wide(), h = float(getHeight());
        for (int i = 0; i < whites; ++i) {
            g.setColour(lit[size_t(white(i))] ? Colour(kCyan) : Colour(0xffc6d3d9));
            g.fillRoundedRectangle(float(i) * w, 0, w - 1.5f, h, 3);
            if (i % 7 == 0) write(g, Rectangle<float>(float(i) * w, h - 16, w, 15).toNearestInt(), "C" + juce::String(2 + i / 7), 11, Colour(kPanel), Justification::centred, true);
        }
        for (int i = 1; i < whites; ++i) if (white(i) - white(i - 1) == 2) {
            g.setColour(lit[size_t(white(i) - 1)] ? Colour(kMint) : Colour(kPanel));
            g.fillRoundedRectangle((float(i) - 0.3f) * w, 0, 0.6f * w, h * 0.6f, 2.5f);
        }
    }
    void mouseDown(const juce::MouseEvent& e) override { play(at(e.position), std::clamp(0.35f + 0.65f * e.position.y / float(getHeight()), 0.1f, 1.f)); }
    void mouseDrag(const juce::MouseEvent& e) override { play(at(e.position), 0.8f); }
    void mouseUp(const juce::MouseEvent&) override { play(-1, 0); }
};
} // namespace

// ---------------------------------------------------------------------- look
Style::Style() {
    using namespace juce;
    setColour(TextButton::textColourOffId, Colour(kText));
    setColour(TextButton::textColourOnId, Colour(kBack));
    setColour(ComboBox::textColourId, Colour(kText));
    setColour(PopupMenu::backgroundColourId, Colour(kPanel));
    setColour(PopupMenu::textColourId, Colour(kText));
    setColour(PopupMenu::highlightedBackgroundColourId, Colour(kCyan).withAlpha(0.22f));
    setColour(PopupMenu::highlightedTextColourId, Colour(kText));
    setColour(TextEditor::backgroundColourId, Colour(kBack));
    setColour(TextEditor::textColourId, Colour(kText));
    setColour(TextEditor::outlineColourId, Colour(kCyan));
    setColour(TextEditor::focusedOutlineColourId, Colour(kCyan));
    setColour(TextEditor::highlightColourId, Colour(kCyan).withAlpha(0.35f));
}
void Style::drawButtonBackground(juce::Graphics& g, juce::Button& b, const juce::Colour&, bool over, bool down) {
    const auto box = b.getLocalBounds().toFloat().reduced(0.5f);
    const float round = std::min(6.f, box.getHeight() / 3);
    g.setColour(b.getToggleState() ? Colour(kCyan) : Colour(0xff17232d).brighter(down ? 0.25f : over ? 0.12f : 0.f));
    g.fillRoundedRectangle(box, round);
    g.setColour(b.getToggleState() ? Colour(kCyan) : b.hasKeyboardFocus(false) ? Colour(kCyan).withAlpha(0.7f) : Colour(kLine).brighter(0.1f));
    g.drawRoundedRectangle(box, round, 1);
}
void Style::drawComboBox(juce::Graphics& g, int w, int h, bool, int, int, int, int, juce::ComboBox& b) {
    const Rectangle<float> box(0.5f, 0.5f, float(w) - 1, float(h) - 1);
    g.setColour(Colour(0xff17232d).brighter(b.isMouseOver(true) ? 0.12f : 0.f));
    g.fillRoundedRectangle(box, 6);
    g.setColour(b.hasKeyboardFocus(true) ? Colour(kCyan).withAlpha(0.7f) : Colour(kLine).brighter(0.1f));
    g.drawRoundedRectangle(box, 6, 1);
}
void Style::positionComboBoxText(juce::ComboBox& b, juce::Label& label) {
    label.setBounds(b.getLocalBounds().reduced(2, 0));
    label.setJustificationType(Justification::centred);
    label.setFont(juce::FontOptions(13.f, juce::Font::bold));
    label.setMinimumHorizontalScale(0.7f);
}

// ---------------------------------------------------------------------- one parameter
Field::Field(Editor& e, juce::String name, uint32_t c) : id(std::move(name)), editor(e), colour(c) {
    dial.colour = colour;
    dial.setSliderStyle(juce::Slider::RotaryHorizontalVerticalDrag);
    dial.setTextBoxStyle(juce::Slider::NoTextBox, true, 0, 0);
    dial.setMouseDragSensitivity(180);
    dial.onDragStart = [this] { editor.remember(); parameter->beginChangeGesture(); };
    dial.onDragEnd = [this] { parameter->endChangeGesture(); };
    dial.onValueChange = [this] {
        if (dial.isMouseButtonDown()) parameter->setValueNotifyingHost(parameter->convertTo0to1(float(dial.getValue())));
        else set(float(dial.getValue()));
        refresh();
    };
    dial.secondary = [this] { type(); };
    dial.textFromValueFunction = [this](double v) { return parameter ? parameter->text(float(v)) : juce::String(v); };
    toggle.onClick = [this] { set(parameter->get() > 0.5f ? 0.f : 1.f); };
    menu.onChange = [this] { set(parameter->range.start + float(menu.getSelectedItemIndex())); };
    bind(e.pad);
}

void Field::bind(int) {
    parameter = editor.find(id);
    jassert(parameter);
    entry.reset();
    const auto& p = *parameter;
    dial.setNormalisableRange({double(p.range.start), double(p.range.end), double(p.range.interval), double(p.range.skew)});
    dial.setDoubleClickReturnValue(true, double(p.initial), juce::ModifierKeys::noModifiers);
    dial.centred = p.range.start < 0 && p.range.end > 0;
    for (auto* c : std::initializer_list<juce::Component*>{&dial, &toggle, &menu}) c->setTitle(p.getName(100)), c->setHelpText(p.look.help);
    if (p.isToggle()) addAndMakeVisible(toggle);
    else if (p.isChoice()) {
        if (menu.getNumItems() == 0) menu.addItemList(p.look.choices, 1);
        addAndMakeVisible(menu);
    } else addAndMakeVisible(dial);
    shown = {};
    refresh();
}

void Field::refresh() {
    const float v = parameter->get();
    if (!dial.isMouseButtonDown()) dial.setValue(v, juce::dontSendNotification);
    const auto now = parameter->text(v);
    if (now == shown) return;
    shown = now;
    toggle.setButtonText(now);
    toggle.setToggleState(parameter->isToggle() && v > 0.5f, juce::dontSendNotification);
    if (parameter->isChoice()) menu.setSelectedItemIndex(juce::roundToInt(v - parameter->range.start), juce::dontSendNotification);
    repaint();
}

void Field::set(float v) { editor.edit(*parameter, v); refresh(); }

void Field::resized() {
    const auto all = getLocalBounds();
    if (getWidth() > 2 * getHeight()) {  // one line: dial, then label above value
        dial.setBounds(all.withWidth(getHeight()).reduced(4));
        return;
    }
    dial.setBounds(all.withTrimmedTop(18).withTrimmedBottom(18));
    const int w = std::min(getWidth() - 6, 92);
    toggle.setBounds(all.withSizeKeepingCentre(std::min(w, 52), 26));
    menu.setBounds(all.withSizeKeepingCentre(w, 28));
}

void Field::paint(juce::Graphics& g) {
    if (getWidth() > 2 * getHeight()) {
        const auto side = getLocalBounds().withTrimmedLeft(getHeight() + 2);
        write(g, side.withTrimmedBottom(getHeight() / 2).translated(0, 3), parameter->label, 12, Colour(kQuiet), Justification::centredLeft);
        write(g, side.withTrimmedTop(getHeight() / 2).translated(0, -3), shown, 14, Colour(kText), Justification::centredLeft, true);
        return;
    }
    write(g, getLocalBounds().removeFromTop(18), parameter->label, 13, Colour(kText), Justification::centred, true);
    if (!parameter->isChoice()) write(g, getLocalBounds().removeFromBottom(18), shown, 13, colour);
}

void Field::mouseDown(const juce::MouseEvent& e) { if (e.mods.isPopupMenu() && !parameter->isChoice()) type(); }
void Field::mouseDoubleClick(const juce::MouseEvent&) { if (!parameter->isChoice()) type(); }

void Field::type() {
    entry = std::make_unique<juce::TextEditor>();
    addAndMakeVisible(*entry);
    entry->setBounds(getWidth() > 2 * getHeight() ? getLocalBounds().withTrimmedLeft(getHeight()).reduced(0, 9) : getLocalBounds().removeFromBottom(24));
    entry->setJustification(Justification::centred);
    entry->setFont(juce::FontOptions(13.f));
    entry->setText(shown, false);
    entry->selectAll();
    entry->grabKeyboardFocus();
    auto close = [self = juce::Component::SafePointer<Field>(this)](bool keep) {
        if (!self || !self->entry) return;
        const auto typed = self->entry->getText();
        const auto old = std::shared_ptr<juce::TextEditor>(self->entry.release());
        old->setVisible(false);
        juce::MessageManager::callAsync([old] {});  // it is still handling this event
        if (keep && typed.containsAnyOf("0123456789")) self->set(self->parameter->parse(typed));
    };
    entry->onReturnKey = [close] { close(true); };
    entry->onEscapeKey = [close] { close(false); };
    entry->onFocusLost = [close] { close(true); };
}

void Field::Dial::paint(juce::Graphics& g) {
    const float side = float(std::min(getWidth(), getHeight())), radius = side / 2 - 3;
    const auto middle = getLocalBounds().toFloat().getCentre();
    constexpr float sweep = 2.45f;
    const float at = float(valueToProportionOfLength(getValue())), angle = (2 * at - 1) * sweep;
    const float zero = centred ? (2 * float(valueToProportionOfLength(0)) - 1) * sweep : -sweep;
    const auto arc = [&](float a, float b, Colour c) {
        juce::Path path;
        path.addCentredArc(middle.x, middle.y, radius, radius, 0, std::min(a, b), std::max(a, b), true);
        g.setColour(c);
        g.strokePath(path, juce::PathStrokeType(3.6f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
    };
    arc(-sweep, sweep, Colour(kLine));
    arc(zero, angle, colour);
    const float r = radius - 5;
    g.setGradientFill({Colour(0xff273843).brighter(isMouseOverOrDragging() ? 0.15f : 0.f), middle.x, middle.y - r, Colour(0xff10171e), middle.x, middle.y + r, false});
    g.fillEllipse(middle.x - r, middle.y - r, 2 * r, 2 * r);
    if (hasKeyboardFocus(false)) { g.setColour(colour.withAlpha(0.6f)); g.drawEllipse(middle.x - r, middle.y - r, 2 * r, 2 * r, 1); }
    g.setColour(Colour(kText));
    const float s = std::sin(angle), c = std::cos(angle);
    g.drawLine(middle.x + 0.45f * r * s, middle.y - 0.45f * r * c, middle.x + 0.92f * r * s, middle.y - 0.92f * r * c, 2.2f);
}

// ---------------------------------------------------------------------- window
Editor::Editor(Instrument& processor) : AudioProcessorEditor(processor), synth(processor), design(processor.design()), factory(processor.presets()), canvas(*this) {
    const float zoom = synth.zoom.load();  // resized() below stores a new one
    setLookAndFeel(&*style);
    setOpaque(true);
    setWantsKeyboardFocus(true);
    addAndMakeVisible(canvas);
    int x = 268;
    const auto put = [&](juce::TextButton& b, int w, std::function<void()> action, const char* help) {
        canvas.addAndMakeVisible(b);
        b.setBounds(x, 16, w, 32);
        b.setHelpText(help);
        b.onClick = std::move(action);
        x += w + 6;
    };
    put(previous, 28, [this] { step(-1); }, "Previous preset");
    put(name, 206, [this] { presetMenu(); }, "Choose, save or load a preset");
    put(next, 28, [this] { step(1); }, "Next preset");
    put(varied, 54, [this] { vary(); }, "Moves the sound a little in a random direction. The tuning stays.");
    put(undoButton, 58, [this] { history(false); }, "Takes back the last change of the controls");
    put(redoButton, 58, [this] { history(true); }, "Repeats the change that was taken back");
    for (const auto& group : design.groups) {
        if (group.ids.empty()) continue;
        const int columns = group.columns, rows = (int(group.ids.size()) + columns - 1) / columns;
        const int width = (group.area.getWidth() - 12) / columns, top = group.area.getBottom() - rows * kRow - 2;
        for (int i = 0; i < int(group.ids.size()); ++i)
            field(group.ids[size_t(i)], group.colour, {group.area.getX() + 6 + i % columns * width, top + i / columns * kRow, width, kRow - 4});
    }
    synth.displays(*this);
    if (!design.keyboard.isEmpty()) show(std::make_unique<Keyboard>(*this), design.keyboard);
    setResizable(true, true);
    if (auto* limits = getConstrainer()) limits->setFixedAspectRatio(double(design.width) / design.height);
    setResizeLimits(design.width * 6 / 10, design.height * 6 / 10, design.width * 2, design.height * 2);
    setSize(juce::roundToInt(float(design.width) * zoom), juce::roundToInt(float(design.height) * zoom));
    timerCallback();
    startTimerHz(30);
}
Editor::~Editor() { stopTimer(); setLookAndFeel(nullptr); }

void Editor::resized() {
    const float zoom = float(getWidth()) / float(design.width);
    synth.zoom.store(zoom);
    canvas.setBounds(0, 0, design.width, design.height);
    canvas.setTransform(juce::AffineTransform::scale(zoom));
}

Field& Editor::field(const juce::String& id, uint32_t colour, Rectangle<int> area) {
    auto& f = fields.emplace_back(*this, id, colour);
    canvas.addAndMakeVisible(f);
    f.setBounds(area);
    return f;
}
void Editor::show(std::unique_ptr<Display> drawing, Rectangle<int> area) {
    canvas.addAndMakeVisible(*drawing);
    drawing->setBounds(area);
    drawing->setTitle(drawing->help);
    drawings.push_back(std::move(drawing));
}
void Editor::wave(Rectangle<int> area, int group, juce::String start, juce::String end) {
    show(std::make_unique<Wave>(*this, group, start, end), area);
    const bool below = group < 0;
    int x = below ? area.getX() : area.getRight() - 136;
    const auto put = [&](juce::TextButton& b, int w, std::function<void()> action, const char* help) {
        canvas.addAndMakeVisible(b);
        b.setBounds(x, below ? area.getBottom() + 10 : area.getY() - 23, w, below ? 28 : 20);
        b.setHelpText(help);
        b.onClick = std::move(action);
        x += w + 6;
    };
    if (below) put(slicer, 118, [this] { browse(true); }, "Cuts a loop at its onsets and spreads the pieces over the pads");
    put(load, 72, [this] { browse(false); }, "Loads WAV, AIFF or FLAC files, up to 30 seconds each");
    put(clear, 58, [this] { setFiles(fileGroup(), {}); }, "Returns to the built-in sound");
}
void Editor::samplePicker(Rectangle<int> area, int group, const juce::String& label, const juce::String& hint) {
    struct Picker final : Display, juce::FileDragAndDropTarget {
        int group;
        juce::TextButton open, remove{"Clear"};
        juce::String name;
        Picker(Editor& e, int g, const juce::String& title, const juce::String& info)
            : Display(e), group(g), open(title) {
            help = info;
            open.setHelpText(info);
            open.onClick = [this] { editor.browse(false, group); };
            remove.onClick = [this] { editor.setFiles(group, {}); };
            addAndMakeVisible(open);
            addAndMakeVisible(remove);
        }
        bool isInterestedInFileDrag(const juce::StringArray& files) override { return files.size() == 1; }
        void filesDropped(const juce::StringArray& paths, int, int) override {
            editor.setFiles(group, {juce::File(paths[0])});
        }
        void resized() override {
            auto row = getLocalBounds().removeFromTop(26);
            remove.setBounds(row.removeFromRight(54));
            open.setBounds(row.withTrimmedRight(4));
        }
        void paint(juce::Graphics& g) override {
            write(g, getLocalBounds().withTrimmedTop(28), name, 12, Colour(kQuiet), Justification::centred);
        }
        void refresh() override {
            const auto s = editor.synth.shown(group);
            const auto text = s ? s->name : juce::String("None");
            if (name != text) { name = text; repaint(); }
        }
    };
    show(std::make_unique<Picker>(*this, group, label, hint), area);
}
void Editor::lane(Rectangle<int> area, juce::String rhythm, juce::String depth, uint32_t colour) {
    if (rhythm.contains("#")) { show(std::make_unique<Lane>(*this, rhythm, colour), area); return; }
    int x = area.getX() + 84;
    for (const auto& id : {depth, rhythm + "Steps", rhythm + "Hits", rhythm + "Rotate"}) {
        if (id.isNotEmpty()) field(id, colour, {x, area.getY() + 1, 112, area.getHeight() - 2});
        x += 114;
    }
    show(std::make_unique<Lane>(*this, rhythm, colour), {x + 4, area.getY() + 8, area.getRight() - x - 14, area.getHeight() - 16});
}
void Editor::envelope(Rectangle<int> area, std::array<juce::String, 5> ids) { show(std::make_unique<Envelope>(*this, std::move(ids)), area); }
void Editor::cloud(Rectangle<int> area) { show(std::make_unique<Cloud>(*this), area); }
void Editor::pads(Rectangle<int> area) { show(std::make_unique<Pads>(*this), area); }

void Editor::Canvas::paint(juce::Graphics& g) {
    const auto& e = editor;
    write(g, {18, 10, 240, 18}, "TAPEMOUTH", 11, Colour(kQuiet), Justification::centredLeft, true);
    write(g, {18, 26, 246, 28}, e.synth.title, 23, Colour(kText), Justification::centredLeft, true);
    for (const auto& group : e.design.groups) {
        g.setColour(Colour(kPanel));
        g.fillRoundedRectangle(group.area.toFloat(), 9);
        g.setColour(Colour(kLine));
        g.drawRoundedRectangle(group.area.toFloat().reduced(0.5f), 9, 1);
        const bool strip = group.area.getHeight() < 60;
        auto title = strip ? group.area.withTrimmedLeft(16) : group.area.withHeight(kTitle).withTrimmedLeft(14);
        juce::String s(group.title);
        if (s == "Selected pad") s = "Pad " + juce::String(e.pad + 1) + "   /   " + noteName(float(36 + e.pad));
        write(g, title, s, 14, Colour(group.colour), Justification::centredLeft, true);
    }
    const int right = getWidth() - 16;
    write(g, {right - 124, 12, 124, 18}, juce::String(e.shownVoices) + (e.shownVoices == 1 ? " voice" : " voices"), 12, Colour(kQuiet), Justification::centredRight);
    const float db = juce::Decibels::gainToDecibels(e.shownMeter, -60.f);
    for (int i = 0; i < 20; ++i) {
        const bool on = db > -60 + 3 * float(i);
        g.setColour(on ? Colour(i >= 18 ? kAmber : kMint) : Colour(kLine));
        g.fillRoundedRectangle(float(right - 120 + 6 * i), 34, 4, 13, 1);
    }
    const bool message = e.status.isNotEmpty();
    write(g, {18, getHeight() - 26, getWidth() - 60, 20}, message ? e.status : e.hint, 13, Colour(message ? kAmber : kQuiet), Justification::centredLeft);
}

void Editor::timerCallback() {
    for (auto& f : fields) f.refresh();
    for (auto& d : drawings) d->refresh();
    auto preset = synth.presetName();
    if (preset.isEmpty()) preset = "Presets";
    if (name.getButtonText() != preset) name.setButtonText(preset);
    undoButton.setEnabled(!undo.empty());
    redoButton.setEnabled(!redo.empty());
    const float peak = synth.meter.load();
    const int voices = synth.sounding.load();
    if (std::abs(peak - shownMeter) > 0.0005f || voices != shownVoices) {
        shownMeter = peak, shownVoices = voices;
        canvas.repaint(canvas.getWidth() - 150, 8, 150, 44);
    }
    juce::String now = "Double-click a dial to reset it, right-click to type a value.";
    if (canvas.isMouseOver(true))
        for (auto* c = canvas.getComponentAt(canvas.getMouseXYRelative()); c && c != &canvas; c = c->getParentComponent()) {
            if (auto* f = dynamic_cast<Field*>(c)) { now = f->parameter->getName(100) + ":  " + f->parameter->look.help; break; }
            if (auto* d = dynamic_cast<Display*>(c)) { now = d->help; break; }
            if (auto* b = dynamic_cast<juce::TextButton*>(c); b && b->getHelpText().isNotEmpty()) { now = b->getHelpText(); break; }
        }
    const bool over = statusTicks && --statusTicks == 0;
    if (over) status.clear();
    if (over || now != hint) hint = now, canvas.repaint(0, canvas.getHeight() - 28, canvas.getWidth(), 28);
}

void Editor::tell(const juce::String& s) { status = s; statusTicks = 150; canvas.repaint(); }

void Editor::choose(int index) {
    if (pad == index) return;
    pad = index;
    for (auto& f : fields) if (f.id.contains("#")) f.bind(pad);
    for (auto& d : drawings) d->padChanged(), d->refresh();
    canvas.repaint();
}

void Editor::setFiles(int group, const juce::Array<juce::File>& files) {
    const auto problem = synth.replace(group, files);
    tell(problem.isNotEmpty() ? problem : files.isEmpty() ? "Built-in sound" : "Loaded " + synth.describe(group));
}
void Editor::filesDropped(const juce::StringArray& paths, int x, int y) {
    juce::Array<juce::File> files;
    for (const auto& path : paths) files.add(juce::File(path));
    if (synth.groups > 1)
        for (auto& d : drawings) if (auto* grid = dynamic_cast<Pads*>(d.get()))
            if (const int target = grid->at(grid->getLocalPoint(this, juce::Point<int>(x, y))); target >= 0) choose(target);
    setFiles(fileGroup(), files);
}
void Editor::browse(bool slices, int group) {
    if (group < 0) group = fileGroup();
    using F = juce::FileBrowserComponent;
    chooser = std::make_unique<juce::FileChooser>(slices ? "Choose a loop to slice" : "Choose recordings", juce::File{}, "*.wav;*.aif;*.aiff;*.flac");
    chooser->launchAsync(F::openMode | F::canSelectFiles | (!slices && synth.capacity(group) > 1 ? F::canSelectMultipleItems : 0),
                         [self = juce::Component::SafePointer<Editor>(this), slices, group](const auto& dialog) {
        if (!self || dialog.getResults().isEmpty()) return;
        if (slices) self->tell(self->synth.slice(dialog.getResult()));
        else self->setFiles(group, dialog.getResults());
    });
}

// ---------------------------------------------------------------------- changes
Editor::Values Editor::values() const {
    Values all;
    for (auto& c : synth.controls) all.push_back(c.parameter->get());
    return all;
}
void Editor::remember() {
    undo.push_back(values());
    if (undo.size() > 64) undo.erase(undo.begin());
    redo.clear();
}
void Editor::edit(Parameter& p, float value) {
    if (value == p.get()) return;
    remember();
    p.beginChangeGesture();
    p.setValueNotifyingHost(p.convertTo0to1(value));
    p.endChangeGesture();
}
void Editor::restore(const Values& wanted) {
    for (size_t i = 0; i < wanted.size(); ++i) {
        auto& p = *synth.controls[i].parameter;
        if (p.get() == wanted[i]) continue;
        p.beginChangeGesture();
        p.setValueNotifyingHost(p.convertTo0to1(wanted[i]));
        p.endChangeGesture();
    }
}
void Editor::history(bool forward) {
    auto &from = forward ? redo : undo, &to = forward ? undo : redo;
    if (from.empty()) return;
    to.push_back(values());
    const auto wanted = std::move(from.back());
    from.pop_back();
    restore(wanted);
}
void Editor::vary() {
    remember();
    auto& random = juce::Random::getSystemRandom();
    bool moved = false;
    for (int tries = 0; tries < 50 && !moved; ++tries)  // few controls at their limits may all stay where they are
        for (auto& c : synth.controls) {
            auto& p = *c.parameter;
            const auto& id = p.paramID;
            if (p.stepped() || !p.look.smooth || id == "level" || id == "frequency" || id == "bpm" || id.endsWithIgnoreCase("pitch")) continue;
            if (id.startsWith("pad") && (p.get() == p.initial || random.nextFloat() < 0.5f)) continue;
            const float before = p.get();
            const float v = std::clamp(p.convertTo0to1(before) + 0.16f * (2 * random.nextFloat() - 1), 0.f, 1.f);
            p.beginChangeGesture();
            p.setValueNotifyingHost(v);
            p.endChangeGesture();
            moved |= p.get() != before;
        }
}
void Editor::step(int by) {
    if (factory.empty()) return;
    const int count = int(factory.size());
    int now = by > 0 ? -1 : 0;
    for (int i = 0; i < count; ++i) if (juce::String(factory[size_t(i)].name).endsWith("/" + synth.presetName()) && synth.presetName().isNotEmpty()) now = i;
    remember();
    synth.apply(factory[size_t((now + by + count) % count)]);
}
void Editor::presetMenu() {
    juce::PopupMenu menu;
    std::vector<std::pair<juce::String, juce::PopupMenu>> groups;
    const auto current = synth.presetName();
    for (int i = 0; i < int(factory.size()); ++i) {
        const juce::String full(factory[size_t(i)].name), group = full.upToFirstOccurrenceOf("/", false, false), own = full.fromFirstOccurrenceOf("/", false, false);
        if (groups.empty() || groups.back().first != group) groups.emplace_back(group, juce::PopupMenu());
        groups.back().second.addItem(i + 1, own, true, own == current);
    }
    for (auto& [group, items] : groups) {
        menu.addSectionHeader(group);
        for (juce::PopupMenu::MenuItemIterator it(items); it.next();) menu.addItem(it.getItem());
    }
    menu.addSeparator();
    menu.addItem(1001, "Save Preset...");
    menu.addItem(1002, "Load Preset...");
    menu.setLookAndFeel(&*style);
    menu.showMenuAsync(juce::PopupMenu::Options().withTargetComponent(name), [self = juce::Component::SafePointer<Editor>(this)](int id) {
        if (!self || !id) return;
        if (id > 1000) { self->presetFile(id == 1001); return; }
        self->remember();
        self->synth.apply(self->factory[size_t(id - 1)]);
    });
}
void Editor::presetFile(bool save) {
    using F = juce::FileBrowserComponent;
    chooser = std::make_unique<juce::FileChooser>(save ? "Save preset" : "Load preset", juce::File{}, "*.tmpreset");
    chooser->launchAsync(F::canSelectFiles | (save ? F::saveMode | F::warnAboutOverwriting : F::openMode),
                         [self = juce::Component::SafePointer<Editor>(this), save](const juce::FileChooser& dialog) {
        auto file = dialog.getResult();
        if (!self || file == juce::File{}) return;
        juce::MemoryBlock data;
        if (save) {
            if (!file.hasFileExtension("tmpreset")) {
                file = file.withFileExtension("tmpreset");
                if (file.exists()) { self->tell("Choose the existing .tmpreset file to overwrite it"); return; }
            }
            self->synth.namePreset(file.getFileNameWithoutExtension());
            self->synth.getStateInformation(data);
            self->tell(file.replaceWithData(data.getData(), data.getSize()) ? "Saved " + file.getFileName() : "Could not save " + file.getFileName());
            return;
        }
        if (file.getSize() > 13 * 1024 * 1024 || !file.loadFileAsData(data)
            || juce::MemoryInputStream(data, false).readString() != "Tapemouth/1/" + self->synth.title) {
            self->tell("This is not a preset of " + self->synth.title);
            return;
        }
        self->remember();
        self->synth.setStateInformation(data.getData(), int(data.getSize()));
        self->synth.namePreset(file.getFileNameWithoutExtension());
        self->tell("Loaded " + file.getFileName());
    });
}
bool Editor::keyPressed(const juce::KeyPress& k) {
    if (k.getModifiers().isCommandDown() && k.getKeyCode() == 'Z') { history(k.getModifiers().isShiftDown()); return true; }
    return false;
}

juce::AudioProcessorEditor* Instrument::createEditor() { return new Editor(*this); }

} // namespace tapemouth

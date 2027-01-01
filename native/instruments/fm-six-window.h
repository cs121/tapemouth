// The window of FM Six, included by fm-six.cpp.

// Where the operators of an algorithm stand: what is heard in the bottom row, what moves it above.
struct Places {
    std::array<float, kOperators> x{};
    std::array<int, kOperators> row{};
    float columns = 1;
    int rows = 1;
    explicit Places(const Algorithm& a) {
        const auto moved = [&](int from) { for (int i = 0; i < kOperators; ++i) if (a.moves[size_t(i)] >> from & 1) return i; return -1; };
        float next = 0;
        const auto place = [&](const auto& self, int i, int height) -> void {
            row[size_t(i)] = height, rows = std::max(rows, height + 1);
            const float from = next;
            for (int j = i + 1; j < kOperators; ++j) if (moved(j) == i) self(self, j, height + 1);
            if (next == from) next += 1;
            x[size_t(i)] = (from + next - 1) / 2;
        };
        for (int i = 0; i < kOperators; ++i) if (a.heard >> i & 1) place(place, i, 0);
        columns = next;
        for (int j = 0; j < kOperators; ++j) {  // over the middle of everything it moves
            float sum = 0;
            int n = 0;
            for (int i = 0; i < kOperators; ++i) if (a.moves[size_t(i)] >> j & 1) sum += x[size_t(i)], ++n;
            if (n > 1) x[size_t(j)] = sum / float(n);
        }
    }
    juce::Rectangle<float> box(int i, juce::Rectangle<float> area, float w, float h) const {
        const float wide = std::min(area.getWidth() / columns, w * 1.55f), tall = std::min(area.getHeight() / float(rows), h * 1.6f);
        const float left = area.getCentreX() - wide * columns / 2, low = area.getCentreY() + tall * float(rows) / 2;
        return {left + wide * (x[size_t(i)] + 0.5f) - w / 2, low - tall * (float(row[size_t(i)]) + 0.5f) - h / 2, w, h};
    }
};
void drawWires(juce::Graphics& g, const Algorithm& a, const std::array<juce::Rectangle<float>, kOperators>& box, float thick) {
    for (int i = 0; i < kOperators; ++i) for (int j = 0; j < kOperators; ++j) if (a.moves[size_t(i)] >> j & 1) {
        const auto from = box[size_t(j)], to = box[size_t(i)];
        const float middle = (from.getBottom() + to.getY()) / 2;
        juce::Path p;
        p.startNewSubPath(from.getCentreX(), from.getBottom()), p.lineTo(from.getCentreX(), middle), p.lineTo(to.getCentreX(), middle), p.lineTo(to.getCentreX(), to.getY());
        g.strokePath(p, juce::PathStrokeType(thick));
    }
    const auto from = box[size_t(a.loopFrom)], to = box[size_t(a.loopTo)];
    const float out = from.getRight() + from.getWidth() * 0.24f, up = to.getY() - to.getHeight() * 0.22f;
    juce::Path p;
    p.startNewSubPath(from.getRight(), from.getCentreY()), p.lineTo(out, from.getCentreY()), p.lineTo(out, up), p.lineTo(to.getCentreX(), up), p.lineTo(to.getCentreX(), to.getY());
    g.strokePath(p, juce::PathStrokeType(thick));
}

struct Machine final : Display {
    FmSix& synth;
    int algorithm = -1, chosen = -1, held = -1;
    float start = 0;
    std::array<float, kOperators> level{}, on{}, lit{};
    explicit Machine(Editor& e) : Display(e), synth(static_cast<FmSix&>(e.synth)) {
        help = "Click an operator to work on it, drag it up or down for its level. A double-click turns it off. What stands at the bottom is heard, what stands above shapes it.";
    }
    std::array<juce::Rectangle<float>, kOperators> boxes() const {
        const Places places(kTable[size_t(std::max(0, algorithm))]);
        std::array<juce::Rectangle<float>, kOperators> all;
        for (int i = 0; i < kOperators; ++i) all[size_t(i)] = places.box(i, getLocalBounds().toFloat().reduced(12, 12), 42, 34);
        return all;
    }
    Parameter& of(int i, const char* what) const { return *editor.find("op" + juce::String(i + 1) + what); }
    void refresh() override {
        bool changed = false;
        const auto keep = [&](auto& known, auto now) { if (known != now) known = now, changed = true; };
        keep(algorithm, int(editor.find("algorithm")->get())), keep(chosen, editor.pad);
        for (int i = 0; i < kOperators; ++i) {
            keep(level[size_t(i)], of(i, "Level").get()), keep(on[size_t(i)], of(i, "On").get());
            keep(lit[size_t(i)], std::round(40 * std::sqrt(std::min(1.f, synth.glow[size_t(i)].load()))) / 40);
        }
        if (changed) repaint();
    }
    void paint(juce::Graphics& g) override {
        field(g);
        if (algorithm < 0) return;
        const auto& a = kTable[size_t(algorithm)];
        const auto all = boxes();
        g.setColour(juce::Colour(kQuiet).withAlpha(0.7f));
        drawWires(g, a, all, 1.5f);
        for (int i = 0; i < kOperators; ++i) {
            const auto b = all[size_t(i)];
            const bool active = on[size_t(i)] > 0.5f && level[size_t(i)] > 0;
            const auto colour = juce::Colour(a.heard >> i & 1 ? kCyan : kAmber).withMultipliedAlpha(active ? 1.f : 0.35f);
            g.setColour(juce::Colour(kPanel)), g.fillRoundedRectangle(b, 5);
            if (active) g.setColour(colour.withAlpha(0.14f + 0.6f * lit[size_t(i)])), g.fillRoundedRectangle(b.withTrimmedTop(b.getHeight() * (1 - level[size_t(i)] / 99)), 5);
            g.setColour(i == chosen ? juce::Colour(kText) : colour), g.drawRoundedRectangle(b, 5, i == chosen ? 2.4f : 1.2f);
            write(g, b.toNearestInt(), juce::String(i + 1), 17, juce::Colour(active ? kText : kQuiet), juce::Justification::centred, true);
        }
    }
    int at(juce::Point<float> p) const { const auto all = boxes(); for (int i = 0; i < kOperators; ++i) if (all[size_t(i)].expanded(4).contains(p)) return i; return -1; }
    void mouseDown(const juce::MouseEvent& e) override {
        held = at(e.position);
        if (held < 0) return;
        editor.choose(held), start = of(held, "Level").get();
        refresh();
    }
    void mouseDrag(const juce::MouseEvent& e) override {
        if (held < 0) return;
        if (!e.mouseWasDraggedSinceMouseDown()) return;
        editor.edit(of(held, "Level"), std::clamp(start - 0.5f * float(e.getDistanceFromDragStartY()), 0.f, 99.f));
        refresh();
    }
    void mouseDoubleClick(const juce::MouseEvent& e) override { if (const int i = at(e.position); i >= 0) editor.remember(), editor.edit(of(i, "On"), of(i, "On").get() > 0.5f ? 0.f : 1.f), refresh(); }
};

struct Algorithms final : Display {
    int shown = -1, second = -1;
    bool blending = false;
    explicit Algorithms(Editor& e) : Display(e) { help = "All 32 algorithms. Click one to use it. A click with the right button makes it the goal of Morph."; }
    juce::Rectangle<int> cell(int i) const { const int w = getWidth() / 8, h = getHeight() / 4; return juce::Rectangle<int>(i % 8 * w, i / 8 * h, w, h).reduced(2); }
    void refresh() override {
        const int a = int(editor.find("algorithm")->get()), b = int(editor.find("morphTo")->get());
        const bool c = editor.find("morph")->get() > 0;
        if (a != shown || b != second || c != blending) shown = a, second = b, blending = c, repaint();
    }
    void paint(juce::Graphics& g) override {
        for (int i = 0; i < kAlgorithms; ++i) {
            const auto box = cell(i);
            const bool on = i == shown, goal = blending && i == second;
            g.setColour(on ? juce::Colour(kCyan).withAlpha(0.2f) : juce::Colour(kField)), g.fillRoundedRectangle(box.toFloat(), 5);
            g.setColour(juce::Colour(on ? kCyan : goal ? kViolet : kLine)), g.drawRoundedRectangle(box.toFloat().reduced(0.5f), 5, on || goal ? 1.8f : 1.f);
            write(g, box.withTrimmedLeft(4).withHeight(13), juce::String(i + 1), 10, juce::Colour(on ? kText : kQuiet), juce::Justification::centredLeft, true);
            const auto& a = kTable[size_t(i)];
            const Places places(a);
            std::array<juce::Rectangle<float>, kOperators> all;
            for (int k = 0; k < kOperators; ++k) all[size_t(k)] = places.box(k, box.toFloat().withTrimmedLeft(13).withTrimmedRight(3).reduced(1, 4), 5, 5);
            g.setColour(juce::Colour(kQuiet).withAlpha(on ? 1.f : 0.6f)), drawWires(g, a, all, 0.9f);
            for (int k = 0; k < kOperators; ++k) g.setColour(juce::Colour(a.heard >> k & 1 ? kCyan : kAmber).withAlpha(on ? 1.f : 0.75f)), g.fillRect(all[size_t(k)]);
        }
    }
    void mouseDown(const juce::MouseEvent& e) override {
        for (int i = 0; i < kAlgorithms; ++i) if (cell(i).contains(e.getPosition())) editor.remember(), editor.edit(*editor.find(e.mods.isPopupMenu() ? "morphTo" : "algorithm"), float(i));
        refresh();
    }
};

// Four points to drag: sideways for the time, up and down for the height.
struct Steps final : Display {
    const juce::String id;
    const uint32_t colour;
    std::array<float, 8> known{};
    int held = -1, over = -1;
    Steps(Editor& e, juce::String name, uint32_t c, const char* what) : Display(e), id(std::move(name)), colour(c) { help = what; }
    Parameter& of(const char* what, int k) const { return *editor.find(id + what + juce::String(k + 1)); }
    void padChanged() override { refresh(); }
    void refresh() override {
        std::array<float, 8> now;
        for (int k = 0; k < 4; ++k) now[size_t(k)] = of("Rate", k).get(), now[size_t(k) + 4] = of("Goal", k).get();
        if (now != known) known = now, repaint();
    }
    juce::Rectangle<float> area() const { return getLocalBounds().toFloat().reduced(14, 12).withTrimmedTop(20).withTrimmedBottom(16); }
    float widest() const { return area().getWidth() / 4.6f; }
    float yOf(float goal) const { return area().getBottom() - area().getHeight() * goal / 99; }
    std::array<juce::Point<float>, 6> points() const {  // start, three stages, key up, end
        std::array<juce::Point<float>, 6> p;
        float x = area().getX();
        p[0] = {x, yOf(known[7])};
        const auto go = [&](int k) { return widest() * (0.05f + 0.95f * (1 - known[size_t(k)] / 99)); };
        for (int k = 0; k < 3; ++k) p[size_t(k) + 1] = {x += go(k), yOf(known[size_t(k) + 4])};
        p[4] = {x += 0.5f * widest(), p[3].y};
        p[5] = {x + go(3), yOf(known[7])};
        return p;
    }
    static constexpr std::array<int, 4> kHandle{1, 2, 3, 5};
    void paint(juce::Graphics& g) override {
        field(g);
        const auto p = points();
        const auto c = juce::Colour(colour);
        if (id == "pitch") g.setColour(juce::Colour(kLine)), g.fillRect(area().getX(), yOf(50) - 0.5f, area().getWidth(), 1.f);
        juce::Path line;
        line.startNewSubPath(p[0]);
        for (size_t i = 1; i < p.size(); ++i) line.lineTo(p[i]);
        auto fill = line;
        const float base = id == "pitch" ? yOf(50) : area().getBottom();
        fill.lineTo(p[5].x, base), fill.lineTo(p[0].x, base), fill.closeSubPath();
        g.setColour(c.withAlpha(0.13f)), g.fillPath(fill);
        g.setColour(juce::Colour(kQuiet).withAlpha(0.4f));
        const float dashes[]{3, 3};
        g.drawDashedLine({p[4].x, area().getY(), p[4].x, area().getBottom()}, dashes, 2);
        g.setColour(c), g.strokePath(line, juce::PathStrokeType(2.f));
        for (int k = 0; k < 4; ++k) {
            const auto at = p[size_t(kHandle[size_t(k)])];
            const float r = k == held || k == over ? 6.5f : 4.5f;
            g.setColour(c), g.fillEllipse(at.x - r, at.y - r, 2 * r, 2 * r);
        }
        const auto top = getLocalBounds().reduced(12, 6).withHeight(16), bottom = getLocalBounds().reduced(12, 5).removeFromBottom(14);
        const juce::String title = id == "pitch" ? "Pitch over time" : "Envelope of operator " + juce::String(editor.pad + 1);
        write(g, top, title, 13, c, juce::Justification::centredLeft, true);
        const int show = held >= 0 ? held : over;
        if (show >= 0) write(g, top, "Speed " + of("Rate", show).text(known[size_t(show)]) + "   Level " + of("Goal", show).text(known[size_t(show) + 4]), 12, juce::Colour(kText), juce::Justification::centredRight);
        write(g, bottom.withX(juce::roundToInt(p[4].x) + 4).withRight(getWidth() - 4), "key up", 11, juce::Colour(kQuiet), juce::Justification::centredLeft);
    }
    int near(juce::Point<float> at) const {
        const auto p = points();
        int best = -1;
        float closest = 18;
        for (int k = 0; k < 4; ++k) if (const float d = p[size_t(kHandle[size_t(k)])].getDistanceFrom(at); d <= closest) closest = d, best = k;
        return best;
    }
    void mouseMove(const juce::MouseEvent& e) override { if (const int k = near(e.position); k != over) over = k, repaint(); }
    void mouseExit(const juce::MouseEvent&) override { over = -1, repaint(); }
    void mouseDown(const juce::MouseEvent& e) override { held = near(e.position); if (held >= 0) editor.remember(); repaint(); }
    void mouseUp(const juce::MouseEvent&) override { held = -1, repaint(); }
    void mouseDrag(const juce::MouseEvent& e) override {
        if (held < 0) return;
        const auto p = points();
        const float from = held == 3 ? p[4].x : p[size_t(held)].x;
        editor.edit(of("Rate", held), std::clamp(99 * (1 - ((e.position.x - from) / widest() - 0.05f) / 0.95f), 0.f, 99.f));
        editor.edit(of("Goal", held), std::clamp(99 * (area().getBottom() - e.position.y) / area().getHeight(), 0.f, 99.f));
        refresh();
    }
};

Design FmSix::design() const {
    return {1000, 680, {
        {"Tone", {16, 104, 968, 116}, kCyan, {"brightness", "touch", "envAttack", "envDecay", "envRelease", "drive", "vintage", "level"}, 8, 1},
        {"Voices", {16, 226, 590, 116}, kMint, {"voiceMode", "glide", "unison", "unisonDetune", "unisonSpread"}, 5, 1},
        {"Tuning", {618, 226, 366, 116}, kMint, {"transpose", "tune", "oscSync"}, 3, 1},
        {"Filter", {16, 348, 968, 116}, kAmber, {"filterType", "cutoff", "resonance", "filterEnv", "filterDecay", "filterTouch"}, 6, 1},
        {"Effects", {16, 470, 968, 116}, kViolet, {"chorus", "echo", "echoTime", "echoFeedback", "space", "spaceSize"}, 6, 1},
        {"Wiring", {740, 104, 244, 206}, kCyan, {"algorithm", "feedback", "morphTo", "morph"}, 2, 2},
        {"Operator #", {16, 316, 968, 116}, kAmber, {"op#On", "op#Wave", "op#Coarse", "op#Fine", "op#Fixed", "op#Hertz", "op#Detune", "op#Level", "op#Velocity", "op#Feedback", "op#Tremolo", "op#Pan"}, 12, 2},
        {"Operator # across the keyboard", {476, 438, 508, 148}, kBlue, {"op#RateKey", "op#BreakKey", "op#LeftDepth", "op#LeftCurve", "op#RightDepth", "op#RightCurve"}, 6, 2},
        {"Vibrato and Tremolo", {16, 104, 968, 116}, kMint, {"lfoShape", "lfoRate", "lfoDelay", "lfoSync", "vibrato", "wheelVibrato", "tremolo"}, 7, 3},
    }, {16, 594, 968, 50}};
}
void FmSix::displays(Editor& e) {
    e.tabs({12, 62, 976, 34}, {"Sound", "Operators", "Movement"});
    e.on(2);
    e.show(std::make_unique<Machine>(e), {16, 104, 300, 206});
    e.show(std::make_unique<Algorithms>(e), {324, 104, 408, 206});
    e.show(std::make_unique<Steps>(e, "op#", kAmber, "Drag the points: sideways for the time, up and down for the level. The third level holds as long as the key is down."), {16, 438, 452, 148});
    e.on(3);
    e.show(std::make_unique<Steps>(e, "pitch", kMint, "Bends the pitch of every note. The line in the middle is the played pitch, the edges are four octaves away."), {16, 226, 968, 360});
}

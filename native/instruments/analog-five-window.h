// The window of Analog Five, included by analog-five.cpp.

// An envelope with points to drag: sideways for the time, up and down for Sustain.
struct Shape final : Display {
    const juce::String id, title;
    const uint32_t colour;
    std::array<float, 4> known{-1, -1, -1, -1};
    bool straight = false;
    int held = -1, over = -1;
    Shape(Editor& e, const char* name, const char* text, uint32_t c) : Display(e), id(name), title(text), colour(c) { help = "Drag the points: sideways for the time, up and down for Sustain."; }
    Parameter& of(int k) const { static constexpr std::array<const char*, 4> names{"Attack", "Decay", "Sustain", "Release"}; return *editor.find(id + names[size_t(k)]); }
    void refresh() override {
        std::array<float, 4> now;
        for (int k = 0; k < 4; ++k) now[size_t(k)] = of(k).get();
        const bool flat = id == "filter" && editor.find("circuit")->get() < 0.5f;
        if (now != known || flat != straight) known = now, straight = flat, repaint();
    }
    juce::Rectangle<float> area() const { return getLocalBounds().toFloat().reduced(14, 10).withTrimmedTop(18); }
    float wide(int k) const { return area().getWidth() * (0.02f + 0.27f * of(k).convertTo0to1(known[size_t(k)])); }
    std::array<juce::Point<float>, 5> points() const {  // start, top, sustain, key up, end
        const auto a = area();
        const float low = a.getBottom(), hold = low - a.getHeight() * known[2], x = a.getX() + wide(0), y = x + wide(1), z = y + 0.13f * a.getWidth();
        return {juce::Point<float>{a.getX(), low}, {x, a.getY()}, {y, hold}, {z, hold}, {z + wide(3), low}};
    }
    static constexpr std::array<int, 3> kHandle{1, 2, 4};
    void paint(juce::Graphics& g) override {
        field(g);
        const auto p = points();
        const auto c = juce::Colour(colour);
        const auto bow = [this](juce::Path& path, juce::Point<float> from, juce::Point<float> to) { path.quadraticTo({from.x + (straight ? 0.45f : 0.28f) * (to.x - from.x), from.y + (straight ? 0.55f : 0.78f) * (to.y - from.y)}, to); };
        juce::Path line;
        line.startNewSubPath(p[0]), bow(line, p[0], p[1]), bow(line, p[1], p[2]), line.lineTo(p[3]), bow(line, p[3], p[4]);
        auto fill = line;
        fill.closeSubPath();
        g.setColour(c.withAlpha(0.13f)), g.fillPath(fill);
        g.setColour(c), g.strokePath(line, juce::PathStrokeType(2.f));
        for (int k = 0; k < 3; ++k) {
            const auto at = p[size_t(kHandle[size_t(k)])];
            const float r = k == held || k == over ? 6.5f : 4.5f;
            g.fillEllipse(at.x - r, at.y - r, 2 * r, 2 * r);
        }
        write(g, getLocalBounds().reduced(12, 6).withHeight(16), title, 13, c, juce::Justification::centredLeft, true);
    }
    int near(juce::Point<float> at) const {
        const auto p = points();
        int best = -1;
        float closest = 18;
        for (int k = 0; k < 3; ++k) if (const float d = p[size_t(kHandle[size_t(k)])].getDistanceFrom(at); d <= closest) closest = d, best = k;
        return best;
    }
    void mouseMove(const juce::MouseEvent& e) override { if (const int k = near(e.position); k != over) over = k, repaint(); }
    void mouseExit(const juce::MouseEvent&) override { over = -1, repaint(); }
    void mouseDown(const juce::MouseEvent& e) override { held = near(e.position); if (held >= 0) editor.remember(); repaint(); }
    void mouseUp(const juce::MouseEvent&) override { held = -1, repaint(); }
    void mouseDrag(const juce::MouseEvent& e) override {
        if (held < 0) return;
        const auto p = points();
        const int k = held == 2 ? 3 : held;
        auto& time = of(k);
        editor.edit(time, time.convertFrom0to1(std::clamp(((e.position.x - p[held == 2 ? 3u : size_t(held)].x) / area().getWidth() - 0.02f) / 0.27f, 0.f, 1.f)));
        if (held == 1) editor.edit(of(2), std::clamp((area().getBottom() - e.position.y) / area().getHeight(), 0.f, 1.f));
        refresh();
    }
};

// The wave that is heard, standing still as on an oscilloscope.
struct Scope final : Display {
    const Tap& tap;
    std::array<float, 480> shown{};
    explicit Scope(Editor& e) : Display(e), tap(static_cast<AnalogFive&>(e.synth).tap) { help = "The sound as a wave. Poly-Mod and Sync change its form with every turn."; }
    void refresh() override {
        const int size = tap.size.load(), head = tap.head.load(std::memory_order_acquire);
        const auto at = [&](int back) { return tap.data[Tap::before][size_t((head - back) & (size - 1))].load(std::memory_order_relaxed); };
        int start = 1400;  // the steepest way up decides where the picture begins
        float best = 0;
        for (int back = 1400; back > 520; --back) if (at(back + 1) <= 0 && at(back) > 0) if (const float rise = at(back - 12) - at(back + 12); rise > best) best = rise, start = back;
        bool changed = false;
        for (int i = 0; i < int(shown.size()); ++i) { const float x = at(start - i); changed |= std::abs(x - shown[size_t(i)]) > 0.003f; shown[size_t(i)] = x; }
        if (changed) repaint();
    }
    void paint(juce::Graphics& g) override {
        field(g);
        const auto a = getLocalBounds().toFloat().reduced(3, 8);
        float most = 0.08f;
        for (float x : shown) most = std::max(most, std::abs(x));
        g.setColour(juce::Colour(kLine)), g.fillRect(a.getX(), a.getCentreY() - 0.5f, a.getWidth(), 1.f);
        juce::Path p;
        for (size_t i = 0; i < shown.size(); ++i) {
            const juce::Point<float> at(a.getX() + a.getWidth() * float(i) / float(shown.size() - 1), a.getCentreY() - 0.46f * a.getHeight() * shown[i] / most);
            if (i) p.lineTo(at); else p.startNewSubPath(at);
        }
        g.setColour(juce::Colour(kMint)), g.strokePath(p, juce::PathStrokeType(1.6f));
    }
};

Design AnalogFive::design() const {
    return {1000, 680, {
        {"Oscillator A", {16, 104, 366, 116}, kCyan, {"oscAPitch", "oscASaw", "oscAPulse", "oscAWidth", "oscASync"}, 5, 1},
        {"Oscillator B", {394, 104, 590, 116}, kCyan, {"oscBPitch", "oscBFine", "oscBSaw", "oscBTriangle", "oscBPulse", "oscBWidth", "oscBLow", "oscBKeys"}, 8, 1},
        {"Mixer", {16, 226, 290, 116}, kMint, {"mixA", "mixB", "mixNoise"}, 3, 1},
        {"Filter", {318, 226, 666, 116}, kAmber, {"circuit", "cutoff", "resonance", "filterEnv", "filterKeys", "filterTouch"}, 6, 1},
        {"Filter Envelope", {476, 348, 508, 116}, kAmber, {"filterAttack", "filterDecay", "filterSustain", "filterRelease"}, 4, 1},
        {"Amplifier", {476, 470, 508, 116}, kViolet, {"ampAttack", "ampDecay", "ampSustain", "ampRelease", "releaseOn", "ampTouch"}, 6, 1},
        {"Poly-Mod", {16, 104, 968, 116}, kAmber, {"pmEnv", "pmOscB", "pmPitchA", "pmWidthA", "pmFilter"}, 5, 2},
        {"LFO", {16, 226, 478, 116}, kMint, {"lfoRate", "lfoSaw", "lfoTriangle", "lfoSquare", "lfoAmount"}, 5, 2},
        {"Wheel-Mod", {506, 226, 478, 116}, kMint, {"wmNoise", "wmPitchA", "wmPitchB", "wmWidthA", "wmWidthB", "wmFilter"}, 6, 2},
        {"Voices", {16, 104, 968, 116}, kMint, {"voiceMode", "voices", "unisonDetune", "spread", "glide", "vintage"}, 6, 3},
        {"Tuning and Level", {16, 226, 968, 116}, kCyan, {"transpose", "tune", "drive", "level"}, 4, 3},
        {"Effects", {16, 348, 968, 116}, kViolet, {"chorus", "echo", "echoTime", "echoFeedback", "space", "spaceSize"}, 6, 3},
    }, {16, 594, 968, 50}};
}
void AnalogFive::displays(Editor& e) {
    e.tabs({12, 62, 976, 34}, {"Sound", "Modulation", "Voices and Effects"});
    e.on(1);
    e.show(std::make_unique<Shape>(e, "filter", "Filter over time", kAmber), {16, 348, 452, 116});
    e.show(std::make_unique<Shape>(e, "amp", "Loudness over time", kViolet), {16, 470, 452, 116});
    e.on(2);
    e.show(std::make_unique<Scope>(e), {16, 348, 968, 238});
}

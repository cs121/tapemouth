#pragma once
#include "editor.h"
#include "spectral.h"

namespace tapemouth {

// What the audio thread shows to the window.
struct Shown {
    using Row = std::array<std::atomic<float>, Bands::count>;
    Row level{}, key{}, cut{};
    std::atomic<bool> keyed{false};
    static void put(Row& to, const std::array<float, Bands::count>& from) {
        for (size_t i = 0; i < from.size(); ++i) to[i].store(from[i], std::memory_order_relaxed);
    }
};

// The spectrum with what is taken away hanging from the top. The edges of the range and the dots can be dragged.
class SpectrumView final : public Display {
    const Shown& data;
    const std::vector<std::pair<float, juce::String>> dots;  // frequency, parameter from -1 to 1
    const juce::String missing;                               // shown while no side chain arrives
    std::array<float, Bands::count> level{}, key{}, cut{};
    juce::String held;
    float across(float hz) const { return float(getWidth()) * Bands::band(hz) / float(Bands::count - 1); }
    float hertz(float x) const { return Bands::hertz(std::clamp(x / float(getWidth()), 0.f, 1.f) * float(Bands::count - 1)); }
    float height(float db) const { return std::clamp(-db / 84.f, 0.f, 1.f) * float(getHeight()); }
    juce::Point<float> dot(size_t i) const { return {across(dots[i].first), float(getHeight()) * (0.5f - 0.36f * editor.find(dots[i].second)->get())}; }
    juce::Path line(const std::array<float, Bands::count>& row, bool closed) const {
        juce::Path p;
        const float dx = float(getWidth()) / float(Bands::count - 1);
        for (int i = 0; i < Bands::count; ++i) {
            const juce::Point<float> at(float(i) * dx, height(row[size_t(i)]));
            if (i) p.lineTo(at); else p.startNewSubPath(at);
        }
        if (closed) p.lineTo(float(getWidth()), float(getHeight())), p.lineTo(0, float(getHeight())), p.closeSubPath();
        return p;
    }
public:
    SpectrumView(Editor& e, const Shown& d, std::vector<std::pair<float, juce::String>> nodes, juce::String hint, juce::String empty = {})
        : Display(e), data(d), dots(std::move(nodes)), missing(std::move(empty)) {
        help = std::move(hint);
        level.fill(-120), key.fill(-120);
    }
    void refresh() override {
        for (size_t i = 0; i < level.size(); ++i) {
            const auto ease = [](float& now, float target, float fall) { now = std::max(target, now + fall * (target - now)); };
            ease(level[i], data.level[i].load(std::memory_order_relaxed), 0.25f);
            ease(key[i], data.key[i].load(std::memory_order_relaxed), 0.25f);
            cut[i] += 0.5f * (data.cut[i].load(std::memory_order_relaxed) - cut[i]);
        }
        repaint();
    }
    void paint(juce::Graphics& g) override {
        field(g);
        const float w = float(getWidth()), h = float(getHeight());
        for (float hz : {100.f, 1000.f, 10000.f}) {
            const int x = juce::roundToInt(across(hz));
            g.setColour(juce::Colour(kLine));
            g.drawVerticalLine(x, 2, h - 2);
            write(g, {x + 5, getHeight() - 19, 50, 15}, hz < 1000 ? "100 Hz" : hz < 10000 ? "1 kHz" : "10 kHz", 11, juce::Colour(kQuiet), juce::Justification::centredLeft);
        }
        g.setColour(juce::Colour(kBlue).withAlpha(0.22f));
        g.fillPath(line(level, true));
        g.setColour(juce::Colour(kBlue));
        g.strokePath(line(level, false), juce::PathStrokeType(1.6f));
        if (data.keyed.load()) {
            g.setColour(juce::Colour(kAmber));
            g.strokePath(line(key, false), juce::PathStrokeType(1.6f));
        }
        juce::Path taken;
        taken.startNewSubPath(0, 0);
        for (int i = 0; i < Bands::count; ++i) taken.lineTo(w * float(i) / float(Bands::count - 1), std::min(h, cut[size_t(i)] / 24 * h * 0.8f));
        taken.lineTo(w, 0);
        taken.closeSubPath();
        g.setColour(juce::Colour(kCyan).withAlpha(0.3f));
        g.fillPath(taken);
        g.setColour(juce::Colour(kCyan));
        g.strokePath(taken, juce::PathStrokeType(1.4f));
        const float low = across(editor.find("low")->get()), high = across(editor.find("high")->get());
        g.setColour(juce::Colour(kBack).withAlpha(0.62f));
        g.fillRect(0.f, 0.f, low, h);
        g.fillRect(high, 0.f, w - high, h);
        g.setColour(juce::Colour(kText).withAlpha(0.7f));
        for (float x : {low, high}) g.fillRoundedRectangle(std::clamp(x - 1.5f, 0.f, w - 3), 3, 3, h - 6, 1.5f);
        for (size_t i = 0; i < dots.size(); ++i) {
            const auto p = dot(i);
            g.setColour(juce::Colour(kText).withAlpha(0.35f));
            if (i) g.drawLine({dot(i - 1), p}, 1.2f);
        }
        for (size_t i = 0; i < dots.size(); ++i) {
            const auto p = dot(i);
            g.setColour(juce::Colour(kBack));
            g.fillEllipse(p.x - 7, p.y - 7, 14, 14);
            g.setColour(juce::Colour(kText));
            g.drawEllipse(p.x - 6, p.y - 6, 12, 12, 2);
        }
        if (missing.isNotEmpty() && !data.keyed.load())
            write(g, getLocalBounds().reduced(40, 10), missing, 16, juce::Colour(kAmber), juce::Justification::centred, true);
    }
    void mouseDown(const juce::MouseEvent& e) override {
        held.clear();
        float nearest = 14;
        for (size_t i = 0; i < dots.size(); ++i) if (const float d = dot(i).getDistanceFrom(e.position); d < nearest) nearest = d, held = dots[i].second;
        if (held.isEmpty()) {
            const float low = std::abs(e.position.x - across(editor.find("low")->get())), high = std::abs(e.position.x - across(editor.find("high")->get()));
            if (std::min(low, high) > 14) return;
            held = low < high ? "low" : "high";
        }
        editor.remember();
        editor.find(held)->beginChangeGesture();
    }
    void mouseDrag(const juce::MouseEvent& e) override {
        if (held.isEmpty()) return;
        auto& p = *editor.find(held);
        float v = (0.5f - e.position.y / float(getHeight())) / 0.36f;
        if (held == "low") v = std::min(hertz(e.position.x), editor.find("high")->get() * 0.7f);
        if (held == "high") v = std::max(hertz(e.position.x), editor.find("low")->get() * 1.4f);
        p.setValueNotifyingHost(p.convertTo0to1(std::clamp(v, p.range.start, p.range.end)));
    }
    void mouseUp(const juce::MouseEvent&) override {
        if (held.isNotEmpty()) editor.find(held)->endChangeGesture();
        held.clear();
    }
    void mouseDoubleClick(const juce::MouseEvent& e) override {
        for (size_t i = 0; i < dots.size(); ++i) if (dot(i).getDistanceFrom(e.position) < 14) editor.edit(*editor.find(dots[i].second), 0);
    }
};
} // namespace tapemouth

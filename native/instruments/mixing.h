// What the mixing effects share: a look at the sound before and after, and a picture whose points can be dragged.
#pragma once
#include "editor.h"
#include "spectral.h"
#include "../studio_effects.h"

namespace tapemouth {

inline float decibels(float gain) { return 20 * std::log10(std::max(gain, 1.e-6f)); }
inline float gainOf(float db) { return std::exp(db * 0.115129255f); }

// The last tenth of a second of input, output and side chain, for the window. The audio thread only stores.
struct Tap {
    static constexpr int most = 16384;
    enum Line { before, after, chain, lines };
    std::array<std::vector<std::atomic<float>>, lines> data{std::vector<std::atomic<float>>(most), std::vector<std::atomic<float>>(most), std::vector<std::atomic<float>>(most)};
    std::atomic<int> size{4096}, head{0};
    std::atomic<float> rate{48000};
    std::atomic<bool> keyed{false};
    void prepare(float hz) {
        int n = 4096;
        while (float(n) < 0.08f * hz && n < most) n *= 2;
        size.store(n), rate.store(hz), head.store(0);
        clear();
    }
    void clear() { for (auto& line : data) for (auto& x : line) x.store(0, std::memory_order_relaxed); }
    void put(Line line, int i, float l, float r) { data[line][size_t((head.load(std::memory_order_relaxed) + i) & (size.load(std::memory_order_relaxed) - 1))].store(0.5f * (l + r), std::memory_order_relaxed); }
    void done(int n) { head.store((head.load(std::memory_order_relaxed) + n) & (size.load(std::memory_order_relaxed) - 1), std::memory_order_release); }
};

// Level over pitch from 20 Hz to 20 kHz.
struct Scan {
    static constexpr int count = 160;
    using Row = std::array<float, count>;
    static float hertz(float place) { return 20 * std::pow(1000.f, place); }  // place from 0 to 1
    static float place(float hz) { return std::log(std::max(hz, 1.f) / 20) / std::log(1000.f); }
    Fft fft;
    std::vector<std::complex<float>> frame;
    void window(int size) {
        if (fft.size != size) fft.prepare(size), frame.assign(size_t(size), {});
    }
    // Two signals travel through one transform.
    void read(const Tap& tap, Tap::Line one, Tap::Line two) {
        const int n = tap.size.load(), from = tap.head.load(std::memory_order_acquire);
        window(n);
        for (int i = 0; i < n; ++i) {
            const auto at = size_t((from + i) & (n - 1));
            const float w = 0.5f - 0.5f * std::cos(tau * float(i) / float(n));
            frame[size_t(i)] = {w * tap.data[one][at].load(std::memory_order_relaxed), w * tap.data[two][at].load(std::memory_order_relaxed)};
        }
        fft.run(frame.data(), false);
    }
    float power(int k, bool second) const {
        const auto a = frame[size_t(k)], b = std::conj(frame[size_t((fft.size - k) & (fft.size - 1))]);
        return std::norm(second ? a - b : a + b) / 4;
    }
    // Power between two frequencies. A sine at full scale is 1.
    float between(float low, float high, float rate, bool second) const {
        const float unit = rate / float(fft.size), last = float(fft.size / 2);
        float a = low / unit + 0.5f, b = high / unit + 0.5f;
        if (b - a < 1.5f) { const float middle = (a + b) / 2; a = middle - 0.75f, b = middle + 0.75f; }
        a = std::clamp(a, 0.f, last), b = std::clamp(b, a, last);
        float sum = 0;
        for (int k = int(a); k <= int(b) && k <= fft.size / 2; ++k) sum += power(k, second) * std::max(0.f, std::min(b, float(k) + 1) - std::max(a, float(k)));
        return sum * 10.6667f / (float(fft.size) * float(fft.size));
    }
    void show(Row& row, float rate, bool second, float fall = 0.25f) const {
        for (int i = 0; i < count; ++i) {
            const float low = hertz((float(i) - 0.5f) / (count - 1)), high = hertz((float(i) + 0.5f) / (count - 1));
            const float now = low > 0.49f * rate ? -120.f : 10 * std::log10(between(low, high, rate, second) + 1.e-12f);
            auto& x = row[size_t(i)];
            x = std::max(now, x + fall * (now - x));
        }
    }
};

// A picture over frequency. Points sit on two parameters each and are dragged, the mouse wheel turns a third one.
class Pane : public Display {
public:
    struct Handle {
        juce::String x, y;             // one of them may be empty
        float top = 1, bottom = 0;     // value of y at the edges of the picture
        uint32_t colour = kText;
        juce::String name, wheel, toggle;
    };
    explicit Pane(Editor& e) : Display(e) {}
protected:
    std::vector<Handle> handles;
    int held = -1, chosen = -1;
    virtual void picked(int) {}
    virtual bool shown(int) const { return true; }
    virtual float across(float x) const { return Scan::place(x) * float(getWidth()); }  // of a value on the horizontal axis
    virtual float along(float pixel) const { return Scan::hertz(std::clamp(pixel / float(getWidth()), 0.f, 1.f)); }
    float value(const juce::String& id) const { return editor.find(id)->get(); }
    static float slide(float v, float top, float bottom, float h) { return (top - v) / (top - bottom) * (h - 20) + 10; }
    juce::Point<float> spot(int i) const {
        const auto& p = handles[size_t(i)];
        const float h = float(getHeight());
        return {p.x.isEmpty() ? float(getWidth()) / 2 : across(value(p.x)), p.y.isEmpty() ? h / 2 : slide(value(p.y), p.top, p.bottom, h)};
    }
    void grid(juce::Graphics& g) const {
        field(g);
        for (const float hz : {20.f, 50.f, 100.f, 200.f, 500.f, 1000.f, 2000.f, 5000.f, 10000.f}) {
            const float x = Scan::place(hz) * float(getWidth());
            g.setColour(juce::Colour(kLine).withAlpha(0.8f));
            if (hz > 20) g.drawVerticalLine(juce::roundToInt(x), 2, float(getHeight()) - 2);
            write(g, {juce::roundToInt(x) + 5, getHeight() - 18, 44, 15}, hz < 1000 ? juce::String(int(hz)) : juce::String(int(hz / 1000)) + "k", 11, juce::Colour(kQuiet), juce::Justification::centredLeft);
        }
    }
    void level(juce::Graphics& g, const Scan::Row& row, uint32_t colour, bool filled, float range = 84) const {
        juce::Path p;
        const float w = float(getWidth()), h = float(getHeight()), dx = w / float(Scan::count - 1);
        for (int i = 0; i < Scan::count; ++i) {
            const juce::Point<float> at(float(i) * dx, std::clamp(-row[size_t(i)] / range, 0.f, 1.f) * h);
            if (i) p.lineTo(at); else p.startNewSubPath(at);
        }
        g.setColour(juce::Colour(colour).withAlpha(filled ? 0.75f : 0.9f));
        g.strokePath(p, juce::PathStrokeType(1.4f));
        if (!filled) return;
        p.lineTo(w, h), p.lineTo(0, h), p.closeSubPath();
        g.setColour(juce::Colour(colour).withAlpha(0.16f));
        g.fillPath(p);
    }
    void points(juce::Graphics& g) const {
        for (int i = 0; i < int(handles.size()); ++i) {
            if (!shown(i)) continue;
            const auto& p = handles[size_t(i)];
            const bool on = p.toggle.isEmpty() || value(p.toggle) > 0.5f;
            const auto colour = juce::Colour(p.colour).withAlpha(on ? 1.f : 0.35f);
            const auto at = spot(i);
            if (p.y.isEmpty()) {
                g.setColour(colour.withMultipliedAlpha(0.8f));
                g.fillRoundedRectangle(std::clamp(at.x - 1.5f, 0.f, float(getWidth()) - 3), 3, 3, float(getHeight()) - 6, 1.5f);
                if (p.name.isNotEmpty()) write(g, {juce::roundToInt(at.x) + 6, 6, 90, 15}, p.name, 12, colour, juce::Justification::centredLeft, true);
                continue;
            }
            g.setColour(juce::Colour(kBack));
            g.fillEllipse(at.x - 10, at.y - 10, 20, 20);
            g.setColour(colour.withMultipliedAlpha(chosen == i ? 0.45f : 0.15f));
            g.fillEllipse(at.x - 9, at.y - 9, 18, 18);
            g.setColour(colour);
            g.drawEllipse(at.x - 9, at.y - 9, 18, 18, chosen == i ? 2.4f : 1.5f);
            if (p.name.isNotEmpty()) write(g, {juce::roundToInt(at.x) - 12, juce::roundToInt(at.y) - 8, 24, 16}, p.name, 12, juce::Colour(kText).withAlpha(on ? 1.f : 0.5f), juce::Justification::centred, true);
        }
    }
    int nearest(juce::Point<float> at) const {
        int found = -1;
        float best = 16;
        for (int i = 0; i < int(handles.size()); ++i) {
            if (!shown(i)) continue;
            const auto p = spot(i);
            const float d = handles[size_t(i)].y.isEmpty() ? std::abs(p.x - at.x) + 4 : handles[size_t(i)].x.isEmpty() ? std::abs(p.y - at.y) + 4 : p.getDistanceFrom(at);
            if (d < best) best = d, found = i;
        }
        return found;
    }
    void set(const juce::String& id, float v) const {
        auto& p = *editor.find(id);
        p.setValueNotifyingHost(p.convertTo0to1(std::clamp(v, p.range.start, p.range.end)));
    }
public:
    void mouseDown(const juce::MouseEvent& e) override {
        held = nearest(e.position);
        if (held < 0) return;
        chosen = held;
        picked(held);
        editor.remember();
        for (const auto& id : {handles[size_t(held)].x, handles[size_t(held)].y}) if (id.isNotEmpty()) editor.find(id)->beginChangeGesture();
        repaint();
    }
    void mouseDrag(const juce::MouseEvent& e) override {
        if (held < 0) return;
        const auto& p = handles[size_t(held)];
        if (p.x.isNotEmpty()) set(p.x, along(e.position.x));
        if (p.y.isNotEmpty()) set(p.y, p.top - (e.position.y - 10) / (float(getHeight()) - 20) * (p.top - p.bottom));
        repaint();
    }
    void mouseUp(const juce::MouseEvent&) override {
        if (held >= 0) for (const auto& id : {handles[size_t(held)].x, handles[size_t(held)].y}) if (id.isNotEmpty()) editor.find(id)->endChangeGesture();
        held = -1;
    }
    void mouseMove(const juce::MouseEvent& e) override {
        const int i = nearest(e.position);
        setMouseCursor(i < 0 ? juce::MouseCursor::NormalCursor : handles[size_t(i)].y.isEmpty() ? juce::MouseCursor::LeftRightResizeCursor
                       : handles[size_t(i)].x.isEmpty() ? juce::MouseCursor::UpDownResizeCursor : juce::MouseCursor::DraggingHandCursor);
    }
    void mouseDoubleClick(const juce::MouseEvent& e) override {
        const int i = nearest(e.position);
        if (i < 0) return;
        const auto& p = handles[size_t(i)];
        const auto& id = p.toggle.isNotEmpty() ? p.toggle : p.y.isNotEmpty() ? p.y : p.x;
        auto& q = *editor.find(id);
        editor.edit(q, p.toggle.isNotEmpty() ? 1 - q.get() : q.initial);
    }
    void mouseWheelMove(const juce::MouseEvent& e, const juce::MouseWheelDetails& wheel) override {
        const int i = nearest(e.position);
        if (i < 0 || handles[size_t(i)].wheel.isEmpty()) return;
        auto& p = *editor.find(handles[size_t(i)].wheel);
        const float v = p.convertFrom0to1(std::clamp(p.convertTo0to1(p.get()) + 0.12f * wheel.deltaY, 0.f, 1.f));
        if (e.eventTime.toMilliseconds() - turned > 600) editor.remember();  // one turn is one step of Undo
        turned = e.eventTime.toMilliseconds();
        p.beginChangeGesture();
        p.setValueNotifyingHost(p.convertTo0to1(v));
        p.endChangeGesture();
    }
private:
    juce::int64 turned = 0;
};

// Only a part of the sound: what lies between two edges. What is left adds up with it to the input exactly.
struct Between {
    float low[2][2]{}, high[2][2]{}, a1 = 0, a2 = 0, a3 = 0, b1 = 0, b2 = 0, b3 = 0;
    static constexpr float k = 1.41421356f;
    void tune(float from, float to, float rate) {
        const float g = std::tan(tau / 2 * std::clamp(from, 5.f, 0.45f * rate) / rate), h = std::tan(tau / 2 * std::clamp(to, 5.f, 0.45f * rate) / rate);
        a1 = 1 / (1 + g * (g + k)), a2 = g * a1, a3 = g * a2;
        b1 = 1 / (1 + h * (h + k)), b2 = h * b1, b3 = h * b2;
    }
    void reset() { *this = {.low = {}, .high = {}, .a1 = a1, .a2 = a2, .a3 = a3, .b1 = b1, .b2 = b2, .b3 = b3}; }
    float lift(int c, float x) {  // what lies above the lower edge
        auto* s = low[c];
        const float v3 = x - s[1], v1 = a1 * s[0] + a2 * v3, v2 = s[1] + a2 * s[0] + a3 * v3;
        s[0] = 2 * v1 - s[0], s[1] = 2 * v2 - s[1];
        return x - k * v1 - v2;
    }
    float drop(int c, float x) {  // what lies below the upper edge
        auto* s = high[c];
        const float v3 = x - s[1], v1 = b1 * s[0] + b2 * v3, v2 = s[1] + b2 * s[0] + b3 * v3;
        s[0] = 2 * v1 - s[0], s[1] = 2 * v2 - s[1];
        return v2;
    }
    float tick(int c, float x) { return drop(c, lift(c, x)); }
};
} // namespace tapemouth

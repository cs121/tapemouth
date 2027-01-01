// An effect that is written instead of chosen: a few lines of a small language, changed while the song plays.
#include "editor.h"
#include "script.h"

namespace tapemouth {
namespace {
using script::Program;

constexpr const char* kStart = R"(# l and r are the sound. Every line is worked out for each sample.
a: Drive
b: Tone
push = 1 + 30 * a * a
hz = 400 * 40 ^ b
l = low(tanh(push * l), hz) / push ^ 0.6
r = low(tanh(push * r), hz) / push ^ 0.6
)";
constexpr const char* kPump = R"(# The level follows the song: down on the beat, up again until the next one
a: Depth
b: Length
c: Beats
step = 2 ^ floor(c * 4 - 2)
place = (beat / step) % 1
g = 1 - a * (1 - clamp(place / (0.1 + 0.9 * b), 0, 1)) ^ 2
l = l * g
r = r * g
)";
constexpr const char* kWobble = R"(# A filter that wobbles in time
a: Floor
b: Ceiling
c: Speed
d: Ring
step = 2 ^ floor(3 - c * 5)
wave = 0.5 - 0.5 * cos(2 * pi * beat / step)
hz = smooth(60 * 60 ^ a * (300 ^ b) ^ wave, 0.004)
q = 0.7 + 7 * d
l = low(l, hz, q)
r = low(r, hz, q)
)";
constexpr const char* kTape = R"(# Unsteady tape with a soft treble
a: Flutter
b: Hiss
c: Age
slow = osc(0.7) * 0.0008 + osc(0.43) * 0.0006
fast = smooth(hold(noise(), 30), 0.02) * 0.0006
time = 0.004 + a * (slow + fast)
dust = high(noise(), 3000) * 0.02 * b * b
hz = 18000 * 0.12 ^ c
l = low(tanh(1.3 * delay(l, time)) / 1.2 + dust, hz)
r = low(tanh(1.3 * delay(r, time * 1.02)) / 1.2 + dust, hz)
)";
constexpr const char* kEcho = R"(# Echoes that change sides and get darker. backl and backr are from the sample before.
a: Time
b: Repeat
c: Dark
d: Amount
time = 60 / bpm * (0.25 + 0.25 * floor(a * 5))
hz = 9000 * 0.05 ^ c
backl = low(delay(l + backr * 0.9 * b, time), hz)
backr = low(delay(r + backl * 0.9 * b, time), hz)
l = l + d * backl
r = r + d * backr
)";
constexpr const char* kGate = R"(# Cuts the tail of each hit, as on drums of the eighties
a: Threshold
b: Hold
loud = env(max(abs(l), abs(r)), 0.0005, 0.02)
open = loud > db(-50 + 40 * a)
left_ = if(open, 0.02 + 0.3 * b, max(left_ - 1 / rate, 0))
g = smooth(left_ > 0, 0.003)
l = l * g
r = r * g
)";
constexpr const char* kFold = R"(# Folds the wave back when it gets too high
a: Fold
b: Skew
d: Mix
push = 1 + 9 * a
x = push * l + b - 0.5 * b
y = push * r + b - 0.5 * b
wetl = high(sin(1.5 * x), 15) * 0.5
wetr = high(sin(1.5 * y), 15) * 0.5
l = mix(l, wetl, d)
r = mix(r, wetr, d)
)";
constexpr const char* kVowel = R"(# Three narrow filters that say ah, eh, ee, oh
a: Vowel
b: Mouth
v = a * 3
one = if(v < 1, mix(730, 530, v), if(v < 2, mix(530, 270, v - 1), mix(270, 500, v - 2)))
two = if(v < 1, mix(1090, 1840, v), if(v < 2, mix(1840, 2290, v - 1), mix(2290, 850, v - 2)))
size = 0.7 + 0.6 * b
mono = (l + r) / 2
say = band(mono, one * size, 8) * 2.4 + band(mono, two * size, 11) * 1.8 + band(mono, 2600 * size, 11)
l = say + 0.06 * l
r = say + 0.06 * r
)";
constexpr const char* kHaas = R"(# One side a little later makes mono wide. Width also lifts what differs.
a: Later
b: Width
late = delay(r, 0.0002 + 0.02 * a)
m = (l + late) / 2
s = (l - late) / 2 * 2 * b
l = m + s
r = m - s
)";

class ScriptFx final : public Effect {
    std::array<const float*, 4> dial{};
    const float& tempo = knob("bpm", "Tempo", 40, 240, 120, {.step = 0.1f, .unit = "BPM", .help = "Value of bpm while the host does not run."});
    juce::String text = kStart;
    std::array<float, 4> now{};
    double seconds = 0, beats = 0;
public:
    std::atomic<bool> broke{false};
private:
    Program* program() const { return static_cast<Program*>(preparedBank()); }
    std::shared_ptr<Bank::Prepared> prepareBank(const Bank&) override {
        auto p = std::make_shared<Program>();
        script::Compiler(*p, text, rate);
        return p;
    }
    void silence() override { if (auto* p = program()) p->reset(); seconds = beats = 0; for (size_t i = 0; i < 4; ++i) now[i] = *dial[i]; }
    void render(float* l, float* r, int n) override {
        auto* p = program();
        if (!p || p->steps.empty()) return;
        const double bpm = transport.bpm > 0 ? transport.bpm : double(tempo), step = bpm / (60 * double(rate));
        for (int i = 0; i < n; ++i) {
            for (size_t k = 0; k < 4; ++k) now[k] += 0.004f * (*dial[k] - now[k]), p->value[script::dialA + k] = now[k];
            p->value[script::seconds] = float(seconds), seconds += 1 / double(rate);
            p->value[script::beat] = float(transport.playing ? transport.ppq + i * step : beats), beats += step;
            p->value[script::tempo] = float(bpm);
            const auto y = p->next({l[i], r[i]}, rate);
            l[i] = y.left, r[i] = y.right;
        }
        if (p->broke) p->broke = false, broke.store(true, std::memory_order_relaxed);
    }
public:
    juce::String words() const override { return text; }
    void setWords(const juce::String& wanted) override {
        const auto next = (wanted.isEmpty() ? juce::String(kStart) : wanted).substring(0, 20000);
        if (next == text && preparedBank()) return;
        text = next, broke = false;
        rebuild();
        updateHostDisplay(ChangeDetails().withNonParameterStateChanged(true));
    }
private:
    class Code final : public Display {
        ScriptFx& owner;
        juce::TextEditor code;
        juce::TextButton run{"Run"};
        juce::String known, message;
        bool good = true, dirty = false;
        std::array<Field*, 4> dials{};
        struct Keys final : juce::KeyListener {
            Code& code;
            explicit Keys(Code& c) : code(c) {}
            bool keyPressed(const juce::KeyPress& k, juce::Component*) override {
                if (k.getKeyCode() != juce::KeyPress::returnKey || !k.getModifiers().isCommandDown()) return false;
                code.start();
                return true;
            }
        } keys{*this};
        void look() {  // tells mistakes while typing, the sound goes on with the last script that ran
            Program p;
            script::Compiler(p, code.getText(), 100);
            good = p.problem.isEmpty(), dirty = code.getText() != owner.words();
            message = !good ? "Line " + juce::String(p.line) + ": " + p.problem : dirty ? juce::String("Ready. Ctrl + Enter runs it.") : juce::String("Running, ") + juce::String(int(p.steps.size())) + " steps per sample";
            repaint();
        }
        void start() {
            look();
            if (!good) { editor.tell(message); return; }
            editor.remember();
            owner.setWords(code.getText());
            refresh();
        }
    public:
        Code(Editor& e, ScriptFx& o) : Display(e), owner(o) {
            help = "Write, then press Run or Ctrl + Enter. Load examples with the arrows at the top.";
            code.setMultiLine(true, false), code.setReturnKeyStartsNewLine(true), code.setTabKeyUsedAsCharacter(false), code.setScrollbarsShown(true);
            code.setFont(juce::FontOptions(juce::Font::getDefaultMonospacedFontName(), 15.f, juce::Font::plain));
            code.setColour(juce::TextEditor::backgroundColourId, juce::Colour(kField)), code.setColour(juce::TextEditor::textColourId, juce::Colour(kText)), code.setColour(juce::TextEditor::outlineColourId, juce::Colour(kLine));
            code.setHelpText(help), run.setHelpText("Translates the script and plays it at once");
            for (int i = 0; i < 4; ++i) dials[size_t(i)] = &e.field("dial" + juce::String(i + 1), kCyan, {28 + 140 * i, 512, 140, 96});
            code.addKeyListener(&keys);
            code.onTextChange = [this] { look(); };
            run.onClick = [this] { start(); };
            addAndMakeVisible(code), addAndMakeVisible(run);
        }
        void resized() override { auto all = getLocalBounds(); auto row = all.removeFromBottom(38); run.setBounds(row.withTrimmedTop(6).removeFromRight(96)); code.setBounds(all); }
        void refresh() override {
            if (const auto now = owner.words(); now != known) {
                known = now, code.setText(now, false);
                Program p;
                script::Compiler(p, now, 100);
                constexpr std::array<const char*, 4> plain{"A", "B", "C", "D"};
                for (int i = 0; i < 4; ++i) dials[size_t(i)]->caption = p.names[size_t(i)].isEmpty() ? juce::String(plain[size_t(i)]) : p.names[size_t(i)], dials[size_t(i)]->repaint();
                look();
            }
            if (owner.broke.exchange(false)) editor.tell("A value grew beyond all limits. The script began again from zero.");
        }
        void paint(juce::Graphics& g) override { write(g, getLocalBounds().removeFromBottom(38).withTrimmedRight(104).withTrimmedTop(6), message, 14, juce::Colour(!good ? 0xffff9d8a : dirty ? kAmber : kMint), juce::Justification::centredLeft); }
    };
    struct Words final : Display {  // the whole language on one page
        explicit Words(Editor& e) : Display(e) { help = "Everything the language knows."; }
        void refresh() override {}
        void paint(juce::Graphics& g) override {
            constexpr std::array<std::pair<const char*, const char*>, 22> rows{{{"l  r", "the sound, in and out"}, {"a b c d", "the dials, 0 to 1"}, {"a: Drive", "names a dial"}, {"t  beat  bpm", "seconds, quarter notes, tempo"}, {"rate  pi", "samples per second, 3.14"},
                {"+ - * / % ^", "% is the rest, ^ the power"}, {"< > <= >= == !=", "1 if true, otherwise 0"}, {"&& || !", "and, or, not"}, {"if(x, yes, no)", "one of two values"}, {"min max clamp mix", "clamp(x, low, high) mix(x, y, 0..1)"},
                {"sin cos tan tanh", "angles in radians"}, {"exp log sqrt pow", ""}, {"abs floor sign db", "db(-6) is 0.5"}, {"noise()", "-1 to 1"}, {"osc(hz)", "sine"}, {"phase(hz)", "0 to 1, again and again"},
                {"low(x, hz, q)", "filter, also high and band"}, {"delay(x, sec)", "up to 2 seconds, 8 of them"}, {"smooth(x, sec)", "follows softly"}, {"env(x, up, down)", "level, times in seconds"}, {"hold(x, hz)", "keeps a value for a while"}, {"# text", "a note to yourself"}}};
            const int h = getHeight() / int(rows.size());
            for (int i = 0; i < int(rows.size()); ++i) {
                g.setColour(juce::Colour(kAmber)), g.setFont(juce::FontOptions(juce::Font::getDefaultMonospacedFontName(), 13.f, juce::Font::plain));
                g.drawText(rows[size_t(i)].first, 0, i * h, 142, h, juce::Justification::centredLeft);
                write(g, {146, i * h, getWidth() - 146, h}, rows[size_t(i)].second, 12, juce::Colour(kQuiet), juce::Justification::centredLeft);
            }
        }
    };
    Design design() const override {
        return {1000, 652, {
            {"Script", {16, 64, 584, 408}, kCyan, {}},
            {"Language", {612, 64, 372, 408}, kAmber, {}},
            {"Dials of the script", {16, 484, 584, 132}, kCyan, {}},
            {"Output", {612, 484, 372, 132}, kMint, {"bpm", "mix", "level"}, 3},
        }, {}};
    }
    void displays(Editor& e) override {
        e.show(std::make_unique<Code>(e, *this), {28, 90, 560, 374});
        e.show(std::make_unique<Words>(e), {624, 90, 350, 376});
    }
    std::vector<Preset> presets() const override {
        return {
            {"Start/Warm Drive", {}, kStart},
            {"Rhythm/Pump", {{"dial1", 0.8}, {"dial2", 0.6}, {"dial3", 0.5}}, kPump},
            {"Rhythm/Wobble", {{"dial1", 0.3}, {"dial2", 0.6}, {"dial3", 0.6}, {"dial4", 0.35}}, kWobble},
            {"Rhythm/Gated Tail", {{"dial1", 0.55}, {"dial2", 0.4}}, kGate},
            {"Colour/Unsteady Tape", {{"dial1", 0.5}, {"dial2", 0.3}, {"dial3", 0.4}}, kTape},
            {"Colour/Wave Folder", {{"dial1", 0.35}, {"dial2", 0.3}, {"dial4", 0.6}}, kFold},
            {"Colour/Talking Filter", {{"dial1", 0.3}, {"dial2", 0.5}}, kVowel},
            {"Space/Ping and Dark", {{"dial1", 0.45}, {"dial2", 0.55}, {"dial3", 0.5}, {"dial4", 0.45}}, kEcho},
            {"Space/Late Side", {{"dial1", 0.5}, {"dial2", 0.6}}, kHaas},
        };
    }
public:
    ScriptFx() : Effect(JucePlugin_Name, {.effect = true, .midi = false}) {
        constexpr std::array<const char*, 4> letters{"A", "B", "C", "D"};
        constexpr std::array<float, 4> start{0.3f, 0.7f, 0.5f, 0.5f};
        for (int i = 0; i < 4; ++i)
            dial[size_t(i)] = &knob("dial" + juce::String(i + 1), "Dial " + juce::String(letters[size_t(i)]), 0, 1, start[size_t(i)], {.label = letters[size_t(i)], .help = "A value from 0 to 1 for the script, called a, b, c or d there."});
        namePreset("Warm Drive");
        addMotion();
        rebuild();
    }
    double getTailLengthSeconds() const override { return 8; }
};
} // namespace
} // namespace tapemouth

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new tapemouth::ScriptFx(); }

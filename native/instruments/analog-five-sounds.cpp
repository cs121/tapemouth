// The sounds of Analog Five: what a machine with five voices was loved for around 1980, and a few that came later.
#include "analog-five.h"

namespace tapemouth::analog {
namespace {
Values operator+(Values a, const Values& b) { a.insert(a.end(), b.begin(), b.end()); return a; }
Values waves(const char* a, const char* b, double widthA = 0.5, double widthB = 0.5) {  // "sp" means saw and pulse, "t" triangle
    const juce::String x(a), y(b);
    return {{"oscASaw", x.contains("s")}, {"oscAPulse", x.contains("p")}, {"oscBSaw", y.contains("s")}, {"oscBTriangle", y.contains("t")}, {"oscBPulse", y.contains("p")}, {"oscAWidth", widthA}, {"oscBWidth", widthB}};
}
Values pitch(double a, double b, double fine) { return {{"oscAPitch", a}, {"oscBPitch", b}, {"oscBFine", fine}}; }
Values mix(double a, double b, double noise = 0) { return {{"mixA", a}, {"mixB", b}, {"mixNoise", noise}}; }
Values filter(double cutoff, double resonance, double sweep, double keys = 1, double circuit = 0) { return {{"cutoff", cutoff}, {"resonance", resonance}, {"filterEnv", sweep}, {"filterKeys", keys}, {"circuit", circuit}}; }
Values swept(double a, double d, double s, double r) { return {{"filterAttack", a}, {"filterDecay", d}, {"filterSustain", s}, {"filterRelease", r}}; }
Values loud(double a, double d, double s, double r) { return {{"ampAttack", a}, {"ampDecay", d}, {"ampSustain", s}, {"ampRelease", r}}; }
Values poly(double envelope, double b, bool toPitch, bool toWidth, bool toFilter) { return {{"pmEnv", envelope}, {"pmOscB", b}, {"pmPitchA", toPitch}, {"pmWidthA", toWidth}, {"pmFilter", toFilter}}; }
// Goals: "ab" pitch of A and B, "xy" their widths, "f" the filter. Without an amount the wheel brings the movement.
Values wheel(const char* shape, double rate, double amount, const char* goals, double noise = 0) {
    const juce::String s(shape), g(goals);
    return {{"lfoTriangle", s.contains("t")}, {"lfoSaw", s.contains("s")}, {"lfoSquare", s.contains("q")}, {"lfoRate", rate}, {"lfoAmount", amount}, {"wmNoise", noise},
            {"wmPitchA", g.contains("a")}, {"wmPitchB", g.contains("b")}, {"wmWidthA", g.contains("x")}, {"wmWidthB", g.contains("y")}, {"wmFilter", g.contains("f")}};
}
Values stacked(double voices, double cents, double glide = 0, bool legato = false) { return {{"voiceMode", legato ? 2 : 1}, {"voices", voices}, {"unisonDetune", cents}, {"glide", glide}}; }
Values room(double amount, double size = 0.4) { return {{"space", amount}, {"spaceSize", size}}; }
Values echoes(double amount, double time = 3, double more = 0.35) { return {{"echo", amount}, {"echoTime", time}, {"echoFeedback", more}}; }
}

std::vector<Preset> factoryPresets() {
    struct Made { const char* name; double level; Values values; };  // equally loud
    const std::vector<Made> all{
        // ------------------------------------------------------------------ brass
        {"Brass/Five Voice Brass", 0.78, waves("s", "s") + pitch(0, 0, 7) + mix(0.9, 0.85) + filter(62, 0.16, 7, 2) + swept(0.075, 0.9, 0.52, 0.25) + loud(0.01, 0.8, 0.9, 0.16) + poly(0.08, 0, true, false, false) + wheel("t", 5.2, 0, "ab")},
        {"Brass/Soft Brass Swell", 0.63, waves("s", "s") + pitch(0, 0, 9) + mix(0.85, 0.85) + filter(85, 0.1, 5.6, 2) + swept(0.5, 2, 0.62, 0.7) + loud(0.09, 1, 0.95, 0.5) + wheel("t", 4.8, 0.05, "b")},
        {"Brass/Stadium Brass", 0.59, waves("sp", "s", 0.42) + pitch(0, 0, 11) + mix(1, 1) + filter(140, 0.12, 6.2, 2) + swept(0.012, 0.8, 0.6, 0.2) + loud(0.004, 0.6, 0.95, 0.16) + poly(0.07, 0, true, false, false)},
        {"Brass/Mellow Horns", 0.61, waves("s", "t") + pitch(0, 0, 3) + mix(0.85, 0.5) + filter(300, 0.02, 2.5) + swept(0.09, 0.8, 0.6, 0.25) + loud(0.05, 0.8, 0.9, 0.25) + wheel("t", 5, 0.05, "ab")},
        {"Brass/Brass Stab", 0.68, waves("s", "s") + pitch(0, 0, 9) + mix(1, 1) + filter(70, 0.24, 6.8, 2) + swept(0.006, 0.42, 0.2, 0.16) + loud(0.002, 0.5, 0.45, 0.14) + poly(0.14, 0, true, false, false)},
        // ------------------------------------------------------------------ strings
        {"Strings/Analog Ensemble", 0.50, waves("s", "s") + pitch(0, 0, 11) + mix(0.85, 0.85) + filter(2100, 0.06, 0) + swept(0.3, 1, 0.7, 1) + loud(0.22, 1, 1, 0.6) + wheel("t", 5.4, 0.06, "b") + Values{{"vintage", 0.45}}},
        {"Strings/Silk Strings", 0.34, waves("p", "p", 0.42, 0.6) + pitch(0, 0, 8) + mix(0.85, 0.85) + filter(2900, 0.03, 0) + swept(0.3, 1, 0.8, 1) + loud(0.32, 1, 1, 0.9) + wheel("t", 4.6, 0.42, "xy") + Values{{"vintage", 0.4}}},
        {"Strings/Octave Strings", 0.65, waves("s", "s") + pitch(0, -12, 5) + mix(0.85, 0.6) + filter(1700, 0.05, 1.6) + swept(0.2, 1.5, 0.6, 0.6) + loud(0.16, 1, 0.9, 0.5) + wheel("t", 5.6, 0.06, "a")},
        {"Strings/Tremble Strings", 0.64, waves("s", "s") + pitch(0, 0, -8) + mix(0.8, 0.8) + filter(2000, 0.1, 1) + swept(0.1, 1, 0.8, 0.6) + loud(0.1, 1, 0.9, 0.45) + wheel("t", 8.5, 0.22, "f")},
        // ------------------------------------------------------------------ keys
        {"Keys/Poly Clav", 0.85, waves("p", "p", 0.14, 0.2) + pitch(0, 12, 2) + mix(0.9, 0.5) + filter(700, 0.28, 4, 1, 1) + swept(0.001, 0.4, 0, 0.12) + loud(0.001, 1.6, 0, 0.09) + Values{{"ampTouch", 0.7}, {"filterTouch", 0.6}, {"voices", 10}}},
        {"Keys/Square Stage Piano", 0.64, waves("p", "t", 0.5) + pitch(0, 12, 2) + mix(0.7, 0.55) + filter(420, 0.04, 3.2) + swept(0.001, 0.9, 0.05, 0.3) + loud(0.002, 3, 0, 0.25) + Values{{"ampTouch", 0.75}, {"filterTouch", 0.6}}},
        {"Keys/Draw Poly Organ", 0.46, waves("p", "p") + pitch(0, 12, 1.5) + mix(0.8, 0.55) + filter(2600, 0.02, 0, 2, 1) + loud(0.003, 0.3, 1, 0.05) + wheel("t", 6.2, 0.05, "ab") + Values{{"ampTouch", 0.1}, {"filterTouch", 0}}},
        {"Keys/Plucked Harpsi Five", 1.00, waves("p", "s", 0.1) + pitch(12, 0, 3) + mix(0.6, 0.7) + filter(3800, 0.1, 2.5, 2, 1) + swept(0.001, 0.5, 0, 0.1) + loud(0.001, 1.8, 0, 0.12) + Values{{"ampTouch", 0.15}}},
        {"Keys/Poly Stab Keys", 1.00, waves("sp", "s", 0.4) + pitch(0, 0, 11) + mix(0.9, 0.9) + filter(500, 0.3, 4.4, 1, 1) + swept(0.001, 0.28, 0.1, 0.22) + loud(0.001, 0.6, 0.3, 0.2)},
        {"Keys/Toy Box Square", 0.83, waves("p", "p", 0.5, 0.25) + pitch(12, 24, 3) + mix(0.8, 0.3) + filter(2800, 0, 1, 2) + swept(0.001, 0.5, 0, 0.3) + loud(0.001, 1.2, 0, 0.5)},
        // ------------------------------------------------------------------ mallets
        {"Mallets/Poly-Mod Bells", 0.70, waves("p", "t", 0.5) + pitch(0, 19, 7) + mix(0.8, 0) + filter(5200, 0, 1.2, 2, 1) + swept(0.001, 2.6, 0, 2) + loud(0.001, 4.5, 0, 2.6) + poly(0, 0.5, true, false, false) + Values{{"transpose", -1}}},
        {"Mallets/Gamelan Metal", 1.00, waves("s", "t") + pitch(0, 15, 30) + mix(0.7, 0.15) + filter(3000, 0.1, 1.5, 2) + swept(0.001, 1.2, 0, 1) + loud(0.001, 2.6, 0, 1.4) + poly(0.1, 0.62, true, false, false) + Values{{"transpose", -2}, {"tune", -40}}},
        {"Mallets/Tuned Steel", 0.86, waves("p", "t", 0.5) + pitch(0, 12, 12) + mix(0.8, 0.25) + filter(900, 0.12, 3.4, 2) + swept(0.001, 0.35, 0.1, 0.4) + loud(0.001, 1.3, 0, 0.6) + poly(0.08, 0.34, true, false, false) + Values{{"tune", -25}}},
        {"Mallets/Glass Harmonic", 0.91, waves("p", "t", 0.5) + pitch(12, 31, 4) + mix(0.7, 0.1) + filter(3400, 0, 1, 2, 1) + swept(0.002, 1.6, 0.1, 1.5) + loud(0.002, 3, 0, 2) + poly(0, 0.3, true, false, false) + Values{{"tune", -13}}},
        // ------------------------------------------------------------------ bass
        {"Bass/Unison Growl Bass", 0.73, waves("sp", "s", 0.5) + pitch(0, 0, 6) + mix(1, 1) + filter(150, 0.3, 5) + swept(0.002, 0.6, 0.2, 0.15) + loud(0.002, 0.6, 0.9, 0.09) + stacked(5, 9) + Values{{"vintage", 0.35}}},
        {"Bass/Round Poly Bass", 1.00, waves("s", "") + pitch(0, 0, 0) + mix(1, 0) + filter(160, 0.3, 7) + swept(0.001, 0.5, 0.14, 0.15) + loud(0.001, 1.2, 0.85, 0.08) + stacked(1, 0)},
        {"Bass/Rubber Five Bass", 1.00, waves("s", "p", 0.5, 0.35) + pitch(0, -12, 3) + mix(0.8, 0.8) + filter(120, 0.45, 4.2) + swept(0.001, 0.24, 0.1, 0.12) + loud(0.001, 0.5, 0.6, 0.09) + stacked(1, 0)},
        {"Bass/Sync Bite Bass", 1.00, waves("sp", "s", 0.4) + pitch(7, 0, 0) + mix(0.95, 0.5) + filter(600, 0.12, 3) + swept(0.001, 0.35, 0.15, 0.12) + loud(0.001, 0.7, 0.6, 0.1) + stacked(1, 0) + poly(0.45, 0, true, false, false) + Values{{"oscASync", 1}}},
        {"Bass/Moving Pulse Bass", 0.53, waves("p", "p", 0.35, 0.65) + pitch(0, 0, 7) + mix(0.9, 0.9) + filter(320, 0.1, 2.8, 1, 1) + swept(0.001, 0.5, 0.3, 0.12) + loud(0.002, 0.8, 0.8, 0.1) + wheel("t", 0.6, 0.45, "xy") + stacked(1, 0)},
        {"Bass/Octave Pump Bass", 1.00, waves("s", "p") + pitch(0, 12, 4) + mix(0.95, 0.45) + filter(260, 0.25, 3.6) + swept(0.001, 0.18, 0.05, 0.1) + loud(0.001, 0.35, 0.35, 0.08) + stacked(1, 0)},
        {"Bass/Poly-Mod Growl Bass", 0.79, waves("s", "t") + pitch(0, 0, 0) + mix(0.95, 0.35) + filter(210, 0.2, 2.6) + swept(0.002, 0.6, 0.3, 0.15) + loud(0.002, 0.8, 0.8, 0.12) + poly(0, 0.5, false, false, true) + stacked(1, 0)},
        // ------------------------------------------------------------------ lead
        {"Lead/Hard Sync Lead", 0.57, waves("s", "") + pitch(0, 0, 0) + mix(1, 0) + filter(5200, 0.12, 2, 1, 1) + swept(0.08, 1.6, 0.4, 0.4) + loud(0.002, 0.8, 1, 0.14) + poly(0.72, 0, true, false, false) + stacked(1, 0) + Values{{"oscASync", 1}} + wheel("t", 5.6, 0, "ab")},
        {"Lead/Howling Sync", 0.56, waves("sp", "s", 0.3) + pitch(12, 0, 0) + mix(1, 0.1) + filter(5000, 0.15, 1, 1) + swept(0.35, 1.4, 0.35, 0.4) + loud(0.003, 0.8, 0.95, 0.2) + poly(0.55, 0, true, false, false) + stacked(3, 9, 0.06) + Values{{"oscASync", 1}, {"drive", 0.3}} + wheel("t", 5.8, 0, "ab")},
        {"Lead/Unison Saw Lead", 0.38, waves("s", "s") + pitch(0, 0, 7) + mix(0.9, 0.9) + filter(1900, 0.12, 2) + swept(0.004, 0.8, 0.4, 0.3) + loud(0.003, 0.8, 0.9, 0.18) + stacked(5, 15, 0.07) + wheel("t", 5.5, 0, "ab")},
        {"Lead/Soft Square Lead", 0.52, waves("p", "t", 0.5) + pitch(0, 0, 3) + mix(0.85, 0.4) + filter(900, 0.08, 1.8) + swept(0.02, 0.6, 0.5, 0.3) + loud(0.015, 0.6, 0.9, 0.2) + stacked(1, 0, 0.09, true) + wheel("t", 5.3, 0.06, "ab")},
        {"Lead/Glide Flute Lead", 0.50, waves("", "t") + pitch(0, 12, 0) + mix(0, 1, 0.04) + filter(1500, 0.1, 1) + swept(0.03, 0.4, 0.4, 0.2) + loud(0.04, 0.5, 0.9, 0.15) + stacked(1, 0, 0.06, true) + wheel("t", 5.1, 0.07, "b")},
        {"Lead/Filter Whistler", 0.57, waves("", "t") + pitch(0, 24, 0) + mix(0, 0.7, 0.08) + filter(1046, 0.9, 0, 2, 1) + loud(0.05, 0.5, 1, 0.2) + stacked(1, 0, 0.1, true) + Values{{"filterTouch", 0}, {"vintage", 0.05}} + wheel("t", 5.4, 0.02, "f")},
        {"Lead/Fifth Stack Lead", 0.44, waves("s", "p", 0.5, 0.4) + pitch(0, 7, 3) + mix(0.9, 0.7) + filter(1500, 0.2, 2.4) + swept(0.002, 0.7, 0.35, 0.25) + loud(0.002, 0.7, 0.9, 0.16) + stacked(3, 8, 0.05)},
        // ------------------------------------------------------------------ pad
        {"Pad/Warm Five Pad", 0.61, waves("s", "p", 0.5, 0.45) + pitch(0, 0, 11) + mix(0.9, 0.45) + filter(800, 0.06, 1.8) + swept(0.45, 2.5, 0.6, 1.8) + loud(0.3, 1.5, 0.9, 1.5) + wheel("t", 0.45, 0.4, "y") + Values{{"chorus", 0.45}, {"spread", 0.6}} + room(0.3, 0.6)},
        {"Pad/Voice Pipe Pad", 1.00, waves("p", "p", 0.3, 0.7) + pitch(0, 12, 5) + mix(0.8, 0.35, 0.02) + filter(950, 0.42, 0.8, 1, 1) + swept(0.3, 1, 0.7, 0.8) + loud(0.18, 1, 0.95, 0.6) + wheel("t", 5.2, 0.08, "ab") + Values{{"chorus", 0.5}, {"spread", 0.5}} + room(0.35, 0.65)},
        {"Pad/Pulse Width Cloud", 0.51, waves("p", "p", 0.4, 0.6) + pitch(0, 0, 10) + mix(0.8, 0.8) + filter(1500, 0.08, 1) + swept(0.7, 2, 0.7, 1.8) + loud(0.5, 1.5, 0.9, 1.6) + wheel("t", 0.32, 0.65, "xy") + Values{{"spread", 0.8}, {"chorus", 0.35}} + room(0.35, 0.7)},
        {"Pad/Slow Filter Sweep", 0.96, waves("s", "s") + pitch(0, -12, 9) + mix(0.85, 0.75) + filter(170, 0.5, 5.2) + swept(4.2, 5, 0.25, 2.5) + loud(0.25, 2, 0.95, 2.2) + Values{{"spread", 0.6}, {"chorus", 0.3}} + room(0.3, 0.7)},
        {"Pad/Poly-Mod Haze", 0.75, waves("p", "t", 0.5) + pitch(0, 0, 0) + mix(0.8, 0.3) + filter(1100, 0.1, 1.4) + swept(1.2, 2.5, 0.5, 2) + loud(0.7, 2, 0.9, 2) + poly(0, 0.13, true, true, false) + Values{{"oscBLow", 1}, {"oscBPitch", 30}, {"spread", 0.8}, {"chorus", 0.4}} + room(0.4, 0.75)},
        {"Pad/Dark Water", 0.86, waves("s", "t") + pitch(-12, 0, 6) + mix(0.75, 0.7, 0.03) + filter(280, 0.25, 1.5) + swept(1.8, 3, 0.4, 2.5) + loud(0.8, 2, 0.95, 2.5) + wheel("t", 0.13, 0.3, "f") + Values{{"spread", 0.7}, {"chorus", 0.4}} + room(0.45, 0.85)},
        {"Pad/Sync Choir", 1.00, waves("s", "s") + pitch(14, 0, 0) + mix(0.6, 0.35) + filter(1300, 0.3, 1) + swept(1, 2, 0.6, 1.5) + loud(0.4, 1.5, 0.9, 1.3) + wheel("t", 0.25, 0.35, "a") + Values{{"oscASync", 1}, {"chorus", 0.6}, {"spread", 0.7}} + room(0.35, 0.7)},
        // ------------------------------------------------------------------ pluck
        {"Pluck/Resonant Pluck", 1.00, waves("s", "p", 0.5, 0.3) + pitch(0, 0, 6) + mix(0.85, 0.7) + filter(260, 0.55, 4.8) + swept(0.001, 0.26, 0, 0.25) + loud(0.001, 0.9, 0, 0.35) + Values{{"spread", 0.5}} + echoes(0.22)},
        {"Pluck/Tight Comp", 1.00, waves("p", "p", 0.35, 0.25) + pitch(0, 12, 4) + mix(0.9, 0.45) + filter(520, 0.2, 3.6, 1, 1) + swept(0.001, 0.14, 0, 0.1) + loud(0.001, 0.28, 0, 0.1) + room(0.12)},
        {"Pluck/Echo Sequence", 1.00, waves("s", "s") + pitch(0, 0, 9) + mix(0.9, 0.8) + filter(380, 0.4, 4) + swept(0.001, 0.2, 0.05, 0.2) + loud(0.001, 0.4, 0.1, 0.2) + Values{{"spread", 0.6}} + echoes(0.4, 3, 0.5) + room(0.15)},
        {"Pluck/Noise Tick Pluck", 1.00, waves("p", "t", 0.5) + pitch(0, 12, 3) + mix(0.8, 0.5, 0.18) + filter(480, 0.3, 4.6) + swept(0.001, 0.11, 0, 0.1) + loud(0.001, 0.55, 0, 0.2) + room(0.2)},
        // ------------------------------------------------------------------ effects
        {"Game FX/Wind Machine", 1.00, waves("", "") + mix(0, 0, 1) + filter(700, 0.5, 0.6) + swept(2, 3, 0.6, 2) + loud(0.9, 1, 1, 1.8) + wheel("", 1, 0.75, "f", 1) + Values{{"drive", 0.35}} + Values{{"spread", 0.6}} + room(0.25, 0.7)},
        {"Game FX/Rotor Blades", 0.60, waves("p", "s", 0.3) + pitch(-12, -12, 9) + mix(0.5, 0.5, 0.7) + filter(190, 0.25, 0.5) + loud(0.3, 1, 1, 0.9) + wheel("s", 9.5, 0.75, "f") + stacked(2, 12)},
        {"Game FX/Laser Battle", 0.93, waves("s", "t") + pitch(12, 24, 0) + mix(1, 0) + filter(4500, 0.3, 1.5) + swept(0.001, 0.35, 0, 0.3) + loud(0.001, 0.6, 0.12, 0.35) + poly(0.85, 0.35, true, false, false) + echoes(0.3, 2, 0.5)},
        {"Game FX/Radio Signal", 1.00, waves("p", "p", 0.5) + pitch(24, 0, 0) + mix(0.7, 0) + filter(2600, 0.45, 0, 0, 1) + loud(0.01, 1, 1, 0.1) + poly(0, 0.42, true, false, true) + Values{{"oscBLow", 1}, {"oscBPitch", 30}, {"oscBKeys", 0}} + wheel("q", 3.1, 0.3, "a") + echoes(0.25)},
        {"Game FX/Deep Reactor", 0.65, waves("s", "s") + pitch(-24, -12, 14) + mix(0.9, 0.7, 0.12) + filter(140, 0.55, 1.4) + swept(1.5, 3, 0.7, 2) + loud(0.6, 1, 1, 1.5) + wheel("t", 0.4, 0.4, "f", 0.4) + Values{{"spread", 0.7}, {"drive", 0.3}} + room(0.3, 0.8)},
        {"Game FX/Breaking Surf", 1.00, waves("", "") + mix(0, 0, 1) + filter(520, 0.05, 4.5) + swept(1.6, 2.6, 0.1, 2.2) + loud(1.2, 2.8, 0.25, 2.4) + wheel("", 1, 0.4, "f", 1) + Values{{"drive", 0.3}} + Values{{"spread", 0.8}} + room(0.2, 0.8)},
    };
    std::vector<Preset> made;
    for (const auto& one : all) { auto values = one.values; values.emplace_back("level", one.level); made.push_back({one.name, std::move(values)}); }
    return made;
}

} // namespace tapemouth::analog

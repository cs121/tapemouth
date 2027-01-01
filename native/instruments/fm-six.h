// The wiring, the sounds and the import of FM Six.
#pragma once
#include "instrument.h"

namespace tapemouth::fm {

constexpr int kOperators = 6, kAlgorithms = 32;

// Operators count from 0. moves[i] holds the operators that move i, as bits; always ones with a higher number.
struct Algorithm {
    std::array<uint8_t, kOperators> moves{};
    uint8_t heard = 0;
    int8_t loopTo = 5, loopFrom = 5;
    constexpr int count() const { int n = 0; for (int i = 0; i < kOperators; ++i) n += heard >> i & 1; return n; }
};
// "21 65 54 43" reads: 2 moves 1, 6 moves 5 and so on. Then what is heard, and the loop.
constexpr Algorithm wired(const char* pairs, const char* heard, int to, int from = 0) {
    Algorithm a;
    for (const char* p = pairs; *p; p += p[2] ? 3 : 2) a.moves[size_t(p[1] - '1')] = uint8_t(a.moves[size_t(p[1] - '1')] | 1 << (p[0] - '1'));
    for (const char* p = heard; *p; ++p) a.heard = uint8_t(a.heard | 1 << (*p - '1'));
    a.loopTo = int8_t(to - 1), a.loopFrom = int8_t((from ? from : to) - 1);
    return a;
}
inline constexpr std::array<Algorithm, kAlgorithms> kTable{
    wired("21 65 54 43", "13", 6), wired("21 65 54 43", "13", 2), wired("32 21 65 54", "14", 6), wired("32 21 65 54", "14", 6, 4),
    wired("21 43 65", "135", 6), wired("21 43 65", "135", 6, 5), wired("21 43 53 65", "13", 6), wired("21 43 53 65", "13", 4),
    wired("21 43 53 65", "13", 2), wired("32 21 54 64", "14", 3), wired("32 21 54 64", "14", 6), wired("21 43 53 63", "13", 2),
    wired("21 43 53 63", "13", 6), wired("21 43 54 64", "13", 6), wired("21 43 54 64", "13", 2), wired("21 31 51 43 65", "1", 6),
    wired("21 31 51 43 65", "1", 2), wired("21 31 41 54 65", "1", 3), wired("32 21 64 65", "145", 6), wired("31 32 54 64", "124", 3),
    wired("31 32 64 65", "1245", 3), wired("21 63 64 65", "1345", 6), wired("32 64 65", "1245", 6), wired("63 64 65", "12345", 6),
    wired("64 65", "12345", 6), wired("32 54 64", "124", 6), wired("32 54 64", "124", 3), wired("21 54 43", "136", 5),
    wired("43 65", "1235", 6), wired("54 43", "1236", 5), wired("65", "12345", 6), wired("", "123456", 6)};

std::vector<Preset> factoryPresets();
std::vector<std::pair<juce::String, Values>> readVoices(const juce::MemoryBlock&);  // a bank or a single voice of a DX7

} // namespace tapemouth::fm

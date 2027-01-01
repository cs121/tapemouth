// What stands behind the voices of a synthesizer: the way down from the doubled rate, chorus, echo and hall.
#pragma once
#include "mixing.h"

namespace tapemouth {

struct Finish {
    const float &chorus, &echo, &echoTime, &echoMore, &space, &size;
    int factor = 2;     // how many samples the voices compute for one that is heard
    float fast = 96000;  // and how many that makes in a second

    explicit Finish(Instrument& owner)
        : chorus(owner.knob("chorus", "Chorus", 0, 1, 0, {.help = "Slow, wide copies, as on the racks of the eighties."})),
          echo(owner.knob("echo", "Echo", 0, 1, 0, {.help = "Repeats from side to side."})),
          echoTime(owner.knob("echoTime", "Echo Time", 0, 6, 3, {.label = "Time", .help = "Distance of the repeats in the tempo of the song.", .choices = {"1/16", "1/8T", "1/8", "1/8D", "1/4", "1/4D", "1/2"}})),
          echoMore(owner.knob("echoFeedback", "Echo Feedback", 0, 0.9f, 0.35f, {.label = "Repeats", .help = "How many repeats follow."})),
          space(owner.knob("space", "Space", 0, 1, 0, {.label = "Reverb", .help = "A hall around the sound."})),
          size(owner.knob("spaceSize", "Hall Size", 0, 1, 0.5f, {.label = "Size", .help = "From a small room to a cathedral."})) {}

    void prepare(float hz) {
        rate = hz, factor = rate < 60000 ? 2 : 1, fast = rate * float(factor);
        taps = Oversampler(2).taps;
        const auto near = size_t(juce::nextPowerOfTwo(int(0.04f * rate))), far = size_t(juce::nextPowerOfTwo(int(2.1f * rate)));
        wideLeft.assign(near, 0), wideRight.assign(near, 0), echoLeft.assign(far, 0), echoRight.assign(far, 0);
        hall = std::make_unique<ReverbNode>(double(rate), 2);
        echoLength = 0;
    }
    void silence() {
        before = {}, head = 0;
        for (auto* line : {&wideLeft, &wideRight, &echoLeft, &echoRight}) std::fill(line->begin(), line->end(), 0.f);
        at = 0, chorusPhase = 0, dullLeft = dullRight = blockLeft = blockRight = 0, echoLength = 0;
        if (hall) emptyHall(), hall->at = 0, hall->wait = hall->wait_goal;
        hallIn = {}, hallOut = {}, hallAt = 0, quiet = 0, ringing = false;
    }
    void control() {
        if (!hall) return;
        const double parameters[]{0.5 + 7.5 * size * size, 8 + 22. * size, 0.25 + 0.7 * size, 0.45, 180, 9000, 0.5, 1};
        hall->update(parameters, {0, false});
    }
    // `bus` holds n * factor pairs. `bend` distorts a value at the high rate, `colour` changes a pair afterwards.
    template<class F, class G> void run(const float* bus, float* l, float* r, int n, bool any, double bpm, Declick& stolen, float rest, F bend, G colour) {
        const auto wideMask = int64_t(wideLeft.size()) - 1, echoMask = int64_t(echoLeft.size()) - 1;
        static constexpr std::array<double, 7> beats{0.25, 1. / 3, 0.5, 0.75, 1, 1.5, 2};
        const float wanted = float(std::min(2., beats[size_t(echoTime)] * 60 / (bpm > 0 ? bpm : 120))) * rate;
        if (echoLength == 0) echoLength = wanted;
        const float dark = 1 - std::exp(-tau * 4200 / rate), dc = 1 - std::exp(-tau * 6 / rate);
        quiet = any || echo > 0.001f ? 0 : std::min(quiet + n, 1 << 29);
        const bool room = space > 0.0005f;
        const auto read = [](const std::vector<float>& line, int64_t now, float late, int64_t mask) {
            const auto whole = int64_t(late);
            const float t = late - float(whole), a = line[size_t((now - whole) & mask)], b = line[size_t((now - whole - 1) & mask)];
            return a + t * (b - a);
        };
        const int length = int(taps.size());
        for (int i = 0; i < n; ++i, ++at) {
            float y[2];
            for (size_t c = 0; c < 2; ++c) {
                if (factor == 1) { y[c] = bend(bus[size_t(2 * i) + c]); continue; }
                for (int s = 0; s < 2; ++s) {
                    const auto slot = size_t((head + s) & 63);
                    before[c][slot] = before[c][slot + 64] = bend(bus[size_t(4 * i + 2 * s) + c]);
                }
                y[c] = dot(taps.data(), &before[c][size_t(((head + 1) & 63) + 64 - length + 1)], length);
            }
            if (factor == 2) head = (head + 2) & 63;
            const auto gone = stolen.next();
            y[0] += rest * gone.left, y[1] += rest * gone.right;
            blockLeft += dc * (y[0] - blockLeft), blockRight += dc * (y[1] - blockRight);
            y[0] -= blockLeft, y[1] -= blockRight;
            colour(y);
            wideLeft[size_t(at & wideMask)] = y[0], wideRight[size_t(at & wideMask)] = y[1];
            if (chorus > 0.001f) {
                const float p = float(chorusPhase), base = 0.0085f * rate, far = 0.0026f * rate, much = 0.62f * chorus;
                const auto wave = [&](float turn) { const float x = p + turn, t = x - std::floor(x); return 1 - 4 * std::abs(t - 0.5f); };
                const float a = read(wideLeft, at, base + far * wave(0), wideMask), b = read(wideRight, at, base + far * wave(0.5f), wideMask),
                            c = read(wideLeft, at, 1.37f * base + 0.7f * far * wave(0.27f), wideMask), d = read(wideRight, at, 1.37f * base + 0.7f * far * wave(0.77f), wideMask);
                y[0] = (1 - 0.3f * chorus) * y[0] + much * (a + 0.5f * d), y[1] = (1 - 0.3f * chorus) * y[1] + much * (b + 0.5f * c);
            }
            chorusPhase += 0.55 / double(rate);
            echoLength += 0.0004f * (wanted - echoLength);
            const float fromLeft = read(echoLeft, at, echoLength, echoMask), fromRight = read(echoRight, at, echoLength, echoMask);
            dullLeft += dark * (fromLeft - dullLeft), dullRight += dark * (fromRight - dullRight);
            echoLeft[size_t(at & echoMask)] = 0.5f * (y[0] + y[1]) + echoMore * dullRight, echoRight[size_t(at & echoMask)] = (0.5f + 0.5f * echoMore) * dullLeft;
            y[0] += echo * dullLeft, y[1] += echo * dullRight;
            // The hall works in whole pieces, whatever the host asks for.
            hallIn[size_t(2 * hallAt)] = y[0], hallIn[size_t(2 * hallAt) + 1] = y[1];
            const float wet = 0.75f * space;
            l[i] += y[0] * (1 - 0.25f * space) + wet * hallOut[size_t(2 * hallAt)];
            r[i] += y[1] * (1 - 0.25f * space) + wet * hallOut[size_t(2 * hallAt) + 1];
            if (++hallAt == kTick) {
                hallAt = 0;
                const bool on = room && float(quiet) < 14 * rate;
                if (on) hallOut = hallIn, hall->run(hallOut.data(), kTick, nullptr);
                else {
                    hallOut = {};
                    if (ringing) emptyHall();
                }
                ringing = on;
            }
        }
        chorusPhase -= std::floor(chorusPhase);
    }
private:
    float rate = 48000;
    std::vector<float> taps;
    std::array<std::array<float, 128>, 2> before{};
    int head = 0;
    std::vector<float> wideLeft, wideRight, echoLeft, echoRight;
    int64_t at = 0;
    double chorusPhase = 0;
    float echoLength = 0, dullLeft = 0, dullRight = 0, blockLeft = 0, blockRight = 0;
    std::unique_ptr<ReverbNode> hall;
    std::array<float, 2 * kTick> hallIn{}, hallOut{};
    int hallAt = 0, quiet = 0;
    bool ringing = false;
    void emptyHall() {  // on the audio thread, so nothing may be allocated
        auto& h = *hall;
        std::fill(h.lines.begin(), h.lines.end(), 0.f);
        for (auto& side : h.diffuser) for (auto& line : side) std::fill(line.begin(), line.end(), 0.f);
        for (auto& side : h.place) for (auto& x : side) x = 0;
        std::fill(h.input.data.begin(), h.input.data.end(), 0.f), h.input.head = 0;
        h.low_a = h.low_b = h.high_a = h.high_b = {};
        for (int k = 0; k < ReverbNode::kLines; ++k) h.store[k] = h.sway[k] = 0, h.length[k] = h.goal[k], h.phase[k] = k * 0.618;
    }
};

} // namespace tapemouth

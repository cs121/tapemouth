#include "Synth.h"
#include "Grains.h"
#include "Tempo.h"
#include "Upsampler.h"
#include <vector>

namespace helix {
using namespace dsp;
namespace {
struct Channel { bool pedal = false; float bend = 0, wheel = 0, pressure = 0, slide = 0; };
struct Voice {
    enum Stage { idle, rising, falling, holding, tail } stage = idle;
    int note = 0, channel = 0;
    uint64_t serial = 0;
    bool down = true;
    float hz = 0, vel = 0, env = 0, transient = 1, releaseLevel = 0, pressure = 0;
    float phase[4]{}, op[4]{}, harmonic[5]{};
    float step[4]{}, pmStep[4]{}, partialStep[5]{}, partialGain[5]{}, pmDepth=0;
    float feed = 0, lfo = 0, wander = 0, freq = 0, g = 0, bal = 0;
    float left = 0, right = 0, prevL = 0, prevR = 0, fade = 0;
    float dark = 0, sway = 0, syncStep = 0;
    Filter filter, steep;
    Synced synced;
    Random rng{}, grainRng{};
    void off() noexcept {
        if (stage == idle || stage == tail) return;
        stage = tail;
        releaseLevel = env;
    }
};

struct Coefficients {
    float tune[4]{}, addWeight[5]{}, addRatio[5]{};
    float att = 0, dec = 0, rel = 0, speed = 0, fmRatio = 0, gain = 0, wetTime = 0;
    void update(const Genes& p, float sr, float bpm) noexcept {
        float sum = .25f;
        for (size_t j = 0; j < 4; ++j) {
            float semis = 48*(p[pitch+j*5]-.5f) + p[fine+j*5]-.5f;
            tune[j] = std::exp2(semis / 12);
            sum += p[level+j*5];
        }
        gain = .38f / sum;
        float weight = 1;
        for (int j = 0; j < 5; ++j) {
            float n = static_cast<float>(j+1);
            addRatio[j] = n*(1 + p[stretch]*p[stretch]*.039f*(n*n-1));
            addWeight[j] = weight*.53f;
            weight *= .27f + .58f*p[tilt];
        }
        att = 1/(sr*.002f*std::exp2(11*p[attack]));
        dec = 5/(sr*.02f*std::exp2(8*p[decay]));
        rel = 1/(sr*.012f*std::exp2(10*p[release]));
        float hz = .035f*std::exp2(9*p[rate]), echoTime = .055f + .59f*p[timeEcho];
        if (bpm > 0) {
            hz = static_cast<float>(1/tempo::snap(1/hz,bpm));
            echoTime = static_cast<float>(tempo::snap(echoTime,bpm));
        }
        speed = hz/sr;
        fmRatio = .5f*std::exp2(4*p[ratio]);
        wetTime = sr*std::min(echoTime,.8f);
    }
};

struct Delay {
    std::vector<std::array<float,2>> ring;
    int at = 0, valid = 0;
    float smooth[2]{};
    void reset() noexcept { at = valid = 0; smooth[0] = smooth[1] = 0; }
    float tap(int ch, float samples) const noexcept {
        int n = static_cast<int>(samples);
        if (valid <= n+1) return 0;
        int i = at - n;
        if (i <= 0) i += static_cast<int>(ring.size());
        return std::lerp(ring[i == static_cast<int>(ring.size()) ? 0 : i][ch],ring[i-1][ch],samples-static_cast<float>(n));
    }
    void process(float& l, float& r, float samples, const Genes& p) noexcept {
        float coeff = .05f + .9f*(1-p[damp]);
        smooth[0] += coeff*(tap(0,samples)-smooth[0]);
        smooth[1] += coeff*(tap(1,samples*(1+.36f*p[offset]))-smooth[1]);
        auto bound = [](float x) { return std::isfinite(x) ? std::clamp(x,-2.f,2.f) : 0.f; };
        ring[at] = {bound(l + smooth[1]*.77f*p[regeneration]), bound(r + smooth[0]*.77f*p[regeneration])};
        l += p[echo]*smooth[0]*.73f;
        r += p[echo]*smooth[1]*.73f;
        valid = std::min(valid+1, static_cast<int>(ring.size()));
        if (++at == static_cast<int>(ring.size())) at = 0;
    }
};

Genes targetFor(const Values& input) noexcept {
    auto p = express(input);
    for (size_t i = pitch; i < cutoff; i += 5) p[i] = std::round(p[i]*48)/48;
    return p;
}
}

struct Synth::Engine {
    Sine sine;
    std::array<Voice,polyphony> voices{};
    std::array<Cloud,polyphony> clouds{};
    std::array<Channel,16> channels{};
    bool mpe = false; // every note has a channel of its own, 2 to 16
    int chosen = -1; // registered parameter on channel 1
    Delay delay;
    Colour colourL, colourR;
    // The voices run at 44.1 to 88 kHz. Above that only their sum is raised to the device's rate.
    static constexpr int maxStages = 3;
    std::array<std::array<Upsampler,2>,maxStages> raise{};
    std::array<std::array<float,2>,1<<maxStages> ready{};
    int stages = 0, taken = 0;
    Genes target{}, p{};
    Coefficients c;
    uint64_t serial = 0;
    unsigned clock = 0;
    int smoothing = 0;
    float sr = 48000, bpm = 0, wet = 0, glide = 0, fall = 0, meter = 0, meterFall = 0;
    void clear() noexcept {
        voices = {};
        channels = {};
        delay.reset();
        colourL = colourR = {};
        for (auto& stage : raise) for (auto& side : stage) side.reset();
        taken = 0;
        clock = 0;
        serial = 0;
        meter = 0;
        p = target;
        smoothing = 0;
        c.update(p,sr,bpm);
        wet = c.wetTime;
    }
    void start(int channel, int note, int value) noexcept {
        size_t best = 0;
        auto rank = [](const Voice& v) { return v.stage == Voice::idle ? 0 : v.stage == Voice::tail ? 1 : 2; };
        for (size_t i=1; i < voices.size(); ++i) {
            auto a = rank(voices[i]), b = rank(voices[best]);
            if (a < b || (a == b && voices[i].serial < voices[best].serial)) best = i;
        }
        auto& v = voices[best];
        float l = v.left, r = v.right;
        v = {};
        v.prevL = l;
        v.prevR = r;
        v.fade = 1;
        v.stage = Voice::rising;
        v.note = note;
        v.channel = channel;
        v.vel = static_cast<float>(value)/127;
        v.serial = ++serial;
        v.hz = 440*std::exp2(static_cast<float>(note-69)/12);
        v.rng.state = static_cast<uint32_t>(serial*137 + note);
        v.grainRng.state = v.rng.next();
        v.lfo = .12f*v.rng.uniform();
        for (auto& f : v.phase) f = v.rng.uniform();
        clouds[best].reset();
    }
    void envelope(Voice& v) const noexcept {
        switch (v.stage) {
            case Voice::rising:
                v.env += c.att;
                if (v.env >= 1) { v.env = 1; v.stage = Voice::falling; }
                break;
            case Voice::falling:
                v.env += c.dec*(p[sustain]-v.env);
                if (std::abs(v.env-p[sustain]) < .0001f) v.stage = Voice::holding;
                break;
            case Voice::holding: v.env += glide*(p[sustain]-v.env); break;
            case Voice::tail:
                v.env -= v.releaseLevel*c.rel;
                if (v.env <= .00001f) { v.env = 0; v.stage = Voice::idle; }
                break;
            case Voice::idle: break;
        }
    }
    void modulate(Voice& v) const noexcept {
        auto& ch = channels[v.channel];
        const Channel all = mpe && v.channel ? channels[0] : Channel{};
        const float wheel = ch.wheel+all.wheel;
        float sinLfo = sine.cycle(v.lfo);
        float lfo = mix(sinLfo, std::clamp(7*sinLfo,-1.f,1.f), p[shape]);
        float bend = ch.bend + all.bend + (.45f*square(p[vibrato]) + wheel*.4f)*lfo
                     + p[sweep]*p[sweep]*30*v.transient + p[drift]*.16f*sine(v.lfo*.5f)
                     + v.wander*p[wobble]*.36f;
        v.freq = v.hz*std::exp2(bend/12)/sr;
        // All pitch sources and ratios use this same control tick.
        for (size_t j=0; j<4; ++j) v.step[j]=std::min(v.freq*c.tune[j],.47f);
        if (p[hardSync] > 0) v.syncStep=std::min(v.freq*c.tune[1]*std::exp2(3*p[syncSweep]*v.env),.47f);
        v.sway = .5f*p[pwm]*lfo;
        float base = v.freq*c.tune[0];
        for (int j=0; j<5; ++j) {
            float step = base*c.addRatio[j];
            v.partialStep[j] = step;
            v.partialGain[j] = c.addWeight[j]*std::clamp((.46f-step)*16,0.f,1.f);
        }
        float modulator = base*c.fmRatio;
        v.pmStep[0]=std::min(.45f,base);
        v.pmStep[1]=std::min(.45f,modulator);
        v.pmStep[2]=std::min(.45f,base*1.5f);
        v.pmStep[3]=std::min(.45f,modulator*2);
        v.pmDepth = .58f*std::clamp(1.2f-modulator*6,0.f,1.f);
        float mod = (v.env-.3f)*p[contour]*2.6f + lfo*p[depth]*2.5f
                    + std::max({ch.pressure,all.pressure,v.pressure})*1.5f + wheel + ch.slide;
        float freq = 36*std::exp2(8.9f*p[cutoff] + mod - .63f*p[age]);
        v.g = std::tan(pi*std::clamp(freq/sr, .0001f,.42f));
        float side = (static_cast<float>((v.note*7 + v.serial*3)%11) - 5)*.064f;
        v.bal = std::clamp(2*p[pan]-1 + side*p[spread] + .58f*lfo*p[motion],-.98f,.98f);
    }

    float hybrid(Voice& v) const noexcept {
        float mixed = 0;
        const float master = v.phase[0];
        for (size_t j = 0; j < 4; ++j) {
            float step = v.step[j];
            const float width = std::clamp(p[pulse+j*5] + (j & 1 ? -v.sway : v.sway),0.f,1.f);
            float x = oscillator(sine, v.phase[j], step, p[wave+j*5], width);
            if (j == 1 && p[hardSync] > 0) x = mix(x,v.synced.process(sine,master,v.step[0],v.syncStep,p[waveB],width),p[hardSync]);
            v.phase[j] = advance(v.phase[j],step);
            mixed += x*p[level+j*5];
        }
        float add = 0;
        for (int j=0; j < 5; ++j) {
            float step = v.partialStep[j];
            if (step < .46f) {
                v.harmonic[j] = advance(v.harmonic[j],step);
                add += sine.cycle(v.harmonic[j])*v.partialGain[j];
            }
        }
        for (int j=0; j<4; ++j) v.op[j] = advance(v.op[j],v.pmStep[j]);
        float index = square(p[indexPM])*v.pmDepth;
        float d = sine(v.op[3] + v.feed*.16f*p[feedback]);
        v.feed = d;
        float cc = sine(v.op[2] + d*index);
        float b = sine(v.op[1] + cc*index*(1-p[route]));
        float a = sine(v.op[0] + b*index);
        float pm = mix(a, .58f*a + .42f*cc, p[route]);
        float dry = mixed*c.gain;
        float blend = mix(dry, .32f*add, p[partials]*(.44f+.31f*v.env));
        return mix(blend, pm*.21f, p[indexPM]*.81f);
    }
    void voice(size_t i, float& l, float& r) noexcept {
        auto& v = voices[i];
        if (v.stage == Voice::idle) return;
        envelope(v);
        float white = v.rng.bipolar();
        v.wander += .001f*(white*22 - v.wander);
        v.lfo = advance(v.lfo,c.speed);
        if ((clock & 7) == 0 || v.freq == 0) modulate(v);
        float x = hybrid(v);
        x += white*(.14f*p[noise] + x*.43f*p[rough]);
        x = clouds[i].process(x, p, v.grainRng, sine, sr);
        v.dark += (.68f-.61f*p[age])*(x-v.dark);
        x = mix(x,v.dark,p[warmth]);
        x = v.filter.process(x, v.g, 1.94f-1.72f*p[resonance], p[mode]);
        if (p[slope] > 0) x = mix(x,v.steep.process(x,v.g,1.94f-.6f*p[resonance],p[mode]),p[slope]);
        x *= v.env*mix(1.f, v.vel, p[velocity])*(1 + 1.6f*p[hit]*v.transient);
        v.transient = v.transient < 1.e-12f ? 0.f : v.transient*fall;
        v.fade = std::max(0.f,v.fade - 500/sr);
        v.left = x*(1-v.bal) + v.prevL*v.fade;
        v.right = x*(1+v.bal) + v.prevR*v.fade;
        l += v.left;
        r += v.right;
    }
    void frame(float& l, float& r) noexcept {
        if (smoothing > 0) {
            for (size_t j=0; j<count; ++j) p[j] += glide*(target[j]-p[j]);
            if (--smoothing == 0) p=target;
            if ((clock & 7) == 0 || !smoothing) c.update(p,sr,bpm);
        }
        l = r = 0;
        for (size_t i=0; i<voices.size(); ++i) voice(i,l,r);
        float driveAmount = 5*square(p[drive]);
        l = colourL.process(l,driveAmount);
        r = colourR.process(r,driveAmount);
        wet += glide*(c.wetTime-wet);
        delay.process(l,r,wet,p);
        auto limit = [this](float x) {
            x *= 1.46f*square(p[output]);
            if (!std::isfinite(x)) return 0.f;
            float a = std::abs(x);
            return a <= .72f ? x : std::copysign(.72f + .24f*(a-.72f)/(a-.48f),x);
        };
        l = limit(l);
        r = limit(r);
        meter = std::max({std::abs(l),std::abs(r),meter*meterFall});
        ++clock;
    }
    void next(float& l, float& r) noexcept {
        if (taken == 0) {
            frame(ready[0][0],ready[0][1]);
            for (int s=0; s<stages; ++s) for (size_t side=0; side<2; ++side) {
                std::array<float,1<<maxStages> from;
                for (int i=0; i<1<<s; ++i) from[i] = ready[i][side];
                for (int i=0; i<1<<s; ++i) raise[s][side].process(from[i],ready[2*i][side],ready[2*i+1][side]);
            }
        }
        l = ready[taken][0];
        r = ready[taken][1];
        if (stages > 0) { l = std::clamp(l,-.96f,.96f); r = std::clamp(r,-.96f,.96f); } // between two limited samples
        taken = (taken+1) & ((1<<stages)-1);
    }
};

Synth::Synth() : engine(std::make_unique<Engine>()) { prepare(48000, initial().values); }
Synth::~Synth() = default;
void Synth::prepare(double rateHz, const Values& v) {
    auto& e = *engine;
    e.sr = static_cast<float>(std::isfinite(rateHz) ? std::clamp(rateHz, 8000., 384000.) : 48000.);
    for (e.stages = 0; e.stages < Engine::maxStages && e.sr >= 88000; ++e.stages) e.sr *= .5f;
    e.glide = 1-std::exp(-1/(.005f*e.sr));
    e.fall = std::exp(-1/(.026f*e.sr));
    e.meterFall = std::exp(-1/(.21f*e.sr));
    e.delay.ring.resize(static_cast<size_t>(1.1f*e.sr)+4);
    set(v);
    reset();
}
void Synth::set(const Values& v) noexcept {
    auto next=targetFor(v);
    if (engine->target==next) return;
    engine->target=next;
    engine->smoothing=static_cast<int>(engine->sr*.080f);
}
void Synth::tempo(float bpm) noexcept {
    bpm = bpm >= 20 && bpm <= 999 ? bpm : 0;
    if (engine->bpm==bpm) return;
    engine->bpm=bpm;
    engine->smoothing=std::max(engine->smoothing,1);
}
void Synth::reset() noexcept { engine->clear(); }
float Synth::peak() const noexcept { return engine->meter; }
int Synth::activeVoices() const noexcept {
    int n = 0;
    for (const auto& v : engine->voices) n += (v.stage != Voice::idle);
    return n;
}
void Synth::midi(int status, int a, int b) noexcept {
    int ch = status & 15, type = status >> 4;
    a &= 127;
    b &= 127;
    Channel& c = engine->channels[ch];
    if (type == 9 && b) { engine->start(ch,a,b); return; }
    const bool own = engine->mpe && ch; // a note alone bends by up to 48 semitones
    if (type == 14) c.bend = static_cast<float>(a + 128*b - 8192)/(own ? 8192.f/48 : 4096.f);
    if (type == 13) c.pressure = static_cast<float>(a)/127;
    if (type == 11) {
        if (a == 1) c.wheel = static_cast<float>(b)/127;
        if (a == 64) c.pedal = b >= 64;
        if (a == 74 && own) c.slide = static_cast<float>(b-64)/32; // two octaves of the filter to either side
        if (ch == 0 && a == 101) engine->chosen = (engine->chosen & 127) | b<<7;
        if (ch == 0 && a == 100) engine->chosen = (engine->chosen & ~127) | b;
        if (ch == 0 && a == 6 && engine->chosen == 6) {
            engine->mpe = b > 0;
            for (auto& each : engine->channels) each = {};
        }
        if (a == 121) c = {};
    }
    for (auto& v : engine->voices) {
        if (v.stage == Voice::idle || (v.channel != ch && !(engine->mpe && !ch && type == 11))) continue; // channel 1 is for all
        if ((type == 8 || type == 9) && v.note == a) v.down = false;
        if (type == 10 && v.note == a) v.pressure = static_cast<float>(b)/127;
        if (type == 11 && a == 123) v.down = false;
        if (type == 11 && a == 120) v = {};
        if (!v.down && !engine->channels[v.channel].pedal && !(engine->mpe && engine->channels[0].pedal)) v.off();
    }
}
void Synth::render(float* l, float* r, int frames) noexcept {
    for (int i=0; i<frames; ++i) engine->next(l[i],r[i]);
}
}

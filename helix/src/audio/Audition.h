#pragma once
#include "Synth.h"
#include "genetics/Growth.h"
#include <atomic>

namespace helix {
// Single producer (editor) and one audio consumer. Only fixed-size data crosses threads.
class Audition {
    Synth player;
    std::array<std::atomic<float>,total> packet{};
    std::atomic<int> key{-1};
    std::atomic<const float*> tape{nullptr};  // belongs to the Lab, which keeps it as long as the plug-in lives
    std::atomic<unsigned> version{0};
    unsigned consumed=0;
    Values pending{};
    const float *pendingTape=nullptr, *taped=nullptr;
    double tapeStep=.5;
    int pendingNote=-1, note=-1, ageFrames=0, releaseAt=0, endAt=0, fadeLength=1, fadeOut=0;
    float peak=0;
    void receive() noexcept {
        const auto seq=version.load();
        if ((seq&1u) || seq==consumed) return;
        Values v;
        for (size_t j=0; j<total; ++j) v[j]=packet[j].load();
        int n=key.load();
        const float* t=tape.load();
        if (version.load()!=seq) return;
        consumed=seq;
        pending=v;
        pendingNote=n;
        pendingTape=t;
        if (note>=0 && fadeOut==0) fadeOut=fadeLength;
    }
public:
    void play(const Genome& g, int midiNote) noexcept {
        version.fetch_add(1);
        for (size_t j=0; j<total; ++j) packet[j].store(g.values[j]);
        key.store(midiNote);
        tape.store(nullptr);
        version.fetch_add(1);
    }
    void play(const float* recording) noexcept {
        version.fetch_add(1);
        key.store(0);
        tape.store(recording);
        version.fetch_add(1);
    }
    void tempo(float bpm) noexcept { player.tempo(bpm); }
    void stop() noexcept { play({},-1); }
    void reset() noexcept {
        consumed=version.load() & ~1u;
        pendingNote=note=-1;
        ageFrames=fadeOut=0;
        peak=0;
    }
    void prepare(double sr) {
        player.prepare(sr,initial().values);
        sr=std::isfinite(sr) ? std::clamp(sr,8000.,384000.) : 48000.;
        tapeStep=Recording::rate/sr;
        releaseAt=static_cast<int>(sr*1.1);
        endAt=static_cast<int>(sr*1.85);
        fadeLength=static_cast<int>(sr*.005);
        reset();
    }
    float mixInto(float* l, float* r, int frames) noexcept {
        receive();
        peak=0;
        float a[64],b[64];
        int i=0;
        while (i<frames) {
            if (note<0) {
                if (pendingNote<0) break;
                note=pendingNote;
                pendingNote=-1;
                ageFrames=0;
                taped=pendingTape;
                if (!taped) {
                    player.set(pending);
                    player.reset();
                    player.midi(0x90,note,103);
                }
            }
            if (ageFrames==releaseAt && !taped) player.midi(0x80,note,0);
            int n=std::min({64,frames-i,(ageFrames<releaseAt ? releaseAt : endAt)-ageFrames});
            if (fadeOut>0) n=std::min(n,fadeOut);
            if (!taped) player.render(a,b,n);
            else for (int j=0;j<n;++j) {
                const double at=(ageFrames+j)*tapeStep;
                const int k=static_cast<int>(at);
                a[j]=b[j]=k+1<Recording::frames ? std::lerp(taped[k],taped[k+1],static_cast<float>(at-k)) : 0.f;
            }
            for (int j=0; j<n; ++j,++i,++ageFrames) {
                float gain=static_cast<float>(std::min({fadeLength,endAt-ageFrames,
                    fadeOut>0 ? fadeOut-j : fadeLength}))/static_cast<float>(fadeLength);
                l[i]=std::clamp(l[i]+gain*a[j],-.96f,.96f);
                r[i]=std::clamp(r[i]+gain*b[j],-.96f,.96f);
                peak=std::max({peak,std::abs(l[i]),std::abs(r[i])});
            }
            if ((fadeOut>0 && (fadeOut-=n)==0) || ageFrames>=endAt) { note=-1; fadeOut=0; }
        }
        return peak;
    }
};
}

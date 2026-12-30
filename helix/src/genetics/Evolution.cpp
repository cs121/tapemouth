#include "Evolution.h"
#include "audio/Synth.h"
#include <vector>

namespace helix {
namespace {
constexpr int rateHz=24000, frames=32768, trials=24;

float correlation(const float* x, int length, int lag) {
    double ab=0,aa=0,bb=0;
    for (int i=lag;i<length;i+=3) {
        double a=x[i], b=x[i-lag];
        ab+=a*b;
        aa+=a*a;
        bb+=b*b;
    }
    return static_cast<float>(ab/std::sqrt(aa*bb+1.e-30));
}

float difference(const Traits& a, const Traits& b) {
    float envelope=0;
    for (size_t j=0;j<a.envelope.size();++j)
        envelope+=std::abs(a.envelope[j]-b.envelope[j]);
    return .25f*std::abs(a.bass-b.bass) + .38f*std::abs(a.brightness-b.brightness)
          +.22f*std::abs(a.periodicity-b.periodicity) +.12f*std::abs(a.harmonicity-b.harmonicity)
          +.17f*std::abs(a.stereo-b.stereo) +.08f*std::abs(a.motion-b.motion)
          +.1f*std::abs(a.crest-b.crest) +.45f*envelope/static_cast<float>(a.envelope.size());
}
float fitness(const Traits& t, const Traits& parent, int profile) {
    auto db=[](float x) { return 20*std::log10(std::max(x,1.e-7f)); };
    float penalty=.018f*std::max(0.f,std::abs(db(t.rms)-db(parent.rms))-4);
    penalty+=.03f*std::max(0.f,-49-db(t.rms)) + .15f*std::max(0.f,-t.stereo);
    penalty+=.28f*std::max(0.f,t.brightness-.78f);
    if (t.peak>.84f) penalty+=.3f;
    float reward=0;
    switch (profile) {
        case 12: reward=.12f*t.bass+.08f*t.periodicity; break;
        case 13: reward=.1f*t.periodicity+.08f*t.harmonicity; break;
        case 14: reward=.1f*t.crest+.13f*t.transient; break;
        case 3: case 9: reward=.12f*t.motion+.07f*t.transient; break;
        case 8: case 11: reward=.1f*t.harmonicity+.07f*t.motion; break;
        default: reward=.12f*t.motion+.06f*(1-t.stereo); break;
    }
    return unit(.75f+reward-penalty);
}
}

Traits analyse(const float* left,const float* right,int n,float sr,float pitchHz) {
    Traits t;
    if (n<64 || !(sr>0 && pitchHz>0)) return t;
    double ll=0,rr=0,lr=0,low=0,high=0,early=0;
    float lo[2]{},hi[2]{};
    const float lp=1-std::exp(-6.2831853f*240/sr);
    const float hp=1-std::exp(-6.2831853f*3200/sr);
    for (int i=0;i<n;++i) {
        float l=left[i],r=right[i];
        if (!std::isfinite(l) || !std::isfinite(r)) return {};
        double energy=l*l+r*r;
        ll+=l*l; rr+=r*r; lr+=l*r;
        if (i<sr*.07f) early+=energy;
        for (int j=0;j<2;++j) {
            float x=j ? r : l;
            lo[j]+=lp*(x-lo[j]);
            hi[j]+=hp*(x-hi[j]);
            low+=lo[j]*lo[j];
            high+=(x-hi[j])*(x-hi[j]);
        }
        auto& bin=t.envelope[static_cast<size_t>(i)*t.envelope.size()/n];
        bin=std::max({bin,std::abs(l),std::abs(r)});
        t.peak=std::max(t.peak,bin);
    }
    double energy=ll+rr;
    if (energy<1.e-15) return {};
    t.rms=static_cast<float>(std::sqrt(energy/(2*n)));
    t.bass=static_cast<float>(std::sqrt(low/energy));
    t.brightness=static_cast<float>(std::sqrt(high/energy));
    t.stereo=static_cast<float>(lr/std::sqrt(ll*rr+1.e-30));
    t.transient=unit(static_cast<float>(std::sqrt(early/energy)));
    t.crest=unit(std::log2(t.peak/t.rms)/5);
    float previous=0;
    for (auto& sample:t.envelope) {
        sample/=t.peak;
        t.motion+=std::abs(sample-previous);
        previous=sample;
    }
    t.motion=unit(t.motion*.14f);
    const float* signal=ll>=rr ? left : right;
    int period=std::max(2,static_cast<int>(std::round(sr/pitchHz)));
    for (int k=1; k<=4; ++k)
        t.harmonicity=std::max(t.harmonicity,correlation(signal,n,period*k));
    t.periodicity=t.harmonicity;
    for (int lag=12;lag<=std::min(n/4,480);lag+=std::max(2,lag/16))
        t.periodicity=std::max(t.periodicity,correlation(signal,n,lag));
    return t;
}

Generation evolve(const Genome& source,float amount,int family,uint32_t sequence,
                  std::stop_token stop,std::atomic<int>* progress) {
    Generation result;
    result.parent.genome=source;
    result.family=family;
    result.sequence=sequence;
    result.strength=unit(amount,0);
    if (result.strength<=0 || source.locks.all() || stop.stop_requested()) return result;
    Synth offline;
    std::vector<float> l(frames),r(frames);
    int note=auditionNote(source.profile);
    float hz=440*std::exp2(static_cast<float>(note-69)/12);
    auto evaluate=[&](const Genome& g) {
        offline.set(g.values);
        offline.reset();
        offline.midi(0x90,note,103);
        for (int at=0;at<frames;at+=256) {
            if (stop.stop_requested()) return Traits{};
            if (at==26368) offline.midi(0x80,note,0);
            offline.render(l.data()+at,r.data()+at,256);
        }
        return analyse(l.data(),r.data(),frames,rateHz,hz);
    };
    offline.prepare(rateHz,source.values);
    result.parent.traits=evaluate(source);
    auto& reference=result.parent.traits;
    Random rng{source.seed ^ (0x9e3779b9u*(sequence+1))};
    std::vector<Candidate> pool;
    pool.reserve(trials);
    for (int j=0;j<trials && !stop.stop_requested();++j) {
        if (progress) progress->store(100*j/trials,std::memory_order_relaxed);
        auto g=mutate(source,rng.next(),result.strength,family);
        float genetic=distance(g,source);
        if (genetic<.00001f) continue;
        auto t=evaluate(g);
        if (t.peak<.0008f || t.rms<.00004f || t.peak>=.959f) continue;
        float delta=difference(t,reference);
        if (delta<.002f*result.strength) continue;
        float fit=fitness(t,reference,source.profile);
        float wanted=result.strength*(family<0 ? .45f : .17f);
        float similarity=unit(1-std::abs(delta-wanted));
        pool.push_back({g,t,.8f*fit+.2f*similarity,genetic});
    }
    // A weak but distinct variant may be a better eighth choice than a duplicate of the first.
    while (result.size<result.children.size() && !pool.empty() && !stop.stop_requested()) {
        auto best=pool.end();
        float bestScore=-1;
        for (auto it=pool.begin(); it!=pool.end(); ++it) {
            float novelty=difference(it->traits,reference);
            for (size_t k=0;k<result.size;++k)
                novelty=std::min(novelty,difference(it->traits,result.children[k].traits));
            if (novelty<.001f*result.strength) continue;
            float score=it->score+.44f*unit(4*novelty);
            if (score>bestScore) { bestScore=score; best=it; }
        }
        if (best==pool.end()) break;
        result.children[result.size++]=*best;
        pool.erase(best);
    }
    if (progress) progress->store(100,std::memory_order_relaxed);
    return result;
}
}

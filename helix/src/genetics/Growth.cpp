#include "Growth.h"
#include "Factory.h"
#include "audio/Synth.h"
#include <complex>
#include <numbers>
#include <thread>

namespace helix {
namespace {
constexpr int frames=Recording::frames, rateHz=Recording::rate;
constexpr int window=2048, hop=1024, slices=frames/hop, bands=72, steps=128;
constexpr float quietest=-60;
constexpr double turn=2*std::numbers::pi;

struct Fourier {
    std::array<std::complex<float>,window/2> twiddle;
    std::array<float,window> fade;
    std::array<int,window/2> band;
    Fourier() {
        for (int i=0;i<window/2;++i) twiddle[i]=std::polar(1.f,static_cast<float>(-turn*i/window));
        for (int i=0;i<window;++i) fade[i]=static_cast<float>(.5-.5*std::cos(turn*(i+.5)/window));
        for (int i=0;i<window/2;++i) {
            const float hz=static_cast<float>(i)*rateHz/window;
            const float place=bands*std::log2(std::max(1.f,hz)/40)/std::log2(11500.f/40);
            band[i]=hz<40 ? -1 : std::min(bands-1,static_cast<int>(place));
        }
    }
    void run(std::array<std::complex<float>,window>& x) const {
        for (int i=1,j=0;i<window;++i) {
            int bit=window>>1;
            for (;j&bit;bit>>=1) j^=bit;
            j^=bit;
            if (i<j) std::swap(x[i],x[j]);
        }
        for (int size=2;size<=window;size*=2)
            for (int i=0;i<window;i+=size)
                for (int k=0;k<size/2;++k) {
                    const auto& t=twiddle[k*(window/size)];
                    const auto a=x[i+k], c=x[i+k+size/2];
                    const std::complex<float> b(c.real()*t.real()-c.imag()*t.imag(),c.real()*t.imag()+c.imag()*t.real());
                    x[i+k]=a+b;
                    x[i+k+size/2]=a-b;
                }
    }
};
const Fourier& fourier() { static const Fourier f; return f; }

// Difference function of the YIN method on the loudest part. Zero if nothing repeats.
float pitchOf(const std::vector<float>& x,double sr) {
    const int size=static_cast<int>(x.size()), longest=static_cast<int>(sr/32), shortest=std::max(2,static_cast<int>(sr/2100));
    const int span=std::min(size-longest-1,static_cast<int>(sr*.12));
    if (span<longest/2) return 0;
    double energy=0,most=-1;
    int at=0;
    for (int i=0;i<size;++i) {
        energy+=x[i]*x[i];
        if (i>=span) energy-=x[i-span]*x[i-span];
        if (i>=span && i<size-longest && energy>most) { most=energy; at=i-span; }
    }
    at=std::min(at+static_cast<int>(.03*sr),size-span-longest-1);  // past the attack
    at=std::max(0,at);
    std::vector<float> d(static_cast<size_t>(longest)+1,1.f);
    double sum=0;
    for (int lag=1;lag<=longest;++lag) {
        double error=0;
        for (int i=0;i<span;++i) { const double gap=x[at+i]-x[at+i+lag]; error+=gap*gap; }
        sum+=error;
        d[lag]=sum>0 ? static_cast<float>(error*lag/sum) : 1.f;
    }
    int best=-1;
    for (int lag=shortest;lag<longest;++lag) if (d[lag]<.16f) {
        while (lag+1<longest && d[lag+1]<d[lag]) ++lag;
        best=lag;
        break;
    }
    if (best<0) {
        best=static_cast<int>(std::min_element(d.begin()+shortest,d.end()-1)-d.begin());
        if (d[best]>.32f) return 0;
    }
    const float a=d[best-1],b=d[best],c=d[best+1],bend=a-2*b+c;
    return static_cast<float>(sr/(best+(bend>1.e-9f ? .5f*(a-c)/bend : 0.f)));
}
constexpr bool isPitch(size_t i) { return i<cutoff && i%5==pitch; }
}

std::shared_ptr<const Recording> record(const std::vector<float>& mono,double sr,std::string name) {
    float peak=0;
    for (float x:mono) { if (!std::isfinite(x)) return {}; peak=std::max(peak,std::abs(x)); }
    if (peak<1.e-4f || !(sr>=8000 && sr<=384000)) return {};
    size_t first=0;
    while (std::abs(mono[first])<.02f*peak) ++first;
    size_t last=mono.size();
    while (std::abs(mono[last-1])<.003f*peak) --last;
    if (static_cast<double>(last-first)<.02*sr) return {};
    const std::vector<float> heard(mono.begin()+static_cast<std::ptrdiff_t>(first),
        mono.begin()+static_cast<std::ptrdiff_t>(std::min(last,first+static_cast<size_t>(1.5*sr))));

    auto r=std::make_shared<Recording>();
    r->name=std::move(name);
    double speed=sr/rateHz;
    if (const float hz=pitchOf(heard,sr); hz>0) {
        const float exact=69+12*std::log2(hz/440);
        r->note=std::clamp(static_cast<int>(std::lround(exact)),24,96);
        r->pitched=true;
        speed*=std::exp2((static_cast<double>(std::lround(exact))-exact)/12);  // at most a quarter tone
    } else r->note=48;

    // Windowed sinc, low enough for both rates.
    r->samples.assign(frames,0.f);
    const double limit=std::min(1.,1/speed);
    const int reach=static_cast<int>(std::ceil(12/limit));
    for (int i=0;i<frames;++i) {
        const double at=i*speed;
        const int middle=static_cast<int>(at);
        if (middle>=static_cast<int>(heard.size())) break;
        double sum=0;
        for (int k=std::max(0,middle-reach);k<=std::min(static_cast<int>(heard.size())-1,middle+reach);++k) {
            const double x=(k-at)*limit, w=x/12.5;
            if (std::abs(w)>=1) continue;
            const double sinc=std::abs(x)<1.e-9 ? 1 : std::sin(turn/2*x)/(turn/2*x);
            sum+=heard[k]*sinc*(.5+.5*std::cos(turn/2*w));
        }
        r->samples[i]=static_cast<float>(sum*limit/peak*.5);
        r->length=i+1;
    }
    const int fade=std::min(240,r->length/4);
    for (int i=0;i<fade;++i) r->samples[r->length-1-i]*=static_cast<float>(i)/static_cast<float>(fade);
    return r;
}

struct Listener::Picture {
    std::array<std::array<float,bands>,slices> level;  // dB below the loudest spot
    std::array<float,steps> envelope;
};

Listener::Listener(const Recording& r) : target(std::make_unique<Picture>(look(r.samples.data(),r.samples.data()))) {}
Listener::~Listener()=default;

Listener::Picture Listener::look(const float* l,const float* r) const {
    Picture p;
    const auto& f=fourier();
    std::array<std::complex<float>,window> x;
    float loudest=1.e-12f;
    for (int s=0;s<slices;++s) {
        for (int i=0;i<window;++i) {
            const int at=s*hop+i-hop/2;
            x[i]=at>=0 && at<frames ? f.fade[i]*.5f*(l[at]+r[at]) : 0.f;
        }
        f.run(x);
        auto& row=p.level[s];
        row.fill(0);
        for (int i=1;i<window/2;++i) if (f.band[i]>=0) row[f.band[i]]+=std::norm(x[i]);
        for (float v:row) loudest=std::max(loudest,v);
    }
    for (auto& row:p.level) for (auto& v:row) v=std::max(quietest,10*std::log10(v/loudest+1.e-9f));
    loudest=1.e-12f;
    for (int s=0;s<steps;++s) {
        float sum=0;
        for (int i=s*frames/steps;i<(s+1)*frames/steps;++i) { const float v=.5f*(l[i]+r[i]); sum+=v*v; }
        p.envelope[s]=sum;
        loudest=std::max(loudest,sum);
    }
    for (auto& v:p.envelope) v=std::max(quietest,10*std::log10(v/loudest+1.e-9f));
    return p;
}

float Listener::match(const float* l,const float* r) const {
    const auto p=look(l,r);
    double sum=0,weight=0;
    for (int s=0;s<slices;++s) for (int b=0;b<bands;++b) {
        const float x=p.level[s][b],y=target->level[s][b],w=.02f+std::max(x,y)/-quietest+1;  // loud spots count
        sum+=w*w*std::abs(x-y);
        weight+=w*w;
    }
    double shape=0,part=0;
    for (int s=0;s<steps;++s) {
        const float x=p.envelope[s],y=target->envelope[s],w=.02f+std::max(x,y)/-quietest+1;
        shape+=w*std::abs(x-y);
        part+=w;
    }
    const double apart=.7*sum/weight+.3*shape/part;
    return std::isfinite(apart) ? static_cast<float>(std::exp(-apart/14)) : 0.f;
}

Generation grow(const Genome& source,std::shared_ptr<const Recording> recording,uint32_t sequence,const std::vector<Genome>& more,
                std::stop_token stop,std::atomic<int>* progress,int trials) {
    Generation result;
    result.parent.genome=source;
    result.strength=1;
    result.sequence=sequence;
    result.recording=recording;
    if (!recording || source.locks.all()) return result;
    const Listener ear(*recording);
    const int note=recording->note, held=std::clamp(recording->length/256*256,2560,26368);
    struct Ear { Synth synth; std::vector<float> l,r; };
    struct Trial { Genome genome; Traits traits; float score=0; };
    const auto hands=static_cast<size_t>(std::clamp(static_cast<int>(std::thread::hardware_concurrency())/2,1,6));
    std::vector<Ear> ears(hands);
    for (auto& e:ears) {
        e.synth.prepare(rateHz,source.values);
        e.l.resize(frames);
        e.r.resize(frames);
    }
    const auto play=[&](Ear& e,const Genome& g) {
        e.synth.set(g.values);
        e.synth.reset();
        e.synth.midi(0x90,note,103);
        for (int at=0;at<frames;at+=256) {
            if (stop.stop_requested()) return false;
            if (at==held) e.synth.midi(0x80,note,0);
            e.synth.render(e.l.data()+at,e.r.data()+at,256);
        }
        return true;
    };
    int heard=0;
    const auto evaluate=[&](std::vector<Trial>& batch) {
        std::atomic<size_t> next{0};
        const auto work=[&](Ear& e) {
            for (size_t i;(i=next.fetch_add(1))<batch.size();) {
                auto& t=batch[i];
                if (!play(e,t.genome)) return;
                float peak=0;
                for (int k=0;k<frames;++k) peak=std::max({peak,std::abs(e.l[k]),std::abs(e.r[k])});
                t.score=peak<.004f ? 0.f : ear.match(e.l.data(),e.r.data())*(peak>=.955f ? .9f : 1.f);
            }
        };
        {
            std::vector<std::jthread> threads;
            for (size_t i=1;i<std::min(ears.size(),batch.size());++i) threads.emplace_back([&,i] { work(ears[i]); });
            work(ears[0]);
        }
        heard+=static_cast<int>(batch.size());
        if (progress) progress->store(std::min(99,99*heard/trials),std::memory_order_relaxed);
    };
    const auto keepLocks=[&](Genome g) {
        for (size_t i=0;i<count;++i) if (source.locks[i]) g.values[i]=source.values[i];
        g.locks=source.locks;
        return g;
    };

    const uint32_t start=source.seed+977u*sequence;  // every search takes another way
    // Start from every finished sound, one of each profile, the present sound and what grew before.
    std::vector<Trial> all;
    all.push_back({source,{},0});
    for (const auto& g:more) all.push_back({keepLocks(g),{},0});
    for (const auto& s:factory()) all.push_back({keepLocks(s.genome),{},0});
    for (int i=0;i<static_cast<int>(profiles.size());++i) all.push_back({keepLocks(generate(i,start+17u*static_cast<uint32_t>(i))),{},0});
    evaluate(all);
    const auto better=[](const Trial& a,const Trial& b) { return a.score>b.score; };
    std::stable_sort(all.begin(),all.end(),better);
    // Separate tribes, so that the eight results do not all descend from one ancestor.
    constexpr size_t tribes=2, population=32/tribes, brood=12;
    std::vector<std::vector<Trial>> tribe(tribes);
    for (size_t i=0;i<std::min(tribes*population,all.size());++i) tribe[i%tribes].push_back(all[i]);

    Random rng{start^0x5bd1e995u};
    const auto gauss=[&] { return rng.uniform()+rng.uniform()+rng.uniform()-1.5f; };
    while (heard<trials && !stop.stop_requested()) {
        const float cooled=1-static_cast<float>(heard)/static_cast<float>(trials), reach=.035f+.3f*cooled*cooled;
        std::vector<Trial> batch;
        std::vector<size_t> parents;
        for (size_t n=0;n<brood;++n) {
            const auto& pool=tribe[n%tribes];
            const auto anyone=[&] { return std::min(pool.size()-1,static_cast<size_t>(rng.uniform()*static_cast<float>(pool.size()))); };
            const float luck=rng.uniform();
            const size_t home=std::min(pool.size()-1,static_cast<size_t>(luck*luck*static_cast<float>(pool.size())));
            auto g=pool[home].genome;
            const float way=rng.uniform();
            if (way<.42f) {  // towards the best and along the difference of two others
                const auto &a=pool[anyone()].genome.values,&b=pool[anyone()].genome.values,&top=pool[0].genome.values;
                const float pull=.6f*rng.uniform(), push=.35f+.5f*rng.uniform(), share=.15f+.75f*rng.uniform();
                for (size_t i=0;i<count;++i) if (rng.uniform()<share) {
                    if (isPitch(i)) { if (rng.uniform()<.3f) g.values[i]=top[i]; }
                    else g.values[i]=unit(g.values[i]+pull*(top[i]-g.values[i])+push*(a[i]-b[i]));
                }
            } else if (way<.56f) {  // whole families of another one
                const auto& other=pool[anyone()].genome.values;
                for (const auto& f:families) if (rng.uniform()<.35f) std::copy(other.begin()+static_cast<std::ptrdiff_t>(f.begin),other.begin()+static_cast<std::ptrdiff_t>(f.end),g.values.begin()+static_cast<std::ptrdiff_t>(f.begin));
            } else {  // a few genes a little
                const int many=1+static_cast<int>(rng.uniform()*7);
                for (int k=0;k<many;++k) {
                    const size_t i=rng.next()%count;
                    if (isPitch(i)) {  // octaves, fifths and semitones
                        constexpr float jumps[]{.25f,-.25f,7/48.f,-7/48.f,1/48.f,-1/48.f,.5f,-.5f};
                        g.values[i]=unit(g.values[i]+jumps[rng.next()%8]);
                    } else if (rng.uniform()<.12f*cooled) g.values[i]=rng.uniform();
                    else g.values[i]=unit(g.values[i]+reach*gauss());
                }
            }
            g=keepLocks(g);
            g.seed=rng.next();
            parents.push_back(home);
            batch.push_back({g,{},0});
        }
        evaluate(batch);
        for (size_t n=0;n<batch.size();++n) {  // a child takes the place of its parent, or of the weakest
            auto& pool=tribe[n%tribes];
            auto &home=pool[parents[n]],&last=pool.back();
            if (batch[n].score>home.score) home=batch[n];
            else if (batch[n].score>last.score && distance(batch[n].genome,home.genome)>.03f) last=batch[n];
        }
        for (auto& pool:tribe) std::stable_sort(pool.begin(),pool.end(),better);
    }
    if (stop.stop_requested()) return result;

    // Eight that sound right and are not the same genome twice.
    all.clear();
    for (const auto& t:tribe) all.insert(all.end(),t.begin(),t.end());
    std::stable_sort(all.begin(),all.end(),better);
    std::vector<Trial> chosen;
    for (float apart=.12f;chosen.size()<result.children.size() && apart>.0005f;apart*=.5f)
        for (const auto& t:all) {
            if (chosen.size()>=result.children.size()) break;
            bool fresh=t.score>0;
            for (const auto& c:chosen) fresh&=distance(c.genome,t.genome)>apart;
            if (fresh) chosen.push_back(t);
        }
    std::stable_sort(chosen.begin(),chosen.end(),better);
    auto& e=ears[0];
    const float hz=440*std::exp2(static_cast<float>(note-69)/12);
    for (auto& t:chosen) {
        // The same sound at a common loudness.
        float low=.2f,high=1;
        for (int k=0;k<7 && !source.locks[output];++k) {
            t.genome.values[output]=.5f*(low+high);
            if (!play(e,t.genome)) return result;
            float peak=0;
            for (int i=0;i<frames;++i) peak=std::max({peak,std::abs(e.l[i]),std::abs(e.r[i])});
            (peak<.45f ? low : high)=t.genome.values[output];
        }
        if (!play(e,t.genome)) return result;
        auto& child=result.children[result.size++];
        child.genome=t.genome;
        child.genome.parentA=source.seed;
        child.genome.parentB=0;
        child.traits=analyse(e.l.data(),e.r.data(),frames,rateHz,hz);
        child.score=ear.match(e.l.data(),e.r.data());
        child.distance=distance(t.genome,source);
    }
    if (progress) progress->store(100,std::memory_order_relaxed);
    return result;
}
}

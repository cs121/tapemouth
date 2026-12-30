#include "plugin/Processor.h"
#include "genetics/Evolution.h"
#include "genetics/Factory.h"
#include "audio/Oscillators.h"
#include "plugin/Text.h"
#include <thread>
#include "presets/State.h"
#include <iostream>
#include <chrono>
#include <set>
#include <vector>
#include <stdexcept>
#include <juce_audio_formats/juce_audio_formats.h>
using namespace helix;
using helix::dsp::square;
#define CHECK(test) do { if (!(test)) throw std::runtime_error(#test " failed at line " + std::to_string(__LINE__)); } while (false)

void genetics() {
    std::set<std::string> ids;
    for (auto& p : params) CHECK(ids.insert(p.id).second);
    auto a = generate(2, 0xfffffff0u), b = generate(6, 124);
    CHECK(a == generate(2, 0xfffffff0u));
    CHECK(a != generate(2, 0xfffffff1u));
    a.locks[wave] = true;
    a.locks[output] = true;
    auto child = mutate(a, 55, .4f);
    CHECK(distance(a,child) > .01f);
    CHECK(child == mutate(a,55,.4f));
    CHECK(child.values[wave] == a.values[wave] && child.values[output] == a.values[output]);
    auto local = mutate(a,123,1,5);
    for (size_t i=0; i<count; ++i) if (familyOf(i)!=5) CHECK(local.values[i] == a.values[i]);
    for (auto mode : {Cross::uniform,Cross::blend,Cross::single,Cross::multi}) {
        auto c = cross(a,b,777,mode,.5f);
        CHECK(c == cross(a,b,777,mode,.5f));
        CHECK(c.values[wave] == a.values[wave]);
        for (size_t i=1; i<count-1; ++i) {
            if (mode == Cross::blend) CHECK(std::abs(c.values[i] - (a.values[i]+b.values[i])*.5f) < .000001f);
            else CHECK(c.values[i] == a.values[i] || c.values[i] == b.values[i]);
        }
    }
    for (size_t i=count; i<total; ++i) {
        auto v = a.values;
        v[i] = 1;
        CHECK(express(v) != express(a.values));
    }
    auto xml = encode(child);
    auto read = [](const juce::String& s) { return decode(s.toRawUTF8(),static_cast<int>(s.getNumBytesAsUTF8())); };
    CHECK(read(xml) == child);
    auto old = juce::parseXML(xml);
    old->setAttribute("version",0);
    for (size_t i=count; i<total; ++i) old->removeAttribute(params[i].id);
    auto migrated = read(old->toString(juce::XmlElement::TextFormat().singleLine().withoutHeader()));
    CHECK(migrated && migrated->values[wave] == child.values[wave] && migrated->values[count] == .5f && migrated->locks.none());
    CHECK(!read(xml.replace("version=\"1\"","version=\"2\"")));
    CHECK(!read(xml.replace("cutoff=\"","cutoff=\"nan")));
    CHECK(!read("<Helix/>"));
    CHECK(!decode(nullptr,5));
}

std::vector<float> phrase(Processor& p, int block, int frames, double sr=48000) {
    p.prepareToPlay(sr, block);
    std::vector<float> result(2*frames);
    juce::MidiBuffer midi;
    for (int start=0; start<frames; start+=block) {
        int n = std::min(frames-start,block);
        float* channels[]{result.data()+start,result.data()+frames+start};
        juce::AudioBuffer<float> audio(channels,2,n);
        auto event = [&](int pos, int status, int note, int value) {
            if (pos >= start && pos < start+n) {
                unsigned char bytes[]{static_cast<unsigned char>(status),static_cast<unsigned char>(note),static_cast<unsigned char>(value)};
                midi.addEvent(bytes,3,pos-start);
            }
        };
        int i=0;
        for (int note : {45,52,60,64,71,69,67,62}) {
            int at = 17 + 12500*i++;
            event(at,0x90,note,103);
            event(at+46631,0x80,note,0);
        }
        p.processBlock(audio,midi);
        CHECK(midi.isEmpty());
    }
    return result;
}

void levels(const float* ptr, int n) {
    for (int i=0; i<n; ++i) CHECK(std::isfinite(ptr[i]) && std::abs(ptr[i]) <= .961f);
}
void plugin() {
    Processor p;
    for (int i=0; i<p.getNumPrograms(); ++i) CHECK(p.getProgramName(i).isNotEmpty());
    auto a = mutate(generate(2,72),129,.46f);
    a.locks[44] = true;
    a.values[count+bright] = .7f;
    p.apply(a,false);
    juce::MemoryBlock state;
    p.getStateInformation(state);
    Processor restored;
    restored.setStateInformation(state.getData(),static_cast<int>(state.getSize()));
    CHECK(restored.snapshot() == a);
    restored.setStateInformation("bad",3);
    CHECK(restored.snapshot() == a);
    auto reference = phrase(p,32,96000);
    CHECK(reference == phrase(restored,2048,96000));
    CHECK(reference == phrase(p,137,96000));
    for (int j=0; j<17; ++j) CHECK(reference[j] == 0);
    CHECK(std::abs(reference[17]) > 0);
    CHECK(*std::max_element(reference.begin(),reference.end()) > .01f);
    p.apply(mutate(a,4321,.55f),true);
    auto variant = phrase(p,64,96000);
    double diff = 0;
    for (size_t i=0; i<reference.size(); ++i) diff += std::abs(variant[i]-reference[i]);
    CHECK(diff/reference.size() > .001);
    for (int rate : {44100,48000,88200,96000,176400,192000})
        for (int n : {32,64,128,256,512,1024,2048}) {
            auto out = phrase(p,n,4096,rate);
            levels(out.data(),static_cast<int>(out.size()));
            CHECK(*std::max_element(out.begin(),out.end()) > .00001f);
        }
    p.prepareToPlay(48000,128);
    juce::AudioBuffer<float> audio(2,128);
    juce::MidiBuffer empty;
    p.keyboard.store(1);
    p.processBlock(audio,empty);
    CHECK(p.voices == 1 && p.meter > 0);
    p.keyboard.store(0);
    p.processBlock(audio,empty);
}

void editorInteraction() {
    Processor p;
    p.prepareToPlay(48000,512);
    std::unique_ptr<juce::AudioProcessorEditor> ui(p.createEditor());
    const auto mouse=juce::Desktop::getInstance().getMainMouseSource();
    const auto now=juce::Time::getCurrentTime();
    using Point=juce::Point<float>;
    auto event=[&](Point down, Point pos) {
        return juce::MouseEvent(mouse,pos,juce::ModifierKeys::leftButtonModifier,1,0,0,0,0,
                                ui.get(),ui.get(),now,down,now,1,pos!=down);
    };
    auto click=[&](Point pos) {
        ui->mouseDown(event(pos,pos));
        ui->mouseUp(event(pos,pos));
    };
    auto before=p.snapshot();
    Point gene(51+20*11.6f,206), raised(gene.x,161);
    ui->mouseDown(event(gene,gene));
    ui->mouseDrag(event(gene,raised));
    ui->mouseUp(event(gene,raised));
    auto after=p.snapshot();
    CHECK(after.values[cutoff]>before.values[cutoff]);
    click({690,312});
    CHECK(p.snapshot().locks[cutoff]);
    click({910,232});
    CHECK(p.snapshot().values[cutoff]==after.values[cutoff]);
    CHECK(distance(after,p.snapshot())>.001f);
    click({975,35});
    CHECK(distance(after,p.snapshot())==0);
    auto key=event({42,641},{42,641});
    ui->mouseDown(key);
    juce::AudioBuffer<float> audio(2,512);
    juce::MidiBuffer midi;
    p.processBlock(audio,midi);
    CHECK(p.voices==1 && audio.getMagnitude(0,512)>.0001f);
    ui->mouseUp(key);
    CHECK(!p.keyboard.load());
    for (int w : {840,1680}) {
        ui->setSize(w,w*5/8);
        auto image=ui->createComponentSnapshot(ui->getLocalBounds());
        CHECK(image.isValid() && image.getWidth()==w);
    }
}

void evolution() {
    auto a=generate(2,7103);
    a.locks[cutoff]=true;
    auto one=evolve(a,.32f,-1,0);
    auto two=evolve(a,.32f,-1,0);
    CHECK(one.size==8 && two.size==8);
    std::set<uint32_t> seeds;
    for (size_t i=0;i<one.size;++i) {
        auto& c=one.children[i];
        CHECK(c.genome==two.children[i].genome && c.score==two.children[i].score);
        CHECK(c.genome.parentA==a.seed && seeds.insert(c.genome.seed).second);
        CHECK(c.distance>0 && c.traits.rms>.00001f && c.traits.peak<.96f);
        CHECK(c.genome.values[cutoff]==a.values[cutoff]);
    }
    auto local=evolve(a,.48f,2,1);
    CHECK(local.size==8);
    for (auto& c:local.children) for (size_t i=0;i<count;++i)
        if (familyOf(i)!=2) CHECK(c.genome.values[i]==a.values[i]);
    CHECK(evolve(a,0,-1,0).size==0);
    a.locks.set();
    CHECK(evolve(a,1,-1,0).size==0);
    a.locks.reset();
    a.values[output]=0;
    a.locks.set(output);
    CHECK(evolve(a,1,-1,0).size==0);
    std::stop_source cancel;
    cancel.request_stop();
    CHECK(evolve(initial(),.4f,-1,0,cancel.get_token()).size==0);
    for (int i=0;i<static_cast<int>(profiles.size());++i)
        CHECK(evolve(generate(i,7103),.32f,-1,0).size==8);
    std::cout << "15 profiles x 8 candidates, reproducibility, locks, silence and cancellation OK\n";
}

void labInteraction(Processor& p,juce::AudioProcessorEditor& ui) {
    p.prepareToPlay(48000,512);
    auto mouse=juce::Desktop::getInstance().getMainMouseSource();
    auto click=[&](juce::Point<float> pt) {
        auto now=juce::Time::getCurrentTime();
        juce::MouseEvent e(mouse,pt,juce::ModifierKeys::leftButtonModifier,1,0,0,0,0,&ui,&ui,now,pt,now,1,false);
        ui.mouseDown(e);
        ui.mouseUp(e);
    };
    auto parent=p.snapshot();
    click({571,312});
    juce::AudioBuffer<float> audio(2,512);
    juce::MidiBuffer midi;
    auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(60);
    do {
        CHECK(std::chrono::steady_clock::now()<deadline);
        std::this_thread::sleep_for(std::chrono::milliseconds(25));
        juce::Timer::callPendingTimersSynchronously();
        click({65,292});
        p.processBlock(audio,midi);
    } while (audio.getMagnitude(0,512)==0);
    CHECK(p.snapshot()==parent && p.voices==0);
    click({135,292});
    CHECK(p.snapshot().parentA==parent.seed && distance(parent,p.snapshot())>0);
    click({91,508});
    CHECK(p.snapshot()==parent);
    for (int i=0;i<5;++i) p.processBlock(audio,midi);
    CHECK(audio.getMagnitude(0,512)==0);
    p.setNonRealtime(true);
    click({65,292});
    p.processBlock(audio,midi);
    CHECK(audio.getMagnitude(0,512)==0 && p.snapshot()==parent);
    p.setNonRealtime(false);
    std::cout << "Lab preview, adoption, restore and offline isolation OK\n";
}

void engine() {
    Synth s;
    auto g = initial();
    float l[2048]{},r[2048]{};
    for (int i=0; i<22; ++i) s.midi(0x90,48+i,96);
    CHECK(s.activeVoices()==16);
    s.midi(0xb0,64,127);
    s.midi(0xb0,123,0);
    s.render(l,r,2048);
    CHECK(s.activeVoices()==16);
    s.midi(0xb0,64,0);
    for (int i=0; i<32; ++i) s.render(l,r,2048);
    CHECK(!s.activeVoices());
    s.reset();
    s.midi(0x90,60,127);
    s.render(l,r,2048);
    g.values[output]=0;
    s.set(g.values);
    s.render(l,r,2048);
    CHECK(std::abs(l[0])+std::abs(r[0]) > 0);
    CHECK(std::abs(l[2047])+std::abs(r[2047]) < .00001f);
    for (int profile=0; profile<static_cast<int>(profiles.size()); ++profile) {
        auto base=generate(profile,7103);
        for (auto sound : {base,mutate(base,31,.32f),cross(base,g,79,Cross::blend,.45f)}) {
            s.prepare(48000,sound.values);
            s.midi(0x90,60,103);
            float peak=0;
            for (int j=0; j<32; ++j) {
                s.render(l,r,2048);
                levels(l,2048); levels(r,2048);
                peak=std::max(peak,s.peak());
            }
            CHECK(peak > .001f);
        }
    }
    for (float x : {0.f,1.f,NAN,INFINITY,-INFINITY}) {
        g.values.fill(x);
        s.prepare(44100,g.values);
        for (int i=0;i<16;++i) s.midi(0x90,i*8,127);
        for (int j=0;j<90;++j) {
            s.render(l,r,2048);
            levels(l,2048); levels(r,2048);
        }
    }
}

void fuzz() {
    Synth s;
    Random rng{90125};
    Values v;
    float l[1024],r[1024];
    int silent = 0, stillQuiet = 0;
    float peak = 0;
    for (int n=0; n<10000; ++n) {
        for (auto& x : v) x = rng.uniform();
        for (auto x : express(v)) CHECK(x >= 0 && x <= 1);
        auto child = mutate(generate(n%15,rng.next()),rng.next(),rng.uniform());
        for (float x : child.values) CHECK(std::isfinite(x) && x >= 0 && x <= 1);
        s.set(v);
        s.reset();
        s.midi(0x90,24+rng.next()%78,110);
        s.render(l,r,1024);
        levels(l,1024); levels(r,1024);
        if (s.peak() < .000001f) {
            ++silent;
            for (int j=1; j<48 && s.peak()<.000001f; ++j) {
                s.render(l,r,1024);
                levels(l,1024); levels(r,1024);
            }
            stillQuiet += s.peak() < .000001f;
        }
        peak = std::max(peak,s.peak());
    }
    std::cout << "10000 genomes, peak " << peak << ", below -120 dBFS in first 1024 samples: " << silent << '\n';
    CHECK(peak > .01f);
    std::cout << "Still below -120 dBFS after 49152 samples: " << stillQuiet << '\n';
}
void benchmark() {
    Synth s;
    float l[2048],r[2048];
    using Clock = std::chrono::steady_clock;
    for (int rate : {44100,48000,96000,192000}) for (int n : {32,128,2048}) {
        s.prepare(rate,generate(0,123).values);
        for (int i=0;i<16;++i) s.midi(0x90,42+i,90);
        for (int j=0;j<20;++j) s.render(l,r,2048);
        std::vector<double> times;
        int runs = std::max(100,rate/n);
        times.reserve(runs);
        double totalTime=0;
        for (int j=0;j<runs;++j) {
            auto start = Clock::now();
            s.render(l,r,n);
            double us = std::chrono::duration<double,std::micro>(Clock::now()-start).count();
            times.push_back(us);
            totalTime += us;
        }
        std::sort(times.begin(),times.end());
        std::cout << rate << " / " << n << " samples: mean " << totalTime/runs << " us, p99 " << times[99*runs/100]
                  << " us, max " << times.back() << " us, deadline " << 1.e6*n/rate << " us\n";
    }
}
// Loudness and colour of every profile and finished sound, two seconds held and one released.
struct Portrait { float loudest=0, peak=0, brightness=0, stereo=0; };
Portrait portrait(const Genome& g) {
    constexpr int rate=48000, n=3*rate;
    Synth s;
    s.prepare(rate,g.values);
    std::vector<float> l(n),r(n);
    const int note=auditionNote(g.profile);
    s.midi(0x90,note,103);
    s.render(l.data(),r.data(),2*rate);
    s.midi(0x80,note,0);
    s.render(l.data()+2*rate,r.data()+2*rate,rate);
    Portrait result;
    for (int i=0;i+rate*2/5<=n;i+=2400) {
        double sum=0;
        for (int j=i;j<i+rate*2/5;++j) sum+=l[j]*l[j]+r[j]*r[j];
        result.loudest=std::max(result.loudest,float(std::sqrt(sum/(rate*4/5))));
    }
    for (int i=0;i<n;++i) result.peak=std::max({result.peak,std::abs(l[i]),std::abs(r[i])});
    double difference=0,energy=0;
    for (int i=0;i<n;++i) { difference+=square(l[i]-r[i]); energy+=square(l[i])+square(r[i]); }
    result.stereo=float(difference/(energy+1.e-20));
    result.brightness=analyse(l.data(),r.data(),n,rate,440*std::exp2(float(note-69)/12)).brightness;
    return result;
}
void portraits() {
    const auto show=[](const juce::String& name,const Genome& g) {
        const auto p=portrait(g);
        std::cout << name.paddedRight(' ',34) << juce::String(20*std::log10(p.loudest+1.e-9f),1).paddedLeft(' ',7) << " dB   peak "
                  << juce::String(20*std::log10(p.peak+1.e-9f),1).paddedLeft(' ',6) << "   bright " << juce::String(p.brightness,2)
                  << "   side " << juce::String(p.stereo,2) << "   output " << juce::String(g.values[output],3) << '\n';
    };
    for (int i=0;i<int(profiles.size());++i) show(profiles[size_t(i)],generate(i,7103));
    for (const auto& s : factory()) show(juce::String(s.group)+" / "+s.name,s.genome);
}
void sessions() {
    Processor p;
    for (size_t i=0;i<count+macroCount;++i) {
        CHECK(juce::String(help(i)).isNotEmpty());
        for (float x : {0.f,.2f,.5f,.83f,1.f}) {
            const auto text=display(i,x);
            CHECK(display(i,parse(i,text))==text);
            CHECK(static_cast<juce::AudioProcessorParameter&>(p.parameter(i)).getText(x,64)==text);
        }
    }
    std::set<std::string> names;
    for (const auto& s : factory()) {
        CHECK(names.insert(s.name).second);
        for (float v : s.genome.values) CHECK(v>=0 && v<=1);
        const auto sound=portrait(s.genome);
        CHECK(sound.loudest>.02f && sound.loudest<.3f && sound.peak<.95f);
        p.change([&](Session& state) { state.favourites.push_back(s.genome); });
    }
    p.change([&](Session& state) {
        while (state.favourites.size()<kFavourites) state.favourites.push_back(generate(int(state.favourites.size()%15),77));
        state.donor=generate(4,9);
        state.amount=.7f;
    });
    *p.sync=false;
    juce::MemoryBlock state;
    p.getStateInformation(state);
    CHECK(state.getSize()<65536);
    CHECK(decode(state.getData(),int(state.getSize()))==p.snapshot());  // what an older version reads
    Processor next;
    next.setStateInformation(state.getData(),int(state.getSize()));
    const auto a=p.session(), b=next.session();
    CHECK(a.favourites==b.favourites && a.donor==b.donor && a.amount==b.amount && !b.sync);
    const auto old=encode(generate(3,5));  // a project from before the session was kept
    next.setStateInformation(old.toRawUTF8(),int(old.getNumBytesAsUTF8()));
    CHECK(next.session().favourites.empty() && !next.session().donor && !next.session().sync);
}
void tempoSync() {
    struct Host final : juce::AudioPlayHead {
        juce::Optional<PositionInfo> getPosition() const override { PositionInfo i; i.setBpm(90); return i; }
    } host;
    // One click into the echo: at 90 BPM a quarter is 32000 samples.
    auto g=factory()[0].genome;
    g.values[attack]=g.values[sustain]=g.values[release]=0;
    g.values[decay]=.1f;
    g.values[echo]=1;
    g.values[timeEcho]=1;
    Processor p;
    p.apply(g,false);
    const auto repeat=[&](bool sync) {
        *p.sync=sync;
        p.setPlayHead(&host);
        p.prepareToPlay(48000,128);
        juce::AudioBuffer<float> audio(2,128);
        juce::MidiBuffer midi;
        for (int i=0;i<40;++i) p.processBlock(audio,midi);
        midi.addEvent(juce::MidiMessage::noteOn(1,40,1.f),0);
        std::vector<float> sound;
        for (int i=0;i<330;++i) {
            p.processBlock(audio,midi);
            sound.insert(sound.end(),audio.getReadPointer(0),audio.getReadPointer(0)+128);
        }
        const auto from=sound.begin()+20000;
        const float most=*std::max_element(from,sound.end());
        for (int i=20000;i<int(sound.size());++i) if (sound[size_t(i)]>.05f*most) return i;
        return 0;
    };
    const int free=repeat(false), synced=repeat(true);
    CHECK(std::abs(free-30960)<400);
    CHECK(std::abs(synced-32000)<400);
}
int main(int argc, char** argv) try {
    juce::ScopedJuceInitialiser_GUI gui;
    juce::ScopedNoDenormals noDenormals;
    std::string op = argc>1 ? argv[1] : "";
    if (op=="--fuzz") fuzz();
    else if (op=="--bench") benchmark();
    else if (op=="--portraits") portraits();
    else if (op=="--render" && argc==3) {
        Processor p;
        int frames=6*48000;
        auto out=phrase(p,128,frames);
        levels(out.data(),static_cast<int>(out.size()));
        auto file=juce::File::getCurrentWorkingDirectory().getChildFile(argv[2]);
        auto stream = file.createOutputStream();
        CHECK(stream && stream->setPosition(0) && stream->truncate().wasOk());
        std::unique_ptr<juce::OutputStream> dest(std::move(stream));
        auto writer=juce::WavAudioFormat().createWriterFor(dest,juce::AudioFormatWriterOptions{}.withSampleRate(48000).withNumChannels(2).withBitsPerSample(24));
        const float* ptrs[]{out.data(),out.data()+frames};
        CHECK(writer && writer->writeFromFloatArrays(ptrs,2,frames));
    } else if (op=="--editor" && argc==3) {
        Processor p;
        std::unique_ptr<juce::AudioProcessorEditor> editor(p.createEditor());
        auto save=[&](juce::File file) {
            auto image=editor->createComponentSnapshot(editor->getLocalBounds());
            juce::MemoryOutputStream png;
            CHECK(juce::PNGImageFormat().writeImageToStream(image,png));
            CHECK(file.replaceWithData(png.getData(),png.getDataSize()));
        };
        auto file=juce::File::getCurrentWorkingDirectory().getChildFile(argv[2]);
        save(file);
        labInteraction(p,*editor);
        save(file.getSiblingFile(file.getFileNameWithoutExtension()+"-Lab.png"));
    } else {
        CHECK(op.empty());
        genetics(); engine(); plugin(); sessions(); tempoSync(); editorInteraction(); evolution();
        Processor processor;
        std::unique_ptr<juce::AudioProcessorEditor> editor(processor.createEditor());
        labInteraction(processor,*editor);
        std::cout << "Genetics, migration, state, DSP, polyphony, MIDI, block invariance and editor OK\n";
    }
    return 0;
} catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }

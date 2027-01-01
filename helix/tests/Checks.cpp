#include "plugin/Processor.h"
#include "genetics/Evolution.h"
#include "genetics/Factory.h"
#include "audio/Oscillators.h"
#include "audio/Upsampler.h"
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
        CHECK(c.values[output] == a.values[output]);
        for (size_t i=1; i<count; ++i) {
            if (i==output) continue;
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
    // Version 1 knew the first 64 genes: the same sound, the later ones neutral.
    auto old = juce::parseXML(xml);
    const auto bits = old->getStringAttribute("locks");
    old->setAttribute("version",1);
    old->setAttribute("locks",bits.getLastCharacters(static_cast<int>(firstGenes)));
    for (size_t i=firstGenes; i<count; ++i) old->removeAttribute(params[i].id);
    auto first = child;
    for (size_t i=firstGenes; i<count; ++i) { first.values[i] = 0; first.locks[i] = false; }
    CHECK(read(old->toString(juce::XmlElement::TextFormat().singleLine().withoutHeader())) == first);
    old->setAttribute("version",0);
    for (size_t i=count; i<total; ++i) old->removeAttribute(params[i].id);
    auto migrated = read(old->toString(juce::XmlElement::TextFormat().singleLine().withoutHeader()));
    CHECK(migrated && migrated->values[wave] == child.values[wave] && migrated->values[count] == .5f && migrated->locks.none());
    CHECK(!read(xml.replace("version=\"2\"","version=\"3\"")));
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
    Point gene(51+20*731.f/(count-1),206), raised(gene.x,161);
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

std::vector<float> played(const Genome& g,int note,double sr,int frames) {
    Synth synth;
    synth.prepare(sr,g.values);
    synth.reset();
    synth.midi(0x90,note,103);
    std::vector<float> l(static_cast<size_t>(frames)),r(l);
    for (int at=0;at<frames;at+=256) synth.render(l.data()+at,r.data()+at,std::min(256,frames-at));
    for (size_t i=0;i<l.size();++i) l[i]=.5f*(l[i]+r[i]);
    return l;
}

void growth() {
    // Pitch, tuning and trimming of a plain tone at three rates.
    for (double sr:{22050.,44100.,96000.}) for (int note:{33,57,81}) {
        std::vector<float> tone(static_cast<size_t>(sr*1.2));
        const double hz=440*std::exp2((note+.3-69)/12);
        for (size_t i=static_cast<size_t>(sr*.2);i<tone.size();++i)
            for (int k=1;k<4;++k) tone[i]+=static_cast<float>(.2/k*std::sin(6.283185307179586*hz*k*static_cast<double>(i)/sr));
        const auto r=record(tone,sr,"Tone");
        CHECK(r && r->pitched && r->note==note);
        CHECK(std::abs(r->length-Recording::rate)<900 && std::abs(r->samples[300])<=.51f);
        int crossings=0;  // now in tune with the note
        for (int i=1200;i<21600;++i) crossings+=r->samples[size_t(i)]>=0 && r->samples[size_t(i-1)]<0;
        CHECK(std::abs(crossings/(20400./Recording::rate)-440*std::exp2((note-69)/12.))<3);
    }
    CHECK(!record({},48000,"") && !record(std::vector<float>(48000),48000,""));
    CHECK(!record(std::vector<float>(48000,std::nanf("")),48000,"") && !record(std::vector<float>(200,.5f),48000,""));
    Random noise{5};
    std::vector<float> hiss(24000);
    for (auto& x:hiss) x=noise.bipolar();
    CHECK(!record(hiss,48000,"")->pitched);

    // The recording of a sound that is not among the finished ones.
    auto hidden=mutate(factory().at(12).genome,99,.5f);
    const auto recording=record(played(hidden,57,48000,66000),48000,"Hidden");
    CHECK(recording);
    auto source=generate(2,7103);
    source.locks[echo]=true;
    const auto first=grow(source,recording,0,{},{},nullptr,1);
    std::atomic<int> progress{0};
    const auto one=grow(source,recording,0,{},{},&progress,900), two=grow(source,recording,0,{},{},nullptr,900);
    CHECK(first.size==8 && one.size==8 && progress==100);
    CHECK(one.children[0].score>first.children[0].score+.05f && one.children[0].score>.62f);
    for (size_t i=0;i<one.size;++i) {
        const auto& c=one.children[i];
        CHECK(c.genome==two.children[i].genome && c.score==two.children[i].score);
        CHECK(c.genome.values[echo]==source.values[echo] && c.genome.locks==source.locks);
        CHECK(c.traits.peak>.05f && c.traits.peak<.96f);
        for (size_t k=0;k<i;++k) CHECK(!(c.genome.values==one.children[k].genome.values));
    }
    std::vector<Genome> more;
    for (const auto& c:one.children) more.push_back(c.genome);
    const auto on=grow(source,recording,1,more,{},nullptr,900);
    CHECK(on.children[0].score>=one.children[0].score-.01f);
    const Listener ear(*recording);
    CHECK(ear.match(recording->samples.data(),recording->samples.data())>.999f);
    std::stop_source cancel;
    cancel.request_stop();
    CHECK(grow(source,recording,0,{},cancel.get_token()).size==0);
    source.locks.set();
    CHECK(grow(source,recording).size==0 && grow(source,nullptr).size==0);
    std::cout << "Growth from a recording: pitch, tuning, match " << first.children[0].score << " -> " << one.children[0].score << " -> " << on.children[0].score << ", locks and cancellation OK\n";
}

void growInteraction(Processor& p,juce::AudioProcessorEditor& ui) {
    p.prepareToPlay(48000,512);
    auto* target=dynamic_cast<juce::FileDragAndDropTarget*>(&ui);
    CHECK(target && target->isInterestedInFileDrag({"a.wav"}) && !target->isInterestedInFileDrag({"a.txt"}));
    const juce::TemporaryFile temp("Plucked Wire.wav");
    {
        const auto sound=played(mutate(factory().at(20).genome,7,.4f),52,44100,60000);
        std::unique_ptr<juce::OutputStream> stream(temp.getFile().createOutputStream());
        CHECK(stream);
        auto writer=juce::WavAudioFormat().createWriterFor(stream,juce::AudioFormatWriterOptions{}.withSampleRate(44100).withNumChannels(1).withBitsPerSample(24));
        const float* data[]{sound.data()};
        CHECK(writer && writer->writeFromFloatArrays(data,1,static_cast<int>(sound.size())));
    }
    const auto before=p.snapshot();
    target->filesDropped({temp.getFile().getFullPathName()},0,0);
    CHECK(p.lab.running() && p.lab.growing && p.lab.open);
    const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(240);
    while (p.lab.running()) {
        CHECK(std::chrono::steady_clock::now()<deadline);
        std::this_thread::sleep_for(std::chrono::milliseconds(25));
        juce::Timer::callPendingTimersSynchronously();
    }
    CHECK(p.lab.generation() && p.lab.generation()->recording && p.lab.generation()->size==8 && p.snapshot()==before);
    auto mouse=juce::Desktop::getInstance().getMainMouseSource();
    const auto click=[&](juce::Point<float> pt) {
        pt*=static_cast<float>(ui.getWidth())/1120;
        auto now=juce::Time::getCurrentTime();
        juce::MouseEvent e(mouse,pt,juce::ModifierKeys::leftButtonModifier,1,0,0,0,0,&ui,&ui,now,pt,now,1,false);
        ui.mouseDown(e);
        ui.mouseUp(e);
    };
    juce::AudioBuffer<float> audio(2,512);
    juce::MidiBuffer midi;
    const auto listen=[&] { float most=0; for (int i=0;i<160;++i) { p.processBlock(audio,midi); most=std::max(most,audio.getMagnitude(0,512)); } return most; };
    click({345,126});  // the recording itself
    CHECK(listen()>.05f);
    CHECK(listen()<.001f);  // once, not in a loop
    click({65,292});  // the best match
    CHECK(listen()>.02f);
    click({135,292});
    CHECK(!(p.snapshot()==before));
    click({91,508});
    CHECK(p.snapshot()==before);
    std::cout << "Recording dropped, grown, heard and adopted OK\n";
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

Corners morphSources() {
    const auto& s=factory();
    return {s.at(9).genome,s.at(12).genome,s.at(20).genome};
}

void morphTest() {
    const auto a=generate(2,7103);
    auto corners=morphSources();
    MorphGrid map;
    map.assign(corners);
    CHECK(map.blend(a.values,{0,0})==a.values);
    CHECK(map.blend(a.values,{1,0})==corners[0]->values);
    CHECK(map.blend(a.values,{0,1})==corners[1]->values);
    CHECK(map.blend(a.values,{1,1})==corners[2]->values);
    auto centre=map.blend(a.values,{.5f,.5f});
    for (size_t j=0;j<total;++j) {
        float expected=(a.values[j]+corners[0]->values[j]+corners[1]->values[j]+corners[2]->values[j])*.25f;
        CHECK(std::abs(centre[j]-expected)<.000001f);
    }
    map.assign({corners[0],corners[1],{}});
    CHECK(map.blend(a.values,{.83f,1})==corners[1]->values);
    map.assign({corners[0],{},{}});
    CHECK(map.blend(a.values,{.36f,0})==map.blend(a.values,{.36f,1}));
    map.assign({});
    CHECK(map.blend(a.values,{1,1})==a.values);
    Processor p;
    auto base=phrase(p,128,32768);
    p.change([&](Session& s){ s.morph.corners=corners; });
    CHECK(base==phrase(p,128,32768));
    *p.morphOn=true;
    *p.morphX=.5f; *p.morphY=.5f;
    CHECK(p.blended().values==centre && p.snapshot()==a);
    auto staticMix=phrase(p,128,32768);
    CHECK(staticMix!=base);
    Processor frozen;
    frozen.apply(p.blended(),false);
    CHECK(phrase(frozen,137,32768)==staticMix);
    *p.morphMotion=.73f;
    auto moved=phrase(p,128,32768);
    CHECK(moved!=staticMix && p.snapshot()==a);
    levels(moved.data(),static_cast<int>(moved.size()));
    juce::MemoryBlock state;
    p.getStateInformation(state);
    Processor next;
    next.setStateInformation(state.getData(),int(state.getSize()));
    CHECK(next.session().morph==p.session().morph);
    CHECK(phrase(next,2048,32768)==moved);
    CHECK(phrase(next,137,32768)==moved);
    const auto old=encode(a);
    next.setStateInformation(old.toRawUTF8(),int(old.getNumBytesAsUTF8()));
    CHECK(!next.morphOn->get() && !next.session().morph.corners[0]);
    CHECK(phrase(next,32,32768)==base);
    struct Host final : juce::AudioPlayHead {
        juce::Optional<PositionInfo> getPosition() const override {
            PositionInfo info; info.setPpqPosition(2); info.setBpm(90); info.setIsPlaying(true); return info;
        }
    } host;
    p.setPlayHead(&host);
    phrase(p,32,32);
    auto at=p.morphPosition();
    CHECK(std::abs(at.x-(.5f+.73f*.32f))<.00001f && std::abs(at.y-.5f)<.00001f);
    p.setPlayHead(nullptr);
    std::cout << "XY morph, 2/3/4 sources, freeze, host timeline, block invariance and recall OK\n";
}

void morphEditor(Processor& p,juce::AudioProcessorEditor& ui,bool freeze) {
    const auto parent=p.snapshot();
    p.change([](Session& s){ s.morph.corners=morphSources(); });
    auto click=[&](juce::Point<float> pt) {
        auto now=juce::Time::getCurrentTime();
        juce::MouseEvent e(juce::Desktop::getInstance().getMainMouseSource(),pt,juce::ModifierKeys::leftButtonModifier,
                          1,0,0,0,0,&ui,&ui,now,pt,now,1,false);
        ui.mouseDown(e);
        ui.mouseUp(e);
    };
    click({411,312});
    click({422,295});
    click({937,417});
    CHECK(p.morphOn->get() && p.morphX->get()>.5f && p.morphY->get()>.4f && p.morphMotion->get()>.5f);
    CHECK(p.snapshot()==parent);
    if (freeze) {
        auto result=p.blended();
        click({812,490});
        CHECK(!p.morphOn->get() && p.snapshot()==result);
        click({970,36});
        CHECK(p.snapshot()==parent);
    }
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
    // MPE: a finger moves its own note, channel 1 moves and holds all.
    const auto pitch=[&](int channel,int bend,int all) {
        Synth m;
        auto tone=initial();
        for (size_t i: {levelB,levelC,levelD,noise,partials,indexPM,grains,echo,drive,warmth,rough,drift,wobble,age,vibrato,depth,hit,contour,sweep,spread,motion}) tone.values[i]=0;
        tone.values[wave]=tone.values[fine]=.5f;
        tone.values[cutoff]=tone.values[sustain]=1;
        m.prepare(48000,tone.values);
        for (const auto& [number,value]: {std::pair{101,0},{100,6},{6,15}}) m.midi(0xb0,number,value);
        m.midi(0xe0|channel,bend&127,bend>>7);
        m.midi(0xe0,all&127,all>>7);
        m.midi(0x91,60,100);
        std::vector<float> a(48000),b(48000);
        m.render(a.data(),b.data(),48000);
        int crossings=0;
        float low=0;
        for (size_t i=24001; i<a.size(); ++i) {
            const float before=low;
            low+=.1f*(a[i]-low);
            crossings+=before<0 && low>=0;
        }
        return static_cast<float>(crossings);
    };
    const float rest=pitch(1,8192,8192);
    CHECK(rest>0);
    CHECK(std::abs(pitch(1,8192+2048,8192)/rest-2)<.06f); // 12 of 48 semitones
    CHECK(std::abs(pitch(2,8192+2048,8192)/rest-1)<.02f);
    CHECK(std::abs(pitch(1,8192,16383)/rest-std::exp2(2/12.f))<.03f);
    s.reset();
    for (const auto& [number,value]: {std::pair{101,0},{100,6},{6,15}}) s.midi(0xb0,number,value);
    s.midi(0x93,60,100);
    s.midi(0xb0,64,127);
    s.midi(0x80,60,0); // another channel
    s.midi(0x83,60,0);
    for (int i=0; i<32; ++i) s.render(l,r,2048);
    CHECK(s.activeVoices()==1);
    s.midi(0xb0,64,0);
    for (int i=0; i<32; ++i) s.render(l,r,2048);
    CHECK(!s.activeVoices());
    s.midi(0xb0,6,0);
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

// Sync, pulse width modulation and the steep filter.
void analog() {
    constexpr int n=48000;
    auto plain=initial();
    for (size_t i : {levelB,levelC,levelD,noise,partials,indexPM,grains,echo,drive,warmth,rough,drift,wobble,age,vibrato,depth,hit,contour,attack,motion,spread,resonance}) plain.values[i]=0;
    plain.values[wave]=plain.values[waveB]=.5f;
    plain.values[fine]=plain.values[fineB]=.5f;
    plain.values[cutoff]=plain.values[sustain]=1;
    const auto played=[&](const Genome& g,int note) {
        Synth s;
        s.prepare(n,g.values);
        std::vector<float> l(2*n),r(2*n);
        s.midi(0x90,note,103);
        s.render(l.data(),r.data(),2*n);
        return std::vector<float>(l.begin()+n,l.end());
    };
    const auto energy=[](const std::vector<float>& x) { double e=0; for (float v:x) e+=square(v); return e/double(x.size()); };
    const auto part=[](const std::vector<float>& x,double hz) {  // energy of one partial
        double re=0,im=0;
        for (size_t i=0;i<x.size();++i) { const double a=6.283185307179586*hz*double(i)/n; re+=x[i]*std::cos(a); im+=x[i]*std::sin(a); }
        return 2*(re*re+im*im)/double(x.size())/double(x.size());
    };
    // B, tuned to an odd interval, alone: on its own pitch, or on that of A.
    auto lead=plain;
    lead.values[level]=0; lead.values[levelB]=1; lead.values[pitchB]=.5f+17/48.f;
    const auto onA=[&](const Genome& g) {
        const auto x=played(g,57);
        double sum=0;
        for (int k=1;k<100;++k) sum+=part(x,220.*k);
        return sum/energy(x);
    };
    CHECK(onA(lead)<.05);
    const auto quiet=played(lead,57);
    lead.values[syncSweep]=1;
    CHECK(played(lead,57)==quiet);  // no sweep without sync
    lead.values[syncSweep]=0;
    lead.values[hardSync]=1;
    CHECK(onA(lead)>.995);
    const auto low=played(lead,57);
    lead.values[syncSweep]=.5f;
    CHECK(onA(lead)>.98);
    CHECK(part(played(lead,57),440)<.5*part(low,440));  // the sweep moves the overtones
    // 2.6 octaves above the cutoff frequency: 12 dB more in each of them.
    auto dark=plain;
    dark.values[cutoff]=.45f;
    const auto drop=[&](const Genome& g) { const auto x=played(g,57); return 10*std::log10(part(x,220)/part(x,220*16.)); };
    const double twelve=drop(dark);
    dark.values[slope]=1;
    const double more=drop(dark)-twelve;
    CHECK(more>27 && more<35);
    // The second partial of a square is silent, unless the width moves.
    auto pulsed=plain;
    pulsed.values[wave]=1; pulsed.values[pulse]=.5f; pulsed.values[rate]=.6f;
    const auto even=[&](const Genome& g) {
        const auto x=played(g,57);
        double most=0;
        for (int i=0;i+4800<=n;i+=4800) most=std::max(most,part({x.begin()+i,x.begin()+i+4800},440)/part({x.begin()+i,x.begin()+i+4800},220));
        return most;
    };
    CHECK(even(pulsed)<.001);
    pulsed.values[pwm]=.8f;
    CHECK(even(pulsed)>.05);
    std::cout << "Sync on the pitch of A, steep filter " << more << " dB further down, moving pulse width OK\n";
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
// A tone below 20 kHz keeps its level when the rate doubles, and its mirror image stays inaudible.
void upsampling() {
    for (double hz : {100.,1000.,10000.,20000.}) {
        dsp::Upsampler up;
        const auto part=[&](double wanted,const std::vector<float>& y) {
            double re=0,im=0,all=0;
            for (size_t i=0;i<y.size();++i) {
                const double window=.5-.5*std::cos(2*juce::MathConstants<double>::pi*i/y.size()), a=2*juce::MathConstants<double>::pi*wanted*i/96000;
                re+=window*y[i]*std::cos(a); im+=window*y[i]*std::sin(a); all+=window;
            }
            return 2*std::sqrt(re*re+im*im)/all;
        };
        std::vector<float> y(19200);
        for (int i=-4800;i<9600;++i) {
            float a,b;
            up.process(static_cast<float>(std::sin(2*juce::MathConstants<double>::pi*hz*i/48000)),a,b);
            if (i>=0) { y[2*i]=a; y[2*i+1]=b; }
        }
        const double level=20*std::log10(part(hz,y)), image=20*std::log10(part(48000-hz,y)+1.e-12);
        std::cout << "Doubled rate, " << hz << " Hz: " << level << " dB, image " << image << " dB\n";
        CHECK(std::abs(level)<.01 && image<-90);
    }
    const auto loudness=[](int rate) { // every device rate plays the same sound
        Synth s;
        s.prepare(rate,generate(0,123).values);
        s.midi(0x90,45,100);
        std::vector<float> l(rate),r(rate);
        s.render(l.data(),r.data(),rate);
        double sum=0;
        for (int i=0;i<rate;++i) sum+=square(l[i])+square(r[i]);
        return 10*std::log10(sum/rate);
    };
    CHECK(std::abs(loudness(96000)-loudness(48000))<.05 && std::abs(loudness(192000)-loudness(48000))<.05);
}
void benchmark() {
    Synth s;
    float l[2048],r[2048];
    using Clock = std::chrono::steady_clock;
    std::cout << "Core, 16 voices, static target\n";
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
    Processor p;
    p.apply(generate(0,123),false);
    p.change([](Session& state){ state.morph.corners=morphSources(); });
    *p.morphOn=true; *p.morphMotion=1.f; *p.morphX=.5f; *p.morphY=.5f;
    std::cout << "Processor, 16 voices, four-source motion\n";
    for (int rate : {48000,96000,192000}) {
        constexpr int n=128;
        p.prepareToPlay(rate,n);
        juce::AudioBuffer<float> buffer(2,n);
        juce::MidiBuffer midi;
        for (int i=0;i<16;++i) midi.addEvent(juce::MidiMessage::noteOn(1,42+i,90.f/127),0);
        for (int j=0;j<320;++j) p.processBlock(buffer,midi);
        CHECK(p.voices==16);
        int runs=rate/n, late=0;
        double budget=1.e6*n/rate, sum=0;
        std::vector<double> times(runs);
        for (auto& time:times) {
            auto start=Clock::now();
            p.processBlock(buffer,midi);
            time=std::chrono::duration<double,std::micro>(Clock::now()-start).count();
            late+=time>budget;
            sum+=time;
        }
        std::sort(times.begin(),times.end());
        std::cout << rate << " / 128 samples: mean " << sum/runs << " us, p99 " << times[99*runs/100]
                  << " us, max " << times.back() << " us, late " << late << "/" << runs << "\n";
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
        p.change([&](Session& state) { if (state.favourites.size()<kFavourites) state.favourites.push_back(s.genome); });
    }
    p.change([&](Session& state) {
        while (state.favourites.size()<kFavourites) state.favourites.push_back(generate(int(state.favourites.size()%15),77));
        state.donor=generate(4,9);
        state.morph.corners=morphSources();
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
    CHECK(a.morph.corners==b.morph.corners);
    // Parent B and the corners of a project from version 1.
    auto parts=juce::StringArray::fromTokens(juce::parseXML(juce::String::fromUTF8(static_cast<const char*>(state.getData()),int(state.getSize())))->getStringAttribute("donor")," ","");
    parts.removeRange(int(5+firstGenes),int(count-firstGenes));
    parts.set(4,parts[4].getLastCharacters(int(firstGenes)));
    const auto first="<Helix donor=\""+parts.joinIntoString(" ")+"\"/>";
    CHECK(decodeSession(first.toRawUTF8(),int(first.getNumBytesAsUTF8())).donor==generate(4,9));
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
        auto render=[&](const juce::File& file) {
            auto out=phrase(p,128,frames);
            levels(out.data(),static_cast<int>(out.size()));
            auto stream=file.createOutputStream();
            CHECK(stream && stream->setPosition(0) && stream->truncate().wasOk());
            std::unique_ptr<juce::OutputStream> dest(std::move(stream));
            auto writer=juce::WavAudioFormat().createWriterFor(dest,juce::AudioFormatWriterOptions{}.withSampleRate(48000).withNumChannels(2).withBitsPerSample(24));
            const float* ptrs[]{out.data(),out.data()+frames};
            CHECK(writer && writer->writeFromFloatArrays(ptrs,2,frames));
        };
        auto file=juce::File::getCurrentWorkingDirectory().getChildFile(argv[2]);
        render(file);
        p.change([](Session& s){ s.morph.corners=morphSources(); });
        *p.morphOn=true; *p.morphX=.5f; *p.morphY=.5f; *p.morphMotion=1.f;
        render(file.getSiblingFile(file.getFileNameWithoutExtension()+"-Morph.wav"));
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
        growInteraction(p,*editor);
        save(file.getSiblingFile(file.getFileNameWithoutExtension()+"-Grown.png"));
        editor->keyPressed(juce::KeyPress(juce::KeyPress::escapeKey));
        morphEditor(p,*editor,false);
        save(file.getSiblingFile(file.getFileNameWithoutExtension()+"-Morph.png"));
    } else {
        CHECK(op.empty());
        genetics(); upsampling(); engine(); analog(); plugin(); sessions(); tempoSync(); morphTest(); editorInteraction(); evolution(); growth();
        Processor processor;
        std::unique_ptr<juce::AudioProcessorEditor> editor(processor.createEditor());
        labInteraction(processor,*editor);
        growInteraction(processor,*editor);
        editor->keyPressed(juce::KeyPress(juce::KeyPress::escapeKey));
        morphEditor(processor,*editor,true);
        std::cout << "Genetics, migration, state, DSP, polyphony, MIDI, block invariance and editor OK\n";
    }
    return 0;
} catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }

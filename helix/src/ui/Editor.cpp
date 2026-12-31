#include "Editor.h"

juce::AudioProcessorEditor* helix::Processor::createEditor() {
    return new helix::Editor(*this);
}

#include "genetics/Factory.h"
#include <juce_audio_formats/juce_audio_formats.h>
#include "plugin/Text.h"
#include "presets/State.h"
#include <numbers>

namespace helix {
namespace {
using namespace juce;
using Rect = Rectangle<float>;
constexpr float width = 1120, height = 700, dx = 731.f/(helix::count-1);
constexpr float tau = std::numbers::pi_v<float>*2;
const Colour bg(0xff0a1015), panel(0xff101a21), line(0xff25343d), text(0xffedf5f5), quiet(0xff99afb9);
const Colour cyan(0xff60e3da), amber(0xffffc274), mint(0xff90e3a8);
const std::array<Colour,families.size()> colours{cyan, Colour(0xff80baf1), mint, Colour(0xffb3a5ee), Colour(0xff8ad5b7), Colour(0xff58c1ed), amber, Colour(0xfff0958c)};
constexpr int macroPage = int(families.size())+1, pages = macroPage+1;
const char* tabs[] = {"Perform","Oscillator","Spectral","Temporal","Modulation","Granular","Spatial","Character","Analog","Macros"};
const char* keys = "awsedftgyhujkolp";
const Rect soundBox(263,18,222,42), previousBox(237,18,24,42), nextBox(487,18,24,42), seedBox(521,18,130,42), seedButton(657,18,87,42);
const Rect syncBox(936,632,146,28);
const Rect openBox(756,20,75,38), saveBox(838,20,75,38), undoBox(936,20,75,38), redoBox(1018,20,76,38);
const Rect dna(26,88,780,248), dnaArea(42,130,748,164);
const Rect mutateBox(842,214,228,40), scopeBox(977,109,93,26), donorBox(842,267,109,34), crossBox(960,267,110,34);
const Rect amountBar(842,173,228,30), lockBox(655,300,129,24);
const Rect labBox(496,300,148,24), backBox(933,108,136,36), runBox(768,108,153,36);
const Rect sampleBox(214,300,121,24);
const Rect morphBox(344,300,141,24),pad(66,166,611,305),motionBar(758,405,309,28);
const Rect morphToggle(531,104,144,31),freezeBox(758,466,148,46),morphBack(919,466,148,46);
Rect sourceBox(int i) { return {758,143.f+i*54.f,309,43}; }
const Rect labAmount(489,118,144,31),labScope(648,108,110,36), playParent(276,108,138,36);
const Rect restoreBox(41,493,128,34),historyBox(178,493,154,34),crossLab(942,493,135,34), sampleLab(782,493,150,34);
Rect tile(int index) { return {26.f+270*(index%4),178.f+153*(index/4),258,142}; }
const Rect keyboard(26,560,884,108);
constexpr float tabWidth = 1068.f/pages;
constexpr float keyWidth = 884.f/15;
constexpr int white[] = {0,2,4,5,7,9,11,12,14,16,17,19,21,23,24};
void box(Graphics& g, Rect b, Colour fill, Colour stroke = Colours::transparentBlack,float radius=7) {
    g.setColour(fill); g.fillRoundedRectangle(b,radius);
    if (!stroke.isTransparent()) { g.setColour(stroke); g.drawRoundedRectangle(b.reduced(.5f),radius,1); }
}
void label(Graphics& g, Rect b, const String& s, float size, Colour c, int align = Justification::centred, bool bold=false) {
    g.setFont(FontOptions("Segoe UI",size,bold ? Font::bold : Font::plain));
    g.setColour(c);
    g.drawText(s,b,Justification(align),true);
}
void button(Graphics& g, Rect b, const String& name, bool enabled=true, bool active=false) {
    box(g,b, active ? cyan : Colour(0xff17232d),active ? cyan : line,6);
    label(g,b,name,15,active ? bg : enabled ? text : quiet.withAlpha(.43f), Justification::centred,true);
}
String percent(float x) { return String(roundToInt(x*100))+"%"; }
uint32_t nextSeed(uint32_t seed) { return Random{seed}.next(); }
bool isFavourite(const std::vector<Genome>& list,const Genome& g) { return std::find(list.begin(),list.end(),g)!=list.end(); }
}

Editor::Editor(Processor& p) : AudioProcessorEditor(p), synth(p), lab(p.lab), current(p.snapshot()),
    undo(p.undo), redo(p.redo) {
    const auto session=p.session();
    donor=session.donor;
    amount=session.amount;
    favourites=session.favourites;
    setWantsKeyboardFocus(true);
    setOpaque(true);
    setResizable(true,true);
    setResizeLimits(840,525,2240,1400);
    if (auto* c=getConstrainer()) c->setFixedAspectRatio(width/height);
    setSize(1120,700);
    startTimerHz(30);
}
Editor::~Editor() {
    stopTimer();
    synth.audition.stop();
    gestureEnd();
    synth.keyboard.store(0);
}
void Editor::timerCallback() {
    if (lab.poll()) {
        if (lab.failed && lab.open) announce(lab.growing ? "The search found nothing. Unlock some genes or try another recording." : "No distinct candidates. Check locks, amount and output level.");
        repaint();
    }
    if (!rotating && isShowing()) angle = std::fmod(angle+.0055f,tau);
    const bool clearMessage = statusTicks && --statusTicks==0;
    if (clearMessage) status.clear();
    auto next = synth.snapshot();
    bool all = next != current || clearMessage || (lab.open && lab.running()) || morphOpen;
    current = next;
    if (const float bpm=synth.tempo.load(); bpm!=shownTempo) { shownTempo=bpm; all=true; }
    if (wheelTicks && --wheelTicks==0 && edit<total) gestureEnd();
    if (++refresh>=8) {  // the host may have loaded another project
        refresh=0;
        auto session=synth.session();
        if (!sliding && amount!=session.amount) { amount=session.amount; all=true; }
        if (session.favourites!=favourites || session.donor!=donor) {
            favourites=std::move(session.favourites);
            donor=session.donor;
            all=true;
        }
    }
    if (all) repaint();
    else {
        if (!lab.open) repaint(0,getHeight()/9,getWidth()*3/4,getHeight()*3/8);
        repaint(0,getHeight()*4/5,getWidth(),getHeight()/5);
    }
}
void Editor::paint(juce::Graphics& g) {
    g.fillAll(bg);
    g.addTransform(juce::AffineTransform::scale(getWidth()/width,getHeight()/height));
    for (int i=0;i<9;++i) {
        float a = std::cos(i*.49f)*12;
        float y = 21.f+4.4f*i;
        g.setColour(line.brighter(.22f));
        g.drawLine(41-a,y,41+a,y,1.3f);
        g.setColour(cyan); g.fillEllipse(39-a,y-2,4,4);
        g.setColour(mint); g.fillEllipse(39+a,y-2,4,4);
    }
    label(g,{69,11,150,39},"H E L I X",31,text,juce::Justification::centredLeft,true);
    label(g,{70,44,154,19},"EVOLUTIONARY SYNTH",12,quiet,juce::Justification::centredLeft,true);
    box(g,soundBox,panel,line);
    auto title=(morphOpen || synth.morphOn->get()) ? "A  /  "+soundName() : soundName();
    label(g,soundBox.reduced(15,0).withTrimmedRight(16),title,17,text,juce::Justification::centredLeft,true);
    g.setColour(cyan);
    const float arrow=soundBox.getRight()-22;
    g.drawLine(arrow,37,arrow+5,42,1.5f); g.drawLine(arrow+5,42,arrow+10,37,1.5f);
    button(g,previousBox,"<"); button(g,nextBox,">");
    box(g,seedBox,panel,line);
    label(g,seedBox.reduced(10,0),"SEED",11,quiet,juce::Justification::centredLeft,true);
    label(g,seedBox.reduced(10,0),juce::String(current.seed),14,mint,juce::Justification::centredRight,true);
    button(g,seedButton,"New seed");
    button(g,openBox,"Load"); button(g,saveBox,"Save");
    button(g,undoBox,"Undo",!undo.empty()); button(g,redoBox,"Redo",!redo.empty());
    if (morphOpen) {
        drawMorph(g);
        drawKeyboard(g);
        label(g,{26,669,1068,28},status.isNotEmpty() ? status : hint.isNotEmpty() ? hint :
            "Drag the pad to blend   /   Play with MIDI or the keys below   /   Freeze to create a new genome",
            14,status.isEmpty() ? quiet : amber,juce::Justification::centredLeft);
        return;
    }
    if (lab.open) {
        drawLab(g);
        drawKeyboard(g);
        label(g,{26,669,1068,28},status.isNotEmpty() ? status : hint.isNotEmpty() ? hint : "Play to audition   /   Use to adopt   /   B to cross   /   Rate with the five dots   /   Escape returns to DNA",
              14,status.isEmpty() ? quiet : amber,juce::Justification::centredLeft);
        return;
    }
    drawDNA(g);
    box(g,{818,88,276,248},panel,line,12);
    label(g,{842,107,130,28},"Evolution",21,text,juce::Justification::centredLeft,true);
    button(g,scopeBox,localScope ? "Family" : "All genes");
    label(g,{842,146,168,24},"Mutation amount",15,quiet,juce::Justification::centredLeft);
    label(g,{1000,146,70,24},percent(amount),16,cyan,juce::Justification::centredRight,true);
    box(g,{842,186,228,4},line,line,2);
    box(g,{842,186,228*amount,4},cyan,cyan,2);
    g.setColour(text); g.fillEllipse(836+228*amount,182,12,12);
    button(g,mutateBox,"Mutate",true,true);
    button(g,donorBox,donor ? "Replace B" : "Store B");
    button(g,crossBox,"Cross",donor.has_value());
    label(g,{838,302,236,30},donor ? "Distance to B   "+percent(distance(current,*donor)) : "Store a second parent to cross",13,quiet);
    drawPanel(g);
    drawKeyboard(g);
    label(g,{26,669,1068,28},status.isNotEmpty() ? status : hint.isNotEmpty() ? hint : "Drag a gene to edit   /   Right-click to lock   /   Double-click to reset   /   Play with A W S E D F ...",14,status.isEmpty() ? quiet : amber,juce::Justification::centredLeft);
}

void Editor::drawDNA(juce::Graphics& g) {
    box(g,dna,panel,line,12);
    label(g,{48,103,140,26},"Sound genome",20,text,juce::Justification::centredLeft,true);
    label(g,{191,105,109,23},juce::String(int(count))+" GENES",12,quiet,juce::Justification::centredLeft,true);
    const auto f = familyOf(selected);
    auto color = colours[f];
    label(g,{401,104,382,24},juce::String(families[f].name)+"    /    "+params[selected].name+"    "+display(selected,current.values[selected],shownTempo),16,color,juce::Justification::centredRight,true);
    g.setColour(line.withAlpha(.57f));
    for (int i=0; i<int(count)-1; i+=4) g.drawVerticalLine(51+int(i*dx),146,282);
    g.drawHorizontalLine(213,45,787);
    float oldA=0,oldB=0;
    for (size_t i=0; i<count; ++i) {
        float x=51+i*dx;
        float phase=angle+i*.204f;
        float z=std::cos(phase);
        float a=213+std::sin(phase)*(52+current.values[i]*16)*radius;
        float b=426-a;
        auto col = colours[familyOf(i)];
        if (i==selected) box(g,{x-5,136,10,153},col.withAlpha(.13f),col.withAlpha(.45f),5);
        if (i) {
            g.setColour(col.withAlpha(.52f+.28f*z)); g.drawLine(x-dx,oldA,x,a,1.9f);
            g.setColour(col.withAlpha(.52f-.28f*z)); g.drawLine(x-dx,oldB,x,b,1.9f);
        }
        oldA=a; oldB=b;
        g.setColour(col.withAlpha(.19f+.23f*current.values[i]));
        g.drawLine(x,a,x,b,1.8f);
        g.setColour(col.withAlpha(.75f));
        g.drawLine(x,a,x,std::lerp(a,b,current.values[i]),2.3f);
        auto bead = [&](float y,float depth) {
            float r=3.55f+1.55f*depth;
            g.setColour(i==selected ? text : col.withAlpha(.72f+.27f*depth));
            g.fillEllipse(x-r,y-r,2*r,2*r);
        };
        bead(a,z); bead(b,-z);
        if (current.locks[i]) { g.setColour(amber); g.fillRect(x-3,139.f,6.f,6.f); }
        if (changed[i]) { g.setColour(mint); g.fillEllipse(x-2,286,4,4); }
    }
    label(g,{48,298,164,28},"Gene "+juce::String(int(selected)+1)+"   /   "+percent(current.values[selected])+"   /   "+juce::String(int(current.locks.count()))+" locked",14,quiet,juce::Justification::centredLeft);
    button(g,sampleBox,"From sample...");
    button(g,morphBox,synth.morphOn->get() ? "Morph active" : "Morphing Lab",true,synth.morphOn->get());
    button(g,lockBox,current.locks[selected] ? "Unlock gene" : "Lock gene");
    button(g,labBox,"Evolution Lab");
}

void Editor::generateChildren() {
    if (lab.running()) return;
    if (amount<=0) { announce("Raise mutation amount to generate candidates"); return; }
    synth.audition.stop();
    lab.start(synth.snapshot(),amount,localScope ? static_cast<int>(familyOf(selected)) : -1);
    status.clear();
    repaint();
}

void Editor::drawLab(juce::Graphics& g) {
    auto gen=lab.generation();
    box(g,{26,88,1068,78},panel,line,12);
    label(g,{46,94,219,36},"Evolution Lab",22,text,juce::Justification::centredLeft,true);
    auto parent=gen ? gen->parent.genome : current;
    const auto* take=gen ? gen->recording.get() : nullptr;
    label(g,{46,127,227,24},take ? juce::String::fromUTF8(take->name.c_str())+"   /   "+(take->pitched ? juce::MidiMessage::getMidiNoteName(take->note,true,true,4) : juce::String("no pitch"))
        : "Parent   /   "+juce::String(parent.seed),14,mint,juce::Justification::centredLeft);
    button(g,playParent,take ? "Play recording" : "Play parent",true,lab.heard==8);
    label(g,{421,107,64,36},percent(amount),16,cyan,juce::Justification::centred,true);
    box(g,{489,131,144,4},line,line,2);
    box(g,{489,131,144*amount,4},cyan,cyan,2);
    g.setColour(text); g.fillEllipse(483+144*amount,127,12,12);
    button(g,labScope,localScope ? families[familyOf(selected)].name : "All genes");
    button(g,runBox,lab.running() ? (lab.growing ? "Growing " : "Scoring ")+juce::String(lab.progress.load())+"%" : "Generate 8",!lab.running(),!lab.running());
    button(g,backBox,"Back to DNA");
    if (gen) for (int j=0;j<static_cast<int>(gen->size);++j) {
        const auto& child=gen->children[j];
        const auto& traits=child.traits;
        bool active=child.genome==current;
        auto rect=tile(j);
        float x=rect.getX(), y=rect.getY();
        auto accent=lab.heard==j ? cyan : active ? mint : juce::Colour(0xff83b8d7);
        box(g,rect,panel,active || lab.heard==j ? accent : line,10);
        label(g,{x+15,y+6,53,24},"0"+juce::String(j+1),17,accent,juce::Justification::centredLeft,true);
        label(g,{x+48,y+6,89,24},juce::String(child.distance*100,1)+"% apart",14,quiet,juce::Justification::centredLeft);
        for (int k=0;k<5;++k) {
            g.setColour(k<child.rating ? amber : line.brighter(.25f));
            g.fillEllipse(x+146+19*k,y+14,9,9);
        }
        // Time envelope of the actual analysis render, normalised per candidate.
        for (int k=0;k<48;++k) {
            float h=std::max(2.f,traits.envelope[k]*32);
            g.setColour(accent.withAlpha(.82f));
            g.fillRoundedRectangle(x+15+k*4.77f,y+49-h*.5f,3.2f,h,1.3f);
        }
        for (int k=0;k<int(families.size());++k) {
            const auto& f=families[k];
            float change=0;
            for (size_t i=f.begin;i<f.end;++i)
                change=std::max(change,std::abs(child.genome.values[i]-parent.values[i]));
            box(g,{x+15+29*k,y+71,25,3},colours[k].withAlpha(.13f+.87f*unit(change*4)),juce::Colours::transparentBlack,1);
        }
        label(g,{x+15,y+76,118,22},(take ? "Match  " : "Fit  ")+percent(child.score),13,quiet,juce::Justification::centredLeft);
        label(g,{x+115,y+76,126,22},juce::String(juce::Decibels::gainToDecibels(traits.peak),1)+" dB peak",13,quiet,juce::Justification::centredRight);
        button(g,{x+13,y+101,59,30},"Play",true,lab.heard==j);
        button(g,{x+78,y+101,63,30},active ? "Active" : "Use",true,active);
        button(g,{x+147,y+101,38,30},"B",true,donor && *donor==child.genome);
        button(g,{x+191,y+101,54,30},isFavourite(favourites,child.genome) ? "Saved" : "Fav",true,isFavourite(favourites,child.genome));
    }
    if (!gen) {
        label(g,{60,283,1000,46},lab.running() ? lab.growing ? "Searching for the sound of the recording" : "Rendering and comparing candidates" : "No generation available",23,text);
        label(g,{60,329,1000,30},lab.running() ? "The current instrument stays playable." : "Check the selected family, locks and mutation amount.",16,quiet);
    }
    box(g,{26,484,1068,62},panel,line,10);
    button(g,restoreBox,"Restore parent",gen!=nullptr);
    button(g,historyBox,gen ? "History    "+juce::String(lab.shown+1)+" / "+juce::String(int(lab.history.size())) : "History",gen && !lab.running());
    if (gen) {
        juce::String info=take ? "Grown from the recording    /    grow on for a closer match" : juce::String(profiles[parent.profile])+"    /    "+juce::String(static_cast<int>(gen->size))+" candidates    /    "
            +percent(gen->strength)+"   "+(gen->family<0 ? "All genes" : families[gen->family].name);
        label(g,{352,492,422,36},info,15,quiet,juce::Justification::centredLeft);
    }
    button(g,crossLab,"Cross with B",donor.has_value());
    button(g,sampleLab,take ? "Grow on..." : "From sample...",!lab.running());
}

void Editor::listen(const Genome& g,int slot) {
    lab.heard=slot;
    const auto* gen=lab.generation();
    synth.audition.play(g,gen && gen->recording ? gen->recording->note : auditionNote(g.profile));
    repaint();
}

void Editor::labHistory() {
    juce::PopupMenu popup, saved;
    for (size_t i=0;i<lab.history.size();++i) {
        auto& gen=lab.history[i];
        auto& parent=gen.parent.genome;
        auto title=juce::String(int(i)+1)+"   "+(gen.recording ? "Grown from "+juce::String::fromUTF8(gen.recording->name.c_str()) : juce::String(profiles[parent.profile]))+"   /   "+juce::String(parent.seed);
        for (size_t n=0;n<i;++n) {
            const auto& older=lab.history[n];
            for (size_t k=0;k<older.size;++k)
                if (older.children[k].genome==parent)
                    title+="    from "+juce::String(int(n)+1)+"."+juce::String(int(k)+1);
        }
        popup.addItem(int(i)+1,title,true,int(i)==lab.shown);
        for (size_t k=0;k<gen.size;++k) {
            auto& candidate=gen.children[k];
            if (isFavourite(favourites,candidate.genome))
                saved.addItem(1000+int(i)*8+int(k),juce::String(int(i)+1)+"."+juce::String(int(k)+1)
                    +"   "+profiles[candidate.genome.profile]+"   /   "+juce::String(candidate.genome.seed));
        }
    }
    if (saved.getNumItems()>0) popup.addSubMenu("Favourites",saved);
    auto self=juce::Component::SafePointer<Editor>(this);
    auto pos=juce::Desktop::getMousePosition();
    popup.showMenuAsync(juce::PopupMenu::Options().withTargetComponent(this).withTargetScreenArea({pos.x,pos.y,1,1}),
        [self](int id) {
            if (!self || !id || self->lab.running()) return;
            self->synth.audition.stop();
            self->lab.heard=-1;
            self->lab.shown=id>=1000 ? (id-1000)/8 : id-1;
            if (id>=1000) {
                int k=(id-1000)%8;
                self->listen(self->lab.generation()->children[k].genome,k);
            }
            self->repaint();
        });
}

void Editor::sampleMenu() {
    const auto* gen=lab.generation();
    if (!lab.open || !gen || !gen->recording) { chooseSample(); return; }
    juce::PopupMenu popup;
    popup.addItem(1,"Grow on towards "+juce::String::fromUTF8(gen->recording->name.c_str()));
    popup.addItem(2,"Choose another recording...");
    popup.showMenuAsync(juce::PopupMenu::Options().withTargetComponent(this).withTargetScreenArea({juce::Desktop::getMousePosition().x,juce::Desktop::getMousePosition().y,1,1}),
        [self=juce::Component::SafePointer<Editor>(this),recording=gen->recording](int id) {
            if (!self || !id) return;
            if (id==1) self->grow(recording); else self->chooseSample();
        });
}
void Editor::chooseSample() {
    chooser=std::make_unique<juce::FileChooser>("Choose a recording of one note or hit",juce::File{},"*.wav;*.aif;*.aiff");
    chooser->launchAsync(juce::FileBrowserComponent::openMode|juce::FileBrowserComponent::canSelectFiles,
        [self=juce::Component::SafePointer<Editor>(this)](const juce::FileChooser& dialog) {
            if (self && dialog.getResult()!=juce::File{}) self->growFrom(dialog.getResult());
        });
}
void Editor::growFrom(const juce::File& file) {
    if (lab.running()) { announce("Wait for the present search or leave the Lab to stop it"); return; }
    juce::AudioFormatManager formats;
    formats.registerBasicFormats();
    std::unique_ptr<juce::AudioFormatReader> reader(formats.createReaderFor(file));
    if (!reader || reader->numChannels<1 || !(reader->sampleRate>=8000)) { announce("Cannot read "+file.getFileName()+". Use WAV or AIFF."); return; }
    const int size=static_cast<int>(std::min<juce::int64>(reader->lengthInSamples,static_cast<juce::int64>(reader->sampleRate*20)));
    juce::AudioBuffer<float> sound(static_cast<int>(std::min(2u,reader->numChannels)),std::max(1,size));
    sound.clear();
    if (!reader->read(&sound,0,size,0,true,true)) { announce("Cannot read "+file.getFileName()); return; }
    std::vector<float> mono(static_cast<size_t>(sound.getNumSamples()));
    for (int c=0;c<sound.getNumChannels();++c)
        for (int i=0;i<sound.getNumSamples();++i) mono[static_cast<size_t>(i)]+=sound.getSample(c,i)/static_cast<float>(sound.getNumChannels());
    auto recording=record(mono,reader->sampleRate,file.getFileNameWithoutExtension().substring(0,40).toStdString());
    if (!recording) { announce(file.getFileName()+" is silent or too short"); return; }
    grow(recording);
}
void Editor::grow(std::shared_ptr<const Recording> recording) {
    enableMorph(false);
    morphOpen=false;
    synth.audition.stop();
    lab.open=true;
    lab.grow(synth.snapshot(),std::move(recording));
    status.clear();
    repaint();
}
bool Editor::isInterestedInFileDrag(const juce::StringArray& files) {
    return files.size()==1 && juce::File(files[0]).hasFileExtension("wav;aif;aiff");
}
void Editor::filesDropped(const juce::StringArray& files,int,int) { growFrom(juce::File(files[0])); }

void Editor::labAction(Point p) {
    auto gen=lab.generation();
    if (backBox.contains(p)) {
        lab.open=false;
        lab.cancel();
        lab.heard=-1;
        synth.audition.stop();
        repaint(); return;
    }
    if (labAmount.contains(p)) { sliding=true; setAmount(p.x); return; }
    if (labScope.contains(p)) { localScope=!localScope; repaint(); return; }
    if (runBox.contains(p)) { generateChildren(); return; }
    if (sampleLab.contains(p) && !lab.running()) { sampleMenu(); return; }
    if (playParent.contains(p) && gen && gen->recording) {
        lab.heard=8;
        synth.audition.play(gen->recording->samples.data());
        repaint(); return;
    }
    if (playParent.contains(p)) { listen(gen ? gen->parent.genome : current,8); return; }
    if (crossLab.contains(p) && donor) { crossMenu(); return; }
    if (!gen) return;
    if (restoreBox.contains(p)) { commit(gen->parent.genome); return; }
    if (historyBox.contains(p) && !lab.running()) { labHistory(); return; }
    for (int j=0;j<static_cast<int>(gen->size);++j) {
        auto b=tile(j);
        if (!b.contains(p)) continue;
        auto& child=gen->children[j];
        auto q=p-b.getPosition();
        if (Rect(141,6,95,24).contains(q)) {
            int value=1+int((q.x-141)/19);
            child.rating=child.rating==value ? 0 : value;
        } else if (Rect(78,101,63,30).contains(q)) commit(child.genome);
        else if (Rect(147,101,38,30).contains(q)) { store(child.genome); announce("Stored candidate as parent B"); }
        else if (Rect(191,101,54,30).contains(q)) favourite(child.genome);
        else listen(child.genome,j);
        repaint(); return;
    }
}


void Editor::drawPanel(juce::Graphics& g) {
    box(g,{26,350,1068,196},panel,line,12);
    for (int i=0;i<pages;++i) {
        Rect b(26+i*tabWidth,350,tabWidth,44);
        auto c = i>=1 && i<macroPage ? colours[i-1] : cyan;
        if (page == i) {
            box(g,b.reduced(5,5),c.withAlpha(.11f));
            g.setColour(c); g.fillRect(b.getX()+13,392.f,b.getWidth()-26,2.f);
        }
        label(g,b,tabs[i],15,page==i ? c : quiet,juce::Justification::centred,true);
    }
    g.setColour(line); g.drawHorizontalLine(394,27,1092);
    dials.fill({});
    static constexpr size_t main[]{cutoff,resonance,attack,decay,sustain,release,echo,output};
    int n=8;
    size_t first=0;
    float start=34;
    if (page==1) {
        n=5; first=5*oscillator; start=236;
        for (int i=0;i<4;++i)
            button(g,{52.f+76*(i%2),420.f+52*(i/2),67,42},juce::String::charToString('A'+i),true,oscillator==i);
    } else if (page==macroPage) { n=macroCount; first=count; }
    else if (page) { auto f=families[page-1]; n=int(f.end-f.begin); first=f.begin; }
    float step=(1086-start)/n;
    for (int j=0;j<n;++j) {
        size_t i=page ? first+j : main[j];
        Rect b(start+j*step,401,step,136);
        dials[i]=b;
        auto col = i<count ? colours[familyOf(i)] : cyan;
        float v = current.values[i];
        if (i==selected) box(g,b.reduced(3,3),col.withAlpha(.055f));
        label(g,b.withHeight(34),params[i].name,n>8 ? 14 : 16,text,juce::Justification::centred,true);
        float x=b.getCentreX(),y=473,radiusKnob=n>8 ? 26.f : 32.f;
        auto arc = [&](float fromAngle,float toAngle,juce::Colour c) {
            juce::Path path;
            path.addCentredArc(x,y,radiusKnob,radiusKnob,0,fromAngle,toAngle,true);
            g.setColour(c);
            g.strokePath(path,juce::PathStrokeType(4,juce::PathStrokeType::curved,juce::PathStrokeType::rounded));
        };
        float a=(v-.5f)*tau*.78f;
        arc(-tau*.39f,tau*.39f,line);
        arc(i>=count ? 0.f : -tau*.39f,a,col);
        float r=radiusKnob-5;
        g.setGradientFill(juce::ColourGradient(juce::Colour(0xff273843),x,y-r,juce::Colour(0xff10171e),x,y+r,false));
        g.fillEllipse(x-r,y-r,2*r,2*r);
        g.setColour(text);
        g.drawLine(x+r*.51f*std::sin(a),y-r*.51f*std::cos(a),x+r*.94f*std::sin(a),y-r*.94f*std::cos(a),2.3f);
        if (i<count && current.locks[i]) { g.setColour(amber); g.fillEllipse(x-3,y-3,6,6); }
        label(g,b.withY(505).withHeight(27),display(i,v,shownTempo),15,col);
    }
}

void Editor::drawKeyboard(juce::Graphics& g) {
    auto active = synth.keyboard.load() | synth.held.load();
    for (int i=0;i<15;++i) {
        Rect key(keyboard.getX()+keyWidth*i,560,keyWidth-2,108);
        box(g,key,active & (1u<<white[i]) ? cyan : juce::Colour(0xffc6d3d9),bg,5);
        if (white[i]%12==0) label(g,key.withY(638).withHeight(25),"C"+juce::String(3+white[i]/12),14,panel,juce::Justification::centred,true);
    }
    for (int i=1;i<15;++i) if (white[i]-white[i-1]==2) {
        Rect b(keyboard.getX()+i*keyWidth-18,560,34,65);
        box(g,b,active & (1u<<(white[i]-1)) ? mint : bg,bg,4);
        box(g,b.reduced(3,3),active & (1u<<(white[i]-1)) ? mint : panel,line,3);
    }
    box(g,{924,560,170,108},panel,line);
    label(g,{940,563,90,22},"VOICES",12,quiet,juce::Justification::centredLeft,true);
    label(g,{982,563,95,22},juce::String(synth.voices.load())+" / 16",15,text,juce::Justification::centredRight,true);
    float peak=synth.meter.load();
    float db=juce::Decibels::gainToDecibels(peak,-60.f);
    label(g,{940,585,90,22},"PEAK",12,quiet,juce::Justification::centredLeft,true);
    label(g,{978,585,99,22},db<=-60 ? "-inf dB" : juce::String(db,1)+" dB",15,mint,juce::Justification::centredRight,true);
    for (int i=0;i<23;++i)
        box(g,{940.f+i*6,612,4,12},db>(i-23)*2.5f ? i>=20 ? amber : mint : line,line,1);
    const bool synced=synth.sync->get();
    button(g,syncBox,!synced ? "Free time" : shownTempo>0 ? "Sync   "+juce::String(shownTempo,1) : "Tempo sync",true,synced);
}

void Editor::announce(const juce::String& s) { status=s; statusTicks=100; }
void Editor::remember() {
    undo.push_back(synth.snapshot());
    if (undo.size()>64) undo.erase(undo.begin());
    redo.clear();
}
void Editor::commit(Genome next) {
    synth.audition.stop();
    lab.heard=-1;
    if (next==synth.snapshot()) return;
    remember();
    for (size_t i=0;i<count;++i) changed[i] = next.values[i] != undo.back().values[i];
    synth.apply(next,true);
    current=next;
    repaint();
}
void Editor::history(bool forward) {
    synth.audition.stop();
    lab.heard=-1;
    auto& fromList=forward ? redo : undo;
    auto& toList=forward ? undo : redo;
    if (fromList.empty()) return;
    toList.push_back(synth.snapshot());
    current=fromList.back();
    fromList.pop_back();
    synth.apply(current,true);
    changed.reset();
    repaint();
}
static juce::PopupMenu::Options atMouse(juce::Component* c) {
    auto pos=juce::Desktop::getMousePosition();
    return juce::PopupMenu::Options().withTargetComponent(c).withTargetScreenArea({pos.x,pos.y,1,1});
}

void Editor::enableMorph(bool on) {
    if (synth.morphOn->get()==on) return;
    synth.morphOn->beginChangeGesture();
    *synth.morphOn=on;
    synth.morphOn->endChangeGesture();
}

void Editor::drawMorph(juce::Graphics& g) {
    auto m=synth.session().morph;
    auto point=synth.morphPosition();
    const bool lower=m.corners[1] || m.corners[2];
    const bool active=m.enabled && m.corners[0];
    const float x=active ? point.x : 0, y=active && lower ? point.y : 0;
    float weights[]{(1-x)*(1-y),x*(1-y),(1-x)*y,x*y};
    if (!m.corners[1]) { weights[3]+=weights[2]; weights[2]=0; }
    if (!m.corners[2]) { weights[2]+=weights[3]; weights[3]=0; }
    const juce::Colour tint[]{cyan,colours[1],mint,amber};
    box(g,{26,88,690,458},panel,line,12);
    label(g,{47,101,239,36},"Morphing Lab",22,text,juce::Justification::centredLeft,true);
    label(g,{290,103,214,32},"X   "+percent(point.x)+"       Y   "+(lower ? percent(point.y) : "off"),15,quiet);
    button(g,morphToggle,active ? "Morph on" : "Morph off",true,active);
    g.setGradientFill(juce::ColourGradient(juce::Colour(0xff143038),pad.getTopLeft(),
        juce::Colour(0xff151f2c),pad.getBottomRight(),false));
    g.fillRoundedRectangle(pad,8);
    for (int i=1;i<12;++i) {
        float gridX=pad.getX()+pad.getWidth()*i/12;
        float gridY=pad.getY()+pad.getHeight()*i/12;
        g.setColour(quiet.withAlpha(i==6 ? .33f : .11f));
        g.drawLine(gridX,pad.getY(),gridX,pad.getBottom());
        g.drawLine(pad.getX(),gridY,pad.getRight(),gridY);
    }
    const Point target{pad.getX()+point.x*pad.getWidth(),pad.getY()+(lower ? point.y : .5f)*pad.getHeight()};
    if (m.motion>0) {
        juce::Path path;
        for (int i=0;i<=96;++i) {
            auto pos=orbit(m.x,m.y,m.motion,i/96.);
            Point dot{pad.getX()+pos.x*pad.getWidth(),pad.getY()+(lower ? pos.y : .5f)*pad.getHeight()};
            if (i==0) path.startNewSubPath(dot); else path.lineTo(dot);
        }
        g.setColour(amber.withAlpha(.6f));
        g.strokePath(path,juce::PathStrokeType(1.7f));
        auto centre=Point(pad.getX()+m.x*pad.getWidth(),pad.getY()+(lower ? m.y : .5f)*pad.getHeight());
        g.drawLine(centre.x-5,centre.y,centre.x+5,centre.y,1.7f);
        g.drawLine(centre.x,centre.y-5,centre.x,centre.y+5,1.7f);
    }
    box(g,{732,88,362,458},panel,line,12);
    label(g,{758,100,309,35},"Sources",20,text,juce::Justification::centredLeft,true);
    for (int i=0;i<4;++i) {
        const auto* source=i==0 ? &current : m.corners[i-1] ? &*m.corners[i-1] : nullptr;
        auto b=sourceBox(i);
        auto letter=juce::String::charToString('A'+i);
        box(g,b,source ? juce::Colour(0xff17232d) : bg,line);
        label(g,b.withWidth(41),letter,18,tint[i],juce::Justification::centred,true);
        juce::String name="Add source";
        if (source) {
            name=profiles[source->profile];
            for (auto& s:factory()) if (s.genome.values==source->values) { name=s.name; break; }
        }
        label(g,b.withTrimmedLeft(42).withTrimmedRight(80),name,15,source ? text : quiet,juce::Justification::centredLeft,true);
        label(g,b.withTrimmedRight(28),source ? percent(weights[i]) : "+",15,tint[i],juce::Justification::centredRight);
        label(g,b.withTrimmedLeft(282),">",15,quiet);
        if (!source) continue;
        Point anchor{(i%2) ? pad.getRight() : pad.getX(), i<2 ? pad.getY() : pad.getBottom()};
        if (!lower) anchor.y=pad.getCentreY();
        if (i>=2 && (!m.corners[1] || !m.corners[2])) anchor.x=pad.getCentreX();
        g.setColour(tint[i].withAlpha(.16f+.64f*weights[i]));
        g.drawLine({anchor,target},1+weights[i]*2);
        g.setColour(tint[i]);
        g.fillEllipse(anchor.x-6,anchor.y-6,12,12);
        label(g,{anchor.x-15,anchor.y+(i<2 ? -26 : 8),30,19},letter,16,tint[i],juce::Justification::centred,true);
    }
    g.setColour(cyan.withAlpha(.18f)); g.fillEllipse(target.x-20,target.y-20,40,40);
    g.setColour(text); g.drawEllipse(target.x-11,target.y-11,22,22,2);
    g.fillEllipse(target.x-5,target.y-5,10,10);
    label(g,{55,502,622,29},lower ? "XY blend    /    A is the active genome" : "A to B    /    Add C or D to use both axes",15,quiet);
    label(g,{758,366,244,32},"Motion   /   8 beats",16,text,juce::Justification::centredLeft,true);
    label(g,{990,366,77,32},percent(m.motion),16,amber,juce::Justification::centredRight);
    box(g,{758,416,309,4},line,line,2);
    box(g,{758,416,309*m.motion,4},amber,amber,2);
    g.setColour(text); g.fillEllipse(752+309*m.motion,412,12,12);
    button(g,freezeBox,"Freeze",active);
    button(g,morphBack,"Back to DNA");
}

// Every bank under its name, one submenu per group. The items are numbered from 100.
static void addSounds(juce::PopupMenu& menu, const Genome* active) {
    const auto& sounds=factory();
    for (size_t i=0;i<sounds.size();) {
        const juce::String bank(sounds[i].bank), name(sounds[i].group);
        if (i==0 || bank!=sounds[i-1].bank) menu.addSectionHeader(bank);
        juce::PopupMenu group;
        for (;i<sounds.size() && bank==sounds[i].bank && name==sounds[i].group;++i)
            group.addItem(100+int(i),sounds[i].name,true,active && sounds[i].genome.values==active->values);
        menu.addSubMenu(name,group);
    }
}

void Editor::chooseCorner(int index) {
    juce::PopupMenu menu;
    menu.addItem(1,"Copy active genome");
    menu.addItem(2,"Use stored parent B",donor.has_value());
    if (index>0) menu.addItem(3,"Remove source");
    addSounds(menu,nullptr);
    menu.addSeparator();
    juce::PopupMenu saved;
    for (size_t i=0;i<favourites.size();++i)
        saved.addItem(1000+int(i),juce::String(profiles[favourites[i].profile])+" / "+juce::String(favourites[i].seed));
    menu.addSubMenu("Favourites",saved,!favourites.empty());
    menu.showMenuAsync(atMouse(this),[self=juce::Component::SafePointer<Editor>(this),index](int id) {
        if (!self || !id) return;
        std::optional<Genome> g;
        if (id==1) g=self->synth.snapshot();
        if (id==2) g=self->donor;
        if (id>=1000) {
            if (size_t(id-1000)>=self->favourites.size()) return;
            g=self->favourites[size_t(id-1000)];
        } else if (id>=100) g=factory()[size_t(id-100)].genome;
        self->synth.change([&](Session& s) { s.morph.corners[size_t(index)]=g; });
        self->repaint();
    });
}

void Editor::dragMorph(Point p) {
    if (padDrag) {
        synth.morphX->setValueNotifyingHost(unit((p.x-pad.getX())/pad.getWidth()));
        synth.morphY->setValueNotifyingHost(unit((p.y-pad.getY())/pad.getHeight()));
    }
    if (motionDrag) synth.morphMotion->setValueNotifyingHost(unit((p.x-motionBar.getX())/motionBar.getWidth()));
    repaint();
}

void Editor::morphAction(Point p) {
    if (pad.expanded(9).contains(p)) {
        padDrag=true;
        synth.morphX->beginChangeGesture();
        synth.morphY->beginChangeGesture();
        dragMorph(p);
        enableMorph(true);
    } else if (motionBar.expanded(6).contains(p)) {
        motionDrag=true;
        synth.morphMotion->beginChangeGesture();
        dragMorph(p);
        enableMorph(true);
    } else if (morphToggle.contains(p)) enableMorph(!synth.morphOn->get());
    else if (freezeBox.contains(p) && synth.morphOn->get()) {
        auto result=synth.blended();
        enableMorph(false);
        commit(result);
        morphOpen=false;
        announce("Blend captured as the active genome");
    } else if (morphBack.contains(p)) { morphOpen=false; hint.clear(); }
    else if (sourceBox(0).contains(p)) soundMenu();
    else for (int i=1;i<4;++i) if (sourceBox(i).contains(p)) chooseCorner(i-1);
    repaint();
}
void Editor::crossMenu() {
    juce::PopupMenu popup;
    popup.addItem(1,"Uniform"); popup.addItem(2,"Single point");
    popup.addItem(3,"Multi-point"); popup.addItem(4,"Blend at "+percent(amount));
    popup.showMenuAsync(atMouse(this),[self=juce::Component::SafePointer<Editor>(this)](int id) {
        if (!self || !id || !self->donor) return;
        auto src=self->synth.snapshot();
        self->commit(cross(src,*self->donor,nextSeed(src.seed),static_cast<Cross>(id-1),
            id==4 ? self->amount : .5f,self->localScope ? int(familyOf(self->selected)) : -1));
    });
}
juce::String Editor::soundName() const {
    for (const auto& sound : factory()) if (sound.genome.values==current.values) return sound.name;
    return profiles[current.profile];
}
void Editor::soundMenu() {
    juce::PopupMenu popup,profile,saved;
    addSounds(popup,&current);
    popup.addSectionHeader("Breed");
    for (int i=0;i<int(profiles.size());++i) profile.addItem(i+1,profiles[i],true,i==current.profile);
    popup.addSubMenu("New from profile",profile);
    popup.addSectionHeader("Project");
    for (size_t i=0;i<favourites.size();++i)
        saved.addItem(1000+int(i),juce::String(profiles[favourites[i].profile])+"   /   "+juce::String(favourites[i].seed),true,favourites[i]==current);
    popup.addSubMenu("Favourites",saved,!favourites.empty());
    popup.addItem(50,isFavourite(favourites,current) ? "Remove from favourites" : "Add to favourites");
    popup.showMenuAsync(atMouse(this),[self=juce::Component::SafePointer<Editor>(this)](int id) {
        if (!self || !id) return;
        if (id==50) self->favourite(self->synth.snapshot());
        else if (id>=1000) { if (size_t(id-1000)<self->favourites.size()) self->commit(self->favourites[size_t(id-1000)]); }
        else if (id>=100) self->commit(factory()[size_t(id-100)].genome);
        else self->commit(generate(id-1,self->synth.snapshot().seed));
    });
}
void Editor::step(int by) {
    const auto& sounds=factory();
    const int n=int(sounds.size());
    int now=by>0 ? -1 : 0;
    for (int i=0;i<n;++i) if (sounds[size_t(i)].genome.values==current.values) now=i;
    commit(sounds[size_t((now+by+n)%n)].genome);
}
void Editor::favourite(const Genome& genome) {
    bool full=false;
    synth.change([&](Session& s) {
        if (std::erase(s.favourites,genome)) return;
        full=s.favourites.size()>=kFavourites;
        if (!full) s.favourites.push_back(genome);
    });
    favourites=synth.session().favourites;
    announce(full ? "32 favourites at most. Remove one first." : isFavourite(favourites,genome) ? "Saved with the project" : "Removed from the favourites");
    repaint();
}
void Editor::store(const Genome& genome) {
    donor=genome;
    synth.change([&](Session& s) { s.donor=genome; });
}
void Editor::chooseFile(bool save) {
    using Browser=juce::FileBrowserComponent;
    chooser=std::make_unique<juce::FileChooser>(save ? "Save genome" : "Load genome",juce::File{},"*.helix");
    auto self=juce::Component::SafePointer<Editor>(this);
    chooser->launchAsync(Browser::canSelectFiles | (save ? Browser::saveMode|Browser::warnAboutOverwriting : Browser::openMode),
        [self,save](const juce::FileChooser& dialog) {
            if (!self) return;
            auto file=dialog.getResult();
            if (file==juce::File{}) return;
            if (save) {
                if (!file.hasFileExtension("helix")) {
                    file=file.withFileExtension("helix");
                    if (file.exists()) { self->announce("Choose the existing .helix file to overwrite it"); return; }
                }
                auto str=encode(self->synth.blended());
                self->announce(file.replaceWithData(str.toRawUTF8(),str.getNumBytesAsUTF8()) ? "Saved "+file.getFileName() : "Save failed");
            } else {
                juce::MemoryBlock data;
                if (file.getSize()<=65536 && file.loadFileAsData(data)) {
                    if (auto g=decode(data.getData(),int(data.getSize()))) {
                        self->enableMorph(false);
                        self->commit(*g); self->announce("Loaded "+file.getFileName()); return;
                    }
                }
                self->announce("Could not load this genome");
            }
        });
}

Editor::Point Editor::local(Point p) const { return {p.x*width/getWidth(),p.y*height/getHeight()}; }
int Editor::keyAt(Point p) const {
    if (!keyboard.contains(p)) return -1;
    float x=(p.x-keyboard.getX())/keyWidth;
    int i=std::clamp(int(x),0,14);
    int nearKey=juce::roundToInt(x);
    if (p.y<625 && nearKey>0 && nearKey<15 && white[nearKey]-white[nearKey-1]==2 && std::abs(x-nearKey)<.295f)
        return white[nearKey]-1;
    return white[i];
}
void Editor::play(int key) {
    mouseKey=key<0 ? 0u : (1u<<key);
    synth.keyboard.store(mouseKey|computerKeys);
    repaint();
}
size_t Editor::dialAt(Point p) const {
    for (size_t i=0;i<total;++i) if (dials[i].contains(p)) return i;
    return total;
}
void Editor::select(size_t i) {
    selected=i;
    page=int(familyOf(i))+1;
    if (page==1) oscillator=int(i)/5;
}
void Editor::setAmount(float x) {
    auto b=lab.open ? labAmount : amountBar;
    amount=unit((x-b.getX())/b.getWidth());
    repaint();
}
void Editor::mouseDown(const juce::MouseEvent& e) {
    grabKeyboardFocus();
    gestureEnd();
    auto p=local(e.position);
    current=synth.snapshot();
    if (soundBox.contains(p)) { soundMenu(); return; }
    if (previousBox.contains(p) || nextBox.contains(p)) { step(nextBox.contains(p) ? 1 : -1); return; }
    if (syncBox.contains(p)) {
        synth.sync->beginChangeGesture();
        *synth.sync=!synth.sync->get();
        synth.sync->endChangeGesture();
        repaint(); return;
    }
    if (seedButton.contains(p)) { commit(generate(current.profile,nextSeed(current.seed))); return; }
    if (openBox.contains(p) || saveBox.contains(p)) { chooseFile(saveBox.contains(p)); return; }
    if (undoBox.contains(p) || redoBox.contains(p)) { history(redoBox.contains(p)); return; }
    if (keyboard.contains(p)) { playing=true; play(keyAt(p)); return; }
    if (morphOpen) { morphAction(p); return; }
    if (lab.open) { labAction(p); return; }
    if (morphBox.contains(p)) {
        morphOpen=true;
        if (!synth.session().morph.corners[0]) {
            auto b=donor.value_or(generate(current.profile==11 ? 2 : 11,nextSeed(current.seed)));
            synth.change([&](Session& s) { s.morph.corners[0]=b; });
        }
        hint.clear(); repaint(); return;
    }
    if (sampleBox.contains(p)) { sampleMenu(); return; }
    if (labBox.contains(p)) {
        lab.open=true;
        if (!lab.generation()) generateChildren();
        repaint(); return;
    }
    if (scopeBox.contains(p)) { localScope=!localScope; repaint(); return; }
    if (amountBar.contains(p)) { sliding=true; setAmount(p.x); return; }
    if (mutateBox.contains(p)) {
        commit(mutate(current,nextSeed(current.seed),amount,localScope ? int(familyOf(selected)) : -1));
        return;
    }
    if (donorBox.contains(p)) { store(current); announce("Stored parent B"); repaint(); return; }
    if (crossBox.contains(p)) { if (donor) crossMenu(); return; }
    if (Rect(26,350,1068,44).contains(p)) {
        page=std::min(macroPage,int((p.x-26)/tabWidth));
        if (page>0 && page<macroPage) selected=families[page-1].begin + (page==1 ? 5*oscillator : 0);
        repaint(); return;
    }
    if (page==1) for (int i=0;i<4;++i)
        if (Rect(52.f+76*(i%2),420.f+52*(i/2),67,42).contains(p)) { select(5*i); repaint(); return; }
    size_t i=dialAt(p);
    if (dnaArea.contains(p)) {
        if (e.mods.isAltDown()) { rotating=true; initialAngle=angle; return; }
        i=std::clamp(juce::roundToInt((p.x-51)/dx),0,int(count)-1);
        select(i);
        repaint();
    }
    if (lockBox.contains(p) || (i<count && e.mods.isPopupMenu())) {
        if (i<count) selected=i;
        auto next=current;
        bool enable=!next.locks[selected];
        if (e.mods.isShiftDown()) {
            auto f=families[familyOf(selected)];
            for (auto k=f.begin;k<f.end;++k) next.locks[k]=enable;
        } else next.locks.flip(selected);
        commit(next);
        return;
    }
    if (i>=total) return;
    if (i<count) selected=i;
    if (e.getNumberOfClicks()>1) {
        auto next=current; next.values[i]=params[i].initial; commit(next); return;
    }
    edit=i;
    from=current.values[i];
    synth.parameter(i).beginChangeGesture();
}

void Editor::mouseDrag(const juce::MouseEvent& e) {
    auto p=local(e.position);
    if (padDrag || motionDrag) { dragMorph(p); return; }
    if (playing) play(keyAt(p));
    if (sliding) setAmount(p.x);
    if (rotating) angle=initialAngle+e.getDistanceFromDragStartX()*.015f;
    if (edit>=total) return;
    float v=unit(from-e.getDistanceFromDragStartY()*(e.mods.isShiftDown() ? .0008f : .006f)*height/getHeight());
    if (v!=current.values[edit]) {
        if (current.values[edit]==from) remember();
        synth.parameter(edit).setValueNotifyingHost(v);
        current.values[edit]=v;
        if (edit<count) changed.set(edit);
        repaint();
    }
}
void Editor::gestureEnd() {
    if (padDrag) { synth.morphX->endChangeGesture(); synth.morphY->endChangeGesture(); }
    if (motionDrag) synth.morphMotion->endChangeGesture();
    padDrag=motionDrag=false;
    if (edit<total) synth.parameter(edit).endChangeGesture();
    edit=total;
    wheelTicks=0;
    if (sliding) synth.change([this](Session& state) { state.amount=amount; });
    rotating=sliding=playing=false;
    if (mouseKey) play(-1);
}
void Editor::mouseUp(const juce::MouseEvent&) { gestureEnd(); }
void Editor::mouseWheelMove(const juce::MouseEvent& e,const juce::MouseWheelDetails& wheel) {
    const auto p=local(e.position);
    if (lab.open || morphOpen || wheel.deltaY==0) return;
    if (dnaArea.contains(p)) {
        radius=std::clamp(radius+wheel.deltaY*.23f,.4f,1.08f); repaint(); return;
    }
    const size_t i=dialAt(p);
    if (i>=total || (edit<total && !wheelTicks)) return;
    if (edit!=i) {
        gestureEnd();
        remember();
        edit=i;
        if (i<count) { selected=i; changed.set(i); }
        synth.parameter(i).beginChangeGesture();
    }
    wheelTicks=15;  // one gesture until the wheel rests for half a second
    const bool stepped=i<cutoff && i%5==pitch;
    const float by=stepped ? (wheel.deltaY>0 ? 1.f : -1.f)/48 : wheel.deltaY*(e.mods.isShiftDown() ? .02f : .12f);
    current.values[i]=unit(synth.parameter(i).get()+by);
    synth.parameter(i).setValueNotifyingHost(current.values[i]);
    repaint();
}
juce::String Editor::hintAt(Point p) const {
    if (morphOpen) {
        if (motionBar.contains(p)) return "Orbit depth. One cycle takes eight beats at the host tempo, or 120 BPM without a host.";
        if (pad.contains(p)) return "Drag to move the mix. The amber cross marks the centre of automatic motion.";
        if (sourceBox(0).contains(p)) return "Change source A using the main sound menu.";
        for (int i=1;i<4;++i) if (sourceBox(i).contains(p)) return "Choose a sound, a favourite or a copy of the active genome.";
        if (saveBox.contains(p)) return "Save the current mix as a standalone genome. The four sources stay editable.";
        if (morphBack.contains(p)) return "Return to the editor. The blend stays active until switched off or frozen.";
        if (freezeBox.contains(p)) return "Make the current mix the active sound and turn morphing off. Undo restores A.";
        return {};
    }
    if (soundBox.contains(p)) return "Finished sounds, the 15 breeding profiles and the favourites of this project";
    if (previousBox.contains(p) || nextBox.contains(p)) return "Previous or next finished sound";
    if (seedButton.contains(p) || seedBox.contains(p)) return "Breeds another sound of the same profile. The same seed always gives the same sound.";
    if (syncBox.contains(p)) return "Locks LFO rate and echo time to note values of the host tempo";
    if (lab.open) return sampleLab.contains(p) ? "Searches for genomes that sound like a recording. Locked genes stay. You can also drop a file here." : juce::String();
    if (openBox.contains(p) || saveBox.contains(p)) return "Loads or saves this sound as a .helix file";
    if (scopeBox.contains(p)) return "Mutates and crosses all genes, or only the family of the selected gene";
    if (amountBar.contains(p)) return "How far a mutation may move the genes";
    if (mutateBox.contains(p)) return "Changes the sound at random. Locked genes stay. Undo brings it back.";
    if (donorBox.contains(p)) return "Remembers the current sound as second parent";
    if (crossBox.contains(p)) return donor ? "Mixes the genes of the current sound with parent B" : "Store a second parent first";
    if (sampleBox.contains(p)) return "Finds eight sounds that come close to a recording. You can also drop a WAV or AIFF file here.";
    if (labBox.contains(p)) return "Renders eight different children of this sound to compare";
    if (morphBox.contains(p)) return "Blend two to four sounds and automate the XY pad";
    if (lockBox.contains(p)) return "A locked gene survives mutation and crossing. Shift locks its whole family.";
    size_t i=dialAt(p);
    if (dnaArea.contains(p)) i=static_cast<size_t>(std::clamp(juce::roundToInt((p.x-51)/dx),0,int(count)-1));
    if (i>=total) return {};
    return juce::String(i<count ? families[familyOf(i)].name : "Macro")+" / "+params[i].name+":   "+help(i);
}
void Editor::mouseMove(const juce::MouseEvent& e) {
    auto next=hintAt(local(e.position));
    if (next==hint) return;
    hint=next;
    repaint(0,getHeight()*9/10,getWidth(),getHeight()/10);
}
void Editor::mouseExit(const juce::MouseEvent&) { if (hint.isNotEmpty()) { hint.clear(); repaint(); } }
bool Editor::keyPressed(const juce::KeyPress& k) {
    if (morphOpen && k==juce::KeyPress::escapeKey) { morphAction(morphBack.getCentre()); return true; }
    if (lab.open && k==juce::KeyPress::escapeKey) { labAction(backBox.getCentre()); return true; }
    if (k.getModifiers().isCommandDown() && k.getKeyCode()=='Z') { history(k.getModifiers().isShiftDown()); return true; }
    if (!k.getModifiers().isCommandDown() && k.getKeyCode()>0 && k.getKeyCode()<128
        && std::strchr(keys,std::tolower(k.getKeyCode()))) { keyStateChanged(true); return true; }
    return false;
}
bool Editor::keyStateChanged(bool) {
    uint32_t mask=0;
    for (int i=0;keys[i];++i) if (juce::KeyPress::isKeyCurrentlyDown(std::toupper(keys[i]))) mask |= 1u<<i;
    if (mask==computerKeys) return false;
    computerKeys=mask;
    synth.keyboard.store(mouseKey|mask);
    repaint();
    return true;
}
void Editor::focusLost(FocusChangeType) {
    computerKeys=0;
    gestureEnd();
    play(-1);
}
} // namespace helix



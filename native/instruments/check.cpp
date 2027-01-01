// Runs one instrument without a host: presets, state, tempo, timing. Exit code 1 on the first broken promise.
#include "check.h"

int main(int argc, char** argv) {
    std::setvbuf(stdout, nullptr, _IONBF, 0);  // a crash must not swallow the lines before it
    const juce::ScopedJuceInitialiser_GUI gui;
    auto synth = make();
    const bool drums = synth->groups == 16;
    const bool struck_ = synth->find("pad1Freq") != nullptr;  // drums without recordings
    const auto music = drums ? chord({60}, 3.5) : struck_ ? chord({36, 38, 42, 45}, 3) : chord({45, 52, 57}, 3);
    std::printf("%s, %d parameters\n", synth->title.toRawUTF8(), int(synth->controls.size()));

    if (argc > 4) {  // <number of a preset> <sound.wav> <seconds> <key:start:length>...
        synth->apply(synth->presets().at(size_t(std::atoi(argv[1]))));
        Host host;
        for (; argc > 4 && juce::String(argv[argc - 1]).contains("="); --argc) {  // <dial=value> at the end
            const juce::String text(argv[argc - 1]);
            setTo(*synth, text.upToFirstOccurrenceOf("=", false, false), text.fromFirstOccurrenceOf("=", false, false).getFloatValue());
        }
        return save(render(*synth, played(argc - 4, argv + 4), std::atof(argv[3]), 128, &host), argv[2]);
    }
    if (argc == 3 || argc == 4) {  // <number of a preset> <picture.png> [page]
        synth->apply(synth->presets().at(size_t(std::atoi(argv[1]))));
        render(*synth, {{0, juce::MidiMessage::noteOn(1, drums ? 60 : 45, 0.8f)}}, 1.3);
        const std::unique_ptr<juce::AudioProcessorEditor> window(synth->createEditor());
        if (argc == 4) dynamic_cast<Editor&>(*window).turn(std::atoi(argv[3]));
        const auto image = window->createComponentSnapshot(window->getLocalBounds(), true, 1.f);
        juce::MemoryOutputStream png;
        return juce::PNGImageFormat().writeImageToStream(image, png) && juce::File::getCurrentWorkingDirectory().getChildFile(argv[2]).replaceWithData(png.getData(), png.getDataSize()) ? 0 : 1;
    }

    checkParameters(*synth);

    for (const auto& preset : synth->presets()) {
        for (const auto& [id, value] : preset.values) {
            const auto* p = synth->find(id);
            check(p && value >= p->range.start && value <= p->range.end, juce::String(preset.name) + ": " + id + " = " + juce::String(value));
        }
        if (failures) break;
        synth->apply(preset);
        const auto sound = render(*synth, music, 4);
        float jump = 0;
        for (int i = 1; i < sound.getNumSamples(); ++i) jump = std::max(jump, std::abs(sound.getSample(0, i) - sound.getSample(0, i - 1)));
        double both = 0, mid = 0;
        for (int i = 0; i < sound.getNumSamples(); ++i) {
            const double l = sound.getSample(0, i), r = sound.getSample(1, i);
            both += (l * l + r * r) / 2, mid += (l + r) * (l + r) / 4;
        }
        const double mono = 10 * std::log10((mid + 1.e-12) / (both + 1.e-12));
        std::printf("  %-34s peak %6.1f dB   loudest 0.4 s %6.1f dB   step %.3f   mono %5.1f dB\n", preset.name, db(sound.getMagnitude(0, sound.getNumSamples())), db(loudest(sound)), jump, mono);
        check(mono > -4.5, juce::String(preset.name) + " survives in mono");
        check(sane(sound), juce::String(preset.name) + " stays finite and within full scale");
        if (!juce::String(preset.name).contains("MIDI only")) check(db(sound.getMagnitude(0, sound.getNumSamples())) > -20 && db(loudest(sound)) > -40, juce::String(preset.name) + " is audible");
    }

    checkEditor(*synth);

    // Modulation: names of the targets are unique, nothing happens without a connection, extremes stay harmless.
    {
        std::vector<Control*> movable;
        juce::StringArray codes;
        for (auto& c : synth->controls) {
            check(codes.addIfNotAlreadyThere(juce::String(c.code)), "unique target " + c.parameter->paramID);
            if (c.movable()) movable.push_back(&c);
        }
        check(movable.size() > 8, "dials to move");
        const Preset still{"Check/Still", {}};
        synth->apply(still);
        const auto plain = render(*synth, music, 1.5);
        synth->apply({"Check/Unused", drawn({{"curve1Length", 1}, {"curve2Mode", 2}, {"mod1Source", 1}, {"mod1Amount", 1}}, 1, {0, 1})});
        check(difference(plain, render(*synth, music, 1.5)) == 0, "no connection, no change");

        const juce::String target = drums ? "pad1Pitch" : "level";
        const auto moved = [&](int length, int mode, float smooth) {
            synth->apply({"Check/Moved", drawn(routed({{"curve1Length", length}, {"curve1Mode", mode}, {"curve1Smooth", smooth}}, {{Motion::curve1, target.toRawUTF8(), -0.8}}), 1, {0, 1})});
        };
        moved(3, 0, 0);
        const auto pulsed = render(*synth, music, 1.5, 480);
        check(difference(plain, pulsed) > 0.01f, "a curve moves the sound");
        check(std::abs(synth->find(target)->get() - synth->find(target)->initial) < 1.e-5f, "the dial itself stays");
        for (int block : {37, 1024}) check(difference(pulsed, render(*synth, music, 1.5, block)) < 1.e-6f, "curves in blocks of " + juce::String(block));
        moved(3, 0, 1);
        for (int block : {64, 1024}) {
            Host a, b;
            a.seconds = b.seconds = 1.37;
            const float apart = difference(render(*synth, music, 1, 480, &a), render(*synth, music, 1, block, &b));
            check(apart < (struck_ ? 0.05f : 0.02f), "curves on the song in blocks of " + juce::String(block) + ": " + juce::String(apart));
        }
        moved(5, 2, 1);
        render(*synth, music, 3.5);
        check(synth->motion.curve[0].shown.load() == 1, "once ends at the end");

        juce::Random dice(7);
        for (int round = 0; round < 24; ++round) {
            synth->apply(still);
            for (int n = 0; n < Motion::slots; ++n) {
                auto& c = *movable[size_t(dice.nextInt(int(movable.size())))];
                setTo(*synth, "mod" + juce::String(n + 1) + "Source", float(1 + dice.nextInt(Motion::count - 1)));
                setTo(*synth, "mod" + juce::String(n + 1) + "Target", float(c.code));
                setTo(*synth, "mod" + juce::String(n + 1) + "Amount", dice.nextBool() ? 1.f : -1.f);
            }
            setTo(*synth, "curve1Length", 1);
            setTo(*synth, "curve1Smooth", 0);
            auto events = music;
            events.push_back({4800, juce::MidiMessage::controllerEvent(1, 1, 127)});
            events.push_back({9600, juce::MidiMessage::channelPressureChange(1, 127)});
            check(sane(render(*synth, events, 0.6)), "extreme modulation, round " + juce::String(round));
        }
        synth->apply(still);
        check(difference(plain, render(*synth, music, 1.5)) < 1.e-6f, "back to the plain sound");
    }

    // By hand: drag a source onto a dial, change its reach, take everything back.
    {
        synth->apply(synth->presets().front());
        const std::unique_ptr<juce::AudioProcessorEditor> window(synth->createEditor());
        auto& editor = dynamic_cast<Editor&>(*window);
        Field* dial = nullptr;
        for (auto* c : window->getChildComponent(0)->getChildren()) if (auto* f = dynamic_cast<Field*>(c); f && f->isVisible() && f->movable() && !dial) dial = f;
        check(dial != nullptr, "a dial to drop on");
        if (dial) {
            const auto at = dial->localPointToGlobal(dial->getLocalBounds().getCentre());
            editor.drag(Motion::curve2, at, false);
            check(window->createComponentSnapshot(window->getLocalBounds()).isValid(), "draws while dragging");
            editor.drag(Motion::curve2, at, true);
            check(editor.connections(Motion::curve2) == 1 && int(synth->find("mod1Target")->get()) == dial->target->code, "dropped on the dial");
            editor.connect(Motion::curve2, *dial);
            check(editor.connections(Motion::curve2) == 1, "connected only once");
            for (int s = Motion::curve1; s < Motion::count; ++s) editor.connect(s, *dial);
            check(editor.slot(6, Editor::source).get() > 0 && editor.slot(7, Editor::source).get() == 0, "seven sources on one dial");
            editor.disconnect(0);
            check(editor.connections(Motion::curve2) == 0, "taken off");
            editor.drag(Motion::wheel, {-5000, -5000}, true);
            check(editor.connections(Motion::wheel) == 1, "dropped beside the window");
        }
        synth->apply(synth->presets().front());
    }

    if (synth->find("reel")) {  // every reel is a loop without a seam and sounds on the played note
        for (int kind = 1; kind <= 10; ++kind) {
            synth->apply({"Check/Reel", {{"reel", kind}, {"cutoff", 9000}, {"depth", 0}, {"spray", 0}, {"bend", 0}, {"textureHits", 0}, {"transposeHits", 0}, {"space", 0}, {"cycle", 6}}});
            const auto reel = synth->builtin(0);
            float steepest = 0, seam = 0;
            for (int c = 0; c < 2; ++c) {
                const float* p = reel->data.getReadPointer(c);
                for (int i = 1; i < reel->size(); ++i) steepest = std::max(steepest, std::abs(p[i] - p[i - 1]));
                seam = std::max(seam, std::abs(p[0] - p[reel->size() - 1]));
            }
            check(seam <= steepest, "no seam in " + reel->name + ": " + juce::String(seam) + " of " + juce::String(steepest));
            const auto sound = render(*synth, {{0, juce::MidiMessage::noteOn(1, 45, 0.8f)}}, 6);
            float on = 0, off = 0;
            for (int h : {1, 2, 4, 8}) for (double c = -20; c <= 20; c += 5) on += tone(sound, 48000, 192000, 110 * h * std::exp2(c / 1200)), off += tone(sound, 48000, 192000, 110 * h * std::exp2((c + 150) / 1200));
            check(on > 1.5f * off, reel->name + " sounds on the note: " + juce::String(on) + " beside " + juce::String(off));
            check(db(loudest(sound)) > -30, reel->name + " is loud enough: " + juce::String(db(loudest(sound))));
        }
    }
    if (synth->find("harmony")) {
        const auto play = [&](int harmony) {
            synth->apply({"Check/Harmony", {{"harmony", harmony}, {"harmonyMix", 1}, {"depth", 0}, {"cutoff", 6000}, {"spread", 0}, {"textureHits", 0}, {"bend", 0}, {"transposeHits", 0}, {"space", 0}}});
            const auto sound = render(*synth, chord({57}, 3), 3);
            return tone(sound, 48000, 65536, 220 * std::exp2(7 / 12.)) / tone(sound, 48000, 65536, 220);
        };
        const float alone = play(0), fifth = play(2);
        check(fifth > 0.3f && fifth > 5 * alone, "grains on the fifth: " + juce::String(alone) + " " + juce::String(fifth));
    }
    if (synth->find("freeze")) {
        const auto play = [&](bool freeze) {
            synth->apply({"Check/Freeze", {{"hall", 0.6f}, {"space", 0}, {"activity", 0}, {"attack", 0.01f}, {"release", 0.1f}}});
            render(*synth, chord({45, 57}, 1.5), 1.5);
            setTo(*synth, "freeze", freeze ? 1.f : 0.f);
            const auto rest = render(*synth, {{0, juce::MidiMessage::noteOff(1, 45)}, {0, juce::MidiMessage::noteOff(1, 57)}}, 12, 128, nullptr, false);
            return loud(rest, int(10 * rate), int(rate));
        };
        const float held = play(true), gone = play(false);
        check(held > 0.004f && held > 30 * gone, "the frozen hall stays: " + juce::String(db(held)) + " against " + juce::String(db(gone)));
        synth->apply({"Check/Thaw", {}});
    }
    {  // a state that holds nothing but a name calls the sound of that name
        const auto wanted = synth->presets().back();
        const auto name = juce::String(wanted.name).fromLastOccurrenceOf("/", false, false);
        synth->apply(wanted);
        std::vector<float> dials;
        for (auto& c : synth->controls) dials.push_back(c.parameter->get());
        juce::MemoryOutputStream state;
        state.writeString("Tapemouth/1/" + synth->title), state.writeInt(0), state.writeInt(-1), state.writeString(name), state.writeString({});
        auto other = make();
        other->setStateInformation(state.getData(), int(state.getDataSize()));
        bool same = other->presetName() == name && other->words() == synth->words();
        for (size_t i = 0; i < dials.size(); ++i) same &= std::abs(other->controls[i].parameter->get() - dials[i]) <= 1.e-4f * std::max(1.f, std::abs(dials[i]));
        check(same, "a name alone brings back " + name);
    }
    if (synth->find("oscASync")) {  // analog
        const Values plain{{"oscBSaw", 0}, {"mixB", 0}, {"mixA", 0.3}, {"cutoff", 18000}, {"resonance", 0}, {"filterEnv", 0}, {"filterKeys", 0}, {"filterTouch", 0}, {"vintage", 0}, {"ampSustain", 1}, {"ampAttack", 0.001}, {"circuit", 1}};
        const auto with = [&](Values more) { auto all = plain; for (auto& [id, v] : more) { for (auto& known : all) if (known.first == id) known.second = v, id = {}; if (id.isNotEmpty()) all.emplace_back(id, v); } synth->apply({"Check/Analog", all}); };
        const auto hold = [&](int key, double seconds = 1.5, float velocity = 1.f) { return render(*synth, {{0, juce::MidiMessage::noteOn(1, key, velocity)}}, seconds); };
        const auto hertz = [](double key) { return 440 * std::exp2((key - 69) / 12); };
        const auto peakNear = [&](const juce::AudioBuffer<float>& b, double hz) {  // cents between the strongest place and hz
            double best = 0, at = 0;
            for (double c = -60; c <= 60; c += 0.5) if (const double x = tone(b, 7200, 57600, hz * std::exp2(c / 1200)); x > best) best = x, at = c;
            return at;
        };
        for (int key : {24, 48, 69, 96}) for (const char* wave : {"A", "B"}) {
            if (*wave == 'A') with({}); else with({{"mixA", 0}, {"mixB", 0.3}, {"oscBSaw", 1}, {"oscBFine", 0}});
            const double off = peakNear(hold(key), hertz(key));
            check(std::abs(off) <= 1, juce::String("oscillator ") + wave + " in tune on " + juce::String(key) + ": " + juce::String(off) + " cents");
        }
        for (int key : {84, 100}) for (const char* wave : {"oscASaw", "oscAPulse"}) {  // what lies between the overtones folded back
            with({{"oscASaw", 0}, {wave, 1}});
            const auto sound = hold(key);
            const double f = hertz(key);
            float worst = 0;
            for (double hz = 300; hz < 15000; hz += 41) if (std::abs(hz / f - std::round(hz / f)) * f > 30) worst = std::max(worst, tone(sound, 7200, 57600, hz));
            const float away = db(worst) - db(tone(sound, 7200, 57600, f));
            std::printf("  aliasing of %s on %d: %.0f dB\n", wave, key, double(away));
            check(away < -72, juce::String(wave) + " without aliasing on " + juce::String(key));
        }
        for (int early : {0, 1}) {  // four poles, and a loop that sings in tune
            const auto at = [&](double cutoff) { with({{"cutoff", cutoff}, {"circuit", early}, {"mixA", 0.2}, {"oscASaw", 0}, {"oscAPulse", 1}}); return db(tone(hold(69), 7200, 57600, 440)); };
            const float slope = at(55) - at(110);
            std::printf("  circuit %d: %.1f dB per octave", early, double(slope));
            check(std::abs(slope + 23.5f) < 2, "four poles: " + juce::String(slope));
            for (int key : {48, 72}) {
                with({{"mixA", 0}, {"mixB", 0}, {"mixNoise", 0.01}, {"cutoff", 261.63}, {"resonance", 1}, {"filterKeys", 2}, {"circuit", early}});
                const auto sound = hold(key, 2);
                std::printf("   sings on %d %+.1f ct %.1f dB", key, peakNear(sound, hertz(key)), double(db(loud(sound, 48000, 24000))));
                check(std::abs(peakNear(sound, hertz(key))) < 25 && db(loud(sound, 48000, 24000)) > -45, "the filter sings on key " + juce::String(key));
            }
            std::printf("\n");
        }
        with({{"oscASync", 1}, {"oscAPitch", 7}});
        const auto tied = hold(57);
        check(tone(tied, 7200, 57600, 220) > 20 * tone(tied, 7200, 57600, 330 * 1.0008), "sync keeps the pitch of B");
        with({{"oscASaw", 0}, {"oscAPulse", 1}, {"oscBTriangle", 1}, {"oscBPitch", 7}, {"oscBFine", 0}, {"pmOscB", 0.5}, {"pmPitchA", 1}});
        const auto bell = hold(57);
        with({{"oscASaw", 0}, {"oscAPulse", 1}});
        check(tone(bell, 7200, 57600, 220) < 0.5f * tone(hold(57), 7200, 57600, 220), "Poly-Mod spreads the tone");
        with({{"oscASaw", 0}, {"oscAPulse", 1}, {"oscAWidth", 0.5}});
        const auto square = hold(45);
        check(db(tone(square, 7200, 57600, 220)) < db(tone(square, 7200, 57600, 110)) - 40, "a square has no even overtones");

        with({{"ampAttack", 0.5}});
        const auto slow = hold(69);
        check(std::abs(loud(slow, 24000 - 480, 960) / loud(slow, 60000, 960) - 1) < 0.06f, "the attack takes its time");
        with({{"ampRelease", 1}});
        const auto let = [&] { const auto b = render(*synth, {{0, juce::MidiMessage::noteOn(1, 69, 1.f)}, {24000, juce::MidiMessage::noteOff(1, 69)}}, 1.6); return db(loud(b, 72000 - 960, 1920)) - db(loud(b, 20000, 1920)); };
        const float fallen = let();
        check(std::abs(fallen + 40) < 2, "40 dB after the release time: " + juce::String(fallen));
        setTo(*synth, "releaseOn", 0);
        check(let() < -80, "without release");

        with({{"ampRelease", 2}});
        render(*synth, {{0, juce::MidiMessage::noteOn(1, 60, 1.f)}, {4800, juce::MidiMessage::noteOff(1, 60)}, {9600, juce::MidiMessage::noteOn(1, 60, 1.f)}}, 0.5);
        check(synth->sounding.load() == 1, "a key struck again keeps its voice");
        for (int mode : {0, 1, 2}) {
            with({{"voiceMode", mode}, {"voices", 5}, {"oscASync", 1}, {"pmPitchA", 1}, {"pmOscB", 0.3}});
            std::vector<Event> odd;  // between two steps of control()
            for (int i = 0; i < 40; ++i) odd.push_back({i * 997 + 1, juce::MidiMessage::noteOn(1, 40 + i % 7, 0.9f)}), odd.push_back({i * 997 + 503, juce::MidiMessage::noteOff(1, 40 + i % 7)});
            check(sane(render(*synth, odd, 1)), "notes at any sample");
            with({{"voiceMode", mode}, {"voices", 5}});
            std::vector<Event> many;
            for (int i = 0; i < 12; ++i) many.push_back({i * 2400, juce::MidiMessage::noteOn(1, 48 + 2 * i, 0.9f)});
            check(sane(render(*synth, many, 1)) && synth->sounding.load() == 5, "five voices, however many keys: " + juce::String(synth->sounding.load()));
            for (int i = 0; i < 12; ++i) many.push_back({30000 + i * 200, juce::MidiMessage::noteOff(1, 48 + 2 * i)});
            render(*synth, many, 3);
            check(synth->sounding.load() == 0, "all voices end in mode " + juce::String(mode));
        }
        with({{"voiceMode", 2}, {"voices", 1}, {"glide", 0.2}});
        const auto slide = render(*synth, {{0, juce::MidiMessage::noteOn(1, 57, 1.f)}, {24000, juce::MidiMessage::noteOn(1, 69, 1.f)}, {24100, juce::MidiMessage::noteOff(1, 57)}}, 2);
        check(tone(slide, 48000, 48000, 440) > 0.02f && tone(slide, 48000, 48000, 220) < 0.004f, "glide arrives at the new key");

        for (const auto& preset : synth->presets()) if (juce::String(preset.name).contains("Analog Ensemble")) synth->apply(preset);
        setTo(*synth, "voices", 16);
        std::vector<Event> full;
        for (int i = 0; i < 16; ++i) full.push_back({0, juce::MidiMessage::noteOn(1, 36 + 3 * i, 0.9f)});
        render(*synth, full, 0.5);
        const auto start = juce::Time::getMillisecondCounterHiRes();
        render(*synth, full, 4);
        const double load = (juce::Time::getMillisecondCounterHiRes() - start) / 40;
        std::printf("  16 voices: %.0f %% of one core\n", load);
        check(load < 60, "fast enough");
        for (double hz : {44100., 96000., 192000.}) {
            synth->setRateAndBufferSizeDetails(hz, 256), synth->prepareToPlay(hz, 256);
            juce::AudioBuffer<float> part(2, 256);
            bool fine = true;
            float most = 0;
            for (int i = 0; i < 200; ++i) {
                juce::MidiBuffer midi;
                if (!i) midi.addEvent(juce::MidiMessage::noteOn(1, 57, 0.9f), 0);
                part.clear(), synth->processBlock(part, midi), fine &= sane(part), most = std::max(most, part.getMagnitude(0, 256));
            }
            check(fine && most > 0.03f, "plays at " + juce::String(hz));
        }
        synth->apply(synth->presets().front());
    }
    if (synth->find("op1Coarse")) {  // FM
        const auto hold = [&](int key, double seconds = 1, float velocity = 0.8f) { return render(*synth, {{0, juce::MidiMessage::noteOn(1, key, velocity)}}, seconds); };
        for (int key : {24, 45, 69, 96, 108}) {
            synth->apply({"Check/Sine", {{"algorithm", 31}}});
            const auto sound = hold(key);
            const double hz = 440 * std::exp2((key - 69) / 12.);
            check(tone(sound, 4800, 32768, hz) > 0.05f && tone(sound, 4800, 32768, hz) > 30 * tone(sound, 4800, 32768, hz * (key < 40 ? 1.4 : 1.06)), "in tune at " + juce::String(key));
            check(tone(sound, 4800, 32768, 2 * hz) < 0.001f * tone(sound, 4800, 32768, hz), "a pure sine at " + juce::String(key));
        }
        // The theory of FM: a modulator of index I leaves J0(I) of the tone and puts J1(I) beside it.
        for (int level : {60, 70, 80, 90}) {
            synth->apply({"Check/Index", {{"op2Level", level}, {"op2Coarse", 5}}});
            const auto sound = hold(57);
            const double index = 2 * std::numbers::pi * 2.08 * std::exp2((level - 99) / 8.), c = tone(sound, 4800, 32768, 220), side = tone(sound, 4800, 32768, 1320);
            const double wanted = std::abs(std::cyl_bessel_j(1, index)) / std::abs(std::cyl_bessel_j(0, index));
            check(std::abs(side / c / wanted - 1) < 0.03, "sidebands at level " + juce::String(level) + ": " + juce::String(side / c) + " instead of " + juce::String(wanted));
        }
        for (int i = 0; i < 32; ++i) {  // every operator is heard by some way, and every algorithm is its own
            synth->apply({"Check/Algorithm", {{"algorithm", i}, {"feedback", 5}, {"op2Level", 80}, {"op3Level", 80}, {"op4Level", 80}, {"op5Level", 80}, {"op6Level", 80}, {"op2Coarse", 2}, {"op3Coarse", 3}, {"op4Coarse", 4}, {"op5Coarse", 5}, {"op6Coarse", 7}}});
            const auto all = hold(48, 0.4);
            check(sane(all) && db(loudest(all)) > -40, "algorithm " + juce::String(i + 1));
            for (int o = 1; o <= 6; ++o) {
                setTo(*synth, "op" + juce::String(o) + "On", 0);
                check(difference(all, hold(48, 0.4)) > 0.003f, "operator " + juce::String(o) + " of algorithm " + juce::String(i + 1));
                setTo(*synth, "op" + juce::String(o) + "On", 1);
            }
            setTo(*synth, "morphTo", float(i)), setTo(*synth, "morph", 1);
            check(difference(all, hold(48, 0.4)) < 1.e-4f, "morphing into itself changes nothing, algorithm " + juce::String(i + 1));
        }
        const auto dirt = [&](const Values& values, int key) {  // what lies between the overtones
            synth->apply({"Check/Clean", values});
            const auto sound = hold(key, 1.2);
            const double hz = 440 * std::exp2((key - 69) / 12.);
            float on = 0, off = 0;
            for (int h = 1; h * hz < 20000; ++h) on = std::max(on, tone(sound, 9600, 32768, h * hz));
            for (double f = 0.13 * hz; f < 16000; f += 0.171 * hz) if (const double away = std::abs(f / hz - std::round(f / hz)); away > 0.06) off = std::max(off, tone(sound, 9600, 32768, f));
            return db(off / on);
        };
        const float bright = dirt({{"op2Level", 84}, {"op2Coarse", 3}}, 84), saw = dirt({{"algorithm", 31}, {"op1Feedback", 0.55}}, 84), wave = dirt({{"algorithm", 31}, {"op1Wave", 7}}, 84);
        std::printf("  aliasing: modulated %.0f dB, feedback %.0f dB, square %.0f dB\n", bright, saw, wave);
        check(bright < -60 && saw < -60 && wave < -60, "clean in the treble");
        const auto edge = [&](float velocity) { synth->apply({"Check/Touch", {{"op2Level", 85}, {"op2Velocity", 6}}}); const auto x = hold(57, 1, velocity); return tone(x, 4800, 32768, 880) / tone(x, 4800, 32768, 220); };
        check(edge(1) > 4 * edge(0.3f), "a hard key is brighter: " + juce::String(edge(0.3f)) + " " + juce::String(edge(1)));
        {   // one voice that slides
            synth->apply({"Check/Legato", {{"voiceMode", 2}, {"glide", 0.1}, {"algorithm", 31}}});
            const auto sound = render(*synth, {{0, juce::MidiMessage::noteOn(1, 57, 0.8f)}, {24000, juce::MidiMessage::noteOn(1, 69, 0.8f)}, {72000, juce::MidiMessage::noteOff(1, 69)}}, 2.5);
            check(synth->sounding.load() == 1, "legato holds one voice");
            check(tone(sound, 48000, 16384, 440) > 30 * tone(sound, 48000, 16384, 220), "arrived at the second note");
            check(tone(sound, 96000, 16384, 220) > 30 * tone(sound, 96000, 16384, 440), "back to the note that is still held");
        }
        {   // the heaviest case
            synth->apply({"Check/Load", {{"unison", 4}, {"feedback", 5}, {"op2Level", 80}, {"op3Level", 80}, {"op4Level", 80}, {"op5Level", 80}, {"op6Level", 80}, {"filterType", 2}, {"chorus", 1}, {"space", 0.5}}});
            std::vector<Event> many;
            for (int k = 0; k < 16; ++k) many.push_back({0, juce::MidiMessage::noteOn(1, 36 + 3 * k, 0.8f)});
            const auto start = juce::Time::getMillisecondCounterHiRes();
            check(sane(render(*synth, many, 4)), "sixteen notes with four copies");
            const double share = (juce::Time::getMillisecondCounterHiRes() - start) / 4000;
            std::printf("  16 notes x 4 copies x 6 operators: %.0f %% of one core\n", 100 * share);
            check(share < 0.9, "faster than real time");
        }
        for (double other : {44100., 96000., 192000.}) {
            synth->apply({"Check/Rate", {{"op2Level", 80}}});
            synth->setRateAndBufferSizeDetails(other, 128), synth->prepareToPlay(other, 128);
            juce::AudioBuffer<float> block(2, 128);
            int turns = 0;
            float last = 0;
            for (int i = 0; i < int(2 * other / 128); ++i) {
                juce::MidiBuffer midi;
                if (i == 0) midi.addEvent(juce::MidiMessage::noteOn(1, 69, 0.8f), 0);
                block.clear(), synth->processBlock(block, midi);
                check(sane(block), "at " + juce::String(other));
                for (int k = 0; k < 128; ++k) if (const float x = block.getSample(0, k); i * 128 > other) { turns += last < 0 && x >= 0; last = x; }
            }
            check(turns >= 436 && turns % 440 < 5 || turns % 440 > 435, "pitch at " + juce::String(other) + ": " + juce::String(turns));
        }

        // Banks of the old machine, written here byte by byte.
        juce::MemoryOutputStream bank;
        for (int b : {0xf0, 0x43, 0, 9, 0x20, 0}) bank.writeByte(char(b));
        for (int n = 0; n < 32; ++n) {
            for (int o = 6; o >= 1; --o) for (int b : {90 + o, 50, 40, 30, 99, 80, 70, 0, 39, 10, 20, 1 | 2 << 2, 3 | 9 << 3, 2 | 5 << 2, 60 + o, 0 | o << 1, 25}) bank.writeByte(char(b));
            for (int b : {99, 98, 97, 96, 50, 51, 52, 53, n, 6 | 1 << 3, 35, 10, 5, 7, 1 | 4 << 1 | 3 << 4, 24 + n % 3}) bank.writeByte(char(b));
            bank.write(("VOICE " + juce::String(n + 1).paddedRight(' ', 4)).toRawUTF8(), 10);
        }
        bank.writeByte(0x11), bank.writeByte(char(0xf7));
        auto found = synth->readBank(bank.getMemoryBlock());
        check(found.size() == 32, "a bank holds 32 sounds");
        if (found.size() == 32) {
            check(found[6].first == "VOICE 7", "name of a voice: " + found[6].first);
            synth->apply({"VOICE 7", found[6].second});
            const auto is = [&](const char* id, float v) { check(std::abs(synth->find(id)->get() - v) < 0.06f, juce::String(id) + " of a bank: " + juce::String(synth->find(id)->get()) + " instead of " + juce::String(v)); };
            is("algorithm", 6), is("feedback", 6), is("op3Level", 63), is("op3Coarse", 3), is("op3Fine", 0.25f), is("op6Rate1", 96), is("op1LeftCurve", 1), is("op1RightCurve", 2);
            is("op2RateKey", 3), is("op2Detune", 1.4f), is("op2Velocity", 5), is("op2BreakKey", 60), is("lfoShape", 4), is("lfoSync", 1), is("transpose", 0), is("pitchGoal2", 51);
            check(sane(render(*synth, music, 2)), "a sound of the bank");
        }
        juce::Random dice(11);
        for (int round = 0; round < 200; ++round) {  // whatever the file holds
            juce::MemoryBlock noise(bank.getData(), size_t(dice.nextInt(int(bank.getDataSize()))));
            for (int k = 0; k < 400 && noise.getSize() > 8; ++k) noise[6 + dice.nextInt(int(noise.getSize()) - 6)] = char(dice.nextInt(256));
            if (round % 2) noise.append(bank.getData(), 4104);
            for (const auto& [name, values] : synth->readBank(noise)) for (const auto& [id, v] : values) {
                const auto* p = synth->find(id);
                check(p && v >= p->range.start - 1.e-6 && v <= p->range.end + 1.e-6, "damaged bank: " + id + " = " + juce::String(v));
            }
            if (failures) break;
        }
        check(synth->readBank({}).empty(), "an empty file");
        synth->apply(synth->presets().front());
    }
    const auto folder = juce::File::getSpecialLocation(juce::File::tempDirectory).getNonexistentChildFile("tapemouth-check", "");
    check(folder.createDirectory().wasOk(), "a folder for test sounds");
    if (synth->find("material")) {
        // A struck body with three known partials, recorded at 300 Hz, played at the note of 200 Hz.
        std::vector<float> body(size_t(2 * rate));
        const double partials[3][3] = {{300, 0.4, 3}, {828, 0.3, 5}, {1620, 0.2, 9}};
        for (size_t i = 4800; i < body.size(); ++i)
            for (const auto& [hz, level, fall] : partials) {
                const double t = double(i - 4800) / rate;
                body[i] += float(level * std::exp(-fall * t) * std::sin(2 * std::numbers::pi * hz * t));
            }
        write(folder.getChildFile("body.wav"), body);
        synth->apply({"Check/Body", {{"frequency", 200}, {"hardness", 1}, {"excitation", 0}, {"beating", 0}, {"strike", 0}, {"space", 0}, {"width", 0}}});
        const auto before = render(*synth, chord({60}, 1.5), 1.5);
        synth->replace(0, {folder.getChildFile("body.wav")});
        check(synth->shownPrepared() != nullptr, "partials measured");
        const auto after = render(*synth, chord({60}, 1.5), 1.5);
        for (double ratio : {1., 2.76, 5.4}) {
            const float hit = tone(after, 2400, 24000, 200 * ratio), beside = tone(after, 2400, 24000, 200 * ratio * 1.12);
            check(hit > 0.002f && hit > 12 * beside, "recorded partial " + juce::String(ratio) + ": " + juce::String(hit) + " beside " + juce::String(beside));
        }
        check(tone(after, 2400, 24000, 552) > 4 * tone(before, 2400, 24000, 552), "the recording changes the body");
        const float early = tone(after, 2400, 9600, 1080), late = tone(after, 21600, 9600, 1080);
        check(late < 0.5f * early, "high partials fall as recorded");
        juce::MemoryBlock saved;
        synth->getStateInformation(saved);
        auto copy = make();
        copy->setStateInformation(saved.getData(), int(saved.getSize()));
        check(difference(render(*copy, chord({60}, 1), 1), render(*synth, chord({60}, 1), 1)) < 1.e-6f, "the body comes back with the project");
        write(folder.getChildFile("silence.wav"), std::vector<float>(9600));
        synth->replace(0, {folder.getChildFile("silence.wav")});
        check(sane(render(*synth, chord({60}, 0.5), 0.5)), "a silent recording");
        synth->replace(0, {});

        // The built-in bodies are in tune, a pickup growls when it is played hard, the tremolo moves between the sides.
        const auto struck = [&](float velocity, int key) { return render(*synth, {{0, juce::MidiMessage::noteOn(1, key, velocity)}}, 1.5); };
        for (int kind = 1; kind <= 6; ++kind) for (int key : {48, 60, 79}) {
            synth->apply({"Check/Built-in", {{"body", kind}, {"excitation", 0}, {"beating", 0}, {"space", 0}, {"width", 0}, {"damping", 0.1}}});
            const auto sound = struck(0.8f, key);
            const double hz = 440 * std::exp2((key - 69) / 12.);
            const float hit = tone(sound, 2400, 48000, hz), beside = tone(sound, 2400, 48000, hz * 1.03);
            check(hit > 0.01f && hit > 12 * beside, "body " + juce::String(kind) + " in tune at " + juce::String(key) + ": " + juce::String(hit) + " beside " + juce::String(beside));
        }
        const auto bite = [&](float velocity) {
            synth->apply({"Check/Pickup", {{"body", 1}, {"excitation", 0}, {"beating", 0}, {"space", 0}, {"width", 0}, {"pickup", 0.6}, {"strike", 0}}});
            const auto sound = struck(velocity, 60);
            return tone(sound, 12000, 48000, 3 * 261.6) / tone(sound, 12000, 48000, 261.6);
        };
        check(bite(1) > 3 * bite(0.2f), "the pickup growls: " + juce::String(bite(0.2f)) + " " + juce::String(bite(1)));
        synth->apply({"Check/Tremolo", {{"body", 1}, {"damping", 0}, {"beating", 0}, {"space", 0}, {"width", 1}, {"tremolo", 1}, {"speed", 2}}});
        const auto moving = struck(0.8f, 60);
        float most = 0;
        for (int i = 4800; i + 4800 < moving.getNumSamples(); i += 2400) most = std::max(most, std::abs(db(moving.getRMSLevel(0, i, 2400)) - db(moving.getRMSLevel(1, i, 2400))));
        check(most > 6, "the tremolo wanders: " + juce::String(most) + " dB");
    }
    if (drums) {
        const auto count = [&](double chance, int repeat) {
            synth->apply({"Check/Chance", {{"run", 1}, {"pad1Hits", 16}, {"pad3Hits", 0}, {"pad7Hits", 0}, {"pad1Chance", chance}, {"pad1Repeat", repeat}}});
            Host host;
            const int first = synth->hits[0].load();
            render(*synth, {}, 7.95, 128, &host);  // four bars
            return synth->hits[0].load() - first;
        };
        check(count(1, 1) == 64, "every hit");
        check(count(0, 1) == 0, "no hit without a chance");
        const int some = count(0.5, 1);
        check(some > 18 && some < 46, "about half of the hits: " + juce::String(some));
        const int rolled = count(1, 4);
        check(std::abs(rolled - 256) <= 2, "four strikes per hit: " + juce::String(rolled));

        // A folder without speaking names: kick, hat and snare are told apart by ear.
        Random random{3};
        const auto make_ = [&](const char* name, double hz, double noise, double seconds) {
            std::vector<float> x(size_t(rate * 0.6));
            float last = 0;
            for (size_t i = 0; i < x.size(); ++i) {
                const double t = double(i) / rate, white = random.bipolar();
                x[i] = float(std::exp(-t / seconds) * ((1 - noise) * std::sin(2 * std::numbers::pi * hz * t) + noise * 0.7 * (white - last)));
                last = float(white);
            }
            write(folder.getChildFile(name), x);
        };
        make_("x1.wav", 52, 0, 0.15), make_("x2.wav", 0, 1, 0.012), make_("x3.wav", 0, 1, 0.12), make_("My Snare 5.wav", 200, 0.5, 0.1);
        folder.getChildFile("broken.wav").replaceWithText("not a sound");
        std::atomic<bool> stop{false};
        int heard = 0;
        const auto kit = Instrument::choose(folder, 5, stop, heard);
        check(kit[0].getFileName() == "x1.wav" && kit[6].getFileName() == "x2.wav" && kit[10].getFileName() == "x3.wav", "roles by ear: " + kit[0].getFileName() + " " + kit[6].getFileName() + " " + kit[10].getFileName());
        check(kit[2].getFileName() == "My Snare 5.wav" || kit[4].getFileName() == "My Snare 5.wav", "roles by name");
        check(heard == 5, "every file heard");
        const auto told = synth->fill(kit);
        check(told.contains("4 recordings") && synth->slotName(0).startsWith("x1"), "the kit is loaded: " + told + " " + synth->slotName(0));
        check(synth->fill({}).startsWith("No drum"), "an empty folder says so");
        for (int pad = 0; pad < 16; ++pad) synth->replace(pad, {});
    }
    folder.deleteRecursively();

    if (synth->find("age")) {  // the reels are in tune over the whole keyboard, the tape wavers
        const auto held = [&](int kind, float age, int key) {
            synth->apply({"Check/Reel", {{"source", kind}, {"age", age}, {"overtone", 0}, {"texture", 0}, {"movement", 0}, {"harmonics", 0.6}, {"attack", 0.005f}, {"sustain", 1}, {"space", 0}, {"hall", 0}, {"activity", 0}}});
            return render(*synth, {{0, juce::MidiMessage::noteOn(1, key, 0.8f)}}, 2.2);
        };
        for (int kind = 1; kind <= 5; ++kind) for (int key : {36, 57, 69, 84}) {
            const auto sound = held(kind, 0, key);
            const double hz = 440 * std::exp2((key - 69) / 12.);
            float hit = 0, beside = 0;  // a chorus is a band: look around the note and between two notes
            for (double c = -30; c <= 30; c += 5) hit += tone(sound, 4800, 96000, hz * std::exp2(c / 1200)), beside += tone(sound, 4800, 96000, hz * std::exp2((c + 150) / 1200));
            check(hit > 6 * beside, "reel " + juce::String(kind) + " at " + juce::String(key) + ": " + juce::String(hit) + " beside " + juce::String(beside));
        }
        const auto fresh = held(3, 0, 69), worn = held(3, 1, 69);
        const float bright = tone(fresh, 4800, 96000, 440), dim = tone(worn, 4800, 96000, 440);
        check(dim < 0.8f * bright, "an old tape wavers: " + juce::String(dim) + " of " + juce::String(bright));
    }
    if (synth->find("bar1")) {  // the keyboards
        const auto play = [&](Values v, std::vector<Event> events, double seconds) {
            Values all{{"tremolo", 0}, {"chorus", 0}, {"rotor", 0}, {"mechanics", 0}, {"drive", 0}, {"leak", 0}};
            for (int i = 1; i <= 9; ++i) all.emplace_back("bar" + juce::String(i), i == 3 ? 8 : 0);
            all.insert(all.end(), v.begin(), v.end());
            synth->apply({"Check/Keys", all});
            return render(*synth, events, seconds);
        };
        const auto hertz = [](int key) { return 440 * std::exp2((key - 69) / 12.); };
        constexpr std::array<const char*, 4> names{"organ", "tine", "reed", "clav"};
        for (int kind = 0; kind < 4; ++kind) for (int key : {33, 45, 57, 69, 81, 93}) {
            const auto sound = play({{"instrument", kind}, {"decay", 12}}, {{0, juce::MidiMessage::noteOn(1, key, 0.7f)}}, 1.6);
            double best = 0, most = 0;
            for (double c = -40; c <= 40; c += 1) if (const double t = tone(sound, 4800, 65536, hertz(key) * std::exp2(c / 1200)); t > most) most = t, best = c;
            std::printf("  %-5s %3d  %+3.0f cents  %6.1f dB\n", names[size_t(kind)], key, best, db(loud(sound, 4800, 24000)));
            check(std::abs(best) <= 3, juce::String(names[size_t(kind)]) + " in tune at " + juce::String(key) + ": " + juce::String(best) + " cents");
            check(db(loud(sound, 4800, 24000)) > -42, juce::String(names[size_t(kind)]) + " loud enough at " + juce::String(key));
        }
        for (int kind = 1; kind < 4; ++kind) {  // soft is rounder than hard, held rings longer than released
            const auto bright = [&](float velocity) {
                const auto s = play({{"instrument", kind}, {"pickup", 0.6}}, {{0, juce::MidiMessage::noteOn(1, 57, velocity)}}, 1);
                float top = 0;
                for (int h = 2; h < 14; ++h) { const float t = tone(s, 2400, 24000, 220 * h); top += t * t; }
                return std::sqrt(top) / tone(s, 2400, 24000, 220);
            };
            const float soft = bright(0.15f), hard = bright(1);
            std::printf("  %-5s overtones soft %.2f hard %.2f\n", names[size_t(kind)], soft, hard);
            check(hard > 1.25f * soft, juce::String(names[size_t(kind)]) + " follows the touch");
            const auto shorter = play({{"instrument", kind}, {"release", 0.05}}, chord({57}, 0.5), 1.5), longer = play({{"instrument", kind}}, chord({57}, 1.4), 1.5);
            check(loud(longer, 43200, 9600) > 20 * loud(shorter, 43200, 9600), juce::String(names[size_t(kind)]) + " is damped");
            const auto length = [&](float seconds) { const auto s = play({{"instrument", kind}, {"decay", seconds}}, {{0, juce::MidiMessage::noteOn(1, 57, 0.7f)}}, 3); return db(loud(s, 96000, 24000)) - db(loud(s, 4800, 24000)); };
            check(length(10) > length(1) + 8, juce::String(names[size_t(kind)]) + " obeys the decay: " + juce::String(length(1)) + " " + juce::String(length(10)));
        }
        {
            const Values organ_{{"instrument", 0}};
            auto one = organ_;
            one.emplace_back("bar5", 8);
            const auto a = play(organ_, chord({60}, 1), 1), b = play(one, chord({60}, 1), 1);
            check(tone(b, 9600, 32768, 3 * hertz(60)) > 20 * tone(a, 9600, 32768, 3 * hertz(60)), "a drawbar adds its overtone");
            one.emplace_back("bar3", 4);
            const float less = db(tone(play(one, chord({60}, 1), 1), 9600, 32768, hertz(60))) - db(tone(b, 9600, 32768, hertz(60)));
            check(std::abs(less + 12) < 1, "four steps are 12 dB: " + juce::String(less));
            auto perc = organ_;
            perc.emplace_back("percussion", 1);
            const auto legato = play(perc, {{0, juce::MidiMessage::noteOn(1, 60, 0.8f)}, {48000, juce::MidiMessage::noteOn(1, 67, 0.8f)}, {67200, juce::MidiMessage::noteOff(1, 60)}, {67200, juce::MidiMessage::noteOff(1, 67)}, {72000, juce::MidiMessage::noteOn(1, 67, 0.8f)}}, 2.5);
            const float first = tone(legato, 480, 9600, 2 * hertz(60)), bound = tone(legato, 48480, 9600, 2 * hertz(67)), again = tone(legato, 72480, 9600, 2 * hertz(67));
            check(first > 0.01f && bound < 0.2f * first && again > 0.6f * first, "percussion only on the first key: " + juce::String(first) + " " + juce::String(bound) + " " + juce::String(again));
            auto turning = organ_;
            turning.emplace_back("rotor", 2);
            const auto moving = play(turning, {{0, juce::MidiMessage::noteOn(1, 72, 0.8f)}}, 5);
            float most = 0;
            for (int i = 144000; i + 2400 < moving.getNumSamples(); i += 600) most = std::max(most, std::abs(db(moving.getRMSLevel(0, i, 2400)) - db(moving.getRMSLevel(1, i, 2400))));
            check(most > 2, "the rotor turns: " + juce::String(most) + " dB between the sides");
        }
    }
    if (struck_) {
        for (int kit = 0; kit < 8; ++kit) {
            synth->apply(synth->presets()[size_t(kit)]);
            setTo(*synth, "level", 1);
            std::printf("  %-28s", synth->presets()[size_t(kit)].name);
            for (int pad = 0; pad < 16; ++pad) {
                const auto hit = render(*synth, {{0, juce::MidiMessage::noteOn(1, 36 + pad, 1.f)}}, 3.5);
                const float peak = hit.getMagnitude(0, hit.getNumSamples());
                std::printf(" %.3f", peak);
                check(peak > 0.15f && peak < 0.8f, juce::String(synth->presets()[size_t(kit)].name) + " pad " + juce::String(pad + 1) + " loudness " + juce::String(peak));
                check(hit.getMagnitude(hit.getNumSamples() - 2400, 2400) < 0.02f, "pad " + juce::String(pad + 1) + " ends");
            }
            std::printf("\n");
        }
        synth->apply({"Check/Bass", {{"keys", 1}, {"pad1Freq", 130.81}, {"pad1Sweep", 0}, {"pad1Decay", 2}, {"pad1Drive", 0}, {"pad1Click", 0}}});
        for (int key : {53, 60, 67, 72}) {
            const auto sound = render(*synth, {{0, juce::MidiMessage::noteOn(1, key, 0.8f)}}, 1);
            const double hz = 130.81 * std::exp2((key - 60) / 12.);
            check(tone(sound, 2400, 32768, hz) > 0.05f && tone(sound, 2400, 32768, hz) > 10 * tone(sound, 2400, 32768, hz * 1.06), "the kick plays in tune at " + juce::String(key));
        }
        synth->apply({"Check/Choke", {{"pad11Ring", 2}, {"pad11Noise", 0}}});
        const auto open = render(*synth, {{0, juce::MidiMessage::noteOn(1, 46, 1.f)}}, 1), closed = render(*synth, {{0, juce::MidiMessage::noteOn(1, 46, 1.f)}, {9600, juce::MidiMessage::noteOn(1, 42, 1.f)}}, 1);
        check(loud(closed, 28800, 9600) < 0.05f * loud(open, 28800, 9600), "the closed hat stops the open one");
    }
    if (synth->find("textureMode")) {
        const auto play = [&](const Preset& patch) {
            synth->apply(patch);
            return render(*synth, chord({45}, 1.8), 2, 64);
        };
        const auto partial = play({"Test/Partial", {{"overtone", 0.5}, {"texture", 0}, {"activity", 0}}});
        const auto legacy = play({"Test/Legacy", {{"overtone", 0}, {"texture", 0.95}, {"textureMode", 0}, {"activity", 0}}});
        const auto cloud = play({"Test/Cloud", {{"overtone", 0}, {"texture", 0.95}, {"activity", 0}}});
        check(difference(partial, legacy) < 1.e-6f, "classic texture recalls the original partial");
        check(difference(partial, cloud) > 0.002f, "cloud and overtone are independent");
        const auto muted = play({"Test/Mute", {{"padLevel", 0}, {"texture", 0}, {"callLevel", 0}}});
        check(muted.getMagnitude(0, muted.getNumSamples()) == 0, "all layers muted");
        const auto dust = play({"Test/Dust", {{"padLevel", 0}, {"texture", 1}, {"callLevel", 0}}});
        check(loudest(dust) > 0.002f, "texture plays alone");
        const Preset calls{"Test/Calls", {{"padLevel", 0}, {"texture", 0}, {"probability", 1}, {"width", 0},
            {"call1Pan", -1}, {"hall", 0}, {"granular", 1}, {"seed", 217}}};
        const auto left = play(calls);
        check(loudest(left) > 0.002f && left.getRMSLevel(1, 0, left.getNumSamples()) == 0, "individual call panning");
        check(difference(left, play(calls)) < 1.e-6f, "seeded call repeats");
        auto changed = calls;
        changed.values.back().second = 218;
        check(difference(left, play(changed)) > 0.001f, "changing seed changes the calls");
        changed.values.emplace_back("call1Weight", 0);
        check(loudest(play(changed)) == 0, "zero weight excludes the call");
        const auto relaxed = play({"Test/Calm", {{"scene", 0}, {"morph", 1}}});
        const auto swarm = play({"Test/Swarm", {{"scene", 2}, {"morph", 1}}});
        check(difference(relaxed, swarm) > 0.01f, "scene morph changes the sound");
        check(difference(play({"Test/Low", {}}), play({"Test/High", {{"tension", 1}}})) > 0.01f, "tension works");
    }

    // The block size of the host must not change the sound.
    synth = make();
    const auto whole = render(*synth, music, 4, 480);
    for (int block : {37, 1024}) { auto other = make(); check(difference(whole, render(*other, music, 4, block)) < 1.e-6f, "blocks of " + juce::String(block)); }
    check(difference(whole, render(*synth, music, 4, 480)) < 1.e-6f, "a restart sounds the same");

    // Sustain pedal, all sound off.
    if (!drums && !struck_) {
        auto held = chord({57}, 0.3);
        held.insert(held.begin(), {0, juce::MidiMessage::controllerEvent(1, 64, 127)});
        synth->apply({"Check/Pedal", {{"duration", 5}, {"ring", 0}, {"damping", 0}, {"release", 0.05f}}});
        const auto pedal = render(*synth, held, 1.2), dry = render(*synth, chord({57}, 0.3), 1.2);
        check(loud(pedal, 40000, 9600) > 3 * loud(dry, 40000, 9600), "the pedal holds notes");
    }
    synth = make();
    render(*synth, {{0, juce::MidiMessage::noteOn(1, 45, 0.8f)}}, 1);
    const auto off = render(*synth, {{0, juce::MidiMessage::allSoundOff(1)}}, 0.5, 128, nullptr, false);
    check(off.getMagnitude(9600, 9600) < 1.e-3f, "all sound off is silent");

    // State: values, name, notes that keep ringing, damaged data.
    const auto all = synth->presets();
    synth->apply(all.back());
    synth->namePreset("Mine");
    juce::MemoryBlock state, again;
    synth->getStateInformation(state);
    auto other = make();
    other->setStateInformation(state.getData(), int(state.getSize()));
    other->getStateInformation(again);
    check(state == again && other->presetName() == "Mine", "state round trip");
    for (size_t cut = 0; cut < state.getSize(); cut += 7) make()->setStateInformation(state.getData(), int(cut));
    synth = make();
    const int key = drums ? 49 : 45;
    const auto before = render(*synth, {{0, juce::MidiMessage::noteOn(1, key, 0.8f)}}, 0.5);
    synth->getStateInformation(state);
    synth->setStateInformation(state.getData(), int(state.getSize()));
    check(loud(render(*synth, {}, 0.2, 128, nullptr, false), 0, 9600) > 0.05f * loud(before, 14400, 9600), "notes ring on while settings load");

    // Tempo: the pattern starts with the bar of the host and follows its speed.
    if (drums) {
        synth->apply({"Check/Clock", {{"run", 1}, {"pad1Hits", 4}, {"pad3Hits", 0}, {"pad7Hits", 0}}});
        for (double bpm : {90., 150.}) {
            Host host;
            host.bpm = bpm;
            const int first = synth->hits[0].load();
            render(*synth, {}, 8 * 60 / bpm - 0.05, 128, &host);
            check(synth->hits[0].load() - first == 8, "eight beats at " + juce::String(bpm) + " BPM, not " + juce::String(synth->hits[0].load() - first));
            host.playing = false;
            const int stopped = synth->hits[0].load();
            render(*synth, {}, 2, 128, &host, false);
            check(synth->hits[0].load() == stopped, "stops with the host");
        }
    } else if (synth->find("bars")) {
        Host host;
        host.seconds = 3;  // beat 6 of 16
        render(*synth, chord({45}, 9), 1, 128, &host);
        check(std::abs(synth->shownPhase.load() - 0.5f) < 0.01f, "the cycle sits on the bars of the host");
    }
    std::printf(failures ? "%d FAILED\n" : "all checks passed\n", failures);
    return failures ? 1 : 0;
}

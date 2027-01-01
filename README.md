<img src="gui/assets/tapemouth.png" alt="Tapemouth – Mund mit Magnetband" width="104" align="right">

# Tapemouth

Tapemouth ist eine Open-Source-DAW für Windows und Linux nach dem Vorbild von Logic Pro: Arrangement, Software-Instrumente, Aufnahme, Mixer und Plug-ins, dazu ein Sound Designer für Effekte in Spielen. Lizenz: [AGPLv3](LICENSE), [fremde Bestandteile](THIRD_PARTY.md). Früher hieß das Programm AetherForge Audio. Datenordner, Dateitypen und Umgebungsvariablen tragen weiter den alten Namen.

Stand: Unter Windows lauffähig. Unter Linux prüfen automatische Tests jede Änderung, auf einem Desktop mit Soundkarte und MIDI-Keyboard ist es noch nicht ausprobiert.

[Symbolübersicht mit Funktionen und Tastenkürzeln](docs/symbole.md) · [Alle Symbole auf einen Blick](docs/symbole.png)

## Installieren

Das Windows-Paket liegt unter [Releases](https://github.com/cs121/tapemouth/releases): ZIP entpacken und `Tapemouth.exe` starten. Das Paket ist nicht signiert, Windows kann beim ersten Start deshalb warnen. **Help → Add to Start Menu** legt einen Eintrag im Startmenü an und öffnet Projekte per Doppelklick, ohne Administratorrechte und nur für das eigene Benutzerkonto. Derselbe Menüpunkt entfernt beides wieder. **Help → Check for Updates…** fragt auf Klick nach einer neueren Version.

Unter Linux baut `build.sh` das Paket `dist/Tapemouth-linux-x86_64.tar.gz`: entpacken und `Tapemouth/Tapemouth` starten. Dasselbe Paket entsteht bei jeder Änderung unter [Actions](https://github.com/cs121/tapemouth/actions), gebaut auf Ubuntu 22.04. Ältere Systeme werden nicht unterstützt.

## Aus dem Quelltext

Benötigt werden Git, Python 3.12 oder neuer, CMake ab 3.22 und ein C++20-Compiler. Unter Windows genügt Visual Studio mit der C++-Workload, sie bringt CMake mit.

```powershell
git submodule update --init --depth 1
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe native/build.py
.\.venv\Scripts\python.exe main.py
```

`main.py --api` startet statt des Desktops die lokale REST-API auf `127.0.0.1:8765`. `build.ps1` erzeugt ein Windows-Paket unter `dist`. Für integrierte LUFS-Normalisierung kann zusätzlich `requirements-loudness.txt` installiert werden.

## Aufbau

| Teil | Ort | Aufgabe |
| --- | --- | --- |
| Oberfläche | `gui`, `app` | Python und Qt, führt das Projekt |
| Audio-Engine | `native` | eigener Prozess in C++ mit JUCE: Geräte, Instrumente, Effekte, Busse, Plug-ins, Aufnahme |
| Verbindung | `audio/engine_*.py` | übersetzt das Projekt für die Engine und schickt nur Änderungen |
| Offline | `audio` | Analyse, Notensatz, Klang-Rezepte, Raumklang-Export |

Die Engine rechnet in Echtzeit. Wiedergabe beginnt ohne Vorberechnung der Spuren, Regler wirken beim nächsten Gerätepuffer. Spuren und Busse verteilen sich bei Bedarf auf mehrere Prozessorkerne. Latenz von Effekten und Plug-ins wird zwischen den Spuren ausgeglichen. Endet die Engine, etwa durch ein fehlerhaftes Plug-in, bleibt das Projekt offen und **Play** startet sie neu. Details zu Streaming, Echtzeit-Tape-Resampling und polyphonem Aftertouch stehen in [docs/echtzeit-engine.md](docs/echtzeit-engine.md).

Tests:

```powershell
.\.venv\Scripts\python.exe native/build.py --tests
.\.venv\Scripts\python.exe -m pytest tests
```

Sie öffnen keine Soundkarte. `AETHERFORGE_AUDIO=silent` startet auch das Programm ohne Gerät.

## ElevenLabs

Unter **Settings → ElevenLabs API key…** den Schlüssel setzen. Windows speichert ihn mit DPAPI für das aktuelle Benutzerkonto verschlüsselt unter `%LOCALAPPDATA%\AetherForgeAudio\credentials`. Für andere Systeme oder Headless-Betrieb `ELEVENLABS_API_KEY` verwenden; die Umgebungsvariable hat Vorrang. Schlüssel werden nicht in Presets, Projekte, Anfragen an die lokale API oder Sidecars geschrieben.

**Cloud audio / ElevenLabs Sound Effect** doppelklicken und im **Sound**-Tab den Prompt bearbeiten. Dauer: 0,5–30 Sekunden; Modell: SFX v3 (Default) oder v2; Loop und Prompt Influence sind einstellbar. **Render**, **Play current**, WAV-Export und Batch verwenden denselben Anbieterpfad. Master-Effekte und WAV-Einstellungen werden lokal angewendet. Der Layer-Rack bleibt leer; für zusätzliche Layer das exportierte WAV in ein lokales Rezept importieren.

Jede neue Kombination aus Prompt, Dauer, Modell, Loop, Prompt Influence und Seed ist eine kostenpflichtige Aufnahme. Der Seed identifiziert lokal die Aufnahme; ElevenLabs bietet dafür keinen reproduzierbaren Provider-Seed. Die Quellaufnahme und Anfrage-/Kostenmetadaten liegen unter `providers/elevenlabs` im Datenordner. Unveränderte Vorschau und Export verwenden den Cache, auch nach Neustart. Andere Exportformate und Master-Effekte lösen keine neue Anfrage aus. Batch-Varianten erhöhen den Seed. Bei Verbindungsfehlern oder Prozessabbruch wird nie automatisch erneut eingereicht. Vor einem neuen Seed den Anbieter-Verlauf prüfen; verwaiste `.lock`-Dateien nach Prozessabbruch sperren nur die betroffene Aufnahme. Laufende HTTP-Anfragen lassen sich nicht zurücknehmen; Abbruch wird nach ihrer Rückkehr wirksam.

Die Quellaufnahme kommt als MP3 44,1 kHz/128 kbit an und wird lokal in das gewählte PCM-WAV-Format konvertiert. Das vermeidet die höheren Tarifanforderungen direkter PCM-Ausgabe. WAV bleibt daher aus einer verlustbehafteten Quelle abgeleitet. API-Vertrag: [ElevenLabs Create sound effect](https://elevenlabs.io/docs/api-reference/text-to-sound-effects/convert).

## Desktop

Aufbau, Bedienung und Tastenbefehle folgen Logic Pro. Unter Windows steht **Strg** für Command und **Alt** für Option. Die **Control Bar** wechselt links zwischen **Tracks** (Arrangement) und **Sound Designer** (Generator für einzelne Klänge) und blendet Library, Inspector, Smart Controls, Mixer und Editoren ein. In der Mitte liegen Transport und LCD mit Position, Zeit, Tempo, Taktart und Tonart, daneben Count-in, Klick und die Solo-Anzeige. In schmalen Fenstern entfallen zuerst Zeit, Master-Lautstärke, Tonart und Taktart. Rechts öffnet sich der Browser.

### Start und Hilfe

- **Startseite.** Ein Projekt ohne Spuren zeigt Vorlagen (Songwriter, Beat, Band Recording, Podcast, Game Music), vier Demo-Songs und die letzten Projekte. Vorlagen stehen auch unter **File → New from Template**, Demo-Songs unter **Help**.
- **Einführung.** **Help → Take the Tour** führt in sechs Schritten von der ersten Wiedergabe bis zum Speichern. Jeder Schritt wartet, bis er ausgeführt ist, und markiert die passende Stelle. Neun weitere Lektionen unter **Help → Lessons** behandeln Fenster, Beat, Noten, Klang, Aufnahme, Arrangement, Mischung, Audiobearbeitung und Soundeffekte für Spiele.
- **Tutorials.** **Help → Lessons → All Tutorials** öffnet sechs Anleitungen bis zum fertigen Ergebnis: Song aus Loops, Gesang, Begleitung zu Akkorden, Musikschleife und Soundeffekt für ein Spiel, Podcast.
- **Handbuch.** **Help → Manual** mit Suche, 16 Kapiteln und der aktuellen Tastenbelegung. Links im Text öffnen Kapitel oder starten Lektionen. **F1** öffnet das Kapitel zum Bereich unter dem Mauszeiger. Die Texte liegen unter `gui/assets/help`.
- **Befehlssuche.** **Strg+Umschalt+P** findet jeden Menüpunkt über einen Teil seines Namens und führt ihn aus.

### Tastenbefehle

**Edit → Key Commands…** (Alt+K) zeigt alle Befehle, sucht darin und belegt sie neu. Die eigene Belegung liegt in `key-commands.json` im Datenordner.

| Taste | Befehl | Taste | Befehl |
| --- | --- | --- | --- |
| Leertaste | Play / Stop | R | Aufnahme |
| Eingabe, 0 | an den Anfang / Stop | C, U | Cycle an/aus, auf Auswahl setzen |
| , und . | einen Takt zurück / vor | K, Umschalt+K | Klick, Count-in |
| Y, I, B, X | Library, Inspector, Smart Controls, Mixer | E, P, Umschalt+P | Editor, Piano Roll, Step Sequencer |
| O, A, G | Browser, Automation, globale Spuren | T | Werkzeugmenü |
| M, S, Strg+Alt+R | Spur stumm, Solo, aufnahmebereit | Strg+M, L | Region stumm, Loop |
| Strg+T, Strg+J | Teilen am Playhead, Verbinden | Strg+R, Strg+D | Region wiederholen, Spur duplizieren |
| Strg+Alt+N / A / S | neue Spuren / Audio / Software-Instrument | Strg+Umschalt+B | Regionen in place bouncen |
| Z, Strg+Pfeile | Einpassen, Zoom | Q | Noten quantisieren |
| Strg+Alt+P, Umschalt+G | Autopunch, Group Clutch | Strg+H, H | Spur ausblenden, ausgeblendete zeigen |
| Umschalt+R | Capture as Recording | /, Umschalt+T | Go to Position, Tap Tempo |
| Strg+K | Musical Typing | Strg+B, Strg+E | Bounce, Quick Export |
| Umschalt+O | Loop-Browser | | |
| Umschalt+N | Note Repeat | Alt+F | Take-Ordner öffnen / schließen |
| Strg+F | Flex Time | Strg+4 | MIDI Transform |
| Strg+Umschalt+D | Track Stack anlegen | 1 bis 9 | Screenset abrufen |
| Alt+L | Pegel- und Lautheitsanzeige | Alt+U | Stimmgerät |
| Strg+Umschalt+P | Befehl suchen | F1 | Hilfe zum Bereich unter dem Mauszeiger |

### Spuren und Regionen

- **Spurarten.** **+** öffnet **New Tracks** für Software-Instrument, Audio oder Drum Kit. Ein Doppelklick auf das farbige Spursymbol öffnet die Auswahl für Symbol und Farbe. **Automatic** stellt das zum Instrument passende Symbol wieder her. Im Spurkopf lassen sich auch Name, Reihenfolge, Mute, Solo, Record, Lautstärke und Panorama ändern.
- **Import.** Audio- und MIDI-Dateien per **File → Import Audio or MIDI…**, Drag-and-drop oder Browser. MIDI-Dateien bringen Noten, Marker, Tempo und Taktart mit. Jede Stimme bekommt eine eigene Spur mit dem passenden Instrument: nach der Angabe in der Datei, sonst nach dem Spurnamen. Installierte Aufnahmen aus der Library haben Vorrang vor den Synthesizer-Klängen. Eine einzelne Stimme, die auf eine Instrumentspur gezogen wird, spielt mit deren Klang.
- **Werkzeuge.** Pointer, Pencil, Eraser, Scissors, Glue, Mute, Fade, Zoom und Marquee. Das zweite Menü legt das Werkzeug für gehaltenes **Strg** fest, voreingestellt ist Marquee. **Alt+Ziehen** kopiert Regionen und dehnt sie an der unteren rechten Ecke zeitlich, **Umschalt+Klick** erweitert die Auswahl.
- **Regionen.** Untere Ecken trimmen, die obere rechte Ecke zieht Loops auf, Griffe setzen Fades. Der Inspector enthält Mute, Loop, nicht-destruktive Quantisierung mit Stärke und Swing, Velocity, Transposition, Gain, Position und Delay. Audioregionen behalten Dauer und Tonhöhe, wenn sich das Projekttempo ändert. Mit **Follow Tempo** im Inspector dehnen sie sich stattdessen mit.
- **Flex Mode.** Der Inspector legt fest, wie eine Audioregion gedehnt und transponiert wird: **Polyphonic** für Akkorde und Mischungen, **Rhythmic** für Schlagzeug, **Monophonic** für eine Stimme mit erhaltenen Formanten, **Tape** wie ein schneller oder langsamer laufendes Band. **Automatic** wählt nach dem Material. Jede Dehnung geht von der ersten Aufnahme aus, mehrfaches Ändern verschlechtert den Klang nicht. Regionen aus älteren Projekten behalten **Classic**.
- **Lineal.** Ziehen im oberen Teil setzt den Cycle-Bereich, ein Klick im unteren Teil den Playhead. Beides wirkt auch bei laufender Wiedergabe. Marker liegen in der Marker-Spur, die Liste dazu steht im Browser unter **Lists**.
- **Abschnitte.** Der Cycle-Bereich markiert einen Abschnitt des Songs. **Repeat Section** (Strg+Alt+D) wiederholt ihn dahinter, **Insert Silence** (Strg+Alt+Z) schafft davor Platz, **Cut Section** (Strg+Alt+X) entfernt ihn und schließt die Lücke. Alle Spuren, Automation, Marker, Akkorde, Tempo und Takt gehen mit.
- **Automation.** Beim Verschieben und Kopieren wandern die Kurven mit den Regionen, **Mix → Move Automation with Regions On/Off** schaltet das ab. **A** zeigt die Kurven. Das Menü im Spurkopf wählt Lautstärke, Panorama oder einen Regler eines Plug-ins dieser Spur. Klick setzt einen Punkt, Ziehen verschiebt ihn, Rechtsklick löscht ihn. Die Lautstärke wird in dB linear interpoliert, 0 dB entspricht dem Spur-Fader. Der Modus im Kanalzug steht auf **Off**, **Read**, **Touch** oder **Latch**. Touch und Latch schreiben Bewegungen von Fader, Panorama und Plug-in-Reglern während der Wiedergabe mit. Touch kehrt beim Loslassen zur alten Kurve zurück, Latch hält den Wert bis zum Stopp. Beim Abspielen folgen Fader und Plug-in-Fenster den Kurven.
- **Akkordspur.** **G** zeigt unter Marker und Tempo die Akkorde. Doppelklick setzt oder ändert einen Akkord, Ziehen verschiebt ihn. **Analyze Chords of MIDI Region** erkennt sie aus den Noten der gewählten Region. Session Players folgen der Akkordspur auf Wunsch, **Match Chord Track** im Piano Roll passt vorhandene Noten an.
- **Tempo einer Aufnahme.** **Adapt Project Tempo to Region** im Regionsmenü erkennt das Tempo der gewählten Audioregion, übernimmt es für das Projekt und legt den ersten Schlag auf das Raster. Dabei entfallen vorhandene Tempowechsel. **Fit Region to Project Tempo** dehnt stattdessen die Region. Schwankt das Tempo der Aufnahme, folgt das Projekt mit Tempowechseln, oder die Schläge der Region rücken mit Flex Time auf das Raster. Erkannt werden 70 bis 180 BPM.
- **Stems.** **Separate into Stems** im Regionsmenü legt Drums, Bass, Voice, Guitar, Piano und Other auf eigene Spuren und schaltet die Region stumm. Zusammen ergeben sie wieder das Original. Was abgewählt ist, kommt zu Other. Die Trennung rechnet ein trainiertes Modell auf dem eigenen Rechner, das einmalig geladen wird (136 MB, Lizenz siehe [THIRD_PARTY.md](THIRD_PARTY.md)). Sie dauert ungefähr so lange wie die Aufnahme und braucht knapp 2 GB Arbeitsspeicher. E-Pianos und Synthesizer landen oft in Other. **Quick** kommt ohne Modell aus, trennt nur Drums, Bass, Voice und Other und lässt mehr von den übrigen Instrumenten stehen.
- **Screensets.** Die Tasten 1 bis 9 rufen Fensteraufteilungen ab. Jede merkt sich Änderungen von selbst, eine unbenutzte Nummer beginnt mit der aktuellen Aufteilung. Siehe **View → Screensets**.
- **Bounce in Place** ersetzt Regionen oder die ganze Spur durch das gerenderte Audio.

### Instrumente und MIDI

- **Instrumente.** Synthesizer, Sampler und Drum Kit. Die **Library** lädt Patches nach Kategorie oder speichert eigene unter **User**. **Smart Controls** zeigen die wichtigsten Klangregler der gewählten Spur, **Edit Instrument…** öffnet alle in einem Fenster, das der gewählten Spur folgt. **Convert to Sampler Track** im Regionsmenü macht aus einer Audioregion ein spielbares Instrument.
- **Synthesizer.** Zwei Oszillatoren mit Sinus, Dreieck, Sägezahn, Rechteck, Rauschen, Wavetable, gezupfter Saite oder angeschlagenem Körper (Holz bis Glas). Dazu Unisono, FM, zwei Filter hintereinander oder nebeneinander, zwei Hüllkurven, zwei LFOs mit Tempo-Sync und bis zu acht freie Modulationen. **Import Wavetable…** im Menü eines Wavetable-Oszillators lädt eigene WAV-Dateien mit 2048 Samples je Schwingung. **Draw Harmonics** im selben Menü öffnet 32 Balken für die Obertöne in vier Stufen, zwischen denen **Position** stufenlos überblendet. Es beginnt mit den Obertönen der bisherigen Wavetable.
- **Loops.** Der Tab **Loops** im Browser (Umschalt+O) enthält 113 eingebaute MIDI-Loops für Drums, Percussion, Bass, Akkorde und Melodie. Sie folgen Tempo und Tonart des Projekts. Ein Klick spielt den Loop, bei laufender Wiedergabe im Takt des Songs. Ziehen oder Doppelklick fügt ihn ein: auf einer passenden Instrumentenspur als Region, sonst als neue Spur mit eigenem Klang. Danach sind es normale Noten.
- **Eigene Loops.** Rechtsklick auf eine Region → **Add to My Loops** behält sie samt Klang der Spur für alle Projekte. **Add Folder…** zeigt die Audiodateien eines Ordners. Das Tempo kommt aus dem Dateinamen (`120bpm`) oder wird erkannt, die Tonart nur aus dem Namen (`F#min`, `Am`). Beim Einfügen passt sich die Datei an das Projekt an. Rechtsklick in der Liste entfernt Loops und Ordner wieder.
- **Sampler.** Die Tastaturkarte zeigt alle Aufnahmen nach Tonhöhe und Anschlagstärke. Ein Klick spielt und wählt eine Aufnahme, darunter lassen sich Start, Ende und Halteschleife mit der Maus ziehen. **Add Samples…** oder Hineinziehen verteilt neue Dateien. Namen wie `Bell_C4_v1_rr2.wav` geben Tonhöhe, Anschlagstufe und Wechselsample an, sonst misst das Programm die Tonhöhe. **Find Loops** sucht Halteschleifen. Im Tab **Synth Layer** lassen sich die Oszillatoren dazumischen. **Granular** im Tab **Filter & Modulation** spielt kurze Stücke rund um eine Stelle der Aufnahme: **Place** wählt sie, **Travel** lässt sie wandern, **Spray** streut die Stücke. Die Tonhöhe ändert sich dabei, das Tempo nicht.
- **Morphen.** **Morph With…** unter der Tastaturkarte verbindet die gewählte Aufnahme mit einer zweiten von bis zu 30 Sekunden. Der Regler **Morph** führt von der einen zur anderen, als Ziel **Morph** auch unter **Modulation**. Die zweite Aufnahme wird auf die Tonhöhe der ersten gestimmt.
- **MIDI-Controller.** Rechtsklick auf einen Regler oder Fader → **Assign MIDI Controller…**, dann am Gerät drehen. **Settings → MIDI Controllers…** (Strg+L) listet und entfernt Zuweisungen. Sie gelten in allen Projekten. Regler des Mixers gehören zu ihrem Zug, Regler von Instrument und Effekten zur gewählten Spur.
- **SFZ-Import.** **Import SFZ…** im Instrument-Menü und im Sampler oder **Import SFZ Instrument…** unter **Sound** lädt Instrumente und Drum Kits mit Anschlagstufen, Wechselsamples, Schleifen, Loslassgeräuschen und Spielweisen. Spielweisen wählt **Articulation** oder die orange markierte Taste. Das Ergebnis liegt als Patch unter **User**. Nicht übernommen werden Effekte, Filterverläufe und eigene Regler der SFZ-Datei.
- **Drum Kit Designer.** **Edit Drum Kit…** in den Smart Controls nimmt ein synthetisches Kit in Audiodateien mit vier Anschlagstufen und je drei Varianten auf und öffnet es zum Bearbeiten. Ein Klick auf ein Pad spielt die Trommel, weiter oben lauter. Lautstärke, Panorama, Stimmung und Dämpfung gelten je Trommel, dazu kommt ein Regler je Mikrofon. Audiodateien lassen sich auf ein Pad ziehen. Namen wie `snare_v2_r1.wav` werden zu Anschlagstufen und Wechselsamples. Fertige Kits samt Mikrofonen lädt der SFZ-Import.
- **MIDI FX.** Der Slot über dem Instrument nimmt bis zu acht Effekte auf: Arpeggiator, Chord Trigger, Transposer (auch auf eine Tonleiter), Velocity Processor, Note Repeater und Randomizer. Sie wirken auf Regionen, die Noten selbst bleiben unverändert. Alle klingen auch beim Live-Spiel. Der Arpeggiator folgt dann dem Raster der laufenden Wiedergabe, im Stand startet ihn der erste Tastendruck. Aufgenommen werden die gespielten Tasten.
- **Piano Roll.** Zeichnen, Verschieben, Längen, Kopieren mit **Alt**, Lasso und Velocity-Spur. **Functions** enthält Time Quantize, Scale Quantize, Transposition, Legato, Humanize, Half/Double Speed und weitere Funktionen. **MIDI Transform…** (Strg+4) wählt Noten nach Tonhöhe, Velocity und Position aus und ändert, markiert oder löscht sie nach einer Regel. Pfeiltasten links/rechts wählen Noten, **Alt+Pfeil** verschiebt oder transponiert sie.
- **Step Sequencer.** Bearbeitet dieselbe MIDI-Region als Raster mit einstellbarer Schrittweite und Musterlänge.
- **Spielen und Aufnehmen.** Musical Typing oder der unter **Settings → MIDI Devices…** gewählte Eingang spielt die ausgewählte Instrumentenspur. Das Haltepedal verlängert die Noten, auch in der Aufnahme. Pitch Bend (±2 Halbtöne), Modulationsrad, Aftertouch und Breath (alle drei Vibrato) sowie Expression (Lautstärke) klingen beim Spielen und werden mit aufgenommen. VST3-Instrumente erhalten jeden Controller einzeln. Drum-Kits reagieren darauf nicht. Im Piano Roll wählt ein Klick auf die Beschriftung der unteren Spur zwischen Velocity, Pitch Bend, Modulation, Aftertouch, Expression und Breath. Kurven zeichnet man dort frei, der Radierer setzt sie auf den Ruhewert. **Note Bend**, **Note Pressure** und **Note Slide** gelten für jede Note einzeln, gezeichnet wird auf die gewählten Noten oder ohne Auswahl auf alle. **MPE** einschalten: **Settings → MIDI Devices… → Keyboard sends MPE**. Dann folgt jede Note ihrem eigenen Finger: Tonhöhe bis ±48 Halbtöne, Druck (Lautstärke und Vibrato), Gleiten (Helligkeit). Arpeggiator, Drum-Kits und der Ausgangskanal für externe Geräte nutzen das nicht. VST3-Instrumente erhalten je Note einen Kanal, wenn im Instrument-Menü **Settings → Send MPE** aktiv ist, HELIX versteht es. MIDI-Dateien mit MPE-Kennung lassen sich lesen und schreiben. **Note Repeat** (Umschalt+N) wiederholt gehaltene Tasten im gewählten Notenwert, die Wiederholungen werden mit aufgenommen. **R** nimmt auf. Eine Aufnahme über einer vorhandenen MIDI-Region ergänzt deren Noten. **Umschalt+R** (Capture as Recording) übernimmt nachträglich, was zur letzten Wiedergabe gespielt wurde.

### Mixer und Plug-ins

- **Kanalzug.** Setting, EQ-Vorschau, Instrument, Audio FX, Sends, Ausgang, Automationsmodus, Panorama, Fader und Peak-Meter. Der Inspector zeigt den Zug der gewählten Spur neben dem Ausgang. 16 Busse mit eigenen Effekten, ein gemeinsamer Hall und der Stereo-Ausgang erscheinen als eigene Züge.
- **Kanalzug je Trommel.** Der Pfeil im Namensschild eines Drum-Kanals klappt eigene Züge für Kick, Snare, Hi-Hat, Toms, Cymbals und Percussion auf, mit EQ, Audio FX, Panorama, Mute, Solo und Fader. Sie laufen danach durch den Zug des Kits. Zugeklappt wirken sie weiter.
- **Step Input** (Strg+Alt+K) schreibt im Stand gespielte Noten am Playhead in die geöffnete Region. Das Raster des Piano Rolls bestimmt ihre Länge, zusammen gehaltene Tasten werden ein Akkord. Strg+Alt+→ setzt eine Pause.
- **Spuralternativen.** **Track Alternatives** im Spurmenü hält bis zu 16 Fassungen der Regionen einer Spur bereit. Kanalzug und Automation gelten für alle.
- **Spuren ausblenden.** **Strg+H** blendet die ausgewählte Spur aus, sie spielt weiter. **H** zeigt ausgeblendete Spuren abgedunkelt an.
- **Gruppen.** Spuren derselben Gruppe (Slot **Group** im Kanalzug oder Spurmenü, acht Gruppen) teilen Faderbewegungen, Mute und Solo. **Umschalt+G** setzt die Gruppen vorübergehend außer Kraft.
- **VCA-Fader.** Der Slot im Kanalzug ordnet eine Spur einem VCA zu. Sein Fader und sein Mute im Mixer wirken auf alle zugeordneten Spuren, deren eigene Fader bleiben stehen.
- **Pegel und Lautheit** (Alt+L) zeigt Spektrum, Lautheit nach ITU-R BS.1770 (Momentary, Short-term, Integrated), True Peak und Korrelation des Stereo-Ausgangs während der Wiedergabe.
- **Stimmgerät** (Alt+U) zeigt Ton, Frequenz und Abweichung am Eingang, der im Aufnahmepanel scharfgeschaltet ist.
- **Plug-in-Fenster.** Ein Klick auf einen Slot öffnet das Plug-in, bei leerem Slot die Auswahl. Kanalzug-Einstellungen lassen sich laden, speichern, kopieren und einfügen, 42 sind eingebaut.
- **Modelle.** Knöpfe oben im Fenster wechseln den Charakter: Compressor **Clean**, **FET**, **Opto** und **Bus**; Reverb **Room**, **Hall**, **Plate** und **Chamber**; Vintage EQ **British**, **American** und **Tube**; Stereo Delay **Digital**, **Tape** und **Analog**; Guitar Amp **Clean**, **Crunch**, **Lead** und **Bass**. **Classic** ist der Hall älterer Projekte.
- **Weitere Effekte.** Multiband Compressor, De-Esser, Transient Shaper und Auto Filter. Das Stereo Delay folgt mit **Left Note** und **Right Note** dem Songtempo, **Ping-Pong** wechselt die Seiten.
- **Anzeigen.** Während der Wiedergabe zeigt der Channel EQ das Spektrum hinter der Kurve, Dynamikeffekte zeigen die Pegelminderung in dB.
- **Pre Fader.** Im Menü eines Sends. Der Send behält seinen Pegel, wenn sich der Fader der Spur bewegt. Der Slot zeigt dann **Pre**.
- **Hardware Insert** (**Utility**) schickt die Spur aus einem weiteren Ausgangspaar der Soundkarte durch ein externes Gerät und holt sie über einen Eingang zurück. Vorher unter **Settings → Audio** bei **Hardware inserts** den Eingang wählen. **Measure** misst die Laufzeit mit einem Klick, die anderen Spuren warten so lange. Ein Export rechnet schneller als Echtzeit und braucht deshalb eine Aufnahme des Rückwegs. Mit einem echten Gerät ist das noch nicht geprüft.
- **Side Chain.** Compressor, Noise Gate, Auto Filter und VST3-Plug-ins mit Side-Chain-Eingang hören auf Wunsch auf eine andere Spur, etwa um Musik unter Sprache abzusenken. Bei den eingebauten Effekten steht die Wahl im Plug-in-Fenster, bei VST3-Plug-ins im Menü des Slots. Das Signal wird vor dem Fader abgegriffen, die Quelle darf also stumm sein.
- **MIDI Learn.** Rechtsklick auf Fader, Pan, Mute, Solo, Master-Lautstärke, Transport-Buttons oder Smart Controls verknüpft einen Hardware-MIDI-CC-Regler oder Taster. Die Belegung liegt in `midi-learn.json`, **Mix → Clear All MIDI Mappings** löscht sie wieder. [Details](docs/midi-learn.md).
- Änderungen an Reglern, Regionen und Effekten wirken bei laufender Wiedergabe.  Eine Reglerbewegung ist ein Undo-Schritt.

### Audiogeräte und Wiedergabe

**Settings → Audio…** wählt Ausgang und Puffergröße. Kleine Puffer verkürzen die Verzögerung beim Spielen, bei Knacksern den Puffer vergrößern. Unten stehen Gerät, Verzögerung, Auslastung und Aussetzer. Bei Interfaces mit mehreren Ausgängen erscheint die Wahl des Paars, bei ASIO zusätzlich **Control Panel…**. Übernehmen stoppt die Wiedergabe und schaltet die Aufnahmebereitschaft aus.

Ohne eigene Wahl nutzt Windows die WASAPI-Betriebsart mit niedriger Latenz. Für Interfaces wie Focusrite den ASIO-Treiber des Herstellers installieren und hier auswählen. Ein- und Ausgang müssen denselben Treiber verwenden. Unter Linux stehen ALSA und JACK bereit, MIDI läuft über den ALSA-Sequencer.

Fällt das Audiogerät aus oder ändert sich seine Abtastrate, hält das Programm an, meldet es und behält die Aufnahme bis dahin. Nach einem Absturz bietet der nächste Start unterbrochene Aufnahmen auf neuen Spuren an.

**Recording correction** ergänzt die vom Treiber gemeldete Verzögerung um einen Messwert in Samples. **Measure…** ermittelt ihn: Es spielt etwa 15 Sekunden lang Klicks ab und nimmt sie mit dem Eingang aus dem Aufnahmepanel auf. Nach einem Wechsel von Gerät oder Puffer neu messen. Die Einstellungen liegen lokal in `audio-settings.json`.

### Aufgenommene Instrumente

139 Instrumente und Kits gehören als Samples zum Paket. Die meisten sind Aufnahmen aus [FreePats](https://freepats.zenvoid.org), [VCSL](https://github.com/sgossner/VCSL), [VSCO 2](https://github.com/sgossner/VSCO-2-CE), [Virtuosity Drums](https://github.com/sfzinstruments/virtuosity_drums) und weiteren freien Sammlungen. Orgeln, Clavinet, 808-Bässe, Panflöte und Ähnliches rechnen die Modelle in `packaging_hooks/modelled_sounds.py` beim Bauen. Beim Start aus dem Quelltext erzeugt `python packaging_hooks/default_sounds.py` sie im Ordner `default-sounds` (rund 200 MB), ohne ihn klingen dort die berechneten Klänge.

Die **Library** bietet 55 Instrumente und zwei Drum Kits aus freien Aufnahmen zum Nachladen an, unter anderem aus Salamander Grand Piano, VSCO 2 Community Edition und Versilian Community Sample Library. Sie stehen abgeblendet in den Kategorien **Piano**, **Keys**, **Bass**, **Guitar**, **Strings**, **Winds & Brass**, **Mallets** und **Drum Kit**. Vorlagen, Loops und MIDI-Import verwenden sie. Solange eines fehlt, spielt der ähnlichste Klang von FM Six oder Vintage Keys (`SUBSTITUTES` in `services/sound_library.py`). Ein Klick nennt Quelle, Lizenz und Größe (2 bis 712 MB) und bietet den Download an. Geladen wird nur, was das Instrument braucht. Beim ersten Einsatz entpackt das Programm die Aufnahmen, die Statusleiste zeigt es an. Das braucht ein Mehrfaches der Downloadgröße, beim Salamander Grand Piano rund 2,6 GB zusätzlich. Rechtsklick → **Delete Download…** gibt den Platz wieder frei. Beim Beenden kürzt das Programm den Zwischenspeicher auf 20 GB, zuletzt Benutztes bleibt.

**Settings → Sound Library…** oder der Knopf unten in der Library lädt alle 57 auf einmal (6 GB) oder eine Auswahl. Beim ersten Start bietet das Programm das von sich aus an. Die Downloads laufen im Hintergrund, **Stop** hält sie an, nach einem Neustart gehen unterbrochene weiter.

Die meisten Sets sind gemeinfrei (CC0). Salamander Grand Piano, Rhodes Piano, Wurlitzer Piano, Pianet und Electric Grand Piano verlangen bei Veröffentlichungen eine Namensnennung (CC BY). Der Text dazu steht unten im Tab **Samples**. Alle Quellen nennt [THIRD_PARTY.md](THIRD_PARTY.md).

### Drum Kits

**Library → Drum Kit** enthält neben den synthetischen Kits zwei aufgenommene Sets: **Virtuosity Drums** (293 MB) und **Big Rusty Drums** (418 MB), beide CC0. Ein Klick auf ein noch nicht geladenes Set bietet den Download an. Er läuft im Hintergrund und zeigt den Fortschritt in der Liste, ein weiterer Klick hält ihn an. Fertige Dateien bleiben für das nächste Mal erhalten. Danach stehen sie auch unter **New Tracks → Drum Kit**. Beim ersten Einsatz entpackt das Programm die Aufnahmen im Hintergrund. Das belegt einmalig rund 1,7 beziehungsweise 3,9 GB neben der Sample-Bibliothek. Eigene Kits lassen sich als SFZ importieren.

### VST3-Plug-ins

**Sound → Euclidean Drone…**, **Vault Resonance…**, **Slice Sampler…**, **Material Resonator…**, **Vintage Keys…**, **Drum Synth…**, **FM Six…**, **Analog Five…** und **HELIX…** laden jeweils ein mitgeliefertes VST3-Instrument auf einer neuen Spur. Im Sound Designer genügt ein Doppelklick unter **VST3 Instruments**. Ein passender Entwurf liefert die Startwerte. Der Instrumentenslot öffnet den Editor erneut. Die Bundles lassen sich auch in anderen Hosts verwenden. [Bedienung, Übernahme von Presets und Build](docs/vst3-instrumente.md).

**Tapemouth VST3** im Menü eines Insert-Slots enthält 21 eigene Effekte, nach Aufgabe sortiert: **Voice Tuner** stimmt Gesang und fügt Begleitstimmen hinzu, **Chord Vocoder** lässt eine Stimme durch Akkorde oder eine andere Spur sprechen, **Beat Bender** wiederholt, dreht und stoppt den Beat in Schritten, **Resonance Tamer** senkt pfeifende und harte Frequenzen ab, **Track Unmasker** macht per Side Chain Platz für eine andere Spur. **Linear EQ**, **Multi Dynamics**, **Master Limiter** und **Stereo Field** sind für Mischung und Mastering, **Colour Drive**, **Low and Air** und **Stompboxes** für Klangfarbe, **Tap Delay**, **Ensemble**, **Ring Shifter** und **Motion FX** für Echos und Bewegung. **Vocal Rider** hält Stimmen gleich laut, **Mastering Assistant** stellt den fertigen Mix ein, **Phase Align** bringt zwei Mikrofone in Deckung, **Audio Repair** reinigt Aufnahmen, **Script FX** rechnet eigene Formeln. [Bedienung](docs/vst3-instrumente.md#effekte).

**VST3 / AU** im Menü eines Insert-Slots oder des Instrument-Slots fügt ein Plug-in ein, sein Fenster öffnet sich von selbst. Plug-ins stehen in der gewünschten Reihenfolge zwischen den eingebauten Effekten, auf Spuren, Trommelzügen, Bussen und dem Stereo-Ausgang, bis zu 16 je Zug. Ziehen verschiebt sie, mit Alt entsteht eine Kopie. Sie hören Tempo und Position des Songs. Alle Einstellungen werden im Projekt gespeichert. Nur Plug-ins aus vertrauenswürdiger Quelle verwenden, denn sie führen eigenen Code aus.

- **Automation.** Jeder Regler eines Plug-ins steht im Menü des Spurkopfs zur Wahl. In **Touch** und **Latch** schreiben Bewegungen im Plug-in-Fenster die Kurve. **Last Touched** zeigt den zuletzt bewegten Regler.
- **Settings** im Slot-Menü lädt die Werkseinstellungen des Plug-ins und speichert eigene.
- **Instrumente mit mehreren Ausgängen** klingen zusammen im Zug ihrer Spur. Der Pfeil neben dem Spurnamen im Mixer öffnet je Ausgang einen eigenen Zug mit Fader, Panorama, Mute, Solo und Effekten. Welcher Klang auf welchem Ausgang liegt, legt das Plug-in fest. Ausgänge, die es selbst ausgeschaltet lässt, wiederholen oft den Hauptausgang, ihre Züge sind deshalb zu Beginn stumm.

**Settings → Plug-in Manager…** durchsucht die üblichen VST3-Ordner und eigene Ordner. Der Haken vor einem Plug-in erlaubt oder sperrt es. Die Suche läuft in einem eigenen Prozess: Stürzt ein Plug-in dabei ab, wird nur dieses gesperrt. Stürzt die Engine beim Spielen in einem Plug-in ab, nennt das Programm es und bietet an, es zu sperren und weiterzumachen. Das Projekt bleibt offen.

### Audioaufnahme

**Alt+R** öffnet das Aufnahmepanel mit Gerät und Kanal. **R** im Spurkopf schaltet die Spur aufnahmebereit, **Record** in der Control Bar startet, bei aktivem Count-in nach einem Vorzähler. Aufnahmen werden blockweise als PCM-24-WAV geschrieben und um die Geräteverzögerung versetzt abgelegt. **CLIP** markiert einen übersteuerten Eingang.

- **Multitrack…** erscheint im Aufnahmepanel. Bei mindestens zwei Eingängen lassen sich bis zu 16 Mono- oder Stereosignale desselben Geräts getrennten Audiospuren zuordnen. Als Ziel eine vorhandene Spur oder **New audio track** wählen. **Off** lässt den Eingang frei. **Arm Tracks** zeigt die Zuordnung mit einzelnen Pegeln. **R** startet und stoppt die gemeinsame Aufnahme. Cycle und Autopunch gelten für alle Ziele. Einmal **Strg+Z** nimmt die gesamte Aufnahme zurück.
- **Monitor input** vor dem Scharfschalten aktivieren, um den Eingang durch die Plug-ins und den Fader seiner Spur zu hören. Dafür Kopfhörer verwenden und das direkte Mithören am Interface gegebenenfalls abschalten. **Disarm** schaltet das Mithören wieder aus.
- **Takes.** Eine Aufnahme über einer vorhandenen Audioregion ersetzt sie nicht, beide werden Takes derselben Region. Bei aktivem Cycle entsteht je Durchlauf ein Take. **[2/3]** im Regionstitel heißt: Take 2 von 3 klingt. Eine Region fasst 32 Takes, danach entfällt der älteste, der nicht klingt.
- **Autopunch** (Strg+Alt+P) nimmt nur im roten Punch-Bereich auf. Er liegt im Lineal unter dem gelben Cycle-Streifen, beginnt mit dessen Grenzen und lässt sich getrennt ziehen. Ein Klick darauf schaltet Autopunch aus. Die Aufnahme beginnt am Playhead und wird nicht wiederholt. Das gilt auch für MIDI.
- **Comping.** Das Dreieck im Regionstitel oder **Alt+F** klappt alle Takes unter der Spur auf. Ziehen über einen Take übernimmt diesen Abschnitt, ein Klick die ganze Passage. Der klingende Take ist farbig. **Takes** im Regionsmenü wählt den Take ohne Aufklappen. Liegt ein Marquee-Bereich auf der Region, wechselt nur dieser Abschnitt, die Nähte bekommen fünf Millisekunden Fade. **Flatten** behält nur das Hörbare, **Unpack to New Tracks** legt die anderen Takes auf stumme Spuren.

### Wellenform-Editor

Doppelklick auf eine Audioregion oder **E** öffnet den Editor. **Start sample** ist der erste ausgewählte Frame der Quelldatei, **End boundary** der erste Frame nach der Auswahl. Alle Bearbeitungen sind Schritte im Projekt, die Quelldatei bleibt erhalten.

- **Zero Crossing** verschiebt die Auswahlgrenzen zu nahen Vorzeichenwechseln. **Silence**, **Reverse** und **Normalize** (−1 dBFS) bearbeiten die Auswahl, **Trim** behält sie an ihrer Position. **Audition** spielt sie vor Fades und Spureffekten ab.
- **Noise Reduction.** 50 Millisekunden bis zehn Sekunden Hintergrundgeräusch auswählen und als Rauschprofil übernehmen, dann den Abschnitt markieren, mit **Amount…** die maximale Absenkung wählen und **Apply to Selection** ausführen. **Preview Reduction** spielt bis zu acht Sekunden vor.
- **Slice / Loop → Auto Slice…** sucht Treffer nach Schwelle, Vorlauf, Nachlauf und Mindestabstand. **Create Slices** ersetzt den Bereich durch die angehakten Clips, **Send to Sampler** übernimmt sie als Pads.
- **Slice / Loop → Loop Editor…** stellt Start, Ende und Crossfade samplegenau ein. **Save Loop** speichert am Clip, **Export Loop WAV…** schreibt einen Zyklus. Der Crossfade verkürzt den Zyklus um die Überblendungsdauer. Die WAV enthält den Clip vor Spur-FX und Master-Fades.

### Projekte und Export

- **Save** (Strg+S) schreibt in die geöffnete `.afproj`, **Save As…** fragt nach einem Namen. **Open Recent** listet die letzten Projekte. Ungesicherte Änderungen stehen im Fenstertitel und werden jede Minute gesichert. Nach einem Absturz bietet Tapemouth die Sicherung beim nächsten Start an. Mehrere offene Fenster sichern getrennt. Die Audiodateien liegen in der lokalen Sample-Bibliothek und nicht im Projekt.
- **File → Export Project with Audio…** sammelt Projekt und referenzierte Audiodateien in einer `.afpack`. Dazu gehören alternative Takes und Spurfassungen, Live-Loops-Zellen, Sampler, Slice-Kits, Sample-Pools und Impulsantworten. Jede Quelle ist nur einmal enthalten. Der Export enthält ganze Quelldateien, auch die weggeschnittenen Teile. Plug-in-Dateien, die lokale Registrierung, Zugangsdaten und externe Anbietercaches bleiben auf dem Rechner. Vor der Weitergabe bei Bedarf die Spur als Audio bouncen. Grenzen sind 4096 Quellen, 64 MiB Projektdaten und insgesamt 8 GiB Nutzdaten.
- **File → Open Project…** öffnet ein Paket als eigenständige Kopie. Tapemouth überprüft Prüfsummen und Audio vor der Übernahme in die lokale Bibliothek. Vorhandene Namen bleiben erhalten. **Strg+S** legt beim ersten Speichern eine neue `.afproj` an. Das ursprüngliche Paket bleibt erhalten.
- **File → Bounce Project…** (Strg+B) schreibt Mix, gewählte Spur oder alle Spuren als WAV, FLAC, MP3 oder Ogg Vorbis, wahlweise nur den Cycle-Bereich. Normalisierung, Dithering und Effektfahne stehen im Dialog. **Quick Export…** (Strg+E) nutzt die Einstellungen aus **Quick Export Settings…**. **Export MIDI File…** schreibt Noten, Marker, Tempo und Taktart.
- Ein Arrangement fasst 128 Spuren mit je 256 Regionen, eine MIDI-Region 8192 Noten. Quelldateien und einzelne Aufnahmen sind auf zwei Stunden begrenzt, bei 96 kHz auf eine.

### Studio

**Tracks → Studio** steht direkt über den Spuren neben **View**. Zum Ausprobieren [Embers](demo/embers_studio.afproj) mit **File → Open…** laden und die Leertaste drücken. **G** zeigt in Takt 5 den Wechsel von 112 BPM und 4/4 auf 132 BPM und 3/4. Das Projekt enthält vier Spuren, zwei Live-Loops-Szenen, einen Rhythmus-Stack und zwei Raumklangobjekte. Alle Klänge entstehen lokal.

Zum Start mit einem leeren Projekt unter **Session Players** vier Takte erzeugen und abspielen. Die Bearbeitung in Studio stoppt die Wiedergabe. Änderungen am Arrangement lassen sich rückgängig machen.

- **Tempo Track & Time Signatures** zeigt beide Spuren als gemeinsame Liste. Mit **At** die Position in Viertelnoten ab Projektbeginn wählen. Für einen Wechsel am Anfang von Takt 3 in 4/4 also 8 eingeben. **BPM** und **Meter** einzeln oder zusammen setzen, mit **Set change** weitere Einträge vorbereiten und mit **Save Map** übernehmen. Ein Taktwechsel schließt den vorigen Takt ab. **G** zeigt die globale Spur, ein Doppelklick öffnet die betreffende Stelle. Das LCD bearbeitet den gerade gültigen Wert. Das Tempo springt am jeweiligen Punkt, mit **Glide** gleitet es bis zum nächsten. Zum Einlesen einer ganzen MIDI-Tempokarte die Datei in ein leeres Arrangement importieren.
- **Session Players** erzeugt editierbare MIDI-Regionen ab dem aktuellen Takt. Drums, Bass und Keys lassen sich einzeln wählen. Die Ziffern 1 bis 7 geben die Akkordstufen der Projekttonart an, je eine pro Takt. Stil, Intensität und Variation steuern das Muster. Bei gleichen Einstellungen entsteht dieselbe Begleitung.
- **Live Loops** speichert acht Szenen. Pro Spur eine Region auswählen, eine Spalte anklicken und **Copy Selection to Column** drücken. Die Zellen sind unabhängige Kopien. Auf einen Spaltenkopf klicken, um eine Szene zu starten. Ein Doppelklick schaltet eine einzelne Zelle dazu oder ab. Grün zeigt laufende Zellen, Gelb die Vorbereitung. Der nächste fertige Mix startet am Ende des gewählten Zyklus von 1 bis 16 Takten. Kurze Regionen wiederholen sich, lange enden an der Zyklusgrenze. **Insert into Tracks** fügt die Kombination am Anfang des gewählten Takts ein.
- **Track Stacks** bündelt die angehakten Spuren über einen der 16 Busse. Der Ausgang dieser Spuren wechselt auf den gewählten Bus. Fader, Mute und Effekte der Summe stehen im Mixer. Die Leiste über den Spuren klappt Stacks auf und zu. Ein Stack lässt sich wie eine Spur anhaken und liegt dann in einem anderen Stack. Im Mixer wählt der Ausgang eines Busses einen anderen Bus. **Dissolve Stack** führt die Mitglieder in den äußeren Stack oder auf Stereo Out zurück. Vorhandene Sends und Bus-Effekte bleiben erhalten.
- **Flex Time** (Strg+F) verschiebt Schläge innerhalb einer Audioregion, die Tonhöhe bleibt. **Q** auf einer Audioregion öffnet dasselbe Fenster. Marker werden erkannt, gezogen oder quantisiert. Solange Flex Time aktiv ist, sind Schnitte im Wellenform-Editor gesperrt.
- **Flex Pitch** analysiert eine ausgewählte einstimmige Audioregion. Für jede erkannte Note lässt sich die Verschiebung in Halbtönen einstellen. **Nearest note** rundet auf Halbtöne, **Project key** auf die Tonleiter. **Audition** spielt die korrigierte Note vor den übrigen Regionseffekten ab. Die Quelldatei bleibt unverändert. Akkorde und gemischte Aufnahmen sind für die Analyse ungeeignet.
- **Score** zeigt einen Durchlauf der gewählten MIDI-Region mit Taktwechseln, Akkorden und Haltebögen. Der Notensatz nutzt ein 32stel-Raster. Über **Piano Roll** lassen sich die Noten ändern. Danach **Score** erneut öffnen. **Save PDF** erzeugt Druckseiten, **Save MusicXML** eine Datei für Notensatzprogramme.
- **Audio Units** als `.component` benötigen macOS, VST2 wird nicht geladen. Fehlt ein Plug-in auf einem anderen Rechner, meldet das Programm **is not installed here**: im Slot das Plug-in gleichen Namens wählen, die Projekteinstellungen bleiben erhalten. Alternativ den Slot mit **Bypass** umgehen. Die lokale Registrierung liegt in `local-plugins.json` im Datenordner.
- **Spatial Audio · Atmos / ADM** weist jeder Spur einen Kanal des 7.1.2-Betts oder eine feste Objektposition zu. Für Objekte die Reihe wählen, im Raum ziehen und die Höhe einstellen. Einzelkanäle und Objekte verwenden die Monosumme nach dem Spurfader und müssen direkt zum Ausgang geroutet sein. Die übrigen Spuren, Busse und Sends landen mit den Stereo-Out-Effekten auf L/R. Die normale Vorschau bleibt stereo. **Export 7.1.4** schreibt eine Lautsprecherfassung in der Reihenfolge L, R, C, LFE, hinten L/R, seitlich L/R, oben vorne L/R, oben hinten L/R. **Export ADM BWF** schreibt das Bett und die einzelnen Objekte mit Positionsdaten als Broadcast-WAV. Beide Exporte verwenden 48 kHz und 24 Bit PCM. Bei Übersteuerung die Pegel absenken. Der ADM-Export dient dem Austausch. Proprietäre Dolby-Metadaten, Dolby-Atmos-Encoding und eine Abnahme im Dolby Renderer gehören nicht dazu.

Den Funktionsvergleich enthält [LOGIC_VERGLEICH.md](LOGIC_VERGLEICH.md). Video bleibt außerhalb des Funktionsumfangs.

### Effekt-Racks

- **Impact Designer** kombiniert Sättigung, EQ und kurze Raumreflexionen. **Spectral Space** verbindet Hochpass, Chorus, Shimmer und Stereobreite. **Broken Tape** kombiniert Sättigung, Flanger, Bitcrusher und gefiltertes Delay. Jedes Rack hat drei Makros und Dry/Wet. Racks stehen in den Audio-FX-Slots und in den Effektlisten von Layer und Sound (**Add Rack**).
- **Edit Effect Chain…** im Spur- oder Setting-Menü und **Region Effects…** im Regionsmenü öffnen die ganze Kette mit **A · Dry** / **B · Effects**, `.affx`-Dateien und **Automate Selected Rack…**. Dry/Wet folgt der Kurve samplegenau, Makros überblenden die an den Stützpunkten berechneten Klänge.

### Editierbare Generator-Clips

**Add Current Sound Designer Sound** im Kontextmenü einer Audiospur — oder **To Tracks** (Strg+Umschalt+T) direkt im Sound Designer — legt am Playhead eine berechnete Region mit ihrem Sound-Rezept ab. Doppelklick auf eine entsperrte Generator-Region öffnet den gespeicherten Sound. Während der Wiedergabe öffnet sich ein Editor im Arrangement mit Vorschau. **Update from Sound Designer** im Inspector berechnet die Region aus dem aktuellen Sound neu und behält Position, Fades und passende Bearbeitungsschritte. **Freeze Generator** sperrt die Neuberechnung bis **Unfreeze Generator**. Der Wellenform-Editor bleibt über **E** erreichbar.

### Slice Sampler und Material Resonator

- **Sound → Offline Recipes → Slice Sampler…** öffnet 16 Pads auf MIDI-Noten 36–51. Aus **Auto Slice → Send to Sampler** werden bis zu 16 ausgewählte Treffer als Pads übernommen. Jedes Pad kann bis zu acht rotierende Sample-Varianten und ein Euclidean-Pattern verwenden. **Enable MIDI In** öffnet das konfigurierte Eingabegerät, **Preview Pattern** wiederholt das Pattern, **Add Pattern to Tracks** übernimmt einen editierbaren Pattern-Clip ab Playhead. Doppelklick öffnet das Kit zur Bearbeitung, **Update Pattern** setzt die neue Fassung an derselben Position ein. `.afkit` speichert die Pad-Einstellungen und Referenzen zur lokalen Sample-Bibliothek.
- **Sound → Offline Recipes → Material Resonator…** erzeugt Holz-, Stein-, Glas- und Metallklänge aus einer kurzen Rauschanregung. Frequenz, Material, Dämpfung und Größe ändern das Resonanzverhalten. Derselbe Resonator steht unter **Add Rack → Material Resonator** für Samples, Clips, Layer und Spuren bereit. Über die lokale API heißt das Generator-Rezept `material-resonator`.

### Sound Designer

- **Generatoren.** **ARPG Sound Recipes** bündelt die 34 Klangrezepte für Waffen, Magie, Kreaturen, Impacts und Umgebungen. Doppelklick oder **Configure Recipe…** öffnet die Kategorie-, Rezept- und Parameterauswahl. Die Generatorsuche findet weiterhin einzelne Rezepte und wählt beim Öffnen den ersten Treffer im Katalog aus. Die FM-, Noise- und Hybrid-Vorlagen haben eigene Einträge. Bei der Wahl einer Drone-Generatorquelle öffnet **ARPG Sound Recipes** denselben Katalog.
- **Layer.** Der Rack-Editor unterstützt bis zu 16 FM-, additive, subtraktive, Noise-, Granular- und Sample-Layer. Der Inspektor bearbeitet Gain, Pan, Pitch, Offset, ADSR, Mute/Solo, Filter, Modulation und Effektketten. Der Sound-Inspektor enthält den Master-Bus und die Randomisierung.
- **Samples.** WAV, AIFF, FLAC, Ogg Vorbis und MP3 mit 1–2 Kanälen, 8–192 kHz, höchstens 30 Sekunden und 64 MiB. Der Import kopiert die Originalbytes. Das Menü **Sound** bietet unter **Sample Library** und **Source of Selected Layer** Bibliothek, Quellvorschau und Quellwechsel. Der Sample-Layer unterstützt Trim, Reverse, Loop, Pitch, unabhängiges Time-Stretching (0,5–2×), zufälligen Start und Fades. Granular-Layer können Samples oder eine synthetische Quelle verwenden.
- **Vorschau.** **Render** (Strg+R) aktualisiert Wellenform und Spektrum. Play in der Control Bar oder die **Leertaste** rendert und spielt den aktuellen Sound ab. Änderungen im lokalen Sound- und Layer-Inspector werden währenddessen im Hintergrund berechnet und am laufenden Playhead übernommen. Der **Cycle**-Schalter wiederholt die Vorschau, etwa beim Einstellen kurzer Impacts. Lange Renders und aufwendige Effektketten brauchen länger für die Aktualisierung. Das Spektrum folgt dem Playhead. **Replay** spielt die letzte Vorschau erneut. **Sound → Capture A for Comparison / Play A** friert eine A-Version ein. Play spielt B ab.
- **Presets und Projekte.** **Save Preset** (Strg+Alt+P) erstellt eine neue unveränderliche Revision. Über das Menü **Sound** lassen sich Vorgänger vergleichen oder unabhängige Kopien speichern. Undo/Redo gruppiert Parameteränderungen zwischen Editoraktionen.
- **Export.** Der WAV-Inspektor bietet 44,1/48/96 kHz, PCM 16/24 Bit oder Float 32 Bit, Mono/Stereo, Peak- oder optionale LUFS-Normalisierung, Master-Fades, bis zu fünf Sekunden zusätzlicher Effektfahne, PCM-Dither und JSON-Sidecars. **File → Batch Export Sound Variants…** exportiert bis zu 50 Varianten mit Fortschritt und Abbruch. Godot-Modus erzeugt kategorisierte PCM-16-WAVs mit Metadaten und behält die gewählte Kanalzahl bei. Godot importiert diese als WAV-Assets. Siehe [Godot-Dokumentation zum Audioimport](https://docs.godotengine.org/en/4.4/tutorials/assets_pipeline/importing_audio_samples.html).
- **Jobs.** **File → Render Jobs…** zeigt einen Schnappschuss der Desktop-Jobs und der laufenden lokalen API. Abbruch greift an Rendergrenzen zwischen Layern, Effekten und Varianten. Bereits fertiggestellte Assets bleiben verfügbar.

Die gemeinsame Ablage liegt unter `%LOCALAPPDATA%\AetherForgeAudio`. Mit `AETHERFORGE_DATA` lässt sich ein anderer Ordner setzen. Darunter liegen `presets`, `samples`, `assets` und `exports`. Verwaltete WAV-Dateien bleiben über Asset-ID, Preset-ID und SHA-256 nachvollziehbar. Bei einem eigenen Exportziel wird zusätzlich eine Kopie geschrieben.

## Euclidean Drone

**Sound → Offline Recipes → Euclidean Drone…** öffnet den Rhythmusgenerator. Ein neuer Sound startet mit einem 16-Sekunden-Zyklus und **Magical Ambience** als Quelle. Im Tab **Rhythms** zeigt jede Modulation ihr Treffer-Muster. **Preview Loop** hört den Entwurf als Schleife ab. **Use in Sound Designer** übernimmt ihn in die Layer-Ansicht für weitere Bearbeitung, Presets und Export. Über **Edit Euclidean Rhythms…** lässt sich ein vorhandener Drone-Layer direkt aus dem Inspector im selben Modul öffnen.

Im Sound Designer lässt sich über **Sound → Source of Selected Layer → Generator (Drone)…** ein anderes lokales Rezept wählen und konfigurieren. Tapemouth rendert das Rezept mit dem im Layer angezeigten **Source seed** bei jeder Vorschau und jedem Export. Projekt, Preset und API-Spezifikation speichern Generator-ID, Rezeptparameter und Seed gemeinsam mit der Drone.

- **Sound → Source of Selected Layer → Rendered Preset…** rendert einen gespeicherten lokalen Sound inklusive Layerkette und Master-Bus in die Sample-Bibliothek. **Exported Asset…** übernimmt ein vorhandenes WAV. **Sound → Sample Library → Render Current Sound to Library** legt die aktuelle Mischung als neues Sample ab und lässt sich auch für einen fertig bearbeiteten Drone-Sound verwenden.
- Die Sample-Bibliothek, eigene WAV-, AIFF- und FLAC-Dateien sowie das synthetische Pad stehen als weitere Quellen zur Wahl. **Start**, **End**, **Reverse** und **Crossfade** bearbeiten den Quellbereich. Grain Size, Density, Position, Pitch Spread, Pan Spread und Grain Envelope bestimmen den Grundklang.
- **A** moduliert die Cutoff-Frequenz des normalen **Filter**-Blocks in Oktaven. Lowpass, Highpass und Bandpass arbeiten mit einstellbarer Resonanz und einem optionalen Filter-LFO. **B** verändert die Grain-Textur, **C** biegt die Tonhöhe vorhandener Grains, **D** transponiert neu erzeugte Grains über eine editierbare Intervallfolge. **Steps**, **Hits** und **Rotate** stehen pro Spur zur Verfügung. Null Treffer deaktivieren die jeweilige Rhythmusmodulation.
- ADSR, Mixer, Tremolo, Layer- und Master-Effekte verwenden den regulären Tapemouth-Signalweg. Hall steht im Effekt-Rack. Ohne zusätzliche WAV-Effektfahne laufen Hall, Delay und Faltung auf dem Master und auf Layern ohne Offset über den Schleifenanfang weiter. Randomisierungsregeln können auch Rhythmusfelder ansprechen, zum Beispiel `layers.0.rhythms.filter.rotation`.

**Preview Loop** wiederholt den aktuellen Stand bis **Stop**. Änderungen an Rhythmus und Klang werden in die laufende Schleife eingeblendet. Die Zyklusdauer beträgt bis zu 30 Sekunden. **Export WAV** speichert mit Standard-WAV-Einstellungen einen Durchlauf. Für eine Generatorquelle enthält der Layer in einer API-Anfrage `generated_source`, zum Beispiel `{"generator":"wind","parameters":{"duration":2},"seed":3}`. Für eine Bibliotheksquelle `generated_source` auf `null` setzen und `sample_id` oder `sample_pool` verwenden. Die editierbaren Standardwerte stehen unter `/api/v1/generators/euclidean-drone/schema`.

## Klänge nachbauen

`audio/imitation.py` misst einen Klang und baut ihn rein synthetisch neu auf. `analyze` erfasst Lautstärke, Grundton, Harmonische, Teiltöne und Bandenergie über die Zeit und richtet sie am lautesten Moment aus. `morph` mittelt mehrere Klänge. `imitate` erzeugt daraus Layer, rendert, vergleicht und korrigiert in mehreren Durchläufen. Das Ergebnis ist eine normale SoundSpecification aus Kurven und Zahlen ohne Audiodaten der Quelle.

- **Teilton-Bank (`partial_bank`).** Bis zu 32 Sinustöne mit eigener Frequenz- und Pegelkurve.
- **Band-Rauschen (`band_noise`).** Gefiltertes Rauschen mit einer RMS-Pegelkurve je Band. Fenster 256 folgt Anschlägen, Fenster 1024 löst tiefe Bänder auf.
- **Waveshaper (`shaper`).** Ein Sinus durch eine Chebyshev-Kennlinie setzt jede Harmonische direkt. Weniger Drive klingt dunkler.

`Detail` begrenzt Blöcke, Harmonische, Teiltöne, Bänder und Kurvenpunkte. `FULL` folgt der Quelle so genau wie möglich, `COARSE` ergibt eine grobe Skizze. Die Layer lassen sich im Desktop bearbeiten, aber dort nicht neu anlegen, weil sie aus der Analyse entstehen. Die Quelle ist auf ihre Abtastrate begrenzt: Eine Aufnahme mit 22 kHz liefert nichts oberhalb von 11 kHz.

## REST-API und externe Clients

`/openapi.json` liefert die Endpunkte und Modelle offline. Fachliche Pfade beginnen mit `/api/v1`.

| Methode | Pfad | Ergebnis |
| --- | --- | --- |
| GET | `/health` | Status und Version |
| GET | `/generators`, `/generators/{id}/schema` | Generatoren, Defaults und Parametergrenzen |
| POST | `/samples` | Sample-ID aus binärer Audiodatei |
| POST | `/generations` | Renderauftrag aus Rezeptparametern oder vollständiger SoundSpecification |
| GET | `/jobs`, `/jobs/{id}` | Status, Fortschritt und Ergebnis-IDs |
| POST | `/jobs/{id}/cancel` | Abbruch an einer sicheren Rendergrenze |
| GET | `/presets`, `/presets/{id}` | Editierbare Presets |
| PATCH | `/presets/{id}` | Neue Revision mit Verweis auf die Vorgängerversion |
| POST | `/presets/{id}/render`, `/presets/{id}/variations` | Neuer Renderauftrag |
| GET | `/assets`, `/assets/{id}` | WAV-Pfad, Prüfsumme und Metadaten |

Die API nimmt Freitext in `style`, `description` und `sound_type` entgegen. Externe Clients übernehmen die Interpretation und senden validierte Rezeptparameter oder eine vollständige Specification. Ein Beispiel steht in der [Client-Anleitung](integrations/codex/README.md).

Der Seed steigt pro Batch-Variante um eins. Ohne explizite Randomisierungsregeln variiert die Engine die Layer-Tonhöhe. Regeln definieren einen numerischen Parameterpfad wie `duration` oder `layers.0.envelope.decay`, Grenzen und eine Verteilung (`uniform`, `low`, `center`, `high`). Locks können Parameter und ganze Layer schützen. Sample-Trimgrenzen werden als Paar validiert und sind von Einzelregeln ausgenommen. Zufällige DSP-Vorgänge und Dither sind bei identischem Preset, Seed, Engine und Laufzeitumgebung reproduzierbar. Die API verarbeitet zwei Aufträge parallel. Desktop und API behalten jeweils bis zu 256 Jobzustände unter `jobs/`. Nach einem Abbruch des Prozesses werden unterbrochene Aufträge beim Neustart als fehlgeschlagen markiert. Bereits abgeschlossene Varianten bleiben abrufbar.

## Build und Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\build.ps1
.\dist\Tapemouth\Tapemouth.exe
.\dist\Tapemouth\Tapemouth.exe --api
.\.venv\Scripts\python.exe -m integrations.godot.smoke PFAD_ZUR_GODOT_KONSOLEN_EXE
```

Den fertigen Build prüft `.\.venv\Scripts\python.exe -m integrations.smoke_build .\dist\Tapemouth\Tapemouth.exe`. Der lokale API-Port muss für diesen Test frei sein.

Der PyInstaller-Build ist ein Windows-Onedir-Paket. Der gesamte Ordner `dist\Tapemouth` gehört zur Distribution. Desktop und API teilen sich das Executable. Installiertes PyLoudNorm kann beim Build mit aufgenommen werden.

## Bekannte Grenzen

Sample-Pitch ändert wie bei klassischer Wiedergabe die Länge. Der zusätzliche Stretch-Regler passt sie mit Waveform-Similarity Overlap-Add an. Effektfahnen enden nach Sounddauer und gewählter Zusatzzeit. Die Vorschau zeigt vorausberechnete FFT-Fenster entlang eines zeitgesteuerten Playheads. Bei LUFS-Normalisierung hat der Peak-Schutz Vorrang, falls das Ziel Headroom überschreiten würde. Pro Datenverzeichnis kann je eine Desktop- und eine API-Instanz die zugehörige Jobhistorie öffnen.

## Vault Resonance

**Sound → Offline Recipes → Vault Resonance…** öffnet das Atmosphären-Panel mit vier Klangvorlagen, Rufbank und Wellenformvorschau. **Note** setzt die MIDI-Grundnote. **Movement**, **Overtone** und **Texture** steuern Modulation, Obertöne und Granulartextur. **Space** dosiert Hall und Echo. **BPM** setzt das Tempo des Echos. **Duration** erlaubt zwei bis 300 Sekunden im Modul und in der API. Lange Renders lassen sich als WAV exportieren oder mit **Add Current Sound Designer Sound** als editierbare Region ins Arrangement übernehmen. Renders über 30 Sekunden erscheinen in der Arrangement-Sample-Auswahl. Die Sample-Auswahl für Synthese-Layer und Rufbänke verwendet weiterhin kurze Quellen.

Im Tab **Calls and Grains** stehen Häufigkeit, Entfernung, maximale Ruflänge, Tonhöhenstreuung, Korngröße, Dichte und Positionsstreuung. Die Rufbank verwaltet bis zu 16 importierte oder bereits vorhandene Aufnahmen direkt im Panel. **Preview Current** spielt den aktuellen Stand, **Capture A / Play A** hält einen Vergleichsstand fest. Der Seed legt Auswahl, Position und Variation der Ereignisse reproduzierbar fest.

**Use in Sound Designer** übernimmt den aktuellen Stand. Projekte und Presets speichern die Rezeptparameter, damit sich das Modul mit denselben Reglern wieder öffnen lässt. Klangvorlagen und Änderungen an den Rezeptreglern bauen die Layer aus dem Rezept neu auf. Änderungen an Seed oder Rufbank behalten die vorhandenen Layer-Einstellungen bei. **Add Current Sound Designer Sound** im Kontextmenü einer Audiospur übernimmt ihn als Region ins Arrangement.

Im Tab **Play** öffnet **Start Playing** das polyphone Instrument. Die Bildschirmtasten, A–K mit W/E/T/Y/U für die Halbtöne und ein optionaler Windows-MIDI-Eingang geben Note, Anschlag und Loslassen weiter. Mit **Record Notes** aktiv erfasst **Stop Playing** einen Take aus Noten, Zeiten und Anschlagstärken. **Preview Current** und **Use in Sound Designer** verwenden den Take für Wiedergabe und WAV-Export. Ein Take fasst bis zu 256 Noten und reserviert innerhalb der maximalen 300 Sekunden Platz für den eingestellten Ausklang.

Unter **Settings → MIDI Devices…** oder direkt im Tab **Play** lassen sich MIDI-Eingang, Ausgang und Ausgangskanal (1–16) einstellen. Der Eingang nimmt Noten auf allen Kanälen an. **Start Playing** sendet Bildschirm- und QWERTY-Noten an den gewählten Ausgang. **Note Thru** leitet zusätzlich eingehende Noten an diesen Ausgang weiter. **Send Take to MIDI** spielt den Take mit seinen relativen Startzeiten, Notenlängen und Anschlagstärken am externen Ziel ab. **Stop** und das Schließen des Moduls geben gehaltene Ausgangsnoten frei. Die Geräteauswahl bleibt im lokalen Tapemouth-Datenordner gespeichert.

**Envelope and LFO** bietet Attack, Hold, Decay, Sustain und Release sowie getrennte Modulationstiefen für Filter, Grain-Position und Panorama der Rufe. **Call probability** und **Call min gap** steuern die Rufbank, solange Tasten gehalten werden. **Shimmer** fügt oktavierte Hallrückkopplung hinzu und steht auch als Effekt in der Effektkette zur Wahl.

Die lokale Render-API verwendet `vault-resonance`. **GET /api/v1/generators/vault-resonance/schema** liefert Defaults und Parameter. **POST /api/v1/generations** rendert mit `vault_notes` eine Notenfolge. Jede Note hat `note`, `start` und `duration` in Sekunden sowie optional `velocity`:

```json
{"generator":"vault-resonance","seed":42,"parameters":{"duration":5,"shimmer":0.55,"call_probability":0.8},"vault_notes":[{"note":48,"start":0,"duration":3,"velocity":96},{"note":52,"start":0,"duration":3,"velocity":92},{"note":55,"start":0,"duration":3,"velocity":91}]}
```

Für eigene Quellen lässt sich die vollständige Spezifikation mit `sample_id` oder `sample_pool` im Layer `ambient_calls` einreichen. Die WAV-Einstellung `tail_seconds` verlängert den Render bei Bedarf über die Rezeptdauer hinaus.


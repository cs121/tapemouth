# Prüfprotokoll · 30.12.2026

Windows x64, Release, Visual Studio 2026, MSVC 19.50, JUCE 9.0.7. [Bauanweisung](BUILD.md). Ausführung aus dem Wurzelverzeichnis.

## Automatische Prüfungen

| Prüfung | Beobachtung |
|---|---|
| CMake | VST3-Bundle mit Modulbeschreibung, Standalone-EXE und helix-check erzeugt |
| Genetik | Identische Seeds, begrenzte Werte, Mutationsbereich, Sperren, zwölf Modifikatoren, vier Kreuzungen und Genabstand geprüft |
| Persistenz | Serialisierung und Rücklesen, synthetisches Schema v0 nach v1, ungültige Zustände und exakte Wiederherstellung im Prozessor geprüft. Die ursprüngliche Rundung der Hostparameter auf 0,01 wurde beseitigt. |
| Audio | MIDI ab Sample 17, 16-Stimmen-Limit, Pedal, Abklingen, Pegelglättung, extreme Werte einschließlich NaN und ±Inf geprüft. Gleiche Sequenz bei 32, 137 und 2048 Samples im gleichen Build exakt gleich. |
| Ratenwechsel | Alle Kombinationen aus 44,1 / 48 / 88,2 / 96 / 176,4 / 192 kHz und 32 / 64 / 128 / 256 / 512 / 1024 / 2048 Samples im Prozessor geprüft |
| Generatoren | Alle 15 Profile mit Seed 7103 und zusätzlich je eine Mutation und Mischung mit dem Grundklang. Bei Note 60 und Velocity 103 jeweils Peak über 0,001 innerhalb von 65.536 Samples. |
| Zufallstest | 10.000 vollständige zufällige Parametersätze mit Seed 90125 sowie 10.000 kontrollierte Mutationen für die Bereichsprüfung. Kein nichtendlicher Ausgangswert, maximaler gemessener Pegel 0,786303. |
| pluginval 1.0.4 | Stufen 5 und 10 bestanden. Stufe 10 nach der DSP-Überarbeitung mit Seed 7103, 44,1 / 48 / 96 / 192 kHz und sieben Puffergrößen von 32 bis 2048. U. a. Editor unter Audiolast, Automation, Statuswiederherstellung, Parameterzugriffe und Fuzzing. Gemeldete Latenz 0 Samples. |
| Steinberg VST3-Validator 3.8.1 | 47 von 47 Tests bestanden. Beim ersten Lauf wurde ein leerer Programmname beanstandet. Nach Korrektur auf „Current Genome“ und Ergänzung des Regressionstests erneut geprüft. Die 64-Bit-Signalverarbeitung ist als nicht unterstützt gemeldet, der Audiopfad rechnet mit Float32. |
| Tapemouth | Echte VST3-Datei im nativen Host gescannt, MIDI-Akkord bei 48 kHz nach 0,5 Sekunden gerendert. Peak 0,401859, Projekt als JSON wieder geladen, beide Renderings samplegleich. Erfordert zusammenpassende Python- und Engine-Versionen. |
| Evolution Lab | Je acht Nachkommen für alle 15 Profile bei Seed 7103 und 32 % Mutation. Wiederholbarkeit, Bereichs- und Gensperren, stumme Eltern mit gesperrtem Ausgang, Abbruch, Übernahme, Wiederherstellung und Stummschaltung der Vorschau beim Offline-Export geprüft. |
| Klang aus einer Aufnahme | Tonhöhe, Stimmung und Beschnitt an neun Sinusmischungen mit 22,05, 44,1 und 96 kHz. Suche nach einem unbekannten mutierten Klang: Ähnlichkeit steigt von 59 auf 78 %, nach dem Weitersuchen auf 81 %. Wiederholbarkeit, Sperren, Abbruch, Stille und Rauschen. Datei ins Fenster ziehen, Aufnahme und Ergebnis anhören, übernehmen und zurücknehmen über Mausereignisse. |
| Morphing Lab | Zwei bis vier Quellen, vier Eckpunkte, Mittelwerte, Position nach Host-Sprung, Freeze und Undo über Mausereignisse. Statische Mischung und eingefrorenes Genom im selben Build samplegleich. Automatische Bewegung bei 128, 137 und 2048 Samples nach Wiederherstellung samplegleich. Älteres Projekt deaktiviert Morphing. |
| Standalone | Prozess gestartet, Hauptfenster HELIX reagierte und wurde regulär mit Exitcode 0 geschlossen. |
| Editor | Simulierte Mausereignisse verändern die Filterfrequenz über die Helix. Sperre, Mutation, Undo und Audiowiedergabe per Klaviatur bestanden. Komponentenansichten mit 840 und 1680 Pixeln Breite erzeugt. |

Der Zufallstest würfelt auch Ausgangspegel, Einschwingzeit und Filter. Bei 48 kHz blieben 145 Signale während der ersten 1024 Samples unter −120 dBFS, davon 25 auch nach 49.152 Samples. Das ist ein offener Befund für die musikalische Auswahl in Phase 4. Die Stabilitätsprüfung bewertet Endlichkeit und Pegelgrenzen. Die längeren Extremtests sind unabhängig von diesem kurzen Fuzz-Durchlauf.

## Zeitmessung

### Interne Rate ab 88 kHz

Alte und neue Fassung zweimal im Wechsel auf demselben Rechner. `Processor::processBlock` mit 16 gehaltenen Stimmen, vier bewegten Quellen und 128 Samples. Angaben in Mikrosekunden, je Zelle beide Läufe.

| Hz | Mittel vorher | Mittel jetzt | Zeitbudget | Über Budget vorher | Über Budget jetzt |
|---:|---:|---:|---:|---:|---:|
| 48000 | 707 / 786 | 727 / 767 | 2667 | 0 / 0 von 375 | 0 / 0 von 375 |
| 96000 | 726 / 744 | 368 / 381 | 1333 | 6 / 4 von 750 | 0 / 0 von 750 |
| 192000 | 728 / 742 | 185 / 203 | 667 | 1168 / 1171 von 1500 | 3 / 3 von 1500 |

Die Wanduhr erfasst weiterhin Unterbrechungen durch das Betriebssystem. Aussetzerfreiheit am Gerät ist nicht nachgewiesen. Die folgenden Messreihen stammen aus der Zeit vor dieser Änderung.

### Kern vor der Änderung

Intel Core Ultra 7 165H. Offline-Wanduhrzeit des DSP-Kerns in Mikrosekunden je Block. 16 gehaltene Stimmen, Alien Atmosphere, Seed 123. Aufwärmphase 20 × 2048 Samples, dann je Kombination mindestens 100 Durchläufe. Bei nur 100 Durchläufen fällt das hier verwendete 99. Perzentil mit dem Maximum zusammen. Die Tabelle zeigt den letzten vollständigen Lauf. Die Zeit für JUCE, Treiber und Benutzeroberfläche ist in diesen Messungen nicht enthalten.

| Hz | Samples | Mittel | P99 | Maximum | Zeitbudget |
|---:|---:|---:|---:|---:|---:|
| 44100 | 32 | 93 | 121 | 237 | 726 |
| 44100 | 128 | 398 | 420 | 521 | 2902 |
| 44100 | 2048 | 7110 | 9647 | 9647 | 46440 |
| 48000 | 32 | 108 | 153 | 248 | 667 |
| 48000 | 128 | 450 | 653 | 1361 | 2667 |
| 48000 | 2048 | 11235 | 21517 | 21517 | 42667 |
| 96000 | 32 | 365 | 2456 | 8521 | 333 |
| 96000 | 128 | 1296 | 3256 | 7694 | 1333 |
| 96000 | 2048 | 22148 | 60508 | 60508 | 21333 |
| 192000 | 32 | 261 | 435 | 1306 | 167 |
| 192000 | 128 | 1209 | 1969 | 8558 | 667 |
| 192000 | 2048 | 14605 | 19135 | 19135 | 10667 |

### Prozessor mit vier bewegten Quellen

Zweite Messreihe desselben Programms. Der vollständige Aufruf von `Processor::processBlock` rechnet 16 gehaltene Stimmen bei 128 Samples, X und Y mittig, Motion auf 100 %. Nach 320 Aufwärmblöcken folgt eine Sekunde Audiomaterial. Angaben in Mikrosekunden. Der Durchlauf verwendet keinen DAW-Host, keinen Gerätetreiber und keinen geöffneten Editor.

| Hz | Mittel | P99 | Maximum | Zeitbudget | Blöcke über Budget |
|---:|---:|---:|---:|---:|---:|
| 48000 | 843 | 1265 | 1353 | 2667 | 0 von 375 |
| 96000 | 829 | 1541 | 1889 | 1333 | 16 von 750 |
| 192000 | 1055 | 1433 | 2844 | 667 | 1254 von 1500 |

Die Wanduhrmessung erfasst auch Unterbrechungen durch das Betriebssystem. Die Zeiten schwankten stark zwischen Läufen, etwa zwischen 478 und 1209 µs im Mittel bei 192 kHz und 128 Samples im Kern. Aus diesen getrennten Reihen lässt sich kein verlässlicher prozentualer Aufwand des Morphings ableiten. Bei 96 und 192 kHz liegen relevante Überschreitungen vor. Der praktische Ausgangspunkt für weitere Gerätetests ist 48 kHz bei 128 Samples. Aussetzerfreiheit am Gerät ist nicht nachgewiesen. Die rohe letzte Messung steht in `build/helix/benchmark.txt`.

### Wiederholung ohne Nebenlast

Sieben vollständige Läufe hintereinander auf demselben Rechner, ohne gleichzeitigen Build. Median der Mittelwerte und höchster Mittelwert in Mikrosekunden. Der Mittelwert liegt in jeder Kombination unter dem Budget, auch bei 192 kHz. Einzelne Blöcke überschritten es weiterhin.

| Hz | Samples | Median | Höchster Mittelwert | Höchster Einzelwert | Zeitbudget |
|---:|---:|---:|---:|---:|---:|
| 48000 | 32 | 96 | 117 | 2793 | 667 |
| 48000 | 128 | 354 | 430 | 1313 | 2667 |
| 96000 | 32 | 87 | 107 | 614 | 333 |
| 96000 | 128 | 365 | 439 | 1287 | 1333 |
| 192000 | 32 | 96 | 111 | 2770 | 167 |
| 192000 | 128 | 392 | 445 | 3323 | 667 |
| 192000 | 2048 | 5958 | 6752 | 12663 | 10667 |

## Wiederholen

```powershell
ctest --test-dir build/helix -C Release -V
./build/helix/Release/helix-check.exe --render build/helix/Helix-Noir.wav
./build/helix/Release/helix-check.exe --editor build/helix/Editor.png
./build/helix/Release/helix-check.exe --bench
```

Der Renderer schreibt zwei Dateien mit je sechs Sekunden Stereo bei 48 kHz und 24 Bit. Die erste nutzt Cyberpunk Noir, Seed 7103, mit einem gemessenen Sample-Peak von −6,00 dBFS und einem RMS-Wert von −21,51 dBFS. `Helix-Noir-Morph.wav` verwendet dieselbe MIDI-Folge und mischt den Ausgangsklang mit Tine Bells, Warm Colony und Rain of Cells. Gemessen wurden −10,03 dBFS Peak und −25,75 dBFS RMS. Die Standbilder `Editor.png`, `Editor-Lab.png` und `Editor-Morph.png` stammen direkt aus dem JUCE-Editor.

Für den optionalen Host-Test werden die Tapemouth-Entwicklungsumgebung und ein passendes `aether-engine` benötigt. Die Testbibliothek liegt in einem eigenen temporären Verzeichnis.

```powershell
$env:AETHERFORGE_AUDIO = 'manual'
python -B -m helix.tests.tapemouth
```

[pluginval](https://github.com/Tracktion/pluginval/releases/tag/v1.0.4) ist ein getrenntes Werkzeug. Die lokale Windows-Fassung liegt im Bauverzeichnis. Protokoll der hohen Prüfstufe unter `build/helix/pluginval-10.txt`.

```powershell
./build/helix/tools/pluginval.exe --strictness-level 10 --random-seed 7103 --sample-rates "44100,48000,96000,192000" --block-sizes "32,64,128,256,512,1024,2048" --output-dir "$PWD/build/helix" --output-filename "pluginval-10.txt" --validate "$PWD/build/helix/Helix_artefacts/Release/VST3/HELIX.vst3" | Out-Host
```

Der offizielle [VST3-Validator](https://steinbergmedia.github.io/vst3_dev_portal/pages/What%2Bis%2Bthe%2BVST%2B3%2BSDK/Validator.html) wurde getrennt aus dem [Steinberg-SDK](https://www.steinberg.net/vst3sdk) gebaut. Für die folgenden Befehle muss der Ordner `vst3sdk` mit der CMakeLists.txt unter `build/helix/tools` liegen. Das SDK verlangt CMake ab 3.25. Im lokalen Build bestanden zuerst 51 Selbsttests des Validators. Der nachfolgende Aufruf prüft das Instrument.

```powershell
cmake -S build/helix/tools/vst3sdk -B build/helix/tools/vst3-build -G "Visual Studio 18 2026" -A x64 -DSMTG_ENABLE_VST3_PLUGIN_EXAMPLES=OFF -DSMTG_ENABLE_VSTGUI_SUPPORT=OFF -DSMTG_CREATE_PLUGIN_LINK=OFF
cmake --build build/helix/tools/vst3-build --config Release --target validator --parallel 4
./build/helix/tools/vst3-build/bin/Release/validator.exe "$PWD/build/helix/Helix_artefacts/Release/VST3/HELIX.vst3" 2>&1 | Tee-Object -FilePath build/helix/steinberg.txt
```

## Noch offen

- Manuell mit echtem MIDI-Controller und Audiointerface auf Windows 10 und 11 spielen. Schnell wiederholte Töne, Notendiebstahl, Sustain, Pitchbend und Automationsfahrten auf hörbare Sprünge prüfen.
- In weiteren DAWs das Laden von Projekten, Offline-Bounce, Host-Automation, DPI-Wechsel und mehrere Instanzen prüfen. Preset-Dateidialoge einschließlich Abbruch und Schreibschutz durchgehen.
- Speicherleck- und Echtzeitinstrumentierung, lange Rückkopplungstests, spektrale Messungen, subjektive Hörprüfung und ein Build mit VS 2022 stehen aus.

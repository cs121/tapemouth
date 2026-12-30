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
| Tapemouth | Echte VST3-Datei im nativen Host gescannt, MIDI-Akkord bei 48 kHz nach 0,5 Sekunden gerendert. Peak 0,210787, Projekt als JSON wieder geladen, beide Renderings samplegleich. Erfordert zusammenpassende Python- und Engine-Versionen. |
| Standalone | Prozess gestartet, Hauptfenster HELIX reagierte und wurde regulär mit Exitcode 0 geschlossen. |
| Editor | Simulierte Mausereignisse verändern die Filterfrequenz über die Helix. Sperre, Mutation, Undo und Audiowiedergabe per Klaviatur bestanden. Komponentenansichten mit 840 und 1680 Pixeln Breite erzeugt. |

Der Zufallstest würfelt auch Ausgangspegel, Einschwingzeit und Filter. Bei 48 kHz blieben 145 Signale während der ersten 1024 Samples unter −120 dBFS, davon 25 auch nach 49.152 Samples. Das ist ein offener Befund für die musikalische Auswahl in Phase 4. Die Stabilitätsprüfung bewertet Endlichkeit und Pegelgrenzen. Die längeren Extremtests sind unabhängig von diesem kurzen Fuzz-Durchlauf.

## Zeitmessung

Intel Core Ultra 7 165H. Offline-Wanduhrzeit des DSP-Kerns in Mikrosekunden je Block. 16 gehaltene Stimmen, Alien Atmosphere, Seed 123. Aufwärmphase 20 × 2048 Samples, dann je Kombination mindestens 100 Durchläufe. Bei nur 100 Durchläufen fällt das hier verwendete 99. Perzentil mit dem Maximum zusammen. Die Tabelle zeigt den letzten vollständigen Lauf. Die Zeit für JUCE, Treiber und Benutzeroberfläche ist in diesen Messungen nicht enthalten.

| Hz | Samples | Mittel | P99 | Maximum | Zeitbudget |
|---:|---:|---:|---:|---:|---:|
| 44100 | 32 | 250 | 1188 | 4315 | 726 |
| 44100 | 128 | 830 | 2922 | 4567 | 2902 |
| 44100 | 2048 | 11069 | 36701 | 36701 | 46440 |
| 48000 | 32 | 232 | 377 | 611 | 667 |
| 48000 | 128 | 1021 | 1480 | 1944 | 2667 |
| 48000 | 2048 | 15760 | 19795 | 19795 | 42667 |
| 96000 | 32 | 258 | 443 | 703 | 333 |
| 96000 | 128 | 1245 | 1641 | 3253 | 1333 |
| 96000 | 2048 | 20074 | 50618 | 50618 | 21333 |
| 192000 | 32 | 319 | 747 | 8630 | 167 |
| 192000 | 128 | 908 | 2258 | 21663 | 667 |
| 192000 | 2048 | 14277 | 36726 | 36726 | 10667 |

Die Zeiten schwankten stark zwischen Läufen. Im vorigen Lauf lag das Maximum bei 48 kHz und 128 Samples bei 3389 µs und damit über dem Budget, bei 96 kHz und 2048 Samples sogar bei 540355 µs. Die Wanduhrmessung erfasst auch Unterbrechungen durch das Betriebssystem. Eine Ursache für die Ausreißer ist nicht isoliert. Bei 192 kHz überschritt bereits der Mittelwert in jeder gemessenen Blockgröße das Budget. Das Ziel eines verlässlichen Echtzeitbetriebs über den gesamten Bereich ist offen. Die rohe letzte Messung steht in `build/helix/benchmark.txt`.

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

Der Renderer schreibt sechs Sekunden Stereo mit 48 kHz und 24 Bit, Profil Cyberpunk Noir, Seed 7103. Die Beispieldatei hat 288.000 Stereo-Frames, einen Sample-Peak von −10,97 dBFS und einen RMS-Wert von −25,74 dBFS. Die Editoransicht wird direkt aus dem JUCE-Editor erzeugt.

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

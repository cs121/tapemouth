# Vergleich mit Logic Pro

Stand 01.01.2027. Grundlage ist das Inhaltsverzeichnis des [Logic Pro User Guide für Mac](https://support.apple.com/guide/logicpro/welcome/mac) zu Version 13. Beide Programme wurden nicht nebeneinander getestet. „Teilweise“ heißt: Der übliche Arbeitsablauf geht, einzelne Möglichkeiten fehlen.

## Bedienung und Optik

| Logic Pro | Tapemouth | Stand |
| --- | --- | --- |
| Control Bar mit Transport und LCD | gleich aufgebaut, passt sich der Fensterbreite an | ja |
| Library, Inspector, Smart Controls, Mixer, Editoren, Browser | an gleicher Stelle, Tasten Y, I, B, X, E, O | ja |
| Spurköpfe mit M, S, R, Lautstärke, Panorama, Icon, Farbe | vorhanden | ja |
| Werkzeugmenü und zweites Werkzeug auf Command | neun Werkzeuge, zweites auf Strg | ja |
| Key Commands frei belegbar | Alt+K, mit Suche | ja |
| Screensets | neun, Tasten 1 bis 9 | ja |
| Projektauswahl mit Vorlagen und Demo-Projekten | Startseite mit fünf Vorlagen, vier Demo-Songs und letzten Projekten | ja |
| Kurzhilfe, Handbuch, geführte Einführung | F1 je Bereich, Handbuch mit Suche, zehn Lektionen im echten Fenster, sechs Tutorials, Befehlssuche. Keine Lernvideos | teilweise |
| Touch Bar, Logic Remote | – | nein |

## Arrangement

| Logic Pro | Tapemouth | Stand |
| --- | --- | --- |
| Regionen teilen, verbinden, loopen, kopieren, dehnen, Fades, Clip-Gain, Ripple | vorhanden (inkl. Smart-Tool-Fade-Zonen, Clip-Gain-Hüllkurve und Ripple Edit `off`/`track`/`all`) | ja |
| Bounce in Place | Region und Spur | ja |
| Cycle, Marker, Snap | vorhanden | ja |
| Take-Ordner und Quick Swipe Comping | aufklappbare Takes, Ziehen über einen Take übernimmt den Abschnitt | ja |
| Automation Read, Touch, Latch | Lautstärke, Panorama, Sends, Busse, Master und alle Plug-in-Regler (inkl. Kurven/`curve` und Stufen/`step`). Die Automation wandert mit den Regionen; eine eigene Regionsautomation gibt es nicht | ja |
| Tempospur, Taktwechsel | Tempo- und Taktpunkte, gleitende Tempoänderungen, wechselndes Raster, MIDI-Import und -Export | ja |
| Abschnitte wiederholen, Stille einfügen, Zeit ausschneiden | im Cycle-Bereich über alle Spuren, samt Automation, Markern, Akkorden, Tempo und Takt | ja |
| Spuren ausblenden | Strg+H und H | ja |
| Spuralternativen | bis zu 16 Fassungen je Spur | ja |
| Track Stacks / Freeze | aufklappbare Summenstapel mit eigener Hauptspur über 16 Busse, auch verschachtelt, nicht-destruktives Track Freeze/Unfreeze; keine reinen Ordner ohne Summe | teilweise |
| Live Loops | acht Szenen, Zellen kombinieren, Zykluswechsel und Übernahme in die Spuren | teilweise |

## Aufnahme

| Logic Pro | Tapemouth | Stand |
| --- | --- | --- |
| Audio- und MIDI-Aufnahme mit Count-in | vorhanden | ja |
| Cycle-Aufnahme | Audio: ein Take je Durchlauf, MIDI: alle Durchläufe in eine Region | ja |
| Capture as Recording | für MIDI | ja |
| Autopunch | eigener Punch-Bereich im Lineal | ja |
| Step Input | mit Musical Typing, Klaviatur im Piano Roll oder MIDI-Eingang | ja |
| Mehrere Audiospuren gleichzeitig aufnehmen | Bis zu 16 Mono- oder Stereosignale eines Geräts mit gemeinsamer Aufnahme und separaten Pegeln | teilweise |
| Monitoring und Latenz | Mithören durch Plug-ins und Fader der Spur, wählbarer Puffer, Korrektur mit eingebauter Messung | ja |
| Note Repeat | mit wählbarem Notenwert, wird mit aufgenommen | ja |

## MIDI und Instrumente

| Logic Pro | Tapemouth | Stand |
| --- | --- | --- |
| Piano Roll, Step Sequencer, Quantisierung, Musical Typing | vorhanden | ja |
| Spielen mit Keyboard | Anschlag, Haltepedal (inkl. nativer CC-64-Verlängerung), Pitch Bend, Modulationsrad, Aftertouch, Expression, Breath und generische CC-Spuren 0–127, MPE mit eigenen Kurven je Note im Piano Roll. Mit einem echten MPE-Keyboard noch nicht geprüft | ja |
| Controller Assignments | Regler und Fader per Rechtsklick lernen, Übernahme ohne Sprung; keine Tasten für Befehle, keine Rückmeldung an motorisierte Geräte | teilweise |
| MIDI FX | sechs Effekte, bis zu acht je Spur, auch beim Live-Spiel; kein Scripter oder Modulator | teilweise |
| Alchemy, Sampler, Drum Machine Designer | Synthesizer mit Wavetables, Saiten- und Körpermodell, zwei Filtern und freier Modulation; Sampler mit Zonen, Anschlagstufen, Wechselsamples, Schleifen, Spielweisen und SFZ-Import; Drum Kit Designer mit Mikrofonen. Additive Obertöne in vier Stufen mit Überblendung, granularer Sampler, Morphing zwischen zwei Aufnahmen | ja |
| Session Players | regelbasierte MIDI-Begleitung für Drums, Bass und Keys nach Akkordstufen oder Akkordspur | teilweise |
| Notensatz | Vorschau für eine MIDI-Region, Bearbeitung im Piano Roll, MusicXML und PDF | teilweise |
| Akkordspur | Akkorde setzen, verschieben, aus MIDI erkennen, Noten anpassen | ja |
| MIDI Transform | Auswahl nach Tonhöhe, Velocity und Position, Regeln je Eigenschaft, Voreinstellungen | ja |
| Klangbibliothek | 139 mitgelieferte Instrumente und Kits, 116 Klänge der eigenen Plug-ins FM Six, Analog Five und Vintage Keys, dazu 57 aufgenommene zum Nachladen, einzeln oder alle auf einmal. Logic liefert Tausende | teilweise |
| Apple Loops | 113 eigene MIDI-Loops in Tempo und Tonart des Projekts, Vorhören im laufenden Song. Eigene Regionen und Ordner mit Audio-Loops lassen sich aufnehmen. Audio-Loops liegen nicht bei | teilweise |

## Mischen und Plug-ins

| Logic Pro | Tapemouth | Stand |
| --- | --- | --- |
| Kanalzüge, Sends, Busse, Stereo-Ausgang | 16 Busse mit Bus-zu-Bus-Routing, Input-Gain, Phasendrehung, Mono-Master, Low-Latency-Mode, Sends vor/nach Fader, Mixer-Suche/-Filter und Mehrfachauswahl-Batch-Bearbeitung | ja |
| Channel EQ, Compressor, Limiter, Noise Gate, Hall, Delay, Modulation | vorhanden, mit Modellen: Compressor vier, Hall vier, Vintage EQ drei, Stereo Delay drei. Dazu Multiband Compressor, De-Esser, Transient Shaper, Auto Filter, Guitar Amp (mit optionalem Cab-IR-Lader) und Rotor Cabinet. Channel EQ mit optionalem dynamischem Band-Modus und Spektrum, Limiter mit 4×-True-Peak-Oversampling, Anzeige der Pegelminderung. Als eigene VST3-Effekte Tonhöhenkorrektur, Vocoder, Beat-Effekt, Resonanzunterdrückung, spektrales Side Chain, Mastering Assistant, Vocal Rider, Phasenabgleich, Reparatur von Aufnahmen und Effekte aus eigenem Text. Hardware Insert für externe Geräte | ja |
| Gruppen | acht Gruppen für Volume, Mute und Solo, dazu VCA-Fader | ja |
| Drumkit mit Kanalzug je Trommel | sechs Züge für Kick, Snare, Hi-Hat, Toms, Becken und Percussion, dazu der Zug des Kits | ja |
| Side Chain | Compressor, Noise Gate, Auto Filter und VST3-Plug-ins, Quelle ist jede andere Spur | ja |
| Audio Units und VST | VST3 als Instrument und in jedem Insert-Slot von Spuren, Bussen und Ausgang, mit Sub-Block-Automation (32 Samples), MIDI-Out, Host-Leiste (A/B, `.vstpreset`, PDC, Pin), Shortcut-Weiterleitung, Crash-Auto-Bypass, Songtempo, Side Chain, Latenzausgleich, getrennter Prozess, Plug-in-Manager mit Suche und Sperre. Ausgänge eines Instruments gemeinsam oder in eigenen Kanalzügen | ja |
| Level Meter, Loudness Meter, Correlation, Tuner | Spektrum, LUFS, True Peak, Korrelation, Stimmgerät | ja |
| Smart Tempo | Tempo einer Region erkennen, auch schwankend, Projekt oder Region anpassen, Regionen folgen dem Projekttempo. Keine Anpassung schon während der Aufnahme | teilweise |
| Stem Splitter | Drums, Bass, Voice, Guitar, Piano und Other mit trainiertem Modell (automatische GPU-Provider-Erkennung mit CPU-Fallback), das einmalig geladen wird | ja |
| Varispeed | – | nein |
| Flex Time, Flex Pitch | Schläge mit Markern verschieben und quantisieren, einzelne Tonhöhen in einstimmigen Aufnahmen bearbeiten. Verfahren für Akkorde, Schlagzeug, Einzelstimmen mit Formanten und Bandeffekt | teilweise |
| Dolby Atmos | 3D-Panner mit festen Objekten, ADM-BWF-Austausch und 7.1.4-Export, kein Dolby-Encoder | teilweise |
| Video | – | nein |

Die Bedienung der neuen Funktionen steht im [Abschnitt Studio](README.md#studio). Der ADM-Export wurde mit dem EBU ADM Renderer auf Kanal- und Objektzuordnung geprüft. Eine Prüfung im Dolby Renderer steht aus. VST3 ist mit 53 Beispiel-Plug-ins aus dem VST3 SDK (darunter die mda-Sammlung) und aus JUCE geprüft: Klang, Zustand, Automation, Fenster und wiederholtes Laden. Dazu kommen Surge XT 1.3.4 (Instrument und Effekte), Dexed 1.1.1 und die vier Dragonfly-Halleffekte 3.2.10 unter Windows. Kommerzielle Plug-ins sind noch nicht getestet.

## Bewusst ausgelassen

Der Aufwand steht hier in keinem Verhältnis zum Nutzen für dieses Werkzeug: Video, vollständige Notenbearbeitung, ein Synthesizer im Umfang von Alchemy mit großer Sample-Bibliothek, Dolby-Encoder, Regionsautomation, Varispeed, Touch Bar und Logic Remote.

## Leistung

Stand `2.7.0` (Protokoll 5): Die Engine nutzt ein lock-free `AudioBinding` mit epochenbasierter Freigabe, 64-Bit-`double`-Summierung, atomare `kPatch`-Updates inkl. Sends (`~7,6 ms` bei 64 Spuren inkl. Python-Diff) und dynamisches Threading bis 16 Kerne. Ein 16-Spur-Benchmark erreicht ca. `8,2×` Echtzeit; pro Spur und Bus zeigt der **Performance Monitor** (`Strg+Umschalt+M`) CPU-Last, PDC und aktive Stimmen mit 1-Klick-Freeze/Unfreeze. Frühere Messung auf einem Intel Core Ultra 7 165H bei 48 kHz mit vier Minuten langen Instrumentenspuren, jede mit Compressor, jede zweite zusätzlich mit Hall:

| | vorher, 24 Spuren | jetzt, 24 Spuren | jetzt, 64 Spuren |
| --- | --- | --- | --- |
| erstes Abspielen | 88,5 s | 0,87 s | 0,87 s |
| Compressor-Regler bewegt | 4,3 s | 11 ms | 39 ms |
| Speicher | 2,1 GiB | 140 MB | 287 MB |
| Last eines Prozessorkerns | – | 29 % | 76 % |

Seit Version 2.1 verteilen sich die Spuren auf bis zu fünf Kerne. Gemessen ohne Soundkarte bei 256 Samples Puffer: 24 Spuren brauchen im Mittel 24 % der verfügbaren Zeit (vorher 37–40 %), 64 Spuren 45 % (vorher 104–114 %, also zu langsam). Der Export von 20 Sekunden mit 64 Spuren dauert 10 statt 20 Sekunden. Eine einzelne Spur mit sehr vielen Plug-ins bleibt auf einem Kern. Bis zu 128 Spuren sind möglich, aber nicht in jeder Besetzung: Mit durchgehend dreistimmigen Synthesizer-Akkorden, EQ, Compressor und auf jeder zweiten Spur Hall liegt die Grenze der Echtzeit bei rund 64 Spuren. Darüber hilft Bounce in Place.

## Nur mit echten Geräten prüfbar

Automatische Tests (inkl. 64-Spur-Soak-Test in `tests/test_beta_phase5_soak.py`) treiben die echte Engine mit simuliertem Gerät an. Das strukturierte manuelle Abnahmeprotokoll für reale Interfaces, kommerzielle VST3-Plug-ins und Installer liegt in [`docs/beta-testplan.md`](docs/beta-testplan.md). Offen sind der Höreindruck, längerer Betrieb, ein ASIO-Interface, eine Aufnahme mit eingestellter Korrektur, das Stimmgerät mit einem Instrument, das Spiel mit einem MIDI-Keyboard/MCU und Tests mit den Top-25 kommerziellen VST3-Plug-ins.

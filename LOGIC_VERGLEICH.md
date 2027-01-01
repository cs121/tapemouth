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
| Kurzhilfe, Handbuch, geführte Einführung | F1 je Bereich, Handbuch mit Suche, sechs Lektionen im echten Fenster, Befehlssuche. Keine Lernvideos | teilweise |
| Touch Bar, Logic Remote | – | nein |

## Arrangement

| Logic Pro | Tapemouth | Stand |
| --- | --- | --- |
| Regionen teilen, verbinden, loopen, kopieren, dehnen, Fades | vorhanden | ja |
| Bounce in Place | Region und Spur | ja |
| Cycle, Marker, Snap | vorhanden | ja |
| Take-Ordner und Quick Swipe Comping | aufklappbare Takes, Ziehen über einen Take übernimmt den Abschnitt | ja |
| Automation Read, Touch, Latch | Lautstärke, Panorama und alle Plug-in-Regler. Die Automation wandert mit den Regionen, eine eigene Regionsautomation gibt es nicht | ja |
| Tempospur, Taktwechsel | Tempo- und Taktpunkte, gleitende Tempoänderungen, wechselndes Raster, MIDI-Import und -Export | ja |
| Abschnitte wiederholen, Stille einfügen, Zeit ausschneiden | im Cycle-Bereich über alle Spuren, samt Automation, Markern, Akkorden, Tempo und Takt | ja |
| Spuren ausblenden | Strg+H und H | ja |
| Spuralternativen | bis zu 16 Fassungen je Spur | ja |
| Track Stacks | aufklappbare Summenstapel mit eigener Hauptspur über 16 Busse, auch verschachtelt; keine reinen Ordner ohne Summe | teilweise |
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
| Spielen mit Keyboard | Anschlag, Haltepedal, Pitch Bend, Modulationsrad, Aftertouch, Expression und Breath, MPE mit eigenen Kurven je Note im Piano Roll. Mit einem echten MPE-Keyboard noch nicht geprüft | ja |
| Controller Assignments | Regler und Fader per Rechtsklick lernen, Übernahme ohne Sprung; keine Tasten für Befehle, keine Rückmeldung an motorisierte Geräte | teilweise |
| MIDI FX | sechs Effekte, bis zu acht je Spur, auch beim Live-Spiel; kein Scripter oder Modulator | teilweise |
| Alchemy, Sampler, Drum Machine Designer | Synthesizer mit Wavetables, Saiten- und Körpermodell, zwei Filtern und freier Modulation; Sampler mit Zonen, Anschlagstufen, Wechselsamples, Schleifen, Spielweisen und SFZ-Import; Drum Kit Designer mit Mikrofonen. Additive Obertöne in vier Stufen mit Überblendung, granularer Sampler, Morphing zwischen zwei Aufnahmen | ja |
| Session Players | regelbasierte MIDI-Begleitung für Drums, Bass und Keys nach Akkordstufen oder Akkordspur | teilweise |
| Notensatz | Vorschau für eine MIDI-Region, Bearbeitung im Piano Roll, MusicXML und PDF | teilweise |
| Akkordspur | Akkorde setzen, verschieben, aus MIDI erkennen, Noten anpassen | ja |
| MIDI Transform | Auswahl nach Tonhöhe, Velocity und Position, Regeln je Eigenschaft, Voreinstellungen | ja |
| Klangbibliothek | 176 eigene Patches, dazu 40 aufgenommene Instrumente und zwei Drum Kits zum Nachladen. Logic liefert Tausende | teilweise |
| Apple Loops | 113 eigene MIDI-Loops in Tempo und Tonart des Projekts, Vorhören im laufenden Song. Eigene Regionen und Ordner mit Audio-Loops lassen sich aufnehmen. Audio-Loops liegen nicht bei | teilweise |

## Mischen und Plug-ins

| Logic Pro | Tapemouth | Stand |
| --- | --- | --- |
| Kanalzüge, Sends, Busse, Stereo-Ausgang | 16 Busse und ein gemeinsamer Hall, Sends vor oder nach dem Fader | ja |
| Channel EQ, Compressor, Limiter, Noise Gate, Hall, Delay, Modulation | vorhanden, mit Modellen: Compressor vier, Hall vier, Vintage EQ drei, Stereo Delay drei. Dazu Multiband Compressor, De-Esser, Transient Shaper, Auto Filter, Guitar Amp (mit optionalem Cab-IR-Lader) und Rotor Cabinet. Channel EQ mit optionalem dynamischem Band-Modus und Spektrum, Limiter mit 4×-True-Peak-Oversampling, Anzeige der Pegelminderung. Als eigene VST3-Effekte Tonhöhenkorrektur, Vocoder, Beat-Effekt, Resonanzunterdrückung, spektrales Side Chain, Mastering Assistant, Vocal Rider, Phasenabgleich, Reparatur von Aufnahmen und Effekte aus eigenem Text. Hardware Insert für externe Geräte | ja |
| Gruppen | acht Gruppen für Volume, Mute und Solo, dazu VCA-Fader | ja |
| Drumkit mit Kanalzug je Trommel | sechs Züge für Kick, Snare, Hi-Hat, Toms, Becken und Percussion, dazu der Zug des Kits | ja |
| Side Chain | Compressor, Noise Gate, Auto Filter und VST3-Plug-ins, Quelle ist jede andere Spur | ja |
| Audio Units und VST | VST3 als Instrument und in jedem Insert-Slot von Spuren, Bussen und Ausgang, mit Automation aller Regler, Songtempo, Side Chain, Einstellungen und Latenzausgleich, getrennter Prozess, Plug-in-Manager mit Suche und Sperre. Ausgänge eines Instruments gemeinsam oder in eigenen Kanalzügen | ja |
| Level Meter, Loudness Meter, Correlation, Tuner | Spektrum, LUFS, True Peak, Korrelation, Stimmgerät | ja |
| Smart Tempo | Tempo einer Region erkennen, auch schwankend, Projekt oder Region anpassen, Regionen folgen dem Projekttempo. Keine Anpassung schon während der Aufnahme | teilweise |
| Stem Splitter | Drums, Bass, Voice, Guitar, Piano und Other mit trainiertem Modell (automatische GPU-Provider-Erkennung mit CPU-Fallback), das einmalig geladen wird | ja |
| Varispeed | – | nein |
| Flex Time, Flex Pitch | Schläge mit Markern verschieben und quantisieren, einzelne Tonhöhen in einstimmigen Aufnahmen bearbeiten. Verfahren für Akkorde, Schlagzeug, Einzelstimmen mit Formanten und Bandeffekt | teilweise |
| Dolby Atmos | 3D-Panner mit festen Objekten, ADM-BWF-Austausch und 7.1.4-Export, kein Dolby-Encoder | teilweise |
| Video | – | nein |

Die Bedienung der neuen Funktionen steht im [Abschnitt Studio](README.md#studio). Der ADM-Export wurde mit dem EBU ADM Renderer auf Kanal- und Objektzuordnung geprüft. Eine Prüfung im Dolby Renderer steht aus. VST3 ist mit 53 Beispiel-Plug-ins aus dem VST3 SDK (darunter die mda-Sammlung) und aus JUCE geprüft: Klang, Zustand, Automation, Fenster und wiederholtes Laden. Verbreitete kommerzielle Plug-ins sind noch nicht getestet.

## Bewusst ausgelassen

Der Aufwand steht hier in keinem Verhältnis zum Nutzen für dieses Werkzeug: Video, vollständige Notenbearbeitung, ein Synthesizer im Umfang von Alchemy mit großer Sample-Bibliothek, Dolby-Encoder, Regionsautomation, Varispeed, Touch Bar und Logic Remote.

## Leistung

Seit dem 29.12.2026 rechnet eine eigene Engine in Echtzeit. Seit dem aktuellen Stand werden Fader-, Panorama-, Mute-/Solo-/VCA- und nicht-automatisierte Insert-Regleränderungen lock-free über `kPatch` ohne Graph-Neukompilierung gepatcht (~3 ms bei 64 Spuren statt 39 ms), und der Threadpool skaliert dynamisch auf bis zu 16 Threads. Frühere Messung auf einem Intel Core Ultra 7 165H bei 48 kHz mit vier Minuten langen Instrumentenspuren, jede mit Compressor, jede zweite zusätzlich mit Hall:

| | vorher, 24 Spuren | jetzt, 24 Spuren | jetzt, 64 Spuren |
| --- | --- | --- | --- |
| erstes Abspielen | 88,5 s | 0,87 s | 0,87 s |
| Compressor-Regler bewegt | 4,3 s | 11 ms | 39 ms |
| Speicher | 2,1 GiB | 140 MB | 287 MB |
| Last eines Prozessorkerns | – | 29 % | 76 % |

Seit Version 2.1 verteilen sich die Spuren auf bis zu fünf Kerne. Gemessen ohne Soundkarte bei 256 Samples Puffer: 24 Spuren brauchen im Mittel 24 % der verfügbaren Zeit (vorher 37–40 %), 64 Spuren 45 % (vorher 104–114 %, also zu langsam). Der Export von 20 Sekunden mit 64 Spuren dauert 10 statt 20 Sekunden. Eine einzelne Spur mit sehr vielen Plug-ins bleibt auf einem Kern. Bis zu 128 Spuren sind möglich, aber nicht in jeder Besetzung: Mit durchgehend dreistimmigen Synthesizer-Akkorden, EQ, Compressor und auf jeder zweiten Spur Hall liegt die Grenze der Echtzeit bei rund 64 Spuren. Darüber hilft Bounce in Place.

## Nur mit echten Geräten prüfbar

Automatische Tests treiben die echte Engine mit einem simulierten Gerät an. Der Ausgang des Testgeräts (WASAPI, niedrige Latenz) lief mit stillem Signal je drei Sekunden bei 96, 128 und 256 Samples, der Treiber meldete 2 bis 5,3 ms Verzögerung. Eine Messung mit der alten Engine am Testgerät (Surface, MME, 48 kHz, 512 Samples) am 29.12.2026 ergab ohne Korrektur einen Versatz von 57 bis 64 ms. Offen sind der Höreindruck, längerer Betrieb, ein ASIO-Interface, eine Aufnahme mit eingestellter Korrektur, das Stimmgerät mit einem Instrument und das Spiel mit einem MIDI-Keyboard.

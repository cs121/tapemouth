# Vom Sound-Tool zur DAW: Prüfung und Migrationsplan

Stand 29.12.2026. Ziel: eine eigenständige DAW für Windows und Linux, die Logic Pro im Alltag möglichst gleichkommt. Klanggestaltung für Spiele bleibt ein starker Anwendungsfall, bestimmt aber nicht mehr den Aufbau.

> **Stand der Umsetzung, 29.12.2026.** Entschieden und umgesetzt: Open Source unter AGPLv3, eigenes Repository, Engine in Echtzeit auf JUCE-Basis ohne Tracktion, VST3 mit Fenster und Latenzausgleich, ein Gerätestrom für alles, beide Drum Kits. Damit sind die Phasen 1 bis 3 und die Grundlagen der Phasen 4 und 6 erledigt. Offen sind Phase 5 (Sound-Design-Kern), Phase 7 (Linux: MIDI, Schlüsselablage, Paket, erster Build), Tests mit echtem ASIO-Interface sowie zwei Kriterien aus Abschnitt 8: Der erste Start dauert bei 64 Spuren noch 0,87 statt 0,5 Sekunden, und der 30-Minuten-Lauf steht aus. Die Abschnitte 1 bis 5 beschreiben den Zustand davor. Das Spiel, für das es entstand, behält seine eigene, unveränderte Kopie des alten Werkzeugs.

## 1. Ergebnis

Die Oberfläche ist weit, die Audio-Engine ist es nicht. Arrangement, Piano Roll, Mixer, Takes, Flex Time und Tastenbefehle folgen bereits Logic. Darunter rechnet das Programm aber jede Spur vorab in einen Puffer und spielt diese Puffer nur ab. Fast alle verbleibenden Lücken haben darin ihre Ursache.

**Empfehlung:** Die Oberfläche behalten, die Engine ersetzen. Kleinere Ergänzungen an der heutigen Engine lohnen nur, wenn ihr Ergebnis die Umstellung überlebt, zum Beispiel das Drumkit.

### Messung der heutigen Engine

Intel Core Ultra 7 165H, 64 GB RAM, 48 kHz, nur Instrumentenspuren, jede mit Compressor, jede zweite zusätzlich mit Hall:

| Projekt | Erstes Abspielen | Spurpuffer | Ein Compressor-Regler bewegt |
| --- | --- | --- | --- |
| 8 Spuren, 1 Minute | 10,4 s | 184 MiB | 0,7 s |
| 24 Spuren, 4 Minuten | 88,5 s | 2,1 GiB | 4,3 s |

In Logic beginnt die Wiedergabe sofort, und ein Regler wirkt beim nächsten Puffer.

## 2. Prüfung gegen die Anforderungen

| Anforderung | Stand | Befund |
| --- | --- | --- |
| Bedienung wie Logic | gut | Einzelheiten im [Vergleich](LOGIC_VERGLEICH.md) |
| Echtzeit-Engine | **fehlt** | Instrumente, Effekte, Busse und Plug-ins laufen offline (`arrangement.py`). Der native Mixer mischt nur fertige Puffer. |
| Projektgröße | **zu klein** | höchstens 5 Minuten und 64 Spuren, alles im Arbeitsspeicher |
| Plug-ins | **Grundfunktion** | VST3 wird offline gerechnet. Es fehlen die Oberfläche des Plug-ins, der interne Zustand, der Latenzausgleich und der Schutz vor Abstürzen. |
| Mithören mit Effekten | **fehlt** | nur trockenes Signal |
| Spielen über Tastatur | eingeschränkt | Noten werden beim ersten Anschlag gerechnet, Spureffekte klingen nicht mit |
| ASIO | Grundfunktion, Stromteilung erledigt | siehe Abschnitt 5, mit echtem Treiber ungeprüft |
| Focusrite | **ungeprüft** | keine eigene Unterstützung, kein Gerät und kein ASIO-Treiber auf diesem PC |
| Linux | **nicht lauffähig als Produkt** | MIDI ([midi.py](audio/midi.py)) und Schlüsselablage ([credentials.py](services/credentials.py)) sind reines Windows, Schrift fest auf Segoe UI, kein Paket, kein Testlauf in der CI |
| Drumkit | Technik fertig, **Samples fehlen** | mitgeliefert sind drei synthetische Kits. Aufgenommene Kits spielen mit Anschlagstufen und Wechselsamples, siehe Abschnitt 7. |
| Projektdateien | eingeschränkt | Audio liegt in einer lokalen Bibliothek statt beim Projekt |
| Eigenständiges Produkt | **nein** | liegt im Spielordner, README beschreibt eine Workstation für ARPG-Effekte, 13 Skripte des Spiels hängen am Ordnerpfad |
| Lizenz | **ungeklärt** | siehe Abschnitt 3 |

## 3. Entscheidung zuerst: Lizenz

Das Paket enthält `pedalboard` unter **GPLv3**. Ein geschlossenes Produkt darf damit nicht ausgeliefert werden. Die Frage muss also vor der Engine geklärt sein.

| | Open Source (GPLv3/AGPLv3) | Geschlossen |
| --- | --- | --- |
| Tracktion Engine | GPLv3 oder später | kostenlos bis 50.000 $ Umsatz mit Logo-Pflicht, danach ab 35 $ je Platz und Monat |
| JUCE 9 | AGPLv3 | kostenlos bis 20.000 $ Umsatz, danach 40 $ je Person und Monat oder 800 $ einmalig |
| ASIO SDK | GPLv3 | kostenloser Weg entfällt, unterschriebener Vertrag mit Steinberg nötig |
| VST3 SDK | MIT | MIT |
| pedalboard | nutzbar | muss ersetzt werden, entfällt mit der neuen Engine ohnehin |
| PySide6, Verovio | nutzbar | nutzbar unter LGPL-Auflagen |

**Empfehlung: Open Source.** Das ist kostenlos, vertragsfrei und passt zu Linux. Verkaufen bleibt erlaubt, der Quelltext muss dann mitgeliefert werden. Vor einem geschlossenen Vertrieb gehört das zu einem Anwalt, diese Tabelle ist keine Rechtsberatung.

## 4. Zielarchitektur

```
Oberfläche (Python, PySide6)  ──Befehle──▶  aether-engine (C++, eigener Prozess)
 Arrangement, Mixer, Editoren                Geräte: ASIO, WASAPI, ALSA, JACK/PipeWire
 Projektmodell, Undo          ◀─Pegel, ───   Audiograph, Latenzausgleich, Automation
                                Position     Lesen und Aufnehmen direkt von der Festplatte
Offline-Dienste (Python)                     Plug-ins mit eigener Oberfläche
 Analyse, Notensatz, Klang-Rendering         eigene Instrumente und Effekte
```

- **Engine: Tracktion Engine mit JUCE.** Sie bringt Wiedergabegraph auf mehreren Kernen, Latenzausgleich, Tempokurven, Clip Launcher, Automation, Aufnahme auf Festplatte und Plug-in-Hosting mit. JUCE liefert ASIO, ALSA und JACK. Das alles selbst zu bauen wäre der größte Einzelposten des Vorhabens.
- **Eigener Prozess.** Stürzt ein Plug-in ab, bleibt das Projekt in der Oberfläche erhalten und die Engine startet neu. Außerdem kommen sich die Ereignisschleifen von Qt und JUCE nicht in die Quere.
- **Das Projektmodell bleibt in Python führend.** Die Oberfläche schickt Änderungen, die Engine hält eine abgeleitete Kopie. Undo, Dateiformat und Tests bleiben so erhalten.
- **Risiko:** Zwei Projektmodelle müssen synchron bleiben. Deshalb steht vor dem Umbau ein Prototyp mit harten Kriterien (Phase 1). Fällt er durch, ist der Ersatz ein eigener Graph auf JUCE-Basis.

Geprüfte und verworfene Wege: Den heutigen Mixer Stück für Stück ausbauen heißt, Hosting, Streaming und Latenzausgleich selbst zu schreiben. Ein Umbau von Ardour oder LMMS verwirft die eigene Oberfläche.

## 5. ASIO und Focusrite

### ASIO heute

ASIO ist über PortAudio eingeschaltet und wird beim Start gefunden. Bei der Prüfung fielen vier Lücken auf. Die ersten drei sind seit dem 29.12.2026 geschlossen und mit simulierten Geräten getestet:

1. **Erledigt:** Live-Instrument und Arrangement öffneten je einen eigenen Ausgang, ASIO erlaubt aber nur einen. Jetzt teilen sie sich einen Strom ([preview_manager.py](audio/preview_manager.py)).
2. **Erledigt:** Das Ausgangspaar ist wählbar.
3. **Erledigt:** Bedienfeld des Treibers, Kanalnamen und Puffergrößen sind erreichbar (`asio.py`).
4. **Offen:** Ändert der Treiber Puffer oder Abtastrate während des Betriebs, reagiert das Programm nicht. Außerdem mischt bei ASIO noch Python statt des nativen Mixers.

Ziel der neuen Engine ist ein nativer Gerätestrom für alles, der bei Treiberänderungen selbst neu startet.

### Focusrite

| Ebene | Windows | Linux |
| --- | --- | --- |
| Audio | Focusrites eigener ASIO-Treiber (4.150.0 vom August 2026 für Windows 10 und 11) | läuft über den Kernel und ALSA, von Focusrite selbst nicht offiziell unterstützt |
| Gain, 48 V, Air, Direct Monitor, Routing | **keine offizielle Schnittstelle gefunden** | über Kernel-Treiber: Scarlett 2. bis 4. Generation, Clarett, Vocaster. Große Modelle der 4. Generation brauchen zusätzlich `fcp-server`. |

Umsetzung in drei Stufen:

1. **Geräteprofile:** Focusrite erkennen, passenden ASIO-Treiber vorschlagen, Eingänge richtig benennen, Loopback-Kanäle kennzeichnen, Versatz automatisch messen. Fehlt der Treiber, führt ein Link zu Focusrite.
2. **Linux:** Gain, 48 V, Air und Direct Monitor im Kanalzug über die ALSA-Regler.
3. **Windows:** Diese Regler nur mit Zustimmung von Focusrite, also dort anfragen. Es gibt inoffizielle Projekte per USB und über Focusrite Control 2. Darauf baue ich nichts Verlässliches, weil jedes Update sie brechen kann. Bis dahin öffnet ein Knopf Focusrite Control.

Gebraucht wird dein genaues Modell, denn ohne Gerät bleibt diese Unterstützung ungeprüft.

## 6. Der alte Sound-Design-Kern

Heute ist der **Sound Designer** ein zweiter Arbeitsbereich mit eigenem Transport, eigenem Rendern und eigener Vorschau. Klänge gelangen als fertige Audioregion ins Arrangement. In der DAW wird daraus Werkzeug an der Spur. Der getrennte Arbeitsbereich entfällt.

| Heute | Künftig | Ort im Ablauf |
| --- | --- | --- |
| Layer-Rack mit bis zu 16 Layern (FM, additiv, subtraktiv, Rauschen, granular, Sample) | **Forge**, spielbares Instrument in Echtzeit | Instrument-Slot, Smart Controls |
| 34 ARPG-Rezepte | Patches für Forge mit 4 bis 8 Makros | Library → Sound Effects |
| Vorlagen FM, Noise und Hybrid | normale Forge-Patches | Library |
| Vault Resonance | Forge-Patches mit Rufbank, die Regler werden Makros | Library → Atmospheres |
| Euclidean Drone | MIDI-Effekt **Euclidean** und granularer Forge-Layer | MIDI FX und Instrument |
| Material Resonator | Echtzeit-Effekt | Audio FX |
| Effekt-Racks | Kanalzug-Einstellungen mit Makros | Setting-Menü |
| Slice Sampler | Slice-Modus des Samplers | **Convert to Sampler Track** |
| Bewegungskurven (Swing, Impact) | Modulatoren in Forge | Smart Controls, Automation |
| Seed und Randomisierung | Knopf **Variation** und Alternativen je Region | Regionsmenü |
| ElevenLabs | optionaler Browser-Tab, Ergebnis ist eine Audioregion | Browser |
| Batch, Godot-Export, Sidecars | **Export Regions as Assets**: Regionen oder Marker als benannte Dateien mit Varianten, Lautheit und Metadaten | File → Export |
| Klangnachbau (`imitation.py`) | **Resynthesize to Forge** | Regionsmenü |

Damit wird auch die Arbeit für Spiele stärker: Ein Treffer entsteht auf Spuren mit Automation, Plug-ins und Takes und geht mit einem Befehl in 20 Varianten hinaus.

**Bestandsschutz.** 89 Presets und 13 Skripte des Spiels nutzen den alten Renderer. Er wird als eigenes Paket `aetherforge_render` eingefroren, mit REST-API und unverändertem Klang. Vorher entstehen Referenz-Renders aller 89 Presets, gegen die jede spätere Änderung geprüft wird. Forge muss nicht samplegenau gleich klingen, das eingefrorene Paket schon.

**Umfang.** Rund 1.700 Zeilen Klangerzeugung und Effekte in Python wechseln nach C++. Tonhöhenanalyse, Tempoerkennung, Notensatz und Klangnachbau bleiben offline in Python.

## 7. Drumkit mit echten Samples

### Geprüfte Quellen

Lizenzangaben stammen aus den Repositorys, Anzahl und Größe aus deren Dateilisten. Heruntergeladen und angehört ist noch nichts.

| Kit | Lizenz | Inhalt | Größe | Einsatz |
| --- | --- | --- | --- | --- |
| [Virtuosity Drums](https://github.com/sfzinstruments/virtuosity_drums) | CC0 | Snare mit 36 Anschlagstufen, Toms 16, Kick und Hi-Hat 4 Stufen mit je 4 Wechselsamples, 6 Mikrofonpositionen | 1,4 GB | **Standardkit** |
| [Big Rusty Drums](https://github.com/sfzinstruments/karoryfer.big-rusty-drums) | CC0 | große Kessel, viele Hi-Hat-Stellungen mit 4 bis 9 Stufen, 4 Wechselsamples, Sticks, Besen und Mallets | 0,7 GB | **Rock, Filmmusik** |
| [Unruly Drums](https://github.com/sfzinstruments/karoryfer.unruly-drums) | CC0 | alle Trommeln mit Snareteppich, 4 Wechselsamples und mehr | 0,8 GB | Effekte, Industrial |
| [Swirly Drums](https://github.com/sfzinstruments/karoryfer.swirly-drums) | CC0 | Cajon, Bongos, Marching Kick, Snare | 1,7 GB | Percussion |
| [Frankensnare](https://github.com/sfzinstruments/karoryfer.frankensnare) | CC0 | Snare-Sammlung | 0,3 GB | austauschbare Snares |
| [VCSL](https://github.com/sgossner/VCSL) | CC0 | Orchesterschlagwerk, Becken, Rahmentrommeln | nur Teile | Orchester-Percussion |
| [Naked Drums](https://github.com/sfzinstruments/WilkinsonAudio.NakedDrums) | CC BY 4.0 | 10 Wechselsamples, bis 5 Stufen, 6 Mikrofonebenen | 1,2 GB | Pop, Rock, mit Namensnennung |
| [DRSKit](https://github.com/sfzinstruments/DrumGizmo.DRSKit), [MuldjordKit](https://github.com/sfzinstruments/DrumGizmo.MuldjordKit) | CC BY 4.0 | Jazz bis Rock, Metal | 0,7 und 0,3 GB | Zusatzkits |
| [Beckstrom 808](https://archive.org/details/808_variations) | CC BY 4.0 | bearbeitete TR-808-Klänge | 0,5 GB | elektronische Zusatzklänge |

**Nicht verwenden:** Das SM Drums-Repository enthält keine Lizenzdatei. MusicRadar untersagt bei mindestens einem Paket die Weitergabe, solche Pakete dürfen nicht mitgeliefert werden.

**808 und Industrial:** Der Drum Kit Designer nimmt unsere synthetischen Kits auf Wunsch in Anschlagstufen und Varianten auf, rund 18 MB je Kit. Die Rechte daran liegen bei uns. Bestehende Projekte behalten ihren Klang.

### Umsetzung

Format, Klang und Drum Kit Designer sind seit dem 29.12.2026 gebaut und mit selbst erzeugten Dateien getestet. Es fehlen die echten Kits, der Probelauf des SFZ-Imports mit ihnen und der Sound Library Manager.

- **Format:** WAV oder FLAC mit SFZ-Zuordnung. Unterstützt wird der Teil von SFZ, den diese Kits nach ihren Zuordnungsdateien brauchen. Eigene Kits entstehen per Drag-and-drop von Audiodateien auf Pads.
- **Klang:** Anschlagstufen, Wechselsamples, Hi-Hat-Gruppen, die sich gegenseitig abschneiden, und Mikrofonpegel für Nah, Overhead und Raum.
- **Drum Kit Designer** im Stil von Logic: Kit-Ansicht, Trommel austauschen, Stimmung, Dämpfung, Pegel. Ein eigener Kanalzug je Trommel ist noch offen.
- **Auslieferung:** Das Programm enthält ein kompaktes Kit. Weitere lädt ein **Sound Library Manager** auf Wunsch nach, mit Prüfsumme und Lizenzhinweis. Vom Standardkit genügen drei Mikrofonpositionen mit rund 425 MB.

## 8. Phasen

Jede Phase endet mit einem benutzbaren Programm. Die Größe vergleicht nur die Phasen untereinander.

| Phase | Inhalt | Größe | Fertig, wenn |
| --- | --- | --- | --- |
| **0 Fundament** | Lizenz festlegen, eigenes Repository, alten Renderer einfrieren, Referenz-Renders, CI für Windows und Linux, README als DAW | klein | die Skripte des Spiels laufen unverändert, Tests laufen auf beiden Systemen |
| **1 Prototyp der Engine** | Prozess, Gerätestrom, 3 Spuren, ein VST3 mit Fenster, Anbindung an die Oberfläche | mittel | alle Kriterien unten erfüllt sind |
| **2 Sample-Drumkit** | SFZ-Lader, Standardkit, eigene Kits als WAV, Drum Kit Designer | mittel | jede Trommel hat Anschlagstufen und Wechselsamples, alte Projekte öffnen |
| **3 Wiedergabe umstellen** | Audio- und MIDI-Spuren, Mixer, Busse, Automation, Tempo, Zyklus, Bounce | groß | alle bestehenden Projekte über die neue Engine laufen, 5-Minuten-Grenze entfällt |
| **4 Aufnahme, ASIO, Focusrite** | ein Strom für alles, Mithören mit Effekten, Kanalnamen, Geräteprofile | mittel | Mehrspuraufnahme mit echtem Interface samplegenau liegt |
| **5 Forge und Effekte** | Abschnitt 6, Synthesizer und Effekte in C++ | groß | der Arbeitsbereich Sound Designer entfällt, jedes Rezept als Patch vorliegt |
| **6 Plug-ins** | Fenster, Zustand, Latenzausgleich, Suche, Sperrliste, LV2 unter Linux | mittel | ein abstürzendes Plug-in kein Projekt kostet |
| **7 Linux-Produkt** | MIDI über ALSA, JACK/PipeWire, Schlüsselablage, Schriften, Flatpak oder AppImage | mittel | gleiche Tests und gleicher Funktionsumfang wie unter Windows |
| **8 Logic-Lücken** | Ordner- und Regionsautomation, MPE, Varispeed, bessere Session Players, Klangbibliothek | offen | nach Nutzen einzeln entscheiden |

Phase 2 kann parallel zu Phase 1 laufen, weil Kit-Format und Samples in beiden Engines gleich bleiben. Linux wird ab Phase 0 mitgetestet, Phase 7 betrifft nur Auslieferung und Feinschliff.

### Kriterien für den Prototyp

1. Wiedergabe startet bei 64 Spuren und 10 Minuten in weniger als 0,5 Sekunden, der Speicher wächst nicht mit der Projektlänge.
2. Eine Reglerbewegung ist innerhalb von zwei Gerätepuffern hörbar.
3. 30 Minuten bei 128 Samples ohne Aussetzer unter ASIO und unter Linux.
4. Ein absichtlich abstürzendes Plug-in beendet die Oberfläche nicht, und die Engine startet mit demselben Projekt neu.
5. Spuren mit und ohne Latenz-Plug-in liegen samplegenau übereinander.

## 9. Sofort möglich, unabhängig vom Umbau

- Erledigt: ASIO teilt sich einen Strom, Drumkit spielt Samples.
- README und Programmtitel auf DAW umstellen, Rezepte in der Library einordnen.

## 10. Offene Entscheidungen

| Frage | Empfehlung |
| --- | --- |
| Lizenz | Open Source |
| Engine | Tracktion Engine, abgesichert durch den Prototyp |
| Ort | eigenes Repository, im Spiel bleibt nur der eingefrorene Renderer |
| Focusrite-Modell und Zugang zu einem Testgerät | von dir |
| Samples laden | zuerst Virtuosity Drums (rund 425 MB) und Big Rusty Drums (rund 0,7 GB) |

## Quellen

- ASIO und VST3: [ASIO SDK, Lizenzdatei](https://github.com/audiosdk/asio/blob/main/LICENSE.txt), [VST 3 Lizenz](https://steinbergmedia.github.io/vst3_dev_portal/pages/VST+3+Licensing/VST3+License), [heise zur Freigabe](https://heise.de/-10963451), [PortAudio, ASIO-Quelltext](https://github.com/PortAudio/portaudio/blob/master/src/hostapi/asio/pa_asio.cpp)
- Engine: [Tracktion Engine, Funktionen](https://github.com/Tracktion/tracktion_engine/blob/develop/FEATURES.md), [Tracktion, Preise](https://engine.tracktion.com/), [JUCE, Preise](https://juce.com/get-juce/), [JUCE 9 EULA](https://juce.com/legal/juce-9-licence/)
- Focusrite: [Windows-Treiber](https://support.focusrite.com/hc/en-gb/articles/13070702714130-Focusrite-Windows-Driver-Release-Notes), [Linux-Treiber scarlett2](https://github.com/torvalds/linux/blob/master/sound/usb/mixer_scarlett2.c), [Linux-Treiber FCP](https://github.com/torvalds/linux/blob/master/sound/usb/fcp.c), [alsa-scarlett-gui](https://sources.debian.org/src/alsa-scarlett-gui/0.5.1-1/README.md), [inoffizielle Ansteuerung unter Windows](https://github.com/alexanderdalesio/focusrite-control-2-api)
- Samples: Repositorys in der Tabelle, [MusicRadar mit Weitergabeverbot](https://www.musicradar.com/news/free-hybrid-drum-samples-324-roland-808-kick-snare-clap-tom-and-percussion-hits)

# Changelog

## 2.7.0 (2027-01-02)

- **FM Six**: Neuer FM-Synthesizer unter **Sound → FM Six…**, auch in anderen Hosts. Sechs Operatoren und die 32 Algorithmen des DX7, dazu neun Wellenformen und eigenes Feedback je Operator, Überblenden zwischen zwei Algorithmen, Unison, Filter, Chorus, Echo und Hall. 61 eigene Presets von klassischen E-Pianos bis zu modernen Bässen und Flächen. Lädt DX7-Bänke (`.syx`).
- **Analog Five**: Neuer analoger Synthesizer unter **Sound → Analog Five…**, auch in anderen Hosts, im Stil der fünfstimmigen Geräte um 1980. Zwei Oszillatoren mit Sync, Filter mit 24 dB in zwei Schaltungen, Poly-Mod, Wheel-Mod und Unison, dazu Chorus, Echo und Hall. 50 eigene Presets, von Bläsern und Streichern über Sync Leads bis zu Poly-Mod-Glocken.
- **Gute Klänge ohne Download**: Die Library zeigt die Presets von FM Six und Analog Five und fünf von Vintage Keys in ihren Kategorien. Ist eine Aufnahme nicht installiert, spielt in Vorlagen, Loops und MIDI-Dateien der ähnlichste dieser Klänge statt einer einfachen Nachbildung.
- **Save… in der Library** speichert jetzt auch Plug-in-Instrumente mit ihrer Einstellung.

## 2.6.0 (2027-01-01)

- **Alle Instrumente auf einmal laden**: Beim ersten Start bietet Tapemouth an, alle 57 aufgenommenen Instrumente herunterzuladen (6 GB). Später geht das jederzeit unter **Settings → Sound Library…** oder unten in der Library, ganz oder in Auswahl. Geladen wird im Hintergrund, nach einem Neustart geht es weiter.
- **Mehr Hilfe**: Vier neue Lektionen zeigen das Fenster, Noten, Klänge und Soundeffekte für Spiele. Sechs Tutorials führen bis zum fertigen Ergebnis (**Help → Lessons → All Tutorials**). Neue Kapitel im Handbuch: Songs aufbauen, Sounds für Spiele, Umstieg von Logic Pro und Begriffe. Links im Handbuch öffnen Kapitel und starten Lektionen.
- **Keine Nachahmungen mehr**: 35 berechnete Klänge, zu denen es eine Aufnahme gibt, stehen nicht mehr in der Library, etwa Synth Flute und Synth Saxophone. Vorlagen, Loops und MIDI-Import nehmen die Aufnahme. Ist sie nicht installiert, spielt ein ähnlicher mitgelieferter Klang. Alte Projekte klingen wie bisher.
- **Synth Horn Section**: Tiefe Töne waren bis zu 20 dB zu leise, jetzt sind alle Lagen ähnlich laut.

## 2.5.0 (2027-01-01)

- **Aufgeräumte Plug-in-Fenster**: **Motion** blendet Kurven und Spielquellen ein und aus, bei Effekten sind sie anfangs eingeklappt. Vintage Keys zeigt nur die Regler des gewählten Instruments, Vault Resonance hat zwei Seiten, Script FX bricht lange Zeilen um, und Motion FX zeigt seine Effektwahl als Menüs.
- **Aufnahmen und Modelle statt berechneter Klänge**: 139 Instrumente und Kits klingen jetzt nach echten Aufnahmen (CC0 oder gemeinfrei) oder nach physikalischen Modellen, etwa Tonrad-Orgeln, Clavinet, Spieluhr und Panflöte. Sie gehören zum Programm. Alte Projekte klingen wie bisher.
- **FM-Pianos entfernt**: Digital Keys und Glass FM Piano stehen nicht mehr in der Library. Projekte damit öffnen weiter.
- **15 weitere Instrumente zum Herunterladen**: Solo Cello, Sitar, Dan Tranh, Tremolo und Pizzicato Strings, Steel String, Jazz und Distortion Guitar, Guitar Banjo, Renaissance Organ, Button Accordion, Ocarina, Hand Bells, Slit Drum und Wine Glasses.
- **Echt vor nachgeahmt**: Ist ein aufgenommenes Instrument installiert, verschwindet seine Nachahmung aus der Library, und neue Spuren, Vorlagen, Loops, Session Players und MIDI-Import nehmen die Aufnahme.
- **Virtuosity Drums**: Closed Hat spielt jetzt die geschlossene Hi-Hat, die offene liegt auf einer eigenen Taste. Wer das Kit schon installiert hat, entfernt es in der Library und lädt es neu. Das gilt auch für andere SFZ-Kits, deren Hi-Hat nur das Pedal öffnet.
- **Live Loops bleiben im Takt**: Endet der Klang einer Szene vor ihrem letzten Schlag, wird der Loop nicht mehr verkürzt.
- **Low-Latency Monitoring**: Das Side Chain bleibt beim richtigen Effekt, wenn ein Effekt davor übersprungen wird. Auch die Kanalzüge einzelner Trommeln überspringen jetzt Effekte mit langer Verzögerung.

## 2.4.0 (2027-01-01)

Die Abnahme von Hand mit echten Audio-Interfaces und kommerziellen Plug-ins steht noch aus, siehe `docs/beta-testplan.md`.

- **Zwei neue Instrumente** unter **Sound**, auch in anderen Hosts:
  - **Vintage Keys**: Orgel mit drehendem Cabinet, zwei E-Pianos und Clav, berechnet statt gesampelt.
  - **Drum Synth**: 16 berechnete Trommeln mit eigenen Reglern und einzelnen Ausgängen je Pad.
- **Sechs neue Effekte** unter **Tapemouth VST3**:
  - **Audio Repair** entfernt Brummen, Knackser, Rauschen und Raumklang.
  - **Vocal Rider** hält eine Stimme auf gleicher Lautstärke, ohne sie zu verdichten.
  - **Mastering Assistant** hört eine Mischung an und stellt Klang, Breite und Lautheit ein.
  - **Phase Align** bringt zwei Mikrofone derselben Quelle in Deckung.
  - **Motion FX** steuert zwei Effekte mit einem Finger oder auf einer Bahn im Songtempo.
  - **Script FX** macht aus wenigen Zeilen Text einen eigenen Effekt.
- **MPE**: Jede Note hat ihre eigene Tonhöhe, ihren eigenen Druck und ihr eigenes Gleiten, beim Spielen, in der Aufnahme, im Piano Roll und in MIDI-Dateien. Einschalten unter **Settings → MIDI Devices… → Keyboard sends MPE**. Die eingebauten Instrumente und HELIX folgen, VST3-Instrumente mit **Send MPE**.
- **Hardware Insert** (**Utility**) schickt eine Spur durch ein externes Gerät und gleicht die gemessene Laufzeit aus.
- **Verschachtelte Track Stacks**: Ein Stack kann in einem anderen liegen, ein Bus in einen anderen Bus führen.
- Sampler: Beim Morphen klingt der Ausklang auch zwischen zwei Stufen gleichmäßig. Bei Klavieren war er dort bis zu 3 dB leiser.
- VST3-Instrumente mit Zusatzausgängen, die der Hersteller ausgeschaltet lässt, klingen nicht mehr doppelt. Surge XT war dadurch 6 dB zu laut. Beim Aufklappen der Einzelausgänge starten diese Züge stumm.
- `build.ps1` findet Python auch, wenn `AETHERFORGE_PYTHON` nur den Programmnamen nennt. Daran scheiterte das Windows-Paket auf GitHub.
- **Echtzeit-Engine & Latenzsicherheit (Phase 0 & 1):**
  - Lock-free unveränderliches `AudioBinding` mit epochenbasierter Freigabe statt `ScopedTryLockType` im Audio-Thread.
  - 64-Bit-`double`-Summierung (`Engine::mixes`) und atomare Send-Pegel-Updates über `kPatch` ohne Graph-Neukompilierung.
  - Protokoll-Handshake (`kProtocolVersion = 4`) verhindert inkompatible Engine-/GUI-Stände (`"Invalid instrument"`-Schutz).
  - Echtes chunked Streaming beim Export (`render_to_file()`, 65.536-Frame-Blöcke, 2-Pass-Peak/LUFS-Messung, atomares Umbenennen).
  - Undo mit Structural Sharing und Interning von VST3-Zuständen; Limits erhöht (`MAX_CLIPS = 1024`, `MAX_NOTES = 65536`, `MAX_AUTOMATION_POINTS = 16384`).
- **VST3-Hosting (Phase 2):**
  - Sub-Block-Automation (`kBlock = 32`) für flüssige VST3-Parameterfahrten ohne hörbare Treppen.
  - Weiterleitung von VST3-MIDI-Out an nachfolgende Plug-ins/Effekte.
  - Host-Kopfzeile (28 px) im Plug-in-Fenster mit **A/B**, **Load…/Save…** (`.vstpreset`), **PDC**-Anzeige (Samples + ms), **Pin** (immer im Vordergrund) und Weiterleitung von `Space`, `R`, `C`, `Strg+Z`, `Strg+Y`/`Strg+Umschalt+Z`, `Strg+S`.
  - Automatischer Bypass des auslösenden Plug-ins bei Engine-Absturz unter Erhalt des gespeicherten Zustands.
- **DAW-Funktionen (Phase 3):**
  - Bus-zu-Bus-Routing (`GroupBus.output_bus`) mit Zyklusprüfung, topologischer Sortierung und PDC-Abgleich.
  - Automation für Busse, Master und Sends sowie gekrümmte (`curve`) und gestufte (`step`) Automationssegmente.
  - Kanalzug-Grundlagen: `input_gain_db`, `phase_invert` (pre-FX), `mono_master` und `low_latency_mode`.
  - Nicht-destruktives **Track Freeze / Unfreeze**.
  - Allgemeine MIDI-CC-Spuren (0–127) mit Roundtrip-MIDI-Dateiexport und nativer CC-64-Sustain-Verlängerung.
  - Echtzeit-WSOLA (`stretch_mode = 1`, allokationsfrei), Clip-Gain-Hüllkurven, Ripple-Edit (`off`/`track`/`all`) und Stem-Export inklusive Bussen.
- **GUI & Workflow (Phase 4):**
  - Pro-Spur-/Pro-Bus-CPU-Last und aktive Stimmen via `kPerf` (Protokoll 4) im neuen **Performance Monitor** (`View → Performance Monitor…`, `Strg+Umschalt+M`) mit 1-Klick-Freeze/Unfreeze.
  - Mehrfachauswahl von Spuren (`Strg+Klick` / `Umschalt+Klick`) mit relativen Fader-Deltas, Mute und Solo.
  - Suchfeld und Typfilter im Mixer (`All`, `Audio`, `Instruments`, `Buses`, `VCAs`, `Selected`) sowie inkrementelles Icon-Caching.
  - Smart-Tool-Fade-Zonen an den Ecken nicht ausgewählter Audioregionen.
  - Multi-Monitor-Begrenzung (`clamp_to_screens()`) für abgekoppelte Mixer-, Piano-Roll- und Monitor-Fenster.
  - Optimierter Fast-Path (`64`-Spur-`kPatch` ca. `7,6 ms`, `16`-Spur-Render ca. `8,2×` Echtzeit).
- **Beta-Packaging, Stabilität & Diagnose (Phase 5):**
  - Windows-GUI-Build ohne Konsolenfenster (`--windowed`, `console=False`), rotierendes Logfile (`logs/tapemouth.log`, `sys.excepthook`), Inno-Setup-Skript (`packaging_hooks/tapemouth.iss`) und `windows-package`-CI-Job.
  - Projekt-Schema-Versionierung (`schema_version = 2`) mit automatischer Migration von v1-Projekten sowie automatischem `.bak`-Backup vor dem Überschreiben.
  - Lokaler Diagnosebericht-Export (**Help → Export Diagnostic Report…**) als ZIP (ohne Netzwerkzugriff/Telemetrie).
  - Neuer 64-Spur-Soak-Test (`tests/test_beta_phase5_soak.py`) und manuelles Beta-Abnahmeprotokoll (`docs/beta-testplan.md`).

## 2.3.0 (2027-01-01)

- **MIDI-Controller zuweisen**: Rechtsklick auf einen Regler oder Fader → **Assign MIDI Controller…**, am Keyboard drehen, fertig. **Settings → MIDI Controllers…** (Strg+L) zeigt alle Zuweisungen. Sie gelten in jedem Projekt, Klangregler folgen der gewählten Spur. Ein Regler übernimmt ohne Sprung.
- **Einzelausgänge**: Hat ein VST3-Instrument mehrere Ausgänge, öffnet der Pfeil im Kanalzug für jeden einen eigenen Zug mit Fader, Panorama, Mute, Solo und Effekten.
- **Morphen im Sampler**: **Morph With…** verbindet eine Aufnahme mit einer zweiten. Der Regler **Morph** führt stufenlos von der einen zur anderen, auch per LFO, Hüllkurve, Anschlag oder Modulationsrad. Die zweite Aufnahme wird automatisch auf die Tonhöhe der ersten gestimmt.
- VST3-Plug-ins mit Umlauten im Namen laden jetzt auch dann, wenn ihre Datei den Namen in einer älteren Kodierung enthält.

## 2.2.0 (2027-01-01)

- **ElevenLabs-Samples für Gitarren, 808s, Bässe, Pads und VST3-Quellen (304 Credits verbraucht):**
  - 24 spielbare Instrumente wurden gesampelt, auf `-1,5 dBFS` normalisiert, FFT-tonhöhenkalibriert, mit Loops versehen und ersetzen ihre Synth-Gegenstücke nahtlos in der Library (ohne Duplikate): 8 Gitarren (`Synth Clean Electric`, `Synth Crunch Guitar`, `Synth Lead Guitar`, `Synth Palm Mute`, `Synth Twelve String`, `Synth Slide Guitar`, `Synth Ukulele`, `Synth Banjo`), 10 Bässe/808s (`808 Sub`, `Trap Glide 808`, `Synth String Bass`, `Round Finger Bass`, `Picked Bass`, `Muted Bass`, `Slap Machine`, `Metal Bass`, `Analog Bass`, `Reese Bass`) und 6 Pads (`Warm Pad`, `Synth Choir`, `Evolving Spectrum`, `Glass Pad`, `Cold Void`, `Tape Memory`).
  - 9 Rohmaterial-WAVs (24-Bit/48 kHz) für die eigenen VST3-Plug-ins liegen unter `sounds/vst-sources/` bereit (`euclidean-drone`, `vault-resonance`, `material-resonator`, `slice-sampler`).
- **3-Phasen-Synth-Upgrade für verbliebene Instrumente:**
  - Engine: subtiler deterministischer Analog-Pitch-Drift (±0,8 Cent) für mehrstimmige Synth-Voices (`voices > 1`) in `native/synth.h`; keine Beeinflussung von Samplern oder reinen Einzeltönen.
  - Vier neue akustische Formant-Wavetables (`Bowed String`, `Brass Bell`, `Woodwind Reed`, `Electric Piano`, Wavetable-Cache `VERSION = 2`).
  - Überarbeitete Presets für `Strings`, `Winds & Brass`, `Keys`, `Mallets`, `Pluck`, `Lead`, `Pad`, `Bass` und `Game FX` (ausdrucksstärkere Velocity-/Modwheel-/Bogen-/Atem-Modulation, dezentes `random -> pan`, Hochpass-Rumpelfilter bei dichten Pads/Leads).
- Bugfix: Absturz beim Speichern der Audio-Einstellungen behoben (entfernten `prefs.output_id()`-Aufruf in `gui/audio_settings.py` bereinigt).
- Lock-free Parameter-Updates (`kPatch`): Fader, Panorama, Mute, Solo, VCA, Bus-Pegel und nicht-automatisierte Insert-Regler werden ohne Graph-Neukompilierung direkt in die laufende Engine gepatcht (`~3 ms` statt `39 ms` bei 64 Spuren).
- Echtzeit-Engine skaliert live und offline dynamisch auf bis zu 16 Threads (bisher max. 5 live).
- True-Peak-Limiter mit optionalem 4×-Oversampling gegen Intersample-Peaks (Standard für neu eingefügte Limiter, alte Projekte bleiben unverändert).
- Dynamischer Channel EQ: Jedes Glocken- und Kuhschwanzband bietet optional `dynamic_db` und `threshold` (Shift+Mausrad im Graphen, Rechtsklick auf die `Dyn`-Zelle für den Threshold).
- Guitar Amp unterstützt eigene Cabinet-Impulsantworten (**Cab IR…** / **Clear IR**), verzögerungsfrei gefaltet.
- Oberfläche mit 60-FPS-Takt und gezieltem Neuzeichnen von Abspielkopf und Pegelanzeigen.
- Mixer und Piano Roll lassen sich per **Pop Out** / **View → Detach…** für Zweitmonitore abdocken und beim Schließen wieder andocken.
- VST3-Plug-in-Fenster leiten die Leertaste zum Transport weiter; unter Windows nutzt der Scanner bei nicht-ASCII-Pfaden einen 8.3-Kurzpfad-Fallback.
- **Separate into Stems** erkennt automatisch verfügbare GPU-Provider (`CUDA`, `DirectML`, `CoreML`) mit sauberem CPU-Fallback.
- Zustandsloses Echtzeit-OLA-Time-Stretching in C++ (`stretch_mode = 1`) erhält die Tonhöhe bei variabler Abspielgeschwindigkeit.
- Piano Roll zeigt optional **Ghosts** (Noten anderer MIDI-Spuren transparent im Hintergrund).
- Mackie-Control-Universal-Unterstützung (MCU) in den MIDI-Einstellungen für Fader, VPots, Spur-Taster, Bänke und Transport.
- Zehn neue Effekte unter **Tapemouth VST3**, alle auch in anderen Hosts. Das Menü ist jetzt nach Aufgabe sortiert.
  - **Linear EQ**: acht Bänder ohne Phasenverschiebung, auch nur für Mitte oder Seiten, gleicht eine Spur an eine Vorlage an.
  - **Multi Dynamics**: verdichtet, öffnet oder hebt bis zu vier Bänder getrennt.
  - **Master Limiter**: hält die Grenze auch zwischen den Samples ein, misst die Lautheit und stellt sich auf ein Ziel ein.
  - **Stereo Field**: Breite je Frequenzbereich, Bass in der Mitte, Anzeige der Mono-Tauglichkeit.
  - **Colour Drive**: sechs Arten Verzerrung für einen frei wählbaren Bereich, bei gleicher Lautstärke.
  - **Low and Air**: Sub unter den Tönen und neue Obertöne darüber.
  - **Stompboxes**: Pedalbrett mit zwölf Pedalen auf sechs Plätzen.
  - **Tap Delay**: 16 Echos zum Zeichnen oder Klopfen, jedes mit Platz, Filter und Tonhöhe.
  - **Ensemble**: Chorus mit bis zu acht Stimmen, String Machine und Orgelvibrato.
  - **Ring Shifter**: Ringmodulation, auch mit einer anderen Spur, und Frequenzverschiebung mit endlosen Treppen.
- Der MIDI-Import wählt zu jeder Stimme das passende Instrument, bisher klang alles außer Schlagzeug nach E-Piano. Installierte Aufnahmen haben Vorrang. **File → Import Audio or MIDI…** und der Browser legen für MIDI-Dateien immer neue Spuren an.
- Library: Rechtsklick → **Delete Download…** löscht ein geladenes Instrument samt entpackten Aufnahmen. Was das offene Projekt benutzt, bleibt geschützt.
- Vor dem Download steht jetzt, dass die Aufnahmen entpackt ein Mehrfaches an Platz brauchen.
- Der Zwischenspeicher wächst nicht mehr unbegrenzt: Beim Beenden bleiben höchstens 20 GB, zuletzt Benutztes zuerst.
- **Separate into Stems** trennt mit einem trainierten Modell in Drums, Bass, Voice, Guitar, Piano und Other, deutlich sauberer als bisher. Die gewünschten Stems lassen sich wählen, die Arbeit zeigt ihren Fortschritt und lässt sich abbrechen. Das Modell (136 MB) lädt das Programm nach Bestätigung einmalig. Das bisherige Verfahren bleibt als **Quick** ohne Download.
- HELIX: neue Bank **Vintage** mit 24 Klängen im Stil klassischer analoger Synthesizer, von Brass und Strings über Glocken bis zu Leads und Bässen.
- HELIX: neue Seite **Analog** mit Oszillator-Sync, dessen Hüllkurvenfahrt, Pulsbreitenmodulation und einem Filter mit bis zu 24 dB je Oktave. Bestehende Projekte und Presets klingen unverändert. Ältere Versionen von HELIX öffnen neu gespeicherte Presets und Projekte nicht.
- Fünf weitere Plug-ins haben Presets **Vintage** und **Modern**, zusammen 63. Bestehende Projekte und Presets klingen unverändert.
  - Slice Sampler: acht neue Kits, von klassischen Drumcomputern bis Trap, Techno, Drum & Bass und Lo-Fi, gewählt mit **Bank**.
  - Chord Vocoder: **Waves** für dichte Akkorde, **Sub** und **Drive**.
  - Material Resonator: gestimmte Körper für E-Piano, Celesta, Kalimba, Handpan und Vibraphon, dazu **Pickup** und **Tremolo**.
  - Vault Resonance: Streicher, Chor, Flöte, Orchester und Drähte als **Source**, **Tape** für den Klang alter Tonbänder.
  - Euclidean Drone: zehn neue Quellen mit **Reel**, von Kurzwelle und altem Klavier bis zu Rhythmen für Techno.
- HELIX braucht bei 96 kHz nur noch die Hälfte und bei 192 kHz ein Viertel der Rechenzeit. Bei voller Polyphonie konnte es dort zu Aussetzern kommen. Der Klang ist jetzt bei jeder Abtastrate derselbe.
- Synthesizer: FM auf Sägezahn, Rechteck, Dreieck und Wavetable sowie die Warps **Sync** und **Pulse** erzeugen kaum noch Störtöne neben der gespielten Tonhöhe. In mittlerer Lage sinken sie bei FM von rund −20 auf unter −70 dB.

## 2.1.1 (2026-12-31)

- Beat Bender knackst nicht mehr, wenn **Soft** hoch eingestellt ist und viele Schnitte dicht aufeinander folgen.
- Chord Vocoder behält seinen Akkord, wenn die Tonleiter gewechselt wird und gerade niemand singt.

## 2.1.0 (2026-12-31)

- Neuer Sampler: beliebig viele Aufnahmen je Tonhöhe und Anschlagstärke, Wechselsamples, Halteschleifen, Loslassgeräusche und umschaltbare Spielweisen. Tonhöhen und Schleifen findet er auf Wunsch selbst.
- SFZ-Import für Instrumente, bisher nur für Drum Kits.
- 40 aufgenommene Instrumente zum Nachladen in der Library: Klaviere, E-Pianos, Orgel, Cembalo, Bässe, Gitarren, Streicher, Bläser und Mallets.
- Neuer Synthesizer: Wavetables mit eigenem Import, Saiten- und Körpermodell, zweites Filter, zweite Hüllkurve, zwei LFOs, freie Modulation, Mono und Legato mit Glide. Sägezahn, Rechteck und Dreieck klingen auch in hohen Lagen sauber, **Drive** erzeugt weniger Störgeräusche.
- Fünf eigene VST3-Instrumente sind fest im Programm enthalten: Euclidean Drone, Vault Resonance, Slice Sampler, Material Resonator und HELIX. Sie laufen auch in anderen Hosts.
- Die fünf Instrumente haben gruppierte Fenster mit Einheiten, Undo und zusammen 112 Presets. Drone, Muster und Echos folgen auf Wunsch dem Songtempo. Der Slice Sampler zerlegt Loops und hat eigene Klangregler je Pad.
- Slice Sampler: Ende und Anschlagstärke-Ebenen je Pad. Im Mixer lässt er sich in 16 Pad-Kanäle aufklappen.
- Vault Resonance: vier Szenen mit **Morph**, **Tension**, eigene Pegel für Pad und Rufe, Häufigkeit, Tiefe und Panorama je Ruf und eine eigene Raumaufnahme.
- Euclidean Drone, Vault Resonance, Slice Sampler und Material Resonator: zwei gezeichnete Kurven im Songtempo, Anschlagstärke, Tonhöhe, Modulationsrad, Aftertouch und Zufall bewegen jeden stufenlosen Regler. Quelle auf den Regler ziehen genügt.
- HELIX: **From sample…** sucht zu einer Aufnahme acht Klänge, die ihr nahekommen und sich weiter züchten lassen.
- Material Resonator: Eine Aufnahme liefert bis zu 24 Teiltöne als Körper.
- Slice Sampler: **Kit from Folder…** stellt aus einem Ordner ein Kit zusammen, **Chance** und **Repeat** variieren das Muster.
- Euclidean Drone: **Harmony** verteilt Grains auf Akkordtöne. Vault Resonance: **Freeze** hält den Hall an.
- Presets von Euclidean Drone und Material Resonator sind ähnlicher laut, **String Machine** verliert in Mono weniger. Projekte behalten ihren Klang.
- Fünf eigene VST3-Effekte mit 53 Presets, im Insert-Slot unter **Tapemouth VST3** und in anderen Hosts:
  - **Voice Tuner** stimmt Gesang in Echtzeit, erkennt die Tonart und singt auf Wunsch zwei weitere Stimmen.
  - **Chord Vocoder** spricht durch Akkorde, die der Melodie folgen, oder durch eine andere Spur.
  - **Beat Bender** wiederholt, dreht, bremst und zerschneidet den Beat in 16 Schritten.
  - **Resonance Tamer** findet Pfeifen und Härten und senkt nur sie ab.
  - **Track Unmasker** nimmt nur die Frequenzen zurück, mit denen eine Spur eine andere verdeckt.
- HELIX: **Morphing Lab** mischt zwei bis vier Klänge auf einem XY-Feld.
- Exporte enthalten den vollständigen Ausklang von VST3-Instrumenten. Eingebaute Muster enden mit dem Song.
- **Vary** in den VST3-Instrumenten ändert den Klang jetzt immer. Bisher blieb er gelegentlich gleich.
- Startseite mit fünf Vorlagen, vier Demo-Songs und den letzten Projekten.
- Hilfe im Programm: Handbuch mit Suche, **F1** für den Bereich unter dem Mauszeiger, geführte Einführung und Befehlssuche mit **Strg+Umschalt+P**.
- **Help → Add to Start Menu** legt einen Startmenü-Eintrag an und öffnet Projekte per Doppelklick. **Check for Updates…** sucht auf Klick nach einer neueren Version.
- 113 eingebaute MIDI-Loops im Browser. Sie folgen Tempo und Tonart und klingen beim Vorhören im Takt des laufenden Songs.
- **Add to My Loops** behält eine Region mit ihrem Klang für alle Projekte. **Add Folder…** im Loop-Browser zeigt eigene Audio-Loops, sie folgen Tempo und Tonart.
- Sechs geführte Lektionen unter **Help → Lessons**: Beat bauen, aufnehmen, arrangieren, mischen, Audio bearbeiten.
- Synthesizer: Obertöne selbst zeichnen, in vier Stufen mit Überblendung. Sampler: granulare Betriebsart.
- Dehnen und Transponieren mit eigenen Verfahren für Akkorde, Schlagzeug, Einzelstimmen und Bandeffekt, automatisch gewählt. Mehrfaches Dehnen geht immer von der ersten Aufnahme aus. Vorhandene Regionen klingen unverändert.
- **Follow Tempo**: Audioregionen dehnen sich mit, wenn sich das Projekttempo ändert.
- Tempoerkennung auch für Aufnahmen mit schwankendem Tempo.
- **Separate into Stems** zerlegt eine Aufnahme in Drums, Bass, Voice und Other.
- **Repeat Section**, **Insert Silence** und **Cut Section** bearbeiten den Cycle-Bereich über alle Spuren, mit Automation, Markern, Akkorden, Tempo und Takt.
- Automation wandert beim Verschieben und Kopieren von Regionen mit. **Mix → Move Automation with Regions On/Off** schaltet das ab.
- Expression (CC 11) und Breath (CC 2) aufnehmen, zeichnen, importieren und exportieren. VST3-Instrumente erhalten Aftertouch jetzt als Aftertouch, bisher kam er als Modulationsrad an.
- Aufnahmen und Quelldateien bis zwei Stunden (bisher 30 Minuten), Songs bis 4000 Takte.
- Neue Effekte: Rotor Cabinet, Vintage EQ, Stereo Delay im Songtempo, Multiband Compressor, De-Esser, Transient Shaper, Auto Filter und Guitar Amp.
- Compressor, Reverb und Phaser haben umschaltbare Modelle. Vorhandene Projekte klingen unverändert, dort bleibt **Classic** beziehungsweise **Clean** gewählt. Neue Projekte nutzen für den gemeinsamen Hall das Modell **Hall**.
- Der Channel EQ zeigt das Spektrum, Dynamikeffekte zeigen die Pegelminderung.
- 112 Einstellungen für Effekte und 42 für ganze Kanalzüge, bisher 21 und 11.
- Regions- und Klangeffekte öffnen dieselben Regler wie im Mixer, mit denselben Einstellungen.
- Bis zu 128 Spuren (bisher 64) und 16 Busse (bisher acht), Sends auf Wunsch vor dem Fader.
- Audiogerät und Plug-ins öffnen beim Einfügen eines Plug-ins und beim Musical Typing im Hintergrund. Das Fenster bleibt dabei bedienbar.
- VST3-Plug-ins stehen jetzt in jedem Insert-Slot zwischen den eingebauten Effekten, auch auf Bussen, Trommelzügen und dem Stereo-Ausgang. Alte Projekte werden beim Öffnen übernommen.
- Alle Regler von VST3-Plug-ins lassen sich automatisieren, auch mit Touch und Latch im Fenster des Plug-ins.
- VST3-Plug-ins erhalten Tempo, Taktart und Position des Songs, nutzen Side Chain und bieten ihre Werkseinstellungen im Slot-Menü an. Ändert ein Plug-in seine Latenz, gleicht das Programm sie sofort aus.
- Plug-ins laden im Hintergrund. Bisher stand das Fenster dabei still.
- Eine Änderung, die das Projekt unlesbar machen würde, nimmt das Programm sofort zurück.
- Die Engine stürzt beim Entfernen eines Plug-ins nicht mehr gelegentlich ab.
- **Musical Typing** schließt sich mit dem Hauptfenster.
- Fenster **Edit Instrument…** mit allen Reglern, Tastaturkarte und Wellenform.
- 176 Synthesizer-Patches in elf Kategorien, alle nach Messung ähnlich laut, ersetzen die alten. Nachgeahmte Naturinstrumente heißen jetzt „Synth …“. Spuren in vorhandenen Projekten behalten ihre Einstellungen, können aber etwas anders klingen.
- Aufnahmen überstehen es, wenn die Festplatte bis zu zehn Sekunden hängt. Bisher endete die Aufnahme nach rund einer Sekunde.
- Fällt das Audiogerät aus oder ändert sich seine Abtastrate, meldet das Programm es nach wenigen Sekunden und behält die Aufnahme bis dahin. Bisher blieb die Wiedergabe ohne Hinweis stehen.
- Nach einem Absturz bietet der nächste Start unterbrochene Aufnahmen zum Einfügen an.
- Drum Kits laden im Hintergrund mit Fortschritt und lassen sich anhalten. Bisher war die Oberfläche währenddessen gesperrt.
- Eigene Kanalzüge für Kick, Snare, Hi-Hat, Toms, Becken und Percussion. Der Pfeil im Namensschild eines Drum-Kanals klappt sie auf.
- Plug-in-Manager: findet installierte VST3-Plug-ins, prüft sie in einem eigenen Prozess und sperrt einzelne. Stürzt die Engine in einem Plug-in ab, nennt das Programm es und bietet an, es zu sperren.
- Die Engine verteilt Spuren und Busse auf mehrere Prozessorkerne.
- Zwei offene Fenster sichern getrennt. Bisher überschrieben sie sich gegenseitig die Sicherung, und das zweite Fenster ließ sich nicht immer öffnen.
- Linux: MIDI-Ein- und -Ausgänge über den ALSA-Sequencer und ein Skript für ein fertiges Paket.

## 2.0.2 (2026-12-29)

- Drum Kits lassen sich unter Windows wieder zuverlässig herunterladen. Bisher brach der Download oft mit „The sound library contains an invalid path“ ab.

## 2.0.1 (2026-12-29)

- Neues Tapemouth-Logo mit Mund und Magnetband im leeren Arrangement und als Programmsymbol.
- 15 neue Symbole für Spuren, Mixer, Bibliothek und Werkzeugleiste. Die [Symbolübersicht](docs/symbole.md) erklärt alle 50 Symbole und die zugehörigen Tastenkürzel.
- Automatische Zuordnung der Spursymbole zu Instrumenten und Patches. Ein Doppelklick auf das farbige Spursymbol bietet 17 Symbole zur Auswahl. **Automatic** stellt die automatische Zuordnung wieder her.
- Eigene Symbole für das Folgen des Abspielkopfs, die Spurhöhe und den Zoom der Zeitachse. Die Werkzeugleiste passt sich schmalen Fenstern an.

## 2.0.0 (2026-12-29)

- Neuer Name: Tapemouth, bisher AetherForge Audio.
- Open Source unter AGPLv3 in eigenem Repository.
- Neue Audio-Engine in Echtzeit als eigener Prozess (C++ mit JUCE). Wiedergabe beginnt ohne Vorberechnung, Regler wirken beim nächsten Gerätepuffer, Projekte brauchen nur einen Bruchteil des Arbeitsspeichers.
- Ein Gerätestrom für Wiedergabe, Aufnahme und Live-Spiel: ASIO, WASAPI mit niedriger Latenz, ALSA und JACK. Live gespielte Noten und Mithören laufen durch Plug-ins und Fader der Spur.
- VST3-Plug-ins mit eigenem Fenster, vollständig gespeichertem Zustand und Latenzausgleich. Nach einem Absturz der Engine startet **Play** sie neu.
- Aufgenommene Drum Kits Virtuosity Drums und Big Rusty Drums in der Library, Download auf Nachfrage.
- Grenze für Quelldateien und Aufnahmen von 5 auf 30 Minuten angehoben.
- PortAudio, Pedalboard und der alte Mixer sind entfallen.
- Drum Kits aus Audiodateien mit Anschlagstufen, Wechselsamples, Mikrofonen und Hi-Hats, die sich gegenseitig abschneiden. Dazu Drum Kit Designer und Import von SFZ-Kits.

- Aufklappbare Takes mit Quick Swipe Comping, eigener Autopunch-Bereich, Track Stacks mit Hauptspur, Screensets.
- Flex Time mit Markern, Tempoerkennung für Audioregionen, gleitende Tempoänderungen.
- Akkordspur mit Erkennung aus MIDI, MIDI Transform, Note Repeat, Aftertouch, MIDI FX Note Repeater und Randomizer.
- **Measure…** in den Audioeinstellungen bestimmt die Aufnahmekorrektur über Lautsprecher und Mikrofon.
- VCA-Fader, Pegel- und Lautheitsanzeige, Stimmgerät und 18 weitere Patches.

- Schnellere Wiedergabe nach Änderungen und blockweises Lesen geeigneter Aufnahmeausschnitte.
- Lokale Audiogeräte-Einstellungen, ASIO-fähige Windows-Bibliothek, Monitoring und synchrone Mehrspuraufnahme.
- Projektpakete mit geprüften Audioquellen sowie erneute Zuordnung lokal installierter Plug-ins.

- Studio in Tracks mit Tempospur, Taktwechseln, Session Players, Live Loops und aufklappbaren Track Stacks.
- Flex Pitch für einstimmige Audioregionen und Notensatz mit MusicXML- und PDF-Ausgabe.
- VST3 und Audio Units über Pedalboard sowie Raumklangexport als ADM BWF und 7.1.4-WAV.

- Tracks workspace rebuilt after Logic Pro: control bar with LCD, library, inspector with channel strips, mixer, smart controls, editors, browser, lists and notes.
- Software instrument tracks (synth, sampler, drum kit) with patches, MIDI regions, piano roll, step sequencer, Musical Typing, MIDI recording and MIDI file import/export.
- Nine timeline tools with a second tool on Ctrl, region loops, non-destructive quantize, markers, pan automation, cycle changes during playback, bounce in place.
- Touch and latch automation for volume and pan, MIDI FX (arpeggiator, chord trigger, transposer, velocity), Capture as Recording, tap tempo and Go to Position.
- Step input and track alternatives. The arpeggiator and the velocity processor work while playing live.
- Pitch bend and modulation wheel: live, recorded, drawn in the piano roll and kept in MIDI files. Tracks can be hidden.
- Automation of every plug-in control including touch and latch, mixer groups, autopunch and sustain pedal.
- Take folders with comping by marquee range, one take per cycle run, and side chains for compressor and noise gate.
- Eight buses with sends, master inserts and plug-in windows, including channel EQ, compressor, limiter, noise gate and pitch shift.
- Reassignable key commands, Save/Save As, recent projects, autosave with crash recovery, bounce to WAV, FLAC or Ogg and track stems.
- Optional ElevenLabs SFX v3/v2 generator shared by desktop and REST jobs.
- Prompt, duration, loop and influence controls, per-user Windows DPAPI credentials and environment override.
- Persistent source cache and provider provenance; preview/export reuse the same take, with no automatic retry after uncertain submissions.
- Explicit cue selection, prompt JSON and dry-run support for game asset exports.
- DAW-style interface: neutral dark theme, control bar with workspace switch, centred transport and LCD, and panel toggles (Inspector I, Mixer X, Automation A, Library Y, Space play/stop, Ctrl+1/2 views).
- Menus reorganised into File, Edit, Sound, Samples, View and Settings. The arrangement's tool strip sits above the tracks and its inspector moves to the left.
- Sound Designer library groups generators by category with search. Inspector values drop trailing zeros and show units (dB, Hz, s, st, ct).

## 1.3.0

- Layers driven by time-varying curves: partial banks, shaped noise bands and Chebyshev waveshapers.
- `audio/imitation.py` measures a sound and rebuilds it from those layers, with adjustable detail, averaging of several sources and a render-compare-correct loop. No source audio enters the result.

## 1.2.0

- Seeded sample pools for sample and granular layers, with all source hashes retained in presets.
- Shared swing and impact motion with per-layer bindings.
- Inharmonic damped modes for impact layers and optional oversampling for FM and waveshaping.
- Imported impulse responses with full or early-reflections convolution.
- Spectrogram view using the render worker's FFT frames.

## 1.1.0

- ARPG-Rezepte mit getrennten Reglern für Bassgewicht, Körnung und Verzerrung.
- Separat editierbarer dumpfer Swoosh und kurzer heller Swish bei Schwert- und Dolchbewegungen.
- Zusätzliche Druck- und Geräuschlayer mit eigenen Hüllkurven und Filtern.

## 1.0.0

- Zeitabhängiges Wiedergabespektrum mit FFT-Fenstern aus dem Render-Worker.
- Konfigurierbare Ausklingzeit für Layer-Filter, Layer-Effekte und Master-Effekte.
- Persistente Desktop- und API-Jobhistorie mit Erkennung unterbrochener Aufträge nach einem Neustart.
- Windows-Standalone-Build mit Desktop- und API-Smoke-Test.

## 0.9.0

- Ausbau von Layer-Editor, Sample-Bibliothek, Time-Stretching, Vorschau, Playhead, A/B, Undo/Redo und Preset-Vergleich.
- Additive, subtraktive und granulare Synthese, Filtermodulation, Tremolo und zwölf Layer-/Master-Effekte.
- 34 ARPG-Rezepte mit eigenen Defaults und maschinenlesbaren Grenzen.
- API-Revisionen, erneute Renderings und Variationen mit begrenzter, gewichteter Randomisierung und Locks.
- Desktop-Batch-Export, Jobübersicht, sichere Abbruchpunkte, Godot-PCM-Export und optionale LUFS-Normalisierung.
- Windows-Standalone-Build und automatisierte DSP-, API-, Desktop- und Godot-Importprüfungen.

## 0.2.0

- FM-Feedback und konfigurierbare Pitch-Hüllkurve mit unverändertem Klang für bisherige Presets.
- Master-Fades im gemeinsamen Renderpfad für Vorschau und Export.
- Reproduzierbares TPDF-Dither beim 16- und 24-Bit-PCM-Export.
- Regressionstests für FM, Fades und Dither sowie API-/Render-Parität mit den neuen Optionen.

## 0.1.0

- Phase 1 mit dunkler PySide6-Workstation und lokalem FastAPI-Server.
- Gemeinsame, validierte Sound-, Layer-, Preset-, Asset- und Jobmodelle.
- Reproduzierbare FM- und Noise-Synthese, nichtdestruktive Sample-Layer und Vier-Layer-Startpreset.
- Wellenform, SoundDevice-Wiedergabe und WAV-Ausgabe in drei Auflösungen.
- JSON-Projekte, unveränderliche Preset-Revisionen und Asset-Verknüpfung.
- REST-Generator-Schemata, Sample-Import und asynchrone Batch-Aufträge.
- Automatisierte DSP-, Export-, Desktop-, Preset-, API- und Jobtests.






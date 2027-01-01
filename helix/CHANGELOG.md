# Änderungen

## 0.1.0 · Entwicklungsstand

- MPE: Nach der Anmeldung durch den Host folgt jede Note auf Kanal 2 bis 16 ihrem eigenen Pitchbend (±48 Halbtöne), Druck und Controller 74 (Filter, zwei Oktaven nach beiden Seiten). Kanal 1 wirkt auf alle.
- Familie **Analog** mit vier neuen Genen: harter Sync von Oszillator B auf A, Hüllkurvenfahrt dazu, Pulsbreitenmodulation durch den LFO und Filtersteilheit von 12 bis 24 dB je Oktave. Format Version 2 mit 68 Genen, ältere Dateien erhalten neutrale Werte und klingen gleich. Die neuen Host-Parameter stehen hinter den bisherigen.
- Bank **Vintage** mit 24 Klängen im Stil klassischer analoger Synthesizer: Brass, Strings und Pads, Keys, Leads, Bässe und ein Effekt.
- Ab 88,2 kHz Geräterate rechnen die Stimmen intern mit der halben, einem Viertel oder einem Achtel der Rate. Der Aufwand steigt nicht mehr mit der Abtastrate, und der Klang ist bei jeder Rate derselbe.
- „From sample…“ sucht zu einer Aufnahme bis zu acht ähnlich klingende Genome, auch per Ziehen einer Datei ins Fenster.
- Morphing Lab für zwei bis vier Quellen mit XY-Automation, Bewegung im Songtempo, Freeze und Export eines einzelnen Genoms. Bestehende Projekte starten ohne Morphing.
- Geringerer Aufwand bei gehaltenen Stimmen, aktiven Grains und synchronisierten Zeitwerten. Nachkommen werden vor dem Vorhören außerhalb des Audiothreads verglichen.

- Eigenständige CMake-Ziele für VST3, Standalone und Offline-Prüfungen.
- 16 Stimmen, vier Oszillatoren, Filter, ADSR, additive Teiltöne, Phasenmodulation, synthetische Grains, Sättigung und Stereo-Echo.
- 68 Gene, zwölf Makros, 15 Generatorprofile, Seed, Mutationen, Sperren, vier Kreuzungsarten und Verwandtschaft über Eltern-Seeds.
- Skalierbarer Editor mit Helix, Klaviatur und Pegelanzeige. Lokaler Preset- und Hostzustand mit Versionsprüfung.
- Reproduzierbarer WAV-Renderer, automatisierte Tests und Messprogramm.
- 27 fertige Klänge in sieben Gruppen, 15 überarbeitete und in der Lautheit angeglichene Profile.
- Parameter mit Einheiten im Host, Hinweise im Editor, Mausrad auf den Reglern.
- Echo im Songtempo. Favoriten, Vergleichskopie und Mutationsstärke im Projekt. Undo und Lab-Verlauf überstehen das Schließen des Fensters.

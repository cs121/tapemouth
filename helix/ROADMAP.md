# HELIX – Entwicklungsplan

## Stand am 30.12.2026

Die Grundlagen und der spielbare Kern der Phase 1 sind vorhanden. Phasen 2 und 3 liefern bereits die genetische Steuerung, die Kreuzungen und mehrere kombinierbare Signalquellen. Die Helix aus Phase 5 dient jetzt als direkter Editor. [Das Prüfprotokoll](TESTING.md) trennt Builds, Funktionsprüfungen, Zeitmessungen und offene Abnahmen.

Als Nächstes haben Laufzeitmessungen auf einem dedizierten Audiogerät, die Begrenzung sehr leiser Zufallsklänge und Abhörtests der Parameterübergänge Vorrang. Danach folgen lokale Mutationsgewichte und eine getrennte Bewertung der Nachkommen pro Profil. Für die spätere Auswahl dürfen sich Lautheit oder Rauschanteil allein nicht als Qualitätsurteil durchsetzen.

## Reihenfolge und Abnahmekriterien

| Priorität | Phase | Nächster prüfbarer Stand |
|---|---|---|
| P0 | 0 · Grundlagen | Bestand, Lizenzen, CMake-Ziele, Datenfluss, Genomvertrag und Testmatrix dokumentieren. |
| P0 | 1 · Instrument | VST3 und Standalone bauen. MIDI samplegenau an 16 Stimmen verteilen, Oszillatoren, Filter und ADSR spielen, automatisieren und Presets wiederherstellen. Offline rendern. |
| P0 | 2 · Genetik | 64 wirksame Gene, reproduzierbare Seeds, kontrollierte Mutation, Sperren, Kreuzung und Makros. Unterschiede im gerenderten Audio prüfen. |
| P1 | 3 · Hybrid | FM/PM und additive Anteile, dann bandbegrenzte Wavetables, asynchrone Grains, Modulationsmatrix und Effektkette. Jede Stufe einzeln messen. |
| P1 | 4 · Evolution | Acht Kandidaten außerhalb des Audiothreads rendern, nach Profil bewerten, vorhören und im Baum mit Undo/Redo, Favoriten und XY-Morphing ablegen. |
| P1 | 5 · Editor | Interaktive Helix ausbauen, erweiterte Parameter, Browser, Suchfilter und Analyzer mit begrenzter Datenrate ergänzen. |
| P1 | 6 · Living Sounds | Deterministische Drift, MIDI-Ausdruck und Temposynchronisation. Ausdruck getrennt vom Erbgut halten und explizit einfrieren. |
| P2 | 7 · Sample-to-Genome | WAV/AIFF offline analysieren, Tonhöhe, Spektrum und Hüllkurve schätzen, iterativ optimieren und Distanz vor und nach der Anpassung messen. |
| P0 vor Veröffentlichung | 8 · Abnahme | DAW- und Gerätetests, Echtzeitprofil, Speicherdiagnose, Validatoren, mindestens 100 kuratierte Presets nach Stabilisierung, Lizenzpaket und Installer. |

Nach jedem Schritt Release bauen, CTest ausführen und offene Nachweise in [TESTING.md](TESTING.md) festhalten. Der MVP benötigt zusätzlich zu Phase 1 hörbare Genetik, mehrere Syntheseverfahren und einen funktionierenden DNA-Editor. Die Veröffentlichung hat weitergehende Anforderungen.

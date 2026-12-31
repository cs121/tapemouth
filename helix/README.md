# HELIX · Evolutionary Synthesizer

Eigenständiges Stereo-Instrument für Windows x64. VST3 und Standalone teilen sich denselben C++20-Kern. Alle Klänge entstehen lokal. Die Standalone-Anwendung benötigt keine laufende Tapemouth-Instanz.

[Build und Start](BUILD.md) · [Prüfprotokoll](TESTING.md) · [Entwicklungsplan](ROADMAP.md) · [Änderungen](CHANGELOG.md)

## In einer Minute zum ersten Klang

1. HELIX starten und im Audiomenü das Ausgabegerät wählen. Auf die Klaviatur klicken oder mit A W S E D F T G Y H U J spielen. MIDI-Kanal 16 wird auch für die interne Klaviatur genutzt.
2. Oben einen der 51 fertigen Klänge oder ein Profil wählen, **<** und **>** blättern. 24 der Klänge liegen in der Bank **Vintage** und erinnern an klassische analoge Synthesizer. „New seed“ erzeugt die nächste deterministische Variante des Profils. „Perform“ zeigt die wichtigsten Regler. Für Details eine Familie anklicken. Die vier Oszillatoren sind unter A bis D erreichbar. **Analog** enthält Oszillator-Sync, Pulsbreitenmodulation und die Filtersteilheit. Für einen Sync-Lead **Sync** auf 100 % stellen, mit **Sync sweep** und **Decay** die Fahrt formen.
3. Ein Segment der Helix nach oben oder unten ziehen. Mit Umschalt fein einstellen, mit Doppelklick den Grundwert aufrufen. Alt und Ziehen dreht die Helix, das Mausrad skaliert ihre Höhe.
4. Rechtsklick oder „Lock gene“ schützt ein Gen vor Mutation und Kreuzung. Mit Umschalt die ganze Familie sperren. Direkte Bearbeitung bleibt möglich. Gelbe Quadrate markieren Sperren, grüne Punkte die zuletzt geänderten Gene.
5. „All genes“ auf „Family“ umschalten, um nur die ausgewählte Familie zu verändern. „Mutate“ übernimmt eine Variation. Mit „Undo“ zurück. „Store B“ merkt sich eine Kopie. Danach einen anderen Klang einstellen und über „Cross“ die Kreuzungsart wählen. Die angezeigte Distanz ist der quadratische Mittelwert der Genabweichungen mit anschließender Wurzel.
6. „Save“ schreibt eine lokale `.helix`-Datei. „Load“ lädt sie. Die DAW speichert denselben Klangzustand. Zusätzlich speichert die DAW bis zu 32 Favoriten, die Vergleichskopie, die Mutationsstärke und „Sync“. Undo und der Verlauf im Lab bleiben erhalten, solange das Plug-in geladen ist, auch bei geschlossenem Fenster.
7. „Evolution Lab“ erzeugt acht Nachkommen. „Play“ spielt einen vor, „Use“ übernimmt ihn, „B“ merkt ihn zum Kreuzen vor, „Fav“ legt ihn zu den Favoriten.
8. „Sync“ richtet das Echo nach dem Songtempo. Projekte aus früheren Ständen öffnen ohne Sync.

## Klang aus einer Aufnahme

„From sample…“ unter der Helix öffnet eine WAV- oder AIFF-Datei. Sie lässt sich auch ins Fenster ziehen. Am besten eignet sich ein einzelner Ton oder Schlag, ausgewertet werden die ersten 1,4 Sekunden. HELIX erkennt die Tonhöhe und sucht einige Sekunden lang im Hintergrund nach Genomen, die ähnlich klingen. Das Instrument bleibt dabei spielbar, „Back to DNA“ bricht ab.

Danach zeigt das Evolution Lab bis zu acht Ergebnisse. „Play recording“ spielt zum Vergleich die Aufnahme, „Match“ nennt die gemessene Ähnlichkeit von Klangfarbe und Lautstärkeverlauf. „Use“ übernimmt einen Klang, „Grow on…“ sucht von den gezeigten Ergebnissen aus weiter. Gesperrte Gene behalten ihren Wert. Die Aufnahme selbst wird nicht im Projekt gespeichert.

HELIX bildet die Aufnahme mit seinen eigenen Oszillatoren nach und spielt sie nicht ab. Sprache, Akkorde und ganze Loops trifft die Suche deshalb nur grob.

## Morphing Lab

„Morphing Lab“ unter der Helix öffnet das XY-Feld. Beim ersten Öffnen ist A der aktive Klang. B übernimmt eine vorhandene Vergleichskopie. Ohne Vergleichskopie schlägt HELIX ein zweites Profil vor. Erst mit dem Ziehen im Feld oder „Morph on“ wird die Mischung hörbar.

- Auf den Namen von B, C oder D klicken, um einen Werksklang, Favoriten, den aktuellen Klang oder die Vergleichskopie zuzuweisen. Mit „Remove source“ lassen sich C und D wieder entfernen.
- Mit zwei Quellen regelt X den Übergang zwischen A und B. Die dritte Quelle belegt die untere Kante. Mit vier Quellen mischt Y zwischen den beiden Paaren A/B und C/D.
- „Motion“ steuert die Größe der Bewegung über acht Viertelschläge. Läuft der Host mit musikalischer Positionsangabe, folgt die Bewegung der Songposition. Ohne Tempoangabe sind es 120 BPM. X, Y, Motion und der Ein/Aus-Schalter lassen sich automatisieren.
- „Back to DNA“ lässt die Mischung aktiv. Die DNA-Regler bearbeiten weiterhin A. „Morph off“ schaltet direkt auf A zurück.
- „Save“ exportiert die momentan gemischten Gene als eigenständige Datei. „Freeze“ übernimmt sie als neues aktives Genom und beendet die Bewegung. „Undo“ stellt A wieder her. Laufende Filter-, Grain- und Echozustände gehören nicht zur Momentaufnahme.

Das DAW-Projekt speichert alle vier Quellen, die Position, den Bewegungsanteil und den Aktivierungszustand. Eine einzelne `.helix`-Datei enthält nur den resultierenden Klang.

## Stand und Grenzen

Die 15 Profile sind parametrisierte Ausgangspunkte, ihre Lautheit ist gemessen und angeglichen. Die Auswahl der 51 fertigen Klänge beruht auf Messungen. Ein Abhörvergleich steht aus. Die Granularstufe verwendet den eigenen Stimmklang. Externe Samples, Wavetable-Import und Sample-to-Genome sind noch nicht verfügbar. Siehe [Roadmap](ROADMAP.md).

[Architektur](ARCHITECTURE.md) · [DSP](DSP_DESIGN.md) · [Genomschema](GENOME_SPECIFICATION.md) · [Lizenzen](THIRD_PARTY_LICENSES.md)

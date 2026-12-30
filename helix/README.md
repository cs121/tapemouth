# HELIX · Evolutionary Synthesizer

Eigenständiges Stereo-Instrument für Windows x64. VST3 und Standalone teilen sich denselben C++20-Kern. Alle Klänge entstehen lokal. Die Standalone-Anwendung benötigt keine laufende Tapemouth-Instanz.

[Build und Start](BUILD.md) · [Prüfprotokoll](TESTING.md) · [Entwicklungsplan](ROADMAP.md) · [Änderungen](CHANGELOG.md)

## In einer Minute zum ersten Klang

1. HELIX starten und im Audiomenü das Ausgabegerät wählen. Auf die Klaviatur klicken oder mit A W S E D F T G Y H U J spielen. MIDI-Kanal 16 wird auch für die interne Klaviatur genutzt.
2. Oben einen der 27 fertigen Klänge oder ein Profil wählen, **<** und **>** blättern. „New seed“ erzeugt die nächste deterministische Variante des Profils. „Perform“ zeigt die wichtigsten Regler. Für Details eine Familie anklicken. Die vier Oszillatoren sind unter A bis D erreichbar.
3. Ein Segment der Helix nach oben oder unten ziehen. Mit Umschalt fein einstellen, mit Doppelklick den Grundwert aufrufen. Alt und Ziehen dreht die Helix, das Mausrad skaliert ihre Höhe.
4. Rechtsklick oder „Lock gene“ schützt ein Gen vor Mutation und Kreuzung. Mit Umschalt die ganze Familie sperren. Direkte Bearbeitung bleibt möglich. Gelbe Quadrate markieren Sperren, grüne Punkte die zuletzt geänderten Gene.
5. „All genes“ auf „Family“ umschalten, um nur die ausgewählte Familie zu verändern. „Mutate“ übernimmt eine Variation. Mit „Undo“ zurück. „Store B“ merkt sich eine Kopie. Danach einen anderen Klang einstellen und über „Cross“ die Kreuzungsart wählen. Die angezeigte Distanz ist der quadratische Mittelwert der Genabweichungen mit anschließender Wurzel.
6. „Save“ schreibt eine lokale `.helix`-Datei. „Load“ lädt sie. Die DAW speichert denselben Klangzustand. Zusätzlich speichert die DAW bis zu 32 Favoriten, die Vergleichskopie, die Mutationsstärke und „Sync“. Undo und der Verlauf im Lab bleiben erhalten, solange das Plug-in geladen ist, auch bei geschlossenem Fenster.
7. „Evolution Lab“ erzeugt acht Nachkommen. „Play“ spielt einen vor, „Use“ übernimmt ihn, „B“ merkt ihn zum Kreuzen vor, „Fav“ legt ihn zu den Favoriten.
8. „Sync“ richtet das Echo nach dem Songtempo. Projekte aus früheren Ständen öffnen ohne Sync.

## Stand und Grenzen

Die 15 Profile sind parametrisierte Ausgangspunkte, ihre Lautheit ist gemessen und angeglichen. Die Auswahl der 27 fertigen Klänge beruht auf Messungen. Ein Abhörvergleich steht aus. Die Granularstufe verwendet den eigenen Stimmklang. Externe Samples, Wavetable-Import und Sample-to-Genome sind noch nicht verfügbar. Siehe [Roadmap](ROADMAP.md).

[Architektur](ARCHITECTURE.md) · [DSP](DSP_DESIGN.md) · [Genomschema](GENOME_SPECIFICATION.md) · [Lizenzen](THIRD_PARTY_LICENSES.md)

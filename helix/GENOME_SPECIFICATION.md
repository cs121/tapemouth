# Sound Genome · Version 2

Genotyp und Genexpression sind getrennt. Ein Gen ist ein endlicher Wert im geschlossenen Intervall [0, 1]. Die 68 Positionen sind in acht Familien gegliedert. Eine Maske kennzeichnet gesperrte Positionen. Der Seed allein beschreibt die Ausgangsvariation. Nach manuellen Änderungen sind die gespeicherten Werte maßgeblich.

| Index ab 0 | Familie | Belegung |
|---|---|---|
| 0–19 | Oscillator | Vier Gruppen aus Wellenform, Pegel, Transposition, Feinstimmung und Pulsbreite |
| 20–27 | Spectral | Grenzfrequenz, Resonanz, Modus, Filterhüllkurve, Rauschen, additive Mischung, Neigung, Inharmonizität |
| 28–33 | Temporal | Attack, Decay, Sustain, Release, Transient, Tonhöhenverlauf |
| 34–41 | Modulation | LFO-Rate, Filterbewegung, Vibrato, LFO-Form, Phasenmodulation, Verhältnis, Rückkopplung, Routing |
| 42–47 | Granular | Größe, Dichte, Position, Tonhöhenstreuung, Zufallsanteil, Mischung |
| 48–55 | Spatial | Breite, Panorama, Bewegung, Echoanteil, Zeit, Rückkopplung, Dämpfung, Stereoversatz |
| 56–63 | Character | Antrieb, Wärme, Rauheit, Drift, Instabilität, Alterung, Anschlagdynamik, Ausgangspegel |
| 64–67 | Analog | Sync von B auf A, Hüllkurvenfahrt des Sync, Pulsbreitenmodulation, Filtersteilheit |

Die Positionsnummern dienen dem Rechenkern und der Zeichnung. Dauerhafte Zuordnung in Dateien und Host über IDs. Neue Gene hinten anfügen, alte IDs nie neu vergeben. Für 128 oder 256 Gene die Anzahl der Maskenwörter und die Schemaversion erhöhen. Neue Felder bei einer Migration mit klangneutralen Werten besetzen. Für geänderte Kennlinien alte Werte zuerst in physikalische Größen zurückübersetzen. Unbekannte zukünftige Versionen ohne Änderung ablehnen.

## Ausdruck und Reproduktion

Die Tabelle `params` in [Genome.cpp](src/genetics/Genome.cpp) definiert die IDs und Grundwerte. Ein 32-Bit-Generator mit festgelegten Ganzzahloperationen erzeugt alle Varianten. Profilnummer und Seed bestimmen einen Ausgangsklang. Mutationen benötigen zusätzlich den Elternzustand, die Stärke, den Geltungsbereich und die Sperren. Pro Stimme gibt es zwei getrennte Folgen für Rauschen und Grains. Für denselben Klangverlauf auch Notenfolge, Startzustand und Abtastrate wiederholen.

Die zwölf Modifikatoren liegen hinter den 68 Genen. Der Mittelpunkt 0,5 ist neutral, die Endpunkte entsprechen folgenden Polen.

| Pole | Betroffene Eigenschaften |
|---|---|
| Dark – Bright | Grenzfrequenz, Obertonneigung, Wärme |
| Organic – Synthetic | Drift, Instabilität, Phasenmodulation |
| Clean – Dirty | Sättigung, Rauschen |
| Soft – Aggressive | Attack, Transient, Antrieb, Grenzfrequenz |
| Static – Evolving | Drift, Filterbewegung |
| Tonal – Atonal | Streckung, Verstimmung, Rauschen |
| Warm – Cold | Dämpfung, Grenzfrequenz |
| Thin – Dense | Oszillatoren C und D, Teiltöne, Grains |
| Stable – Chaotic | Streuung, Instabilität, Filterbewegung |
| Dry – Spatial | Echo, Breite, Ausklang |
| Ancient – Futuristic | Alterung, Grains, Phasenmodulation |
| Harmonic – Metallic | Teiltöne, Neigung, Streckung, Phasenmodulation |

Die Geninteraktion dämpft Rauschen bei starker Ansteuerung und lässt die Inharmonizität mit dem additiven Anteil wachsen. Das ist eine gerichtete Wechselwirkung. Ein diploides Modell mit dominanten und rezessiven Allelen ist noch offen.

## Dateiformat

### XY-Mischung

Die Quellen werden vor der Genexpression linear gemischt. Bei vier Quellen sind die Gewichte von A, B, C und D der Reihe nach `(1−x)(1−y)`, `x(1−y)`, `(1−x)y` und `xy`. Ist nur eine untere Quelle belegt, erhält sie das gesamte Gewicht y. Ohne untere Quelle ist y wirkungslos. Alle 68 Gene und zwölf Makros werden einbezogen. Die Sperrmaske schützt vor Mutation und Kreuzung und wird von A übernommen. Die ursprünglichen Quellgenome bleiben bis zur ausdrücklichen Übernahme unverändert.

Der DAW-Zustand verwendet die optionalen Attribute `corner0` bis `corner2` für B bis D sowie `morphOn`, `morphX`, `morphY` und `morphMotion`. A bleibt das Grundgenom. Ältere Projekte öffnen ohne Mischung. Ein eingefrorenes Genom führt A und B in den zwei bisherigen Elternfeldern. Bei drei oder vier Quellen gehen die übrigen Seeds in den neuen Seed ein, die vollständigen Quellgenome bleiben nur im Projekt verfügbar.

### Grundformat

Eine `.helix`-Datei und der Prozessorzustand enthalten dasselbe flache XML-Element `Helix` mit maximal 64 KiB. Version 2 trägt `version`, `seed`, `parentA`, `parentB`, `profile`, `locks` und je ein Attribut pro Parameter. In `locks` steht das erste Gen ganz rechts. `0` für Eltern-Seeds ist der Ausgangswert und kein eindeutiger Stammbaumbezeichner. Version 1 kennt nur die ersten 64 Gene und eine entsprechend kurze Sperrmaske. Die Gene ab Index 64 erhalten beim Laden den Wert 0 und sind damit wirkungslos, der Klang bleibt gleich. Das gilt auch für Favoriten, B und die Morphing-Quellen eines Projekts. Versionsstand 0 ist das im Test erzeugte Vorgängerschema mit Seed und 64 Genen. Beim Laden wird es um neutrale Makros, leere Sperren und Standardmetadaten ergänzt. Felder werden vor Übernahme validiert. Der Prozessorzustand trägt zusätzliche Attribute für Favoriten, Vergleichskopie, Mutationsstärke und Temposynchronisation. Fehlen sie, gelten leere Favoriten und feste Echozeit. Live-Stimmen, Echo-Speicher und aktuell gedrückte Tasten sind keine Presetdaten.

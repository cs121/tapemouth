# Architekturentscheidungen

## 29.12.2026 · Projektgrenze

Tapemouth enthält eine Python-Oberfläche, eine native Host-Engine und ein fest versioniertes JUCE-Submodul. HELIX bekommt ein eigenes CMake-Projekt mit eigenen Plug-in-IDs. Keine Änderung an der Host-Audioverarbeitung, keine Python-Laufzeit und kein Download beim Konfigurieren. JUCE baut die Windows-Standalone-Hülle mit Audio- und MIDI-Gerätewahl sowie die VST3-Hülle aus demselben Prozessor.

## Datenfluss

1. Genom und Makros bilden einen normierten Parametersatz. Stabile englische IDs verbinden Editor, Automation und Persistenz. Mutation und Kreuzung arbeiten auf Kopien im Bedien-Thread.
2. Der Prozessor liest zu Blockbeginn die Parameter in einen lokalen Wert. Eine Versionsmarke schützt zusammengehörige Änderungen gegen teilweise Übernahme. Bei gleichzeitiger Änderung bleibt der vorige Blockzustand gültig. Der Audiothread wartet nie.
3. Der C++20-Kern übersetzt den Satz in beschränkte Größen. Er rendert direkt zwischen den Zeitstempeln der MIDI-Ereignisse. Sein Zustand gehört genau einer Prozessorinstanz. Tests und Offline-Renderer verwenden denselben Pfad.
4. Der Editor liest Parameter und atomare Anzeigen per Timer. Animation, Dateidialoge, Serialisierung und spätere Fitnessberechnungen liegen außerhalb der Audioverarbeitung.

## Risiken und Prüfungen

Die XY-Mischung benötigt keine zusätzlichen Stimmen. Die Oberfläche veröffentlicht B bis D nur nach Änderungen über atomare Werte mit Versionszähler. Der Audiothread versucht pro Block höchstens eine Übernahme. Bei einer gleichzeitigen Änderung wird der letzte vollständige Zustand weiterverwendet. Er liest A und die vier Morph-Parameter aus dem Host. Automatische Bewegung aktualisiert das Ziel alle 32 Samples, auch über MIDI-Ereignisse und Gerätepuffer hinweg. Das ist ein Steuerraster ohne zusätzliche Pufferlatenz.

- Eine Änderung der Parameterreihenfolge darf keine Klangdaten umdeuten. IDs dauerhaft beibehalten, Versionswechsel mit alten Dateien prüfen.
- Sprünge bei Notendiebstahl und Automation im Zeitbereich prüfen. Die Grenzfrequenz an die tatsächliche Abtastrate binden.
- JUCE-Hüllen und Gerätetreiber getrennt vom eigenen Callback prüfen. Offline-Zeitmessungen belegen keine Aussetzerfreiheit am Gerät.
- Für spätere große Sample-Daten sind vorab geladene, unveränderliche Speicherbereiche mit Freigabe auf einem Hintergrundthread vorgesehen. Keine Sample-Zeiger in Presetdateien.
- Bewertung und Sample-Optimierung brauchen eigene Renderer. Es gibt keinen Rückkanal in laufende Stimmen, bis der Benutzer einen Kandidaten übernimmt.

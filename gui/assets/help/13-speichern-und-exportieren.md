# Speichern und exportieren

| Ziel | Weg |
| --- | --- |
| Projekt speichern | **Strg+S** |
| Projekt mit allen Aufnahmen weitergeben | **File → Export Project with Audio…** |
| fertigen Song schreiben | **Strg+B** (Bounce) |
| schnell eine WAV-Datei schreiben | **Strg+E** |
| Songteil als Schleife für ein Spiel | [Musikschleife für ein Spiel](chapter:tutorials/Musikschleife%20f%C3%BCr%20ein%20Spiel) |
| Noten für andere Programme | **File → Export MIDI File…** |

**Bounce** schreibt den ganzen Song oder den Cycle-Bereich, auf Wunsch jede Spur einzeln (Stems), mit Lautheit nach Vorgabe.

## Welches Format

| Zweck | Format | Lautheit |
| --- | --- | --- |
| Streaming, Weitergabe an ein Studio | WAV, 24 Bit | −14 LUFS, fürs Studio ohne Normalisierung |
| Verschicken, Podcast | MP3 | Podcast −16 LUFS |
| Musik im Spiel | Ogg oder WAV | nach Vorgabe des Spiels |
| Archiv | FLAC oder WAV | ohne Normalisierung |

**Audio Tail** hängt Zeit für den Ausklang von Hall und Echo an.

## Projekt weitergeben

Die Projektdatei `.afproj` enthält nur Verweise auf die Aufnahmen. Für einen anderen Rechner oder ein Archiv **File → Export Project with Audio…** nehmen. Die `.afpack` enthält alle Aufnahmen, aber keine Plug-ins anderer Hersteller.

## Sicherung

Jede Minute entsteht eine Sicherung, solange etwas ungespeichert ist. Nach einem Absturz bietet das Programm sie beim nächsten Start an.

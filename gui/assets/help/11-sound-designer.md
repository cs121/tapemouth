# Sounds für Spiele

**Strg+2** wechselt zum Sound Designer, **Strg+1** zurück zu den Spuren. Die Spuren bauen Musik, der Sound Designer baut einen einzelnen Klang aus Schichten.

Geführt geht es mit der Lektion [Make a Game Sound](lesson:Make%20a%20Game%20Sound).

## Aufbau

- **Links** stehen Generatoren und gespeicherte Presets. **ARPG Sound Recipes** enthält 34 Rezepte für Waffen, Magie, Kreaturen, Einschläge und Umgebungen.
- **In der Mitte** bearbeitet der Tab **Layer** die gewählte Schicht, **Sound** den ganzen Klang und **WAV Export** das Dateiformat.
- **Rechts** liegen Wellenform und Spektrum, darunter die Schichten (**Layers**).

## Einen Klang bauen

1. Ein Rezept wählen, das in die Nähe kommt. Oder unter **Layers** einen Typ wählen und **+ Add** drücken.
2. **Leertaste** rechnet und spielt. Änderungen an Reglern sind beim nächsten Spielen zu hören.
3. Mit **Import Sample…** eine eigene Aufnahme als Schicht dazulegen.

Ein Einschlag besteht oft aus drei Schichten: kurzer heller Anschlag, tiefer Körper, leiser Ausklang. Jede Schicht einzeln anhören, dann mischen: **Layer Mixer…**.

## Varianten

- **Sound → Randomize Sound…** ändert den Klang zufällig, von 0 (gar nicht) bis 1 (stark). **Strg+Z** geht zurück.
- **File → Batch Export Sound Variants…** schreibt bis zu 50 Varianten in einen Ordner.

## Ins Spiel oder in den Song

| Ziel | Weg |
| --- | --- |
| eine Datei | **Strg+E** |
| viele Varianten | **File → Batch Export Sound Variants…** |
| Klang in den Song | **Strg+Umschalt+T**, er landet am Playhead |
| Klang im Song später ändern | Doppelklick auf die Region |
| Musik als Schleife | [Musikschleife für ein Spiel](chapter:tutorials/Musikschleife%20f%C3%BCr%20ein%20Spiel) |

Für kurze Effekte reicht Mono mit 16 Bit. Das Spiel verteilt den Klang selbst im Raum.

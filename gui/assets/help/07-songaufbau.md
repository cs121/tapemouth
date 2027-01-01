# Songs aufbauen

## Akkorde und Begleitung

**G** zeigt die globalen Spuren. Ein Doppelklick auf die Akkordspur setzt einen Akkord, zum Beispiel `Dm7`. Ziehen verschiebt ihn, ein leerer Name löscht ihn.

- **Edit → Analyze Chords of MIDI Region** schreibt die Akkorde einer gespielten Region in die Spur.
- **Studio → Session Players…** (Menü über den Spuren) erzeugt Schlagzeug, Bass und Tasten dazu. Ohne Akkordspur gelten die Ziffern bei **Scale degrees**: `1 5 6 4` heißt in C-Dur C, G, Am, F.
- **Functions → Match Chord Track** in der Piano Roll rückt vorhandene Noten auf die Akkorde.

Schritt für Schritt: [Begleitung zu eigenen Akkorden](chapter:tutorials/Begleitung%20zu%20eigenen%20Akkorden).

## Abschnitte planen

1. Mit **Alt+'** Marker für Intro, Strophe und Refrain setzen. **Alt+,** und **Alt+.** springen dazwischen.
2. Einen Abschnitt fertig bauen, dann mit **Strg+Alt+D** wiederholen.
3. In den Wiederholungen etwas weglassen oder ändern.

Mehr dazu: [Ganze Abschnitte umbauen](chapter:spuren-und-regionen/Ganze%20Abschnitte%20umbauen).

## Tempo und Takt ändern

**Studio → Tempo Track & Time Signatures…** setzt Tempo und Taktart an einer Stelle. Mit **Glide** gleitet das Tempo bis zum nächsten Eintrag, zum Beispiel für ein Ritardando am Schluss. Das LCD ändert den Wert, der am Playhead gilt.

**Umschalt+T** mehrmals im Takt drücken übernimmt das geklopfte Tempo.

## Ideen ausprobieren

**Studio → Live Loops…** spielt Regionen als Szenen, ohne sie im Song anzuordnen.

1. Vorher je Spur eine Region wählen (**Umschalt** und Klick).
2. Im Fenster eine Spalte anklicken, **Copy Selection to Column** drücken. Für jede Szene wiederholen.
3. Ein Klick auf den Spaltenkopf startet eine Szene. Der Wechsel wartet, bis der Zyklus zu Ende ist.
4. Ein Doppelklick auf eine Zelle nimmt sie dazu oder heraus.
5. **Insert into Tracks** schreibt die klingende Kombination in den Song.

## Mehrere Fassungen behalten

Rechtsklick auf den Spurkopf → **Track Alternatives**. **Duplicate** legt eine Kopie der Regionen an, in der sich gefahrlos arbeiten lässt. Klang und Effekte gelten für alle Fassungen.

## Noten drucken

Rechtsklick auf eine MIDI-Region → **Score…** zeigt sie als Notenblatt. **Save PDF** druckt, **Save MusicXML** gibt sie an ein Notensatzprogramm weiter. Geändert wird in der Piano Roll.

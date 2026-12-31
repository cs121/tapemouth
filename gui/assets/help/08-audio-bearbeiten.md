# Audio bearbeiten

## Timing

**Strg+F** öffnet Flex Time für die gewählte Audioregion. Erkannte Anschläge lassen sich verschieben oder auf das Raster rücken.

## Tempo anpassen

Im Menü der Region:

- **Adapt Project Tempo to Region** übernimmt das Tempo der Aufnahme für das Projekt.
- **Fit Region to Project Tempo** dehnt die Aufnahme auf das Projekttempo.

- **Follow Project Tempo On/Off** dehnt die Region künftig mit, wenn sich das Projekttempo ändert.

Schwankt das Tempo der Aufnahme, bekommt das Projekt passende Tempowechsel, oder die Schläge rücken auf das Raster.

## Verfahren wählen

**Flex Mode** im Inspector bestimmt, wie Länge und Tonhöhe geändert werden:

- **Automatic** wählt nach dem Material.
- **Polyphonic** passt zu Akkorden und ganzen Mischungen.
- **Rhythmic** hält Anschläge scharf.
- **Monophonic** erhält den Charakter einer Stimme.
- **Tape** ändert Tempo und Tonhöhe gemeinsam.
- **Classic** ist das Verfahren früherer Versionen.

Jede Dehnung geht von der ersten Aufnahme aus. Mehrfaches Ändern verschlechtert den Klang nicht.

## In Stems zerlegen

**Separate into Stems** im Menü der Region legt Drums, Bass, Voice und Other auf eigene Spuren. Zusammen ergeben sie das Original. Ein Rest der übrigen Instrumente bleibt in jedem Teil hörbar.

## Tonhöhe

**Studio → Flex Pitch…** (Menü über den Spuren) zeigt die erkannten Töne einer einstimmigen Aufnahme. Töne nach oben oder unten ziehen korrigiert sie, die Länge bleibt gleich.

## Aufräumen

- **Strg+Umschalt+X** entfernt Stille und lässt nur die klingenden Teile stehen.
- **Normalize Region Gain** gleicht die Lautstärke aus, ohne die Datei zu ändern.
- **Strg+Umschalt+B** rechnet Regionen mit allen Effekten in eine neue Aufnahme.

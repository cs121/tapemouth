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

1. Die Aufnahme (WAV, MP3, FLAC …) auf eine Spur ziehen.
2. Im Menü der Region **Separate into Stems** wählen und ankreuzen, was eine eigene Spur bekommen soll. Der Rest kommt zu **Other**.
3. **Separate** drücken. Beim ersten Mal lädt das Programm das Modell (136 MB).

Die Trennung dauert ungefähr so lange wie die Aufnahme. **Cancel** bricht sie ab. Danach liegen die Stems auf eigenen Spuren, das Original ist stumm. Alle zusammen ergeben wieder das Original.

**Quick** braucht keinen Download und ist schneller, lässt aber mehr von den übrigen Instrumenten in jedem Teil hören. E-Pianos und Synthesizer landen oft in **Other**.

## Tonhöhe

**Studio → Flex Pitch…** (Menü über den Spuren) zeigt die erkannten Töne einer einstimmigen Aufnahme. Töne nach oben oder unten ziehen korrigiert sie, die Länge bleibt gleich.

## In der Wellenform arbeiten

**E** oder ein Doppelklick auf die Region öffnet den Editor. Einen Bereich mit der Maus wählen, dann:

- **Silence**, **Reverse**, **Normalize** und **Trim** bearbeiten ihn. Die Datei bleibt unverändert, **Strg+Z** geht zurück.
- **Noise Reduction** nimmt Rauschen heraus: eine Stelle nur mit Rauschen wählen, **Use Selection as Noise Profile**. Dann den ganzen Abschnitt wählen und **Apply to Selection**.
- **Slice / Loop** → **Auto Slice…** zerlegt einen Beat in seine Schläge. **Send to Sampler** legt sie auf Pads.

## Aufräumen

- **Strg+Umschalt+X** entfernt Stille und lässt nur die klingenden Teile stehen.
- **Normalize Region Gain** gleicht die Lautstärke aus, ohne die Datei zu ändern.
- **Strg+Umschalt+B** rechnet Regionen mit allen Effekten in eine neue Aufnahme.

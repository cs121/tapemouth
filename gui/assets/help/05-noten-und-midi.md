# Noten und MIDI

## Piano Roll

**P** öffnet die Piano Roll für die gewählte Region. Fehlt eine Region, legt ein Doppelklick auf eine Instrumentenspur eine an.

- Mit dem Stift zeichnen, mit dem Zeiger verschieben, am rechten Rand die Länge ziehen.
- **Alt** beim Ziehen kopiert.
- Unten stehen Velocity, Pitch Bend, Modulation, Aftertouch, Expression und Breath. Die Beschriftung wechselt zwischen ihnen.
- **Note Bend**, **Note Pressure** und **Note Slide** dort gelten für jede Note einzeln. Erst die Note wählen, dann zeichnen.
- **Q** rückt gewählte Noten auf das Raster. Der Inspector der Region macht dasselbe umkehrbar, mit Stärke und Swing.

## Step Sequencer

**Umschalt+P** zeigt dieselbe Region als Raster, gut für Schlagzeug und Basslinien.

## MIDI FX

Der Slot über dem Instrument im Kanalzug verändert gespielte Noten: Arpeggiator, Chord Trigger, Transposer, Velocity Processor, Note Repeater, Randomizer.

## Regler am Keyboard zuweisen

1. Rechtsklick auf einen Regler oder Fader → **Assign MIDI Controller…**
2. Am Keyboard drehen oder schieben.

**Strg+L** zeigt alle Zuweisungen und entfernt sie wieder. Sie gelten in jedem Projekt. Regler von Instrument und Effekten wirken auf die gewählte Spur.

## Keyboard mit MPE

Auf MPE-Keyboards hat jede Note ihren eigenen Finger: biegen, drücken, gleiten.

1. **Settings → MIDI Devices…** → Keyboard wählen und **Keyboard sends MPE** anhaken.
2. Am Keyboard MPE mit 48 Halbtönen Bereich einstellen, das ist dort üblich.

Die eingebauten Instrumente folgen sofort. Bei einem VST3-Instrument, zum Beispiel HELIX, zusätzlich im Instrument-Menü unter **Settings** den Punkt **Send MPE** anhaken.

## Begleitung vorschlagen lassen

Akkorde in die Akkordspur schreiben (**G**, dann Doppelklick). **Studio → Session Players…** (Menü über den Spuren) erzeugt dazu Schlagzeug, Bass und Tasten als bearbeitbare Noten.

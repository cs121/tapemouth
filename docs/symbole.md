# Tapemouth · Symbolübersicht

[Alle 50 Symbole als Grafik öffnen](symbole.png) · [Logo als PNG](../gui/assets/tapemouth.png) · [Programmsymbol als ICO](../gui/assets/tapemouth.ico)

![Die 50 Symbole von Tapemouth mit Namen und IDs](symbole.png)

## Spursymbol wählen

Doppelklicke auf das farbige Symbol im Spurkopf. Du kannst zwischen 17 Symbolen wählen. **Automatic** stellt die automatische Auswahl wieder her. Der Mixer zeigt dieselbe Auswahl wie der Spurkopf. Die Farbe lässt sich im selben Menü unter **Color** ändern.

Tapemouth erkennt die mitgelieferten Instrumente anhand des Patches. Drum Kits und Sampler haben eigene Symbole. Bei anderen Instrumenten steht die Klaviatur für ein Software-Instrument. Eine Audiospur erhält zunächst die Wellenform. Ein von Hand gewähltes Symbol bleibt beim Klangwechsel erhalten und wird im Projekt gespeichert.

## Transport

| Symbol | ID | Funktion |
| --- | --- | --- |
| Zum Anfang | `rewind` | Zum Projektanfang springen (Eingabetaste) |
| Takt zurück | `back` | Einen Takt zurückspringen (Komma) |
| Takt vor | `forward` | Einen Takt vorspringen (Punkt) |
| Wiedergabe | `play` | Wiedergabe starten oder stoppen (Leertaste) |
| Stopp | `stop` | Anhalten und bei erneutem Drücken zum Anfang springen (0) |
| Aufnahme | `record` | Aufnahme starten (R) |
| Schleife | `cycle` | Den markierten Bereich wiederholen (C) |
| Vorzähler | `count_in` | Vor der Aufnahme einzählen (Umschalt+K) |
| Metronom | `metronome` | Klick ein- und ausschalten (K) |
| Erneut abspielen | `replay` | Im Sound Designer den letzten berechneten Klang erneut abspielen |

## Ansichten und Navigation

| Symbol | ID | Funktion |
| --- | --- | --- |
| Bibliothek | `library` | Klänge und Kanalzug-Einstellungen auswählen (Y) |
| Inspektor | `inspector` | Einstellungen der Spur und der Region anzeigen (I) |
| Smart Controls | `controls` | Klangregler aufrufen (B) |
| Mixer | `mixer` | Kanalzüge ein- und ausblenden (X) |
| Editoren | `editors` | Den passenden Editor zur gewählten Region öffnen (E) |
| Browser | `browser` | Sounds, Dateien, Listen und Notizen anzeigen (O) |
| Automation | `automation` | Automationskurven anzeigen (A) |
| Abspielkopf folgen | `catch` | Den sichtbaren Ausschnitt bei der Wiedergabe mitführen |
| Spurhöhe | `zoom_y` | Die Höhe der Spuren ändern (Alt+Mausrad) |
| Zeitachse | `zoom_x` | Den zeitlichen Ausschnitt ändern (Strg+Mausrad) |

## Werkzeuge

| Symbol | ID | Funktion |
| --- | --- | --- |
| Zeiger | `pointer` | Regionen und Noten auswählen, verschieben oder kürzen |
| Stift | `pencil` | MIDI-Regionen und Noten zeichnen oder Audiodateien einfügen |
| Radierer | `eraser` | Regionen oder Noten löschen |
| Schere | `scissors` | Regionen am Raster teilen |
| Kleber | `glue` | Eine Region mit der nächsten verbinden |
| Stummschalten | `mute` | Eine Region stummschalten oder wieder hörbar machen |
| Blende | `fade` | Ein-, Aus- und Überblendungen bearbeiten |
| Bereichsauswahl | `marquee` | Einen Zeitbereich über mehrere Spuren auswählen |
| Lupe | `zoom` | Einen Ausschnitt vergrößern oder zur vorherigen Ansicht zurückkehren |
| Anschlagstärke | `velocity` | Die Anschlagstärke von Noten in der Pianorolle ändern |

## Spuren und Instrumente

| Symbol | ID | Funktion |
| --- | --- | --- |
| Audio | `audio` | Audiospur oder Audiodatei |
| Mikrofon | `microphone` | Gesang und Sprache, Kategorie „Voice“ |
| Klaviatur | `keyboard` | Tasteninstrumente, Plug-in-Instrumente und weitere Software-Instrumente |
| Schlagzeug | `drums` | Drum Kits und die Kategorie „Drums & Impacts“ |
| Bass | `bass` | Bassschlüssel für die Kategorie „Bass“ |
| Gitarre | `guitar` | Gezupfte Klänge der Kategorie „Pluck“ |
| Synthesizer | `synth` | Rechteckwelle für die Kategorie „Lead“ |
| Flächenklang | `pad` | Übereinanderliegende Ebenen für die Kategorie „Pad“ |
| Sampler | `sampler` | Instrument, das mit einem geladenen Sample spielt |
| Magnetband | `tape` | Kassette als frei wählbares Spursymbol |

## Mischen, Bearbeiten und Verwalten

| Symbol | ID | Funktion |
| --- | --- | --- |
| Bus | `bus` | Signale mehrerer Spuren zusammenführen |
| Hall | `reverb` | Hallrückweg im Mixer und Kategorie „Ambience“ |
| Stereoausgang | `output` | Stereo Out und Kategorie „Mastering“ |
| Klangeffekte | `fx` | Effektklänge der Kategorie „Game FX“ |
| Ein und aus | `power` | Plug-in aktivieren oder umgehen |
| Neue Spuren | `new_track` | Den Dialog „New Tracks“ öffnen (Strg+Alt+N) |
| Berechnen | `render` | Im Sound Designer den Klang berechnen (Strg+R) |
| Download | `download` | Verfügbare Schlagzeugpakete in der Bibliothek kennzeichnen |
| Befehlsliste | `list` | Tastaturbefehle anzeigen und bearbeiten (Alt+K) |
| Notizen | `notes` | Notizblatt als frei wählbares Spursymbol |

## Logo und Quelldateien

Das Tapemouth-Logo zeigt zwei Bandspulen zwischen roten Lippen. Eine Schlaufe aus Magnetband läuft über die Unterlippe. Das transparente PNG hat 1254 × 1254 Pixel. Die ICO-Datei enthält zehn Größen von 16 bis 256 Pixeln.

[gui/icons.py](../gui/icons.py) zeichnet die Bedienelemente mit Qt. [gui/track_icons.py](../gui/track_icons.py) ordnet die Symbole den Spuren und Bibliothekskategorien zu. Die Auswahl der Symbole ändert den Klang nicht.

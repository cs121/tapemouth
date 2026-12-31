# Tapemouth-Instrumente als VST3

Tapemouth liefert unter Windows und Linux fünf eigene Instrumente fest mit: Euclidean Drone, Vault Resonance, Slice Sampler, Material Resonator und HELIX. Sie laufen in Tapemouth und in anderen VST3-Hosts. Jedes Bundle enthält ein eigenes Stereo-Instrument mit MIDI-Eingang. Es benötigt weder Python noch einen laufenden Tapemouth-Prozess. Die Instrumente melden null Samples Zusatzlatenz.

## Laden

In Tapemouth legt **Sound → Euclidean Drone…**, **Vault Resonance…**, **Slice Sampler…**, **Material Resonator…** oder **HELIX…** eine neue Instrumentenspur an und öffnet den Plug-in-Editor. Dasselbe geht per Doppelklick unter **Sound Designer → VST3 Instruments**. Die bisherige Spur und der Sound-Entwurf bleiben erhalten. Zum erneuten Öffnen den Instrumentenslot im Kanalzug anklicken. Zum Wechseln oder Entfernen dient **VST3 / AU Plug-ins…** im Slot-Menü.

Für einen anderen Host den Ordner mit den Bundles als Suchpfad hinzufügen oder die vollständigen `.vst3`-Ordner in den VST3-Ordner kopieren und neu scannen. Unter Windows ist ein möglicher Pfad `%LOCALAPPDATA%\Programs\Common\VST3`, unter Linux `~/.vst3`. Die Plattform des Bundles muss zum Host passen.

## Fenster

Alle vier Instrumente außer HELIX teilen sich denselben Aufbau. Oben stehen Presets mit **<** und **>**, daneben **Vary** für eine leichte Zufallsvariation sowie **Undo** und **Redo**. Das Preset-Menü speichert und lädt eigene Klänge als `.tmpreset`. Die Regler sind nach Aufgabe gruppiert und zeigen ihre Einheit. Ein Doppelklick setzt einen Regler zurück, ein Rechtsklick öffnet die Eingabe eines Werts. Die Zeile unten erklärt den Regler unter der Maus. Die Ecke unten rechts ändert die Fenstergröße.

## Spielen

- **Euclidean Drone** spielt acht Stimmen, MIDI 45 mit Originalgeschwindigkeit. **Source** wählt einen von fünf eingebauten Klängen oder eine eigene Aufnahme. Die beiden Griffe in der Wellenform begrenzen den gespielten Bereich. **Size**, **Density**, **Spray**, **Detune** und **Width** formen die Grains. Vier Reihen steuern Filter, Textur, Pitch Bend und die Transposition neuer Grains. Pro Reihe setzen **Steps**, **Hits** und **Rotate** das Muster und **Depth** die Stärke. Null Treffer schalten die Reihe aus. Im Muster dreht seitliches Ziehen, das Mausrad ändert die Treffer. Mit **Sync** folgt der Zyklus dem Songtempo, sonst gilt **Free time** in Sekunden.
- **Vault Resonance** spielt bis zu 16 Stimmen mit Attack, Hold, Decay, Sustain und Release. **Octave**, **Overtone**, **Texture** und **Brightness** formen das Pad, **Hall**, **Echoes** und **Shimmer** den Raum. Mit **Sync** folgen die Echos dem Songtempo. **Load…** lädt bis zu 16 Aufnahmen als Rufbank. Ohne Dateien entstehen die Rufe synthetisch. **Activity**, **Chance** und **Gap** bestimmen, wie oft sie erklingen. **Granular** zerlegt sie in Grains. **Weight**, **Depth** und **Pan** gelten für den einzelnen Ruf. **Morph** blendet vom eigenen Klang zur gewählten **Scene**, **Tension** steigert Reibung, Dichte und Bewegung gemeinsam. **IR mix** regelt den Anteil einer geladenen Raumaufnahme bis acht Sekunden.
- **Slice Sampler** spielt die 16 Pads über MIDI 36 bis 51. Ein Klick wählt ein Pad und spielt es vor. Vier synthetische Kits sind eingebaut. Jedes Pad hat eigene Regler für Pegel, Panorama, Tonhöhe, Klangfarbe, Ausklang und Startpunkt sowie **Reverse**, **Gate** und eine Choke-Gruppe. Pads derselben Gruppe schneiden sich gegenseitig ab, etwa offene und geschlossene Hi-Hat. **Load…** nimmt bis zu acht Varianten für ein Pad, die sich abwechseln. Mit **Layers** wählt die Anschlagstärke zwischen ihnen, geordnet von leise nach laut. **End** legt das Ende des Ausschnitts fest. Im Mixer von Tapemouth lässt sich die Spur in 16 Pad-Kanäle aufklappen. **Slice Loop…** zerlegt eine Aufnahme an ihren Anschlägen und verteilt sie auf die Pads. Für das Muster MIDI 60 halten oder **Auto play** einschalten, dann läuft es mit dem Song. **Bars** legt die Länge fest, **Swing** verzögert jeden zweiten Schritt.
- **Material Resonator** regt sechs Resonanzen an. **Length**, **Hardness** und **Position** bestimmen den Anschlag, **Bow** streicht den Körper an, solange die Taste gehalten wird. **Material** überblendet Holz, Stein, Glas und Metall. Mit **Keep pitch** bleibt das Instrument bei jeder Größe gestimmt, ohne verschiebt **Size** die Tonhöhe. **Beating** lässt die Resonanzen schweben. **Damping**, **Ring** und **Limit** regeln den Ausklang.
- **HELIX** ist ein Synthesizer mit 16 Stimmen, dessen Klang aus 64 Genen entsteht. Sie lassen sich ziehen, sperren, mutieren und kreuzen. [Bedienung und Grenzen](../helix/README.md).

Alle fünf Instrumente reagieren auf das Haltepedal, der Slice Sampler bei Pads mit **Gate**. Projekte aus früheren Ständen behalten ihre Werte und bleiben beim eingestellten festen Tempo, bis **Sync** eingeschaltet wird.

Eine neue Dateiauswahl ersetzt die jeweilige Quelle, Rufbank oder die Varianten des gewählten Pads. Alternativ Dateien ins Fenster oder auf ein Pad ziehen. **Clear** stellt den synthetischen Klang wieder her. Akzeptiert werden WAV, AIFF und FLAC mit einem oder zwei Kanälen, 8 bis 192 kHz und bis zu 30 Sekunden je Datei. Der Plug-in-Zustand enthält die Audiodaten als 16-Bit-PCM mit insgesamt bis zu 12 MiB je Instanz.

## Bestehende Sounds

**Sound → Offline Recipes** öffnet die bisherigen Werkzeuge für Layer, Presets, WAV-Export und alte Projekte. Die lokale API verwendet weiterhin die gespeicherten Rezepte. Ein Projekt wird beim Öffnen nicht konvertiert.

Wenn der aktuelle Entwurf zum gewählten Instrument passt, übernimmt die neue Spur dessen Klangparameter. Die Drone verwendet den ersten Drone-Layer, die ersten vier Intervalle und eine Quelle. Eine Generatorquelle wird beim Übernehmen einmal berechnet. Bei einem Sample-Pool wird eine Aufnahme übernommen. Vault übernimmt die Rezeptparameter und die Rufbank. Material Resonator übernimmt die Rezeptwerte. **New VST3 Track** im bisherigen Slice Sampler übernimmt das Kit samt Samples und Rhythmen. So lassen sich auch `.afkit`-Dateien und Auto-Slice-Ergebnisse übertragen.

Der Wechsel übernimmt keine Layer-Mischung, Effektketten oder aufgenommenen Takes. Das Plug-in wird mit MIDI gespielt. Spätere Änderungen am Entwurf und an der Instrumentenspur sind unabhängig.

## Bauen und prüfen

`python native/build.py --instruments` baut mit JUCE, CMake und einem C++20-Compiler nur die fünf Bundles unter `build/engine/VST3`. Der reguläre Build baut die Engine und alle fünf Instrumente. Im Desktop-Paket liegen die Bundles unter `_internal/VST3`. `python -m integrations.smoke_build` prüft, dass jedes davon aus dem fertigen Paket lädt und klingt. Die Host-Tests laufen nach dem regulären Build mit `python -m pytest tests/test_sound_instruments.py`.

`cmake --build build/engine --config Release --target instruments-check` baut für die vier Instrumente je ein Prüfprogramm unter `build/engine/checks`. Es prüft ohne Host IDs, Presets, Gleichheit bei verschiedenen Puffergrößen, Pedal, Zustand, Songtempo und das Fenster.

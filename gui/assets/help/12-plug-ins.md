# Plug-ins

## Mitgelieferte Effekte

Im Menü eines Slots unter **Tapemouth VST3**:

| Aufgabe | Effekt |
| --- | --- |
| Gesang stimmen, Begleitstimmen hinzufügen | **Voice Tuner** |
| Stimme durch Akkorde oder eine andere Spur sprechen lassen | **Chord Vocoder** |
| Beat wiederholen, umdrehen, anhalten | **Beat Bender** |
| Pfeifen, Dröhnen und Härten entfernen | **Resonance Tamer** |
| Platz für Gesang oder Kick schaffen | **Track Unmasker** |
| Mischung im Klang formen oder an eine Vorlage angleichen | **Linear EQ** |
| Brummen, Knackser, Rauschen oder Hall aus einer Aufnahme nehmen | **Audio Repair** |
| Stimme gleich laut halten | **Vocal Rider** |
| Zwei Mikrofone derselben Quelle zusammenbringen | **Phase Align** |
| Fertigen Mix anhören und einstellen lassen | **Mastering Assistant** |
| Bässe, Mitten und Höhen getrennt verdichten | **Multi Dynamics** |
| Fertigen Song laut machen, ohne zu übersteuern | **Master Limiter** |
| Breite einstellen, Mono prüfen | **Stereo Field** |
| Wärme, Biss oder Zerstörung | **Colour Drive** |
| Bass vertiefen, Höhen auffrischen | **Low and Air** |
| Gitarre, Bass oder Synthesizer mit Pedalen | **Stompboxes** |
| Echos im Rhythmus zeichnen oder klopfen | **Tap Delay** |
| Aus einer Stimme viele machen | **Ensemble** |
| Glocken, Roboter, endlose Treppen | **Ring Shifter** |
| Effekte mit dem Finger oder im Takt bewegen | **Motion FX** |
| Eigenen Effekt schreiben | **Script FX** |

Beim **Track Unmasker** danach im Menü des Slots unter **Side Chain** die Spur wählen, die Platz braucht.

Der **Master Limiter** gehört als letzter Effekt auf den Stereo Out: **Target** wählen, die lauteste Stelle spielen, **Set Gain** drücken.

## Externe Geräte

**Utility → Hardware Insert** führt eine Spur durch ein Gerät an der Soundkarte.

1. **Settings → Audio**: bei **Hardware inserts** den Eingang wählen, an dem das Gerät zurückkommt.
2. Im Fenster des Effekts Ausgang und Eingang wählen.
3. **Measure** drücken. Die anderen Spuren warten danach genau so lange, wie der Weg dauert.

Der Bounce kann nicht durch das Gerät laufen. Den Rückweg vorher auf eine Audiospur aufnehmen.

## Finden und einfügen

**Settings → Plug-in Manager…** durchsucht die üblichen VST3-Ordner. Ein Plug-in, das beim Prüfen abstürzt, wird gesperrt und stört das Programm nicht.

Im Kanalzug steht jedes geprüfte Plug-in unter **VST3 / AU** im Menü des Slots. Es verhält sich dort wie ein eingebauter Effekt: verschieben, kopieren, umgehen, automatisieren.

## Ausgänge einzeln mischen

Manche Instrumente, vor allem Schlagzeug, haben mehrere Ausgänge. Der Pfeil neben dem Spurnamen im Mixer (**X**) öffnet für jeden einen eigenen Kanalzug. Im Plug-in selbst wählen, was auf welchem Ausgang liegt.

## Wenn ein Plug-in Ärger macht

- Stürzt die Audio-Engine ab, bleibt das Projekt offen. **Play** startet sie neu.
- Fehlt ein Plug-in auf diesem Rechner, bleibt der Slot mit allen Einstellungen erhalten.
- Unterstützt werden VST3-Plug-ins mit 64 Bit. VST2 lässt sich nicht laden.

# Probleme lösen

## Kein Ton

1. Bewegen sich die Pegel im Mixer? Wenn ja: **Settings → Audio…**, Ausgang prüfen.
2. Leuchtet **S** in der Control Bar? Dann ist eine Spur auf Solo. Ein Klick darauf löst alle Solos.
3. Ist die Spur mit **M** stumm geschaltet oder ihr Fader ganz unten?
4. Steht der Playhead hinter dem Ende des Songs? **Eingabe** springt an den Anfang.

## Knacksen und Aussetzer

- Puffergröße unter **Settings → Audio…** verdoppeln.
- Spuren mit vielen Effekten über **Track → Bounce Track in Place** festschreiben.
- Andere Programme schließen, die denselben Treiber benutzen.

## Verzögerung beim Spielen

- Kleinerer Puffer, 64 oder 128 Samples.
- ASIO- oder WASAPI-Treiber statt DirectSound.
- Effekte mit Vorausschau (Limiter, manche Plug-ins) auf der gespielten Spur umgehen.

## Keyboard reagiert nicht

Unter **Settings → MIDI Devices…** den Eingang wählen, dann eine Instrumentenspur anklicken. Manche Keyboards lassen sich nur von einem Programm gleichzeitig benutzen.

## Instrument lädt nicht herunter

- **Settings → Sound Library…** zeigt den Stand. Bei **Failed** nennt der Mauszeiger darüber den Grund.
- Ein neuer Versuch setzt dort fort, wo der Download stehen blieb.
- Steht unten **Not enough space**, weniger Instrumente ankreuzen oder Platz schaffen.

## Ein Klang fehlt nach dem Öffnen

Ein Plug-in eines anderen Herstellers ist nicht installiert. Der Slot behält seine Einstellungen. Plug-in installieren, **Settings → Plug-in Manager…** neu suchen lassen.

## Fehler melden

**Help → Export Diagnostic Report…** schreibt eine Datei mit technischen Angaben, ohne etwas zu verschicken. **Help → Report a Problem…** öffnet die Seite des Projekts auf GitHub. Hilfreich sind Version, Windows-Version und die Schritte bis zum Fehler.

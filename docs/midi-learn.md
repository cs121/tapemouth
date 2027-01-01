# MIDI Learn & Mackie Control Universal (MCU)

Mit **MIDI Learn** lassen sich Hardware-Regler, Fader und Taster (MIDI Control Change) per Rechtsklick direkt mit Bedienelementen in Tapemouth verknüpfen.

## Unterstützte Ziele

- **Mixer & Kanalzug:** Fader (`gain_db`), Pan, Mute, Solo sowie Master-Lautstärke.
- **Smart Controls:** Regler des Instruments, der MIDI-Effekte und der Insert-Effekte auf der jeweils gewählten Spur. Beim Spurwechsel folgt die Zuweisung automatisch der neuen Spur.
- **Transport:** Play / Stop, Stop, Record und Cycle.

## Bedienung

1. **Rechtsklick** auf einen Fader, Regler, Mute-/Solo-Schalter oder Transport-Button.
2. **MIDI Learn** wählen. In der Statusleiste erscheint der Hinweis *„MIDI Learn: move a MIDI control for … (Esc to cancel)“*.
3. Den gewünschten Hardware-Regler oder Taster bewegen. Die Zuordnung wird sofort aktiv und gespeichert.
4. Mit **Esc** lässt sich der Lernmodus abbrechen, ohne eine Belegung zu ändern.

## Belegungen löschen & Speicherung

- Einzelne Belegungen lassen sich über das Rechtsklick-Menü mit **Clear MIDI Mapping** entfernen.
- Alle Belegungen löscht **Mix → Clear All MIDI Mappings** (oder derselbe Eintrag im Rechtsklick-Menü).
- Sämtliche Zuweisungen liegen dauerhaft in `midi-learn.json` im Datenordner.
- Taster (Mute, Solo, Transport) reagieren auf die steigende Flanke (`CC >= 64`), sodass ein kurzes Drücken genau einmal umschaltet.
- Eingehende MIDI-CC-Nachrichten werden vom Treiber-Thread über ein Qt-Signal sicher an den GUI-Thread übergeben.

## Mackie Control Universal (MCU)

In den MIDI-Einstellungen (**Settings → MIDI…**) lässt sich der Modus **Mackie Control (MCU) surface mode** aktivieren. Unterstützt werden:

- **Fader:** 14-Bit Pitch Bend auf Kanal 1–8 steuert die Spuren der aktiven Bank (`bank_offset + 0..7`), Kanal 9 den Master-Fader.
- **Pan (VPot):** Relative CCs `16..23` regeln das Panorama der aktiven Bank.
- **Spurschalter:** Note On `0..7` (Record Arm), `8..15` (Solo), `16..23` (Mute), `24..31` (Auswahl).
- **Bank-/Kanalwahl:** `46`/`47` (±8 Spuren), `48`/`49` (±1 Spur).
- **Transport:** `86` (Cycle), `91`/`92` (Takt zurück/vor), `93` (Stop), `94` (Play/Stop), `95` (Record).

Alle MCU-Befehle laufen über das lock-free `kPatch`-Update der Engine und blockieren dabei keine Notenwiedergabe mehr durch doppeltes Auslösen.

# Testplan für die Abnahme von Hand (`2.5.0`)

Dieser Testplan definiert die **manuelle Abnahme** vor der breiten Veröffentlichung der Tapemouth-Beta. Automatisierte Unit-, Integrations- und Soak-Tests decken die Engine und UI headless ab; folgende Prüfungen erfordern reale Audio-Hardware, reale Monitore und lizenzierte kommerzielle VST3-Plug-ins.

## 1. Audio-Interfaces & Dauerlauf

| Bereich | Testfall | Puffer / Rate | Erwartetes Ergebnis | Status |
| --- | --- | --- | --- | --- |
| Windows ASIO | Wiedergabe + Aufnahme mit realem Interface (z. B. Focusrite, RME, Steinberg, MOTU) | 64 / 128 / 256 / 512 Samples @ 48 kHz | Kein Knacken, stabile Roundtrip-Latenzmessung und Korrektur | offen |
| Windows WASAPI | Low-Latency-Modus und Shared-Modus | 96 / 128 / 256 Samples @ 48 kHz | Stabiler Start/Stop, sauberer Gerätewechsel | offen |
| Linux PipeWire / JACK / ALSA | Wiedergabe + Live-Monitoring + Aufnahme | 128 / 256 Samples @ 48 kHz | Keine Xruns bei normaler Last, korrekte Kanäle | offen |
| 60-Minuten-Dauerlauf | 24–64 Spuren mit Automation, Bus-zu-Bus, Plug-ins | 256 Samples @ 48 kHz | 0 Abstürze, konstante Speicherbelegung, 0 unerklärte Xruns | offen |
| Low-Latency-Mode | Umschalten mit latenzbehaftetem Limiter/VST3 | 64 / 128 Samples | Latente Plug-ins werden umgangen, Live-Spiel spürbar direkter | offen |

## 2. Top-25 kommerzielle & freie VST3-Plug-ins

Pro Plug-in prüfen: **Scan**, **Öffnen/HiDPI-Skalierung**, **Klang**, **A/B**, **`.vstpreset` Load/Save**, **Sub-Block-Automation**, **MIDI-Out (falls unterstützt)**, **PDC-Wechsel**, **Shortcut-Weiterleitung (`Space`, `R`, `C`, `Strg+Z`, `Strg+S`)**, **Projekt speichern/neu laden**, **Absichtlicher Absturz → Auto-Bypass**.

1. FabFilter Pro-Q 3 / Pro-Q 4
2. FabFilter Pro-L 2
3. FabFilter Pro-C 2
4. Xfer Serum
5. Vital
6. u-he Diva
7. u-he Repro / ZebraHZ
8. Native Instruments Kontakt 7 / 8
9. Spectrasonics Omnisphere
10. Arturia Pigments
11. Valhalla VintageVerb
12. Valhalla Delay
13. Soundtoys Decapitator / EchoBoy
14. Slate / LiquidSonics Reverb
15. Melodyne (Standard-Insert, kein ARA2)
16. iZotope Ozone / Neutron
17. Waves / Plugin Alliance Kompressor
18. Surge XT
19. Dexed
20. Odin 2
21. TDR Nova
22. TDR Kotelnikov
23. Klanghelm MJUC / IVGI
24. Voxengo SPAN
25. OrilRiver / Dragonfly Reverb

## 3. MIDI-Controller, MCU & Multi-Monitor

- [ ] USB-MIDI-Keyboard: Velocity, Pitch Bend, Mod Wheel, Aftertouch, CC 64 Sustain (inkl. Verlängerung beim Rendern), CC 7 / 10 / 74 Lanes.
- [ ] MIDI Learn: Rechtsklick → **Assign MIDI Controller…**, Übernahme ohne Parametersprung, projektübergreifende Speicherung.
- [ ] Mackie Control Universal (MCU): Fader, VPots, Bankwechsel, Mute/Solo/Rec, Transport.
- [ ] Multi-Monitor-Setup (100 % / 125 % / 150 % DPI): Mixer, Piano Roll und **Performance Monitor** (`Strg+Umschalt+M`) abkoppeln, Monitor trennen, Neustart → Fenster bleiben sichtbar im Bildschirmbereich (`clamp_to_screens()`).

## 4. Installer, Upgrade & Datenresilienz

- [ ] Windows: Saubere Installation via Inno Setup (`packaging_hooks/tapemouth.iss`), Start ohne Konsolenfenster, Doppelklick auf `.afproj`/`.afpack`, saubere Deinstallation.
- [ ] Linux: Entpacktes `Tapemouth-linux-x86_64.tar.gz` auf Ubuntu 22.04+ starten und `integrations.smoke_build` gegen Paket prüfen.
- [ ] Altes Projekt mit `schema_version: 1` öffnen → automatische Migration auf `schema_version: 2`, beim Speichern entsteht `<name>.afproj.bak`.
- [ ] Beschädigte `.afproj`-Datei öffnen → verständliche Fehlermeldung, kein Absturz.
- [ ] **Help → Export Diagnostic Report…** erzeugt eine lokale `.zip`-Datei mit `system.json`, `audio_settings.json`, `plugins.json` und `logs/tapemouth.log` (kein Netzwerkverkehr).
- [ ] **Performance Monitor** (`Strg+Umschalt+M`) zeigt Live-CPU-%, PDC und Status; 1-Klick-**Freeze/Unfreeze** reduziert die CPU-Last.

## 5. Go-/No-Go-Kriterien für die öffentliche Beta

**Go:**
- Alle automatisierten Tests grün (`0 failed`).
- Mindestens je 1 ASIO- und 1 WASAPI-Interface sowie 1 Linux-PipeWire/ALSA-Setup ohne Abstürze und ohne dauerhafte Xruns im 60-Minuten-Dauerlauf.
- Mindestens 20 der Top-25 VST3-Plug-ins bestehen Laden, Klang, Automation, Preset-Speicherung und Reload.
- Installer/ZIP-Artefakte aus CI starten sauber und erzeugen bei Fehlern auswertbare Diagnose-ZIPs.

**No-Go (Beta zurückhalten):**
- Reproduzierbarer Audio-Thread-Hänger oder Datenverlust beim Speichern.
- Systematische VST3-Inkompatibilität bei weit verbreiteten Synthesizern/EQs (z. B. Pro-Q, Kontakt, Serum, Vital).
- Fehlende `.bak`-Sicherung oder unlesbare migrierte Projekte.

## 6. Bewusst auf Post-Beta verschoben

Folgende umfangreiche Architekturentscheidungen sind **kein** Teil dieser Beta:

- Vollständige Out-of-Process-Per-Plugin-IPC-Sandbox für VST3
- CLAP-C-SDK-Integration
- C++-Neuschreibung der Hardware-MIDI-I/O
- OpenGL-/GPU-Neuschreibung von Timeline und Mixer
- Videospur, ARA2, DAWproject-Import/Export
- Vollständiger Notensatz/Engraving und lizenzierter Dolby-Encoder

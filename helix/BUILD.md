# Bauen unter Windows x64

Im Stammverzeichnis des Tapemouth-Repositories arbeiten. Das Ziel ist eigenständig und muss nicht zusammen mit der DAW gebaut werden. Der Build von Tapemouth baut das VST3 unter Windows und Linux ebenfalls und liefert es mit.

- Visual Studio 2022 mit „Desktopentwicklung mit C++“, aktuellem Windows SDK und CMake ab 3.22. C++20 einschließlich Gleitkomma-`from_chars` erforderlich.
- JUCE 9.0.7 ist als Git-Submodul festgelegt. Ist es noch leer, einmal `git submodule update --init external/JUCE` ausführen. Für lokale Checkouts kann beim Konfigurieren `-DJUCE_SOURCE=C:/Pfad/JUCE` übergeben werden. Der Build lädt keine Pakete nach.
- In einer Developer PowerShell mit CMake im Suchpfad ausführen.

```powershell
cmake -S helix -B build/helix -G "Visual Studio 17 2022" -A x64
cmake --build build/helix --config Release --parallel 5
ctest --test-dir build/helix -C Release --output-on-failure
```

Der lokale Rechner hat Visual Studio Community 2026 18.5, MSVC 19.50, CMake 4.2.3 und SDK 10.0.26100.0. Der lokal verwendete Generator ist `-G "Visual Studio 18 2026"`. Beim Wechsel des Generators ein separates Bauverzeichnis wählen. Die Konfiguration mit VS 2022 steht zur Nachprüfung aus.

Bei geringerem Arbeitsspeicher die Parallelität reduzieren. Beim ersten Konfigurieren baut JUCE sein Hilfsprogramm juceaide.

## Ergebnisse unter build/helix

| Ziel | Pfad |
|---|---|
| Helix_Standalone | `Helix_artefacts/Release/Standalone/HELIX.exe` |
| Helix_VST3 | `Helix_artefacts/Release/VST3/HELIX.vst3` |
| helix-check | `Release/helix-check.exe` |

Für eine DAW den vollständigen VST3-Ordner in einen vom Host gescannten Ordner kopieren oder das Build-Verzeichnis als Suchpfad angeben. Der Build installiert nichts systemweit. Standalone über die EXE starten. Im JUCE-Menü „Audio/MIDI Settings“ Ausgabegerät und bei Bedarf den MIDI-Eingang wählen. Die Bildschirmtastatur funktioniert auch ohne MIDI-Hardware.

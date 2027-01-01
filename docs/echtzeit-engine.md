# Echtzeit-Engine (`native/`)

Die Audio-Engine läuft als eigener C++20-/JUCE-Prozess und kommuniziert binär mit der Python-Oberfläche. Sämtliche Verarbeitung im Audio-Thread erfolgt **ohne Heap-Allokationen, ohne Sperren und ohne Dateisystemzugriffe**.

## Kernfunktionen

- **Lock-Free `AudioBinding` & 64-Bit-Summierung (`native/main.cpp`, `native/engine.h`):** Graphenwechsel nutzen unveränderliche `AudioBinding`-Instanzen mit epochenbasierter Freigabe statt `ScopedTryLockType` im Audio-Thread. Die Summierpuffer (`Engine::mixes`) arbeiten in 64-Bit `double`.
- **Protokoll-Handshake (`kProtocolVersion = 4`):** Die GUI prüft beim Start die Protokollversion gegen `aether-engine`, um Fehlanpassungen (z. B. veraltete Binaries) früh und verständlich zu melden.
- **Lock-Free-Parameter-Updates (`kPatch`):** Fader, Panorama, Mute, Solo, VCA, Bus-Pegel, **Send-Pegel** (`live_send` / `live_send_mask`) und nicht-automatisierte Insert-Regler werden ohne Graph-Neukompilierung direkt in die laufende Engine gepatcht (`~7,6 ms` bei 64 Spuren inkl. Python-Diff).
- **Sub-Block-VST3-Automation & MIDI-Out (`native/engine.h`, `native/session.h`):** Bei aktiver Automation (`steers_moving()`) werden VST3-Parameter in 32-Sample-Unterblöcken (`kBlock = 32`) nachgeführt. VST3-MIDI-Ausgangsereignisse werden über vorab reservierte Puffer an nachfolgende Knoten weitergereicht.
- **Bus-zu-Bus-Routing & Telemetrie (`kPerf = 35`):** Iterative topologische Sortierung (`Graph::arrange()`) unterstützt verschachtelte Bus-zu-Bus-Wege samt Zyklusprüfung und PDC-Abgleich. `kPerf` liefert pro Spur und Bus CPU-Last sowie aktive Stimmenzahl für den **Performance Monitor**.
- **Dynamische Mehrkern-Skalierung (`native/pool.h`, `native/main.cpp`):** Spuren und Busse verteilen sich live und offline automatisch auf bis zu **16 Threads** (abhängig von der CPU-Kernzahl, überschreibbar per `AETHERFORGE_THREADS`).
- **Lock-Free Disk-Streaming (`native/stream.h`):** Audiodateien über `524.288` Frames (~10,9 s bei 48 kHz) werden über einen `StreamReader` mit 32 × 8192-Frame-Seqlock-Ringpuffer gelesen. Das Prefetching läuft außerhalb des Audio-Threads.
- **Chunked Streaming Export (`audio/engine_session.py::render_to_file`):** Bounces und Stems (optional inkl. Bussen) werden in 65.536-Frame-Blöcken mit 2-Pass-Peak/LUFS-Messung und atomarem Umbenennen direkt auf die Platte geschrieben.
- **Direkte C++-PCM-24-WAV-Aufnahme:** Aufnahmen werden ohne Python-Zwischenpuffer direkt im Engine-Prozess über dedizierte Schreiber auf die Platte geschrieben.
- **Echtzeit-Tape-/Varispeed-Resampling & WSOLA Time-Stretch (`native/engine.h`):**
  - `stretch_mode = 0`: Audioregionen mit `algorithm="tape"` und `transpose` ohne `flex_pitch`/Clip-Effekte werden per 4-Punkt-Catmull-Rom-Interpolation abgespielt (`0.125×` bis `4.0×`).
  - `stretch_mode = 1`: Allokationsfreies, begrenztes Echtzeit-WSOLA-Time-Stretching im Audio-Thread erhält die Tonhöhe bei variabler Abspielgeschwindigkeit (RAM und Streaming).
- **Erweiterte Mixing-DSP:**
  - **True-Peak-Limiter (`LimiterNode`):** Optionale 4×-Polyphase-Oversampling-Erkennung und -Begrenzung gegen Intersample-Peaks (`+20` Samples Latenz, per PDC ausgeglichen).
  - **Dynamischer Channel EQ (`ChannelEqNode`):** Jedes Glocken- und Kuhschwanzband unterstützt optional `dynamic_db` und `threshold` mit eigenem RMS-Detektor im Audio-Thread.
  - **Guitar-Amp Cabinet-IR (`AmpNode`):** Optionaler, erst bei geladener Impulsantwort allozierter `Convolver` ersetzt die eingebaute 5-Biquad-Boxensimulation verzögerungsfrei.
- **Polyphoner Aftertouch (`0xA0`):** Eingehender polyphoner Druck wirkt pro Stimme auf den Synthesizer (`kWheel`-Modulationsquelle sowie Vibrato bei aktivem `wheel_vibrato`) und wird zusätzlich an VST3-Instrumente und MIDI-fähige Insert-Effekte weitergeleitet.
- **Multi-Out VST3, Spacebar-Weiterleitung & Unicode-Pfade:** Generisches Splitting für Multi-Out-Instrumente (`Out 1–16`), frei zuweisbare Stereo-Ausgangspaare pro Bus, Weiterleitung der Leertaste aus VST3-Editoren an den Transport sowie automatischer Windows-8.3-Kurzpfad-Fallback für nicht-ASCII VST3-Pfade.
- **Latenzkompensation (PDC):** Automatischer Ausgleich bis `32.000` Samples pro Effekt und `65.000` Samples pro Route.
- **Analog-Drift & akustische Wavetables (`native/synth.h`, `audio/wavetables.py`):** Mehrstimmige Synthesizer-Voices (`voices > 1`, nicht bei Samplern) erhalten einen dezenten deterministischen Tonhöhen-Drift (±0,8 Cent, allokationsfrei). Vier neue Formant-Wavetables (`Bowed String`, `Brass Bell`, `Woodwind Reed`, `Electric Piano`, Cache `VERSION = 2`) verbessern Streicher, Bläser, Holzbläser und E-Pianos.

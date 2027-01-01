# Echtzeit-Engine (`native/`)

Die Audio-Engine läuft als eigener C++20-/JUCE-Prozess und kommuniziert binär mit der Python-Oberfläche. Sämtliche Verarbeitung im Audio-Thread erfolgt **ohne Heap-Allokationen, ohne Sperren und ohne Dateisystemzugriffe**.

## Kernfunktionen

- **Lock-Free-Parameter-Updates (`kPatch`):** Fader, Panorama, Mute, Solo, VCA, Bus-Pegel und nicht-automatisierte Insert-Regler werden ohne Graph-Neukompilierung über atomare Seqlocks/Overrides direkt in die laufende Engine gepatcht (`~3 ms` End-to-End auch bei 64 Spuren statt `39 ms`).
- **Dynamische Mehrkern-Skalierung (`native/pool.h`, `native/main.cpp`):** Spuren und Busse verteilen sich live und offline automatisch auf bis zu **16 Threads** (abhängig von der CPU-Kernzahl, überschreibbar per `AETHERFORGE_THREADS`).
- **Lock-Free Disk-Streaming (`native/stream.h`):** Audiodateien über `524.288` Frames (~10,9 s bei 48 kHz) werden über einen `StreamReader` mit 32 × 8192-Frame-Seqlock-Ringpuffer gelesen. Das Prefetching läuft außerhalb des Audio-Threads.
- **Direkte C++-PCM-24-WAV-Aufnahme:** Aufnahmen werden ohne Python-Zwischenpuffer direkt im Engine-Prozess über dedizierte Schreiber auf die Platte geschrieben.
- **Echtzeit-Tape-/Varispeed-Resampling & Pitch-Preserving Stretch (`native/engine.h`):**
  - `stretch_mode = 0`: Audioregionen mit `algorithm="tape"` und `transpose` ohne `flex_pitch`/Clip-Effekte werden per 4-Punkt-Catmull-Rom-Interpolation abgespielt (`0.125×` bis `4.0×`).
  - `stretch_mode = 1`: Zustandsloses, allokationsfreies 2×-Hann-OLA-Time-Stretching im Audio-Thread erhält die Tonhöhe bei variabler Abspielgeschwindigkeit (RAM und Streaming).
- **Erweiterte Mixing-DSP:**
  - **True-Peak-Limiter (`LimiterNode`):** Optionale 4×-Polyphase-Oversampling-Erkennung und -Begrenzung gegen Intersample-Peaks (`+20` Samples Latenz, per PDC ausgeglichen).
  - **Dynamischer Channel EQ (`ChannelEqNode`):** Jedes Glocken- und Kuhschwanzband unterstützt optional `dynamic_db` und `threshold` mit eigenem RMS-Detektor im Audio-Thread.
  - **Guitar-Amp Cabinet-IR (`AmpNode`):** Optionaler, erst bei geladener Impulsantwort allozierter `Convolver` ersetzt die eingebaute 5-Biquad-Boxensimulation verzögerungsfrei.
- **Polyphoner Aftertouch (`0xA0`):** Eingehender polyphoner Druck wirkt pro Stimme auf den Synthesizer (`kWheel`-Modulationsquelle sowie Vibrato bei aktivem `wheel_vibrato`) und wird zusätzlich an VST3-Instrumente und MIDI-fähige Insert-Effekte weitergeleitet.
- **Multi-Out VST3, Spacebar-Weiterleitung & Unicode-Pfade:** Generisches Splitting für Multi-Out-Instrumente (`Out 1–16`), frei zuweisbare Stereo-Ausgangspaare pro Bus, Weiterleitung der Leertaste aus VST3-Editoren an den Transport sowie automatischer Windows-8.3-Kurzpfad-Fallback für nicht-ASCII VST3-Pfade.
- **Latenzkompensation (PDC):** Automatischer Ausgleich bis `32.000` Samples pro Effekt und `65.000` Samples pro Route.
- **Analog-Drift & akustische Wavetables (`native/synth.h`, `audio/wavetables.py`):** Mehrstimmige Synthesizer-Voices (`voices > 1`, nicht bei Samplern) erhalten einen dezenten deterministischen Tonhöhen-Drift (±0,8 Cent, allokationsfrei). Vier neue Formant-Wavetables (`Bowed String`, `Brass Bell`, `Woodwind Reed`, `Electric Piano`, Cache `VERSION = 2`) verbessern Streicher, Bläser, Holzbläser und E-Pianos.

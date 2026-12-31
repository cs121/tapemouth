# DSP-Entwurf

- Stereo-Instrument ohne Audioeingang und ohne Look-ahead. Feste Stimmenzahl 16. MIDI-Kanal und Tonhöhe identifizieren eine Note. Freie Stimmen zuerst, dann ausklingende, schließlich die älteste gehaltene Stimme.
- Vier unabhängige Phasen pro Stimme. Periodische Sprünge von Sägezahn und Puls mit PolyBLEP korrigieren. Dreieck aus bandbegrenztem Rechteck oder korrigierten Knicken. Sinus als Grundfunktion für additive Teiltöne und Phasenmodulation.
- Amplitudenhüllkurve mit getrennten Attack-, Decay-, Sustain- und Release-Phasen. Filter als zustandsvariables Filter mit begrenzter Resonanz und Abstand zur Nyquist-Frequenz.
- Änderungen an laufenden Stimmen glätten. Denormal-Schutz am Blockanfang. Ungültige Eingaben vor der Abbildung abfangen, Rückkopplung begrenzen, Summenausgang auf endliche Werte prüfen.
- Vorab reservierte Speicherbereiche, keine blockgrößenabhängige Warteschlange. Tests umfassen kurze und lange Puffer, Abtastratenwechsel und einen direkten Vergleich der Audioausgabe bei verschiedenen Blockteilungen.
- Noch zu messen sind spektrale Faltung bei starker Modulation, CPU-Spitzen am Gerät und Übergänge bei Extremwerten. Ein Schutzbegrenzer ersetzt keine Pegelabstimmung.

## Implementierter Signalweg

Vor der Genexpression kann das Morphing Lab zwei bis vier Quellen interpolieren. Für die Bewegung werden Sinus und Cosinus mit einer Periode von acht Viertelnoten verwendet. Der maximale Radius beträgt je Achse 0,32 des Wertebereichs. Am Rand wird die Bewegung begrenzt. Die Temposynchronisation der Bewegung arbeitet unabhängig vom Echo-Schalter. Die Auswahl der nächsten rhythmischen Teilung für Echo und LFO vergleicht die quadrierte Dauer mit den Produkten benachbarter Notenwerte. Damit entfallen die Logarithmen im laufenden Parameterübergang.

1. Der Host übergibt kurze MIDI-Nachrichten direkt mit Sample-Offset. Noten, Velocity, Sustain-Pedal, Pitchbend (±2 Halbtöne), Modwheel, Kanal- und polyphoner Druck steuern die Stimmen. Beim Stehlen klingt der letzte Ausgangswert über 2 ms aus.
2. Der Block liest 76 normierte Werte. Die Genexpression begrenzt sie und quantisiert die Zieltransposition auf Halbtöne. Ein Einpol-Glätter mit 5 ms Zeitkonstante folgt dem Ziel sampleweise. Aufwendigere Koeffizienten werden alle acht Samples aktualisiert. Der Zähler läuft über Blockgrenzen weiter.
3. Die vier Oszillatoren überblenden zwischen Sinus, knickkorrigiertem Dreieck, PolyBLEP-Sägezahn, Rechteck und Puls. Fünf additive Teiltöne mit Amplitudenneigung und spektraler Streckung werden oberhalb 0,46 der Abtastrate ausgeblendet. Vier Sinusoperatoren mischen eine serielle und eine parallele PM-Struktur. Der letzte Operator verwendet eine begrenzte Rückkopplung mit einem Sample Verzögerung.
4. Pro Stimme stehen sechs asynchrone Fenster und 32.768 Samples Verlauf bereit. Die Granularstufe liest ausschließlich bereits geschriebenes Material. Die maximal verfügbare Zeit sinkt mit steigender Abtastrate. Darauf folgen Klangfärbung, Tief-/Band-/Hochpass und Amplitudenhüllkurve.
5. Die Sättigung verarbeitet zwei Zwischenwerte pro Sample und verwendet ein kurzes Dreipunktfilter vor der Rückkehr zur Projektrate. Ein interpoliertes Stereo-Echo kreuzt die Kanäle bei maximal 0,77 Rückkopplung. Der weiche Ausgangsbegrenzer startet bei 0,72 und nähert sich 0,96. Für den Host wird keine zusätzliche Pufferlatenz gemeldet.

Die Signalberechnung arbeitet mit Float32. Die erste Ausführung hat eine feste Qualitätsstufe. Sättigungsfilter, starke PM und Pitch-Shifting der Grains sind noch nicht über einen vollständigen Alias-Sweep qualifiziert. Der DSP-Kern hat keine Abhängigkeit von JUCE und führt im Renderpfad keine Speicherreservierung, Dateiarbeit oder Synchronisation über Sperren aus. Dies ist eine Aussage über den eigenen Pfad im Quellcode. Echtzeitverhalten der Hüllen, MIDI-Treiber und Geräte separat prüfen.

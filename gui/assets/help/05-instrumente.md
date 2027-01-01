# Instrumente und Klänge

## Klang wählen

**Y** öffnet die Library. Ein Klick lädt den Patch auf die gewählte Spur. Aufgenommene Instrumente wie Klavier, Streicher und Schlagzeug lassen sich dort nachladen, die Größe steht vor dem Laden dabei. Beim ersten Spielen entpackt das Programm die Aufnahmen, das braucht ein Mehrfaches dieses Platzes. Rechtsklick → **Delete Download…** entfernt ein geladenes Instrument und seine entpackten Aufnahmen wieder.

**Settings → Sound Library…** lädt alle aufgenommenen Instrumente auf einmal oder die angehakten. Der Knopf unten in der Library öffnet dasselbe Fenster und zeigt den Fortschritt. Du kannst dabei weiterarbeiten. Nach einem Neustart geht ein unterbrochener Download weiter.

Auch ohne Downloads ist jede Kategorie gefüllt: Der mitgelieferte FM-Synthesizer **FM Six** spielt Pianos, Orgeln, Bässe, Gitarren, Streicher, Bläser, Mallets und Flächen. **Analog Five** ergänzt warme analoge Klänge. Fehlt ein aufgenommenes Instrument, das eine Vorlage, ein Loop oder eine MIDI-Datei braucht, springt der ähnlichste dieser Klänge ein. Ein Klick auf den Instrument-Slot im Kanalzug öffnet alle Regler.

**B** zeigt die Smart Controls: die wichtigsten Regler des Klangs auf einen Blick. **Edit Instrument…** öffnet alle Regler.

## Loops

**Umschalt+O** öffnet die Loops im Browser. Ein Klick spielt einen Loop, bei laufender Wiedergabe im Takt des Songs. Noch ein Klick beendet ihn.

Ziehen oder Doppelklick fügt ihn ein. Auf einer passenden Instrumentenspur wird daraus eine Region, sonst eine neue Spur mit eigenem Klang. Tempo und Tonart kommen vom Projekt, die Noten lassen sich im Piano Roll ändern.

### Eigene Loops

- Rechtsklick auf eine Region → **Add to My Loops**. Sie steht danach in jedem Projekt unter **My Loops**, mit dem Klang ihrer Spur.
- **Add Folder…** zeigt die Audiodateien eines Ordners. Sie werden beim Einfügen auf das Projekttempo gedehnt.
- Steht im Dateinamen eine Tonart wie `Am` oder `F#min`, wird auch die Tonhöhe angepasst.
- Rechtsklick in der Liste entfernt einen Loop oder Ordner. Die Dateien im Ordner bleiben erhalten.

## Welches Instrument wofür

| Wunsch | Weg |
| --- | --- |
| eigener Synthesizer-Klang | **Sound → HELIX…** |
| Synthesizer unter eine Aufnahme mischen | Instrument-Fenster, Tab **Synth Layer**, Regler **Layer** aufdrehen |
| eigenes Obertonspektrum | dort einen Oszillator auf **Wavetable** stellen, dann **Draw Harmonics** |
| Klangfläche aus einer Aufnahme | Sampler, Tab **Filter & Modulation**, **Granular** |
| eine Aufnahme in eine andere verwandeln | Sampler, **Morph With…**, dann den Regler **Morph** drehen |
| Orgel, E-Piano oder Clav | **Sound → Vintage Keys…** |
| warme analoge Bläser, Streicher, Bässe und Sync Leads | **Sound → Analog Five…** |
| FM-Klänge der Achtziger und moderne FM | **Sound → FM Six…** |
| eine Klangbank für den DX7 spielen | **Sound → FM Six…**, Preset-Menü → **Open DX7 Bank (.syx)…** |
| Trommeln von Grund auf bauen | **Sound → Drum Synth…** |
| eigene Aufnahme spielen | Audioregion → **Convert to Sampler Track** |
| fertige Sample-Instrumente | **Sound → Import SFZ Instrument…** |
| eigenes Schlagzeug | **Edit Drum Kit…** in den Smart Controls |
| Instrument eines anderen Herstellers | Instrument-Slot im Kanalzug → **VST3 / AU** |

## Einen Klang anpassen

| Der Klang ist | Regler |
| --- | --- |
| zu hell oder zu dumpf | **Cutoff** |
| zu hart am Anfang | **Attack** länger |
| zu kurz nach dem Loslassen | **Release** länger |
| zu starr | Instrument-Fenster, **Add Modulation**: ein LFO bewegt zum Beispiel das Filter |
| zu dünn | **Add Effect** in den Smart Controls: Chorus oder Reverb |

Geführt geht es mit der Lektion [Shape a Sound](lesson:Shape%20a%20Sound).

## Eigene Klänge behalten

**Save…** in der Library legt den Klang samt Effekten unter **User** ab.

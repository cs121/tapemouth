# Umstieg von Logic Pro

Aufbau und Tasten folgen Logic Pro. **Strg** steht für Command, **Alt** für Option.

## Gleich geblieben

Leertaste, **R**, **C**, **K**, **Y**, **I**, **B**, **X**, **E**, **P**, **O**, **A**, **G**, **T**, **Z**, **Q**, **U**, **L** und **M**, **S** für die Spur wirken wie gewohnt, ebenso **Strg+T** zum Teilen und **Strg+J** zum Verbinden. Alles lässt sich unter **Edit → Key Commands…** umbelegen.

## Was wo steckt

| Logic Pro | Tapemouth |
| --- | --- |
| Sound Library Manager | **Settings → Sound Library…** |
| Session Players | **Studio → Session Players…** (Menü über den Spuren) |
| Live Loops | **Studio → Live Loops…** |
| Quick Sampler, Sampler | Audioregion → **Convert to Sampler Track** |
| Drum Machine Designer | **Edit Drum Kit…** in den Smart Controls |
| Alchemy | **Sound → HELIX…** |
| Vintage B3, Electric Piano, Clav | **Sound → Vintage Keys…** |
| ES2, Retro Synth im Modus Analog oder Sync | **Sound → Analog Five…** |
| EFM1, Retro Synth im Modus FM | **Sound → FM Six…** |
| Smart Tempo | **Edit → Adapt Project Tempo to Region** |
| Stem Splitter | **Edit → Separate into Stems** |
| Mastering Assistant | Effekt auf dem Stereo Out unter **Tapemouth VST3** |
| Pitch Correction | **Voice Tuner** unter **Tapemouth VST3** |
| Projekt mit Assets sichern | **File → Export Project with Audio…** |
| Summing Stack | **Strg+Umschalt+D** |

## Was fehlt

Video, Varispeed, Regionsautomation, Scripter, Audio Units unter Windows und Linux sowie mitgelieferte Audio-Loops. Eigene Ordner mit Loops zeigt der Loop-Browser mit **Add Folder…**.

## Projekte mitnehmen

Logic-Projekte lassen sich nicht öffnen. So kommt ein Song herüber:

1. In Logic alle Spuren als Audiodateien exportieren, dazu die MIDI-Spuren als MIDI-Datei.
2. In Tapemouth ein leeres Projekt anlegen und die MIDI-Datei zuerst importieren (**Strg+Umschalt+I**). Sie bringt Tempo, Taktart und Marker mit.
3. Die Audiodateien an den Anfang ziehen. Jede bekommt eine Spur.

# Fremde Bestandteile

Tapemouth steht unter der [GNU Affero General Public License, Version 3](LICENSE). Es verwendet folgende Bestandteile, die ihre eigenen Lizenzen behalten.

| Bestandteil | Lizenz | Verwendung |
| --- | --- | --- |
| [JUCE 9](https://juce.com) | AGPLv3, enthaltene Bibliotheken nach deren Lizenzdateien in `external/JUCE` | Geräte, Plug-ins, Prozess der Audio-Engine |
| [Steinberg ASIO SDK](https://github.com/audiosdk/asio), in JUCE enthalten | GPLv3 | ASIO-Treiber unter Windows |
| [Steinberg VST3 SDK](https://github.com/steinbergmedia/vst3sdk), in JUCE enthalten | MIT | VST3-Plug-ins |
| [PySide6 / Qt](https://www.qt.io) | LGPL-3.0 | Oberfläche |
| [Verovio](https://www.verovio.org) | LGPL-3.0 | Notensatz |
| NumPy, SciPy | BSD und weitere freie Lizenzen | Berechnungen |
| python-soundfile, Uvicorn | BSD | Audiodateien, lokale API |
| FastAPI, Pydantic, PyQtGraph, pyloudnorm | MIT | API, Datenmodelle, Kurven, Lautheit |
| [ONNX Runtime](https://onnxruntime.ai) | MIT | Rechnet das Modell für **Separate into Stems** |

Die Lizenztexte liegen dem Windows-Paket im Ordner `_internal/licenses` bei. Qt, PySide6 und Verovio sind dort als eigene Dateien enthalten und lassen sich austauschen. Ihren Quelltext gibt es bei den verlinkten Projekten.

## Klänge

Sie gehören nicht zum Quelltext. Das Programm lädt sie auf Wunsch von der angegebenen Quelle.

| Set | Urheber | Lizenz |
| --- | --- | --- |
| [Virtuosity Drums](https://github.com/sfzinstruments/virtuosity_drums) | Versilian Studios, Karoryfer Samples | CC0 1.0 |
| [Big Rusty Drums](https://github.com/sfzinstruments/karoryfer.big-rusty-drums) | Karoryfer Samples | CC0 1.0 |
| [Versilian Community Sample Library](https://github.com/sgossner/VCSL) | Versilian Studios und Mitwirkende | CC0 1.0 |
| [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) | Versilian Studios | CC0 1.0 |
| [Emilyguitar](https://github.com/sfzinstruments/karoryfer.emilyguitar), [Black And Green Guitars](https://github.com/sfzinstruments/karoryfer.black-and-green-guitars), [Growlybass](https://github.com/sfzinstruments/karoryfer.growlybass), [Meatbass](https://github.com/sfzinstruments/karoryfer.meatbass) | Karoryfer Samples | CC0 1.0 |
| [Salamander Grand Piano](https://github.com/sfzinstruments/SalamanderGrandPiano) | Alexander Holm, nachgestimmt von Markus Fiedler, Zuordnung von kinwie | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [E-Pianos](https://github.com/sfzinstruments/GregSullivan.E-Pianos) | Greg Sullivan | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [jRhodes3d](https://github.com/sfzinstruments/jlearman.jRhodes3d) | Jeffrey Learman | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

## Modell für Stems

Es gehört weder zum Quelltext noch zum Paket. **Separate into Stems** lädt es erst, wenn man es dort bestätigt, und prüft die Prüfsumme.

| Modell | Urheber | Lizenz |
| --- | --- | --- |
| [Demucs, Variante htdemucs_6s](https://github.com/adefossez/demucs), als [ONNX-Datei](https://huggingface.co/adowu/htdemucs-6s-onnx) von adowu | Alexandre Défossez, Meta | Code MIT. Für das trainierte Modell nennt der Urheber die Lizenz ungeklärt, vermutlich ohne kommerzielle Nutzung |

ASIO und VST sind Marken der Steinberg Media Technologies GmbH.

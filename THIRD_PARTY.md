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

Die Lizenztexte liegen dem Windows-Paket im Ordner `_internal/licenses` bei. Qt, PySide6 und Verovio sind dort als eigene Dateien enthalten und lassen sich austauschen. Ihren Quelltext gibt es bei den verlinkten Projekten.

## Klänge

Sie gehören nicht zum Quelltext. Das Programm lädt sie auf Wunsch von der angegebenen Quelle.

| Set | Urheber | Lizenz |
| --- | --- | --- |
| [Virtuosity Drums](https://github.com/sfzinstruments/virtuosity_drums) | Versilian Studios, Karoryfer Samples | CC0 1.0 |
| [Big Rusty Drums](https://github.com/sfzinstruments/karoryfer.big-rusty-drums) | Karoryfer Samples | CC0 1.0 |

ASIO und VST sind Marken der Steinberg Media Technologies GmbH.

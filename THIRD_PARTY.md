# Fremde Bestandteile

Tapemouth steht unter der [GNU Affero General Public License, Version 3](LICENSE). Es verwendet folgende Bestandteile, die ihre eigenen Lizenzen behalten.

| Bestandteil | Lizenz | Verwendung |
| --- | --- | --- |
| [JUCE 9](https://juce.com) | AGPLv3, enthaltene Bibliotheken nach deren Lizenzdateien in `external/JUCE` | Geräte, Plug-ins, Prozess der Audio-Engine |
| [Steinberg ASIO SDK](https://github.com/audiosdk/asio), in JUCE enthalten | GPLv3 | ASIO-Treiber unter Windows |
| [Steinberg VST3 SDK](https://github.com/steinbergmedia/vst3sdk), in JUCE enthalten | MIT | VST3-Plug-ins |
| [PySide6 / Qt](https://www.qt.io) | LGPL-3.0 | Oberfläche |
| [Qt Virtual Keyboard](https://doc.qt.io/qt-6/qtvirtualkeyboard-index.html) | GPL-3.0, nicht LGPL | Bildschirmtastatur. PyInstaller nimmt sie mit Qt in das Windows-Paket auf (`Qt6VirtualKeyboard.dll`, `qtvirtualkeyboardplugin.dll`), Tapemouth ruft sie nicht auf |
| [Verovio](https://www.verovio.org) | LGPL-3.0 | Notensatz |
| Schriften [Bravura](https://github.com/steinbergmedia/bravura), [Leipzig](https://github.com/rism-digital/leipzig) und Tinos, in Verovio enthalten | SIL Open Font License 1.1 | Notenzeichen und Text in Partituren |
| NumPy, SciPy | BSD und weitere freie Lizenzen | Berechnungen |
| OpenBLAS mit LAPACK und GCC-Laufzeit, in NumPy und SciPy enthalten | BSD, GCC-Laufzeit GPL-3.0 mit Laufzeitausnahme | Lineare Algebra |
| python-soundfile, Uvicorn | BSD | Audiodateien, lokale API |
| [libsndfile](https://github.com/libsndfile/libsndfile), mit python-soundfile geliefert | LGPL-2.1 | Lesen und Schreiben von Audiodateien |
| [LAME](https://lame.sourceforge.io) und [mpg123](https://www.mpg123.de), in libsndfile enthalten | LGPL-2.0 oder später, LGPL-2.1 | MP3 schreiben und lesen |
| FLAC, Ogg, Vorbis, Opus, in libsndfile enthalten | BSD | weitere Audioformate |
| FastAPI, Pydantic, PyQtGraph, pyloudnorm | MIT | API, Datenmodelle, Kurven, Lautheit |
| CET-Farbtabellen von Peter Kovesi, in PyQtGraph enthalten | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Farbverläufe |
| [ONNX Runtime](https://onnxruntime.ai) | MIT | Rechnet das Modell für **Separate into Stems** |
| [Python](https://www.python.org) mit OpenSSL, libffi und weiteren Bibliotheken | PSF-2.0, Apache-2.0, MIT und weitere | Laufzeit |
| Aufnahmen von FreePats, Versilian Studios, Karoryfer Samples, Jeff Learman und Neil Bickford, Liste mit Quellen in `_internal/default-sounds/CREDITS.txt` | CC0 1.0, jSteelDrum Unlicense | mitgelieferte Instrumente |
| [PyInstaller](https://pyinstaller.org) | GPL-2.0 oder später mit Ausnahme für gepackte Programme | Startprogramm des Pakets |

Die Lizenztexte liegen dem Paket im Ordner `_internal/licenses` bei, auch die der hier nicht einzeln genannten Python-Pakete. Der Text der SIL Open Font License steht in `_internal/verovio/data/fonts/Tinos-OFL.txt`. Qt, PySide6, Verovio und libsndfile sind als eigene Dateien enthalten und lassen sich austauschen. Ihren Quelltext gibt es bei den verlinkten Projekten.

### Bibliotheken in JUCE

Je nach Programmteil sind zlib (Zlib), HarfBuzz (MIT), SheenBidi (Apache-2.0), LunaSVG und PlutoVG (MIT), libpng (libpng-2.0), jpeglib (IJG), WebP (BSD) sowie FLAC, Ogg, Vorbis und Opus (BSD) eingebunden. Das [Inventar von JUCE](https://github.com/juce-framework/JUCE/blob/9.0.7/JUCE.spdx.json) nennt Versionen und Fundorte.

This software is based in part on the work of the Independent JPEG Group.

Lizenztext von libFLAC, der im Ordner `_internal/licenses` fehlt:

```text
libFLAC - Free Lossless Audio Codec library
Copyright (C) 2000-2009  Josh Coalson
Copyright (C) 2011-2023  Xiph.Org Foundation

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions
are met:

- Redistributions of source code must retain the above copyright
notice, this list of conditions and the following disclaimer.

- Redistributions in binary form must reproduce the above copyright
notice, this list of conditions and the following disclaimer in the
documentation and/or other materials provided with the distribution.

- Neither the name of the Xiph.Org Foundation nor the names of its
contributors may be used to endorse or promote products derived from
this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
A PARTICULAR PURPOSE ARE DISCLAIMED.  IN NO EVENT SHALL THE FOUNDATION OR
CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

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

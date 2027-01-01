# Tapemouth als Closed Source: was dafür nötig wäre

Stand 1. Januar 2027. Grundlage sind das Repository, das am 31.12.2026 gebaute Windows-Paket und die verlinkten Lizenztexte. Das ist eine technische Bestandsaufnahme, keine Rechtsberatung.

## Ergebnis

Machbar. Kein Bestandteil schließt eine geschlossene Fassung endgültig aus. Nötig sind zwei Lizenzen (JUCE und, falls gewünscht, ASIO), der Ausbau von zwei Qt-Dateien und des Stem-Modells sowie die Pflichten der LGPL. Offen ist vor allem, ob JUCE den Wechsel von der AGPLv3 mitträgt. Diese Antwort zuerst einholen, denn alles Weitere hängt daran.

Unwiderruflich bleibt: Alle bis heute veröffentlichten Versionen stehen unter der AGPLv3. Jeder darf sie weitergeben, ändern und verkaufen. Geschlossen werden können nur künftige Fassungen.

## Bestandteile

| Bestandteil | Heute | Für Closed Source |
| --- | --- | --- |
| Eigener Code | AGPLv3, in Git nur ein Autor | neu lizenzierbar, solange keine fremden Beiträge dazukommen |
| JUCE 9 | AGPLv3 | kommerzielle JUCE-Lizenz |
| ASIO SDK | GPLv3 | unterschriebener Vertrag mit Steinberg oder ohne ASIO bauen |
| VST3 SDK | MIT | unverändert, Lizenztext beilegen, Markenregeln beachten |
| Qt Virtual Keyboard | GPL-3.0 | aus dem Paket entfernen |
| Qt, PySide6, Verovio | LGPL-3.0 | bleibt, Pflichten siehe Schritt 4 |
| libsndfile mit LAME und mpg123 | LGPL-2.x | bleibt, gleiche Vorgehensweise |
| Übrige Bibliotheken | BSD, MIT, Apache-2.0 und ähnliche | bleiben, Texte beilegen |
| Stem-Modell htdemucs_6s | keine Lizenz für kommerzielle Nutzung | entfernen oder ersetzen |
| Klänge CC0, CC BY | Download auf Wunsch | bleiben, bei CC BY Namen nennen |
| ElevenLabs-Klänge | nur lokal, nicht veröffentlicht | nicht ausliefern |

## Schritte

### 1. JUCE klären

Anfrage an sales@juce.com mit drei Fragen:

1. Darf ein bisher unter der AGPLv3 veröffentlichtes Projekt künftig unter der JUCE-Lizenz geschlossen erscheinen?
2. Darf daneben eine AGPLv3-Fassung weiterbestehen? Klausel 2.3 der [JUCE-9-EULA](https://juce.com/legal/juce-9-licence/) verbietet, das Framework unter eine Open-Source-Lizenz mit Offenlegungspflicht zu bringen. Die EULA gilt zugleich ausdrücklich nicht für eine Nutzung unter der AGPLv3. Wie beides zusammenwirkt, steht dort nicht.
3. Welche Einnahmen zählen bei der gewählten Rechtsform?

| Stufe | Grenze in zwölf Monaten | Preis je Nutzer |
| --- | --- | --- |
| Starter | 20.000 $ | kostenlos |
| Indie | 300.000 $ | 40 $ im Monat oder 800 $ einmalig je Hauptversion |
| Pro | keine | 175 $ im Monat, mindestens zwölf Monate, oder 3.500 $ einmalig je Hauptversion |

Es zählt der Umsatz, nicht der Gewinn. Bei einer Firma zählt nach Klausel 1.2.1 der gesamte Umsatz samt verbundener Unternehmen, auch ohne Bezug zu JUCE. Bei einer Einzelperson nennt der Text nur Einnahmen aus der Nutzung von JUCE. Das ist unsere Lesart und gehört in Frage 3.

### 2. ASIO entscheiden

| Weg | Folge |
| --- | --- |
| **Vertrag mit Steinberg** | [Gebührenfrei](https://forums.steinberg.net/t/asio-sdk-proprietary-licensing-faq/1044024). Ein Vertrag deckt mehrere Produkte ab. Er muss vor jeder öffentlichen Fassung gegengezeichnet sein, auch vor einer Beta. Steinberg nennt keine feste Dauer und bittet, 30 Tage nicht nachzufragen. |
| **Zunächst ohne ASIO** | `JUCE_ASIO=0` in `native/CMakeLists.txt`. Unter Windows bleibt WASAPI. Für eine DAW mit Interfaces wie Focusrite ist das ein spürbarer Nachteil. |

Empfehlung: den Vertrag früh einreichen und die geschlossene Fassung erst danach veröffentlichen. Unterzeichnen kann auch eine Einzelperson mit vollem Namen. Ein Projektname genügt nicht.

### 3. GPL-Dateien aus dem Paket nehmen

`Qt6VirtualKeyboard.dll` und `plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll` gibt es [nur unter GPL-3.0 oder kommerzieller Qt-Lizenz](https://doc.qt.io/qt-6/licensing.html). Tapemouth nutzt sie nicht, PyInstaller nimmt sie mit. Sie lassen sich nach dem Bau löschen, wie es `build.ps1` schon mit den ICU-Dateien macht. Danach prüfen, ob das Programm startet und ob weitere Qt-Dateien ohne Zweck entfallen können. Das Linux-Paket getrennt prüfen, es wurde hier nicht untersucht.

### 4. LGPL-Pflichten erfüllen

Nach Abschnitt 4 der LGPL-3.0:

- Gut sichtbar nennen, dass Qt, PySide6 und Verovio enthalten sind und unter der LGPL stehen. Zeigt das Programm Urheberhinweise an, gehören diese Bibliotheken dazu, mit Verweis auf die Lizenztexte.
- GPL- und LGPL-Text beilegen. Das geschieht bereits.
- Bibliotheken als austauschbare Dateien ausliefern. Der heutige Ordneraufbau erfüllt das. Kein Ein-Datei-Paket, keine statische Bindung, keine Prüfung, die geänderte Bibliotheken ablehnt.
- Die Nutzungsbedingungen dürfen Änderungen an diesen Bibliotheken und Reverse Engineering zu deren Fehlersuche nicht verbieten.
- Den Quelltext der genau ausgelieferten Versionen selbst bereithalten, statt nur auf die Projekte zu verlinken.

Für libsndfile, LAME und mpg123 gilt die LGPL-2.x mit ähnlichen Pflichten. Dass mitgelieferte DLLs den Abschnitt 4d erfüllen, ist gängige Praxis. Der Wortlaut ist enger und gehört in die anwaltliche Prüfung.

### 5. Inhalte und Namen bereinigen

- **Stem-Modell:** Der Urheber kann [keine Lizenz für die Gewichte erteilen](https://github.com/adefossez/demucs). **Separate into Stems** braucht ein Modell mit klarer Lizenz oder entfällt. **Quick** kommt ohne Modell aus und kann bleiben.
- **ElevenLabs-Klänge:** Die [Bedingungen](https://elevenlabs.io/sound-effects-terms) verbieten isolierte Samples und Klangsammlungen. Die 24 Instrumente unter `sounds/` daher nicht ausliefern. Ihre synthetischen Gegenstücke stehen weiter im Code.
- **HELIX:** Umbenennen. [Helix ist eine Marke der Yamaha Guitar Group](https://www.guitarcenter.com/rebates/Line%206_173306_2021-02-04_150157.pdf), auch für ein Audio-Plug-in.
- **Tapemouth:** Vor dem Verkauf bei DPMA und EUIPO recherchieren lassen.
- **Logic Pro, Rhodes, Wurlitzer:** In Werbung und Produktnamen nicht verwenden. Die Patch-Namen prüfen lassen.
- **Demo:** Herkunft der Aufnahmen in `Tapemouth-Demo.afpack` belegen oder die Demo weglassen.

### 6. Repository trennen

- Neue Arbeit in einem privaten Repository fortsetzen. Das öffentliche bleibt auf der letzten AGPLv3-Fassung stehen.
- Ab sofort keine fremden Beiträge ohne schriftliche Rechteübertragung annehmen.
- `LICENSE`, README, Programmhilfe und Downloadseite an die neue Lizenz anpassen und Nutzungsbedingungen schreiben lassen.
- Der Python-Code steckt im Paket nur als Bytecode und lässt sich weitgehend zurückübersetzen. Wer den Quelltext wirklich schützen will, muss ihn kompilieren, zum Beispiel mit Nuitka. Das ist ein eigener Umbau mit eigenen Tests.

### 7. Anwaltlich prüfen lassen

- **Anteil der KI am Code.** 46 Commits nennen Claude als Mitautor. Rein maschinell erzeugter Code ist in Deutschland [nach verbreiteter Auffassung nicht geschützt](https://cms.law/de/deu/legal-updates/KI-generierter-Softwarecode-in-der-Due-Diligence). Der Verkauf bleibt möglich, das Vorgehen gegen Kopien wird schwächer. Entwürfe, Entscheidungen und eigene Überarbeitungen deshalb dokumentieren.
- LGPL-Umsetzung, Nutzungsbedingungen, Marken.
- Pflichten beim Verkauf an Verbraucher: Widerruf, Updates, Gewährleistung, Umsatzsteuer, Cyber Resilience Act.

## Reihenfolge

1. Antwort von JUCE einholen und den ASIO-Vertrag einreichen. Beides kostet nichts und hat die längste Wartezeit.
2. Markenrecherche und anwaltliche Prüfung.
3. Erst bei grünem Licht: Repository trennen, GPL-Dateien und Stem-Modell entfernen, HELIX umbenennen.
4. Paket gegen [THIRD_PARTY.md](../THIRD_PARTY.md) abgleichen, signieren, veröffentlichen.

**Abbruch lohnt sich,** wenn JUCE den Wechsel ablehnt oder der KI-Anteil den Schutz weitgehend aushöhlt. Dann bleibt der Verkauf unter der AGPLv3 mit Installer, Updates, Support und eigenen Klangpaketen der bessere Weg. Er braucht keinen dieser Verträge.

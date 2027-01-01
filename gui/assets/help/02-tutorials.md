# Tutorials

Zwei Arten zu lernen: Die **Lektionen** laufen im Programm, markieren die Stelle und warten, bis der Schritt ausgeführt ist. Die **Tutorials** darunter führen bis zu einem fertigen Ergebnis.

## Lektionen im Fenster

| Lektion | Inhalt |
| --- | --- |
| [First Steps](lesson:First%20Steps) | Song öffnen, hören, Klang tauschen, speichern |
| [Know the Window](lesson:Know%20the%20Window) | wofür die Bereiche da sind |
| [Make a Beat](lesson:Make%20a%20Beat) | Loops, Step Sequencer, Bass, Swing |
| [Write Notes](lesson:Write%20Notes) | Piano Roll, Anschlag, Arpeggiator |
| [Shape a Sound](lesson:Shape%20a%20Sound) | Filter, Hüllkurve, Modulation |
| [Record](lesson:Record) | Mikrofon, Klick, mehrere Durchgänge |
| [Arrange a Song](lesson:Arrange%20a%20Song) | Abschnitte, Wiederholung, Automation |
| [Mix a Song](lesson:Mix%20a%20Song) | Balance, EQ, Lautheit |
| [Edit Audio](lesson:Edit%20Audio) | dehnen, stimmen, zerlegen |
| [Make a Game Sound](lesson:Make%20a%20Game%20Sound) | Soundeffekt mit Varianten |

Ein Klick startet die Lektion. Manche öffnen dafür ein Beispielprojekt, vorher fragt das Programm nach ungesicherten Änderungen.

## Tutorials bis zum fertigen Ergebnis

- [Ein Song aus Loops](chapter:tutorials/Ein%20Song%20aus%20Loops)
- [Gesang aufnehmen und mischen](chapter:tutorials/Gesang%20aufnehmen%20und%20mischen)
- [Begleitung zu eigenen Akkorden](chapter:tutorials/Begleitung%20zu%20eigenen%20Akkorden)
- [Musikschleife für ein Spiel](chapter:tutorials/Musikschleife%20f%C3%BCr%20ein%20Spiel)
- [Soundeffekt mit Varianten](chapter:tutorials/Soundeffekt%20mit%20Varianten)
- [Podcast](chapter:tutorials/Podcast)

## Ein Song aus Loops

Ergebnis: ein kurzer Song mit Strophe und Refrain, ganz ohne Keyboard.

1. Leeres Projekt: **Strg+N**. Oben im LCD das Tempo auf 90 und die Tonart auf A minor stellen.
2. **Umschalt+O** öffnet die Loops. Ein Klick spielt einen Loop, ein Doppelklick fügt ihn als Spur ein. Je einen Loop für Schlagzeug, Bass, Akkorde und Melodie einfügen. Alle passen sich Tempo und Tonart an.
3. Die Loops landen am Playhead. Steht er nicht am Anfang, vorher **Eingabe** drücken.
4. Alle Regionen wählen (**Strg+A**) und **L** drücken. Jede wiederholt sich jetzt viermal.
5. Die obere rechte Ecke jeder Region bis zum Beginn von Takt 9 ziehen, damit alle gleich lang sind.
6. Den Cycle-Bereich oben im Lineal über Takt 1 bis 8 ziehen und **Strg+Alt+D** drücken. Der Abschnitt steht jetzt zweimal da.
7. Im ersten Abschnitt die Melodie stumm schalten (**Strg+M**). Das ist die Strophe, der zweite Abschnitt der Refrain.
8. **X** öffnet den Mixer. Erst Schlagzeug und Bass einpegeln, dann den Rest dazu.
9. **Strg+B** schreibt den Song. Unter **Normalize** hebt **Loudness (LUFS)** mit dem Ziel −14 ihn auf die Lautstärke der Streaming-Dienste.

Klingt es eintönig, hilft Weglassen mehr als Hinzufügen: In den letzten zwei Takten vor dem Refrain das Schlagzeug stumm schalten.

## Gesang aufnehmen und mischen

Ergebnis: eine saubere Gesangsspur aus mehreren Durchgängen, mit Hall und fester Lautstärke.

1. Kopfhörer aufsetzen. **File → New from Template → Songwriter** wählen. Die Spur **Lead Vocal** hat schon EQ, Kompressor und De-Esser.
2. Im Spurkopf von **Lead Vocal** auf **R** klicken, dann **Alt+R** drücken. Im Aufnahmefeld den Eingang wählen und die lauteste Stelle singen. Der Pegel soll etwa zwei Drittel erreichen, **CLIP** darf nicht aufleuchten.
3. Im Lineal oben die Strophe als Cycle-Bereich ziehen, mit einem Takt Vorlauf.
4. **R** drücken und drei bis vier Durchgänge singen. Jeder wird ein Take. **Leertaste** beendet.
5. **Alt+F** klappt die Takes auf. Anhören, dann über die besten Stellen ziehen. Die Übergänge blendet das Programm selbst.
6. Trifft ein Ton nicht: im Kanalzug einen leeren Slot anklicken und unter **Tapemouth VST3** den **Voice Tuner** wählen.
7. Ist der Gesang mal zu laut, mal zu leise: **Vocal Rider** hinter den Voice Tuner setzen.
8. Im Kanalzug den Send auf den gemeinsamen Hall so weit aufdrehen, bis er auffällt, dann ein Stück zurück.
9. Geht die Stimme trotzdem unter, die anderen Spuren leiser stellen, nicht die Stimme lauter.

Klingt die Aufnahme verspätet, die Verzögerung einmal messen: **Settings → Audio…**, **Measure…**.

## Begleitung zu eigenen Akkorden

Ergebnis: Schlagzeug, Bass und Tasten, die den eigenen Akkorden folgen.

1. Leeres Projekt, Tempo und Tonart im LCD einstellen.
2. **G** zeigt die globalen Spuren. Auf der Akkordspur bei Takt 1 doppelklicken und `Am` eingeben. Bei Takt 2 `F`, bei Takt 3 `C`, bei Takt 4 `G`.
3. **Eingabe** springt an den Anfang. Im Menü **Studio** über den Spuren **Session Players…** wählen.
4. **Follow the chord track** ist angehakt. **Style** und **Intensity** wählen, bei **Bars** 8 eintragen, **Create Tracks** drücken.
5. Anhören. Gefällt ein Muster nicht: **Strg+Z**, dann mit einer anderen Zahl bei **Variation** noch einmal.
6. Die Regionen sind normale Noten. **P** öffnet sie in der Piano Roll.
7. Für die Melodie mit **Strg+Alt+S** eine Spur anlegen, mit **Y** einen Klang wählen und mit **Strg+K** auf der Computertastatur dazu spielen. **R** nimmt auf.
8. Liegen Töne daneben: in der Piano Roll **Strg+A**, dann **Functions → Match Chord Track**.

## Musikschleife für ein Spiel

Ergebnis: eine Datei, die im Spiel ohne hörbaren Bruch von vorn beginnt.

Das Problem: Hall und Echo klingen über das Ende hinaus. Schneidet man sie ab, hört man den Sprung. Die Lösung ist, den **zweiten** Durchlauf zu exportieren. In ihm klingt der Hall des ersten schon mit.

1. **File → New from Template → Game Music** wählen und ein Stück von acht Takten bauen.
2. Den Cycle-Bereich genau über die acht Takte ziehen.
3. **Strg+Alt+D** wiederholt den Abschnitt dahinter.
4. Den Cycle-Bereich auf den zweiten Durchlauf ziehen, Takt 9 bis 16. Mit **C** und **Leertaste** prüfen, ob der Übergang stimmt.
5. **Strg+B**: **Range** auf **Cycle Range**, **Audio Tail** auf 0, **File Format** auf WAV oder Ogg. MP3 fügt am Anfang Stille hinzu und eignet sich nicht für Schleifen.
6. Im Spiel die Datei als Schleife abspielen. In Godot steht das im Import-Dock unter Loop.

Für Musik, die mit der Gefahr wächst: im selben Fenster bei **Source** den Eintrag **All Tracks as Audio Files** wählen. Alle Dateien sind gleich lang, das Spiel blendet die Spuren einzeln ein.

## Soundeffekt mit Varianten

Ergebnis: mehrere ähnliche Schläge, damit sich im Spiel nicht immer derselbe wiederholt.

1. **Strg+2** öffnet den Sound Designer.
2. Links **ARPG Sound Recipes** doppelklicken, zum Beispiel **Weapons** und **Sword Impact** wählen, Regler einstellen, **Use Recipe**.
3. **Leertaste** spielt. Der Cycle-Knopf oben wiederholt den Klang, das hilft beim Einstellen.
4. Der Klang besteht aus Schichten. Eine anklicken und im Tab **Layer** Lautstärke, Tonhöhe und Filter ändern.
5. **Sound → Capture A for Comparison** merkt sich den Stand, **Sound → Play A** spielt ihn zum Vergleich.
6. **Save Preset** behält den Klang.
7. **File → Batch Export Sound Variants…**: Anzahl 5, Stärke 0,3, Ordner wählen. Jede Datei klingt etwas anders.
8. Im Spiel bei jedem Schlag eine der Dateien zufällig wählen.

Format und Lautstärke der Dateien stehen im Tab **WAV Export**.

## Podcast

Ergebnis: zwei Stimmen, Musik, die beim Sprechen leiser wird, eine fertige MP3.

1. **File → New from Template → Podcast** wählen.
2. Die Aufnahmen auf **Host** und **Guest** ziehen, die Musik auf **Music**. Die Musik weicht dem Host schon aus.
3. Rauscht es im Hintergrund: im Kanalzug unter **Tapemouth VST3** das **Audio Repair** als ersten Effekt einsetzen.
4. Die Region der Stimme wählen und **Strg+Umschalt+X** drücken. In den Pausen ist danach Ruhe, die Sätze bleiben an ihrer Stelle.
5. Versprecher: davor und dahinter mit **Strg+T** teilen, das Stück löschen, den Rest heranziehen.
6. **Alt+L** zeigt die Lautheit. Üblich für Podcasts sind −16 LUFS.
7. **Strg+B**: **File Format** MP3, **Normalize** auf **Loudness (LUFS)**, Ziel −16.

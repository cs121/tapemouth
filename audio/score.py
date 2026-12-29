"""MusicXML for one MIDI region. Quantize the printed copy only, preserving chords and ties."""

from collections import defaultdict
import re
from xml.etree import ElementTree as ET

DIVISIONS = 8  # 32nd-note print grid
VALUES = ((48, "whole"), (32, "whole"), (24, "half"), (16, "half"), (12, "quarter"), (8, "quarter"),
          (6, "eighth"), (4, "eighth"), (3, "16th"), (2, "16th"), (1, "32nd"))
FIFTHS = {"C♭": -7, "G♭": -6, "D♭": -5, "A♭": -4, "E♭": -3, "B♭": -2, "F": -1, "C": 0,
          "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F♯": 6, "C♯": 7}


def field(parent, name, value):
    ET.SubElement(parent, name).text = str(value)


def symbols(measure, voice, length, flats, pitches=(), before=False, after=False):
    while length:
        ticks, kind = next(item for item in VALUES if item[0] <= length)
        length -= ticks
        for i, pitch in enumerate(pitches or [None]):
            note = ET.SubElement(measure, "note")
            if pitch is None:
                ET.SubElement(note, "rest")
            else:
                if i:
                    ET.SubElement(note, "chord")
                child = ET.SubElement(note, "pitch")
                names = "CDDEEFGGAABB" if flats else "CCDDEFFGGAAB"
                field(child, "step", names[pitch % 12])
                if pitch % 12 in (1, 3, 6, 8, 10):
                    field(child, "alter", -1 if flats else 1)
                field(child, "octave", pitch // 12 - 1)
            field(note, "duration", ticks)
            ties = [kind for flag, kind in ((before, "stop"), (after or length, "start")) if flag and pitches]
            for tie in ties:
                ET.SubElement(note, "tie", type=tie)
            field(note, "voice", voice)
            field(note, "type", kind)
            if ticks % 3 == 0:
                ET.SubElement(note, "dot")
            if ties:
                notation = ET.SubElement(note, "notations")
                for tie in ties:
                    ET.SubElement(notation, "tied", type=tie)
        before = True


def music_xml(model, clip):
    clock = model.clock
    first = clock.bar(clip.beat)
    stop = clock.bar(clip.beat + clip.beats - 1e-8) + 1
    if stop - first > 512:
        raise ValueError("Select up to 512 bars for the score.")
    root = ET.Element("score-partwise", version="4.0")
    part_list = ET.SubElement(root, "part-list")
    field(ET.SubElement(part_list, "score-part", id="P1"), "part-name", clip.name)
    part = ET.SubElement(root, "part", id="P1")
    tonic, mode = model.key.split()
    fifths = FIFTHS[tonic] - (3 if mode == "minor" else 0)
    if fifths < -7:
        fifths += 12
    notes = defaultdict(list)
    for at, duration, pitch, _ in clip.played_notes():
        start = round((clip.beat + at) * DIVISIONS)
        end = max(start + 1, round((clip.beat + at + duration) * DIVISIONS))
        notes[start, end].append(pitch)

    # Overlapping notes with different durations need separate voices. Equal spans form a chord.
    voices = []
    for (start, end), pitches in sorted(notes.items()):
        voice = next((items for items in voices if items[-1][1] <= start), None)
        if voice is None:
            voice = []
            voices.append(voice)
        voice.append((start, end, sorted(set(pitches))))
    if len(voices) > 16:
        raise ValueError("More than 16 overlapping voices. Split this region before engraving it.")
    bass = bool(notes) and sum(min(values) for values in notes.values()) / len(notes) < 55
    previous = None
    for bar in range(first, stop):
        beat = clock.downbeat(bar)
        start = round(beat * DIVISIONS)
        end = max(start + 1, round(clock.downbeat(bar + 1) * DIVISIONS))
        measure = ET.SubElement(part, "measure", number=str(bar + 1))
        n, d = signature = clock.meter(beat)
        if previous != signature:
            attr = ET.SubElement(measure, "attributes")
            if previous is None:
                field(attr, "divisions", DIVISIONS)
                key = ET.SubElement(attr, "key")
                field(key, "fifths", fifths)
                field(key, "mode", mode)
            meter = ET.SubElement(attr, "time")
            field(meter, "beats", n)
            field(meter, "beat-type", d)
            if previous is None:
                clef = ET.SubElement(attr, "clef")
                field(clef, "sign", "F" if bass else "G")
                field(clef, "line", 4 if bass else 2)
        previous = signature
        marks = [b for b in clock.marks if beat <= b < clock.downbeat(bar + 1)]
        if bar == first and beat not in marks:
            marks.insert(0, beat)
        for at in marks:
            direction = ET.SubElement(measure, "direction", placement="above")
            field(ET.SubElement(direction, "direction-type"), "words", f"{clock.bpm_at(at):g} BPM")
            if at != beat:
                field(direction, "offset", round((at - beat) * DIVISIONS))
            ET.SubElement(direction, "sound", tempo=f"{clock.bpm_at(at):g}")
        for index, events in enumerate(voices or [[]], 1):
            if index > 1:
                field(ET.SubElement(measure, "backup"), "duration", end - start)
            cursor = start
            for left, right, pitches in events:
                if right <= start or left >= end:
                    continue
                symbols(measure, index, max(left - cursor, 0), fifths < 0)
                symbols(measure, index, min(end, right) - max(start, left), fifths < 0, pitches,
                        left < start, right > end)
                cursor = min(end, right)
            symbols(measure, index, end - cursor, fifths < 0)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def qt_svg(svg):
    """QtSvg ignores nested view boxes. Flatten Verovio's inner viewport into a scaled group."""
    viewports = re.findall(r'<svg [^>]*viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
    if len(viewports) == 2:
        width, inner = (float(pair[0]) for pair in viewports)
        svg = re.sub(r'<svg class="definition-scale"[^>]*>',
                     f'<g transform="scale({width / inner})" color="black" stroke="black">', svg)
        svg = svg.replace("</svg>", "</g>", 1)
    return svg.replace('font-size="0px"', 'font-size="405px"').encode()


def engrave(xml):
    try:
        import verovio
    except ImportError as exc:
        raise ValueError("Install verovio to display the score.") from exc
    toolkit = verovio.toolkit()
    toolkit.setOptions({"pageWidth": 2100, "pageHeight": 2700, "scale": 45, "header": "none", "footer": "none",
                        "svgViewBox": True, "adjustPageHeight": True})
    if not toolkit.loadData(xml.decode("utf-8")) or not toolkit.getPageCount():
        raise ValueError("Could not engrave this region.")
    return [qt_svg(toolkit.renderToSVG(page)) for page in range(1, toolkit.getPageCount() + 1)]

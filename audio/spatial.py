"""Spatial interchange and 7.1.4 speaker print. No Dolby codec or proprietary metadata."""

from math import sqrt
from pathlib import Path
from struct import pack
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET

import numpy as np

from app.config import APP_NAME
from audio.arrangement import mix_controls
from audio.engine_session import render_mix
from services.storage import replace_file

RATE = 48000
BED = {"L": (-1, 1, 0), "R": (1, 1, 0), "C": (0, 1, 0), "LFE": (-1, 1, -1),
       "Lss": (-1, 0, 0), "Rss": (1, 0, 0), "Lrs": (-1, -1, 0), "Rrs": (1, -1, 0),
       "Lts": (-1, 0, 1), "Rts": (1, 0, 1)}
ZERO = "00:00:00.00000"


def metadata(objects, frames):
    """Link each PCM track to its ADM channel and pack via XML and the binary CHNA table."""
    minutes, fraction = divmod(round(frames * 100000 / RATE), 6000000)
    duration = f"{minutes // 60:02}:{minutes % 60:02}:{fraction / 100000:08.5f}"
    root = ET.Element("ebuCoreMain", xmlns="urn:ebu:metadata-schema:ebuCore_2017")
    adm = ET.SubElement(ET.SubElement(ET.SubElement(root, "coreMetadata"), "format"), "audioFormatExtended")
    programme = ET.SubElement(adm, "audioProgramme", audioProgrammeID="APR_1001", audioProgrammeName=APP_NAME,
                              start=ZERO, end=duration)
    ET.SubElement(programme, "audioContentIDRef").text = "ACO_1001"
    content = ET.SubElement(adm, "audioContent", audioContentID="ACO_1001", audioContentName="Mix")
    ET.SubElement(content, "dialogue", mixedContentKind="0").text = "2"
    channels = [*BED.items(), *((track.name[:64], (track.spatial.x, track.spatial.y, track.spatial.z))
                               for track in objects)]
    chna = bytearray(pack("<HH", len(channels), len(channels)))
    for i, (name, xyz) in enumerate(channels, 1):
        bed = i <= len(BED)
        label, definition = ("0001", "DirectSpeakers") if bed else ("0003", "Objects")
        kind = {"typeLabel": label, "typeDefinition": definition}
        pcm = {"formatLabel": "0001", "formatDefinition": "PCM"}
        channel_code = f"{label}{0x1000 + i:04x}"
        channel_id = "AC_" + channel_code
        track_id = f"AT_{channel_code}_01"
        stream_id = "AS_" + channel_code
        uid = f"ATU_{i:08x}"
        if i == 1 or not bed:
            obj_id = f"AO_{0x1000 + i:04x}"
            pack_id = f"AP_{label}{0x1001 if bed else 0x1001 + i - len(BED):04x}"
            title = "7.1.2 Bed" if bed else name
            ET.SubElement(content, "audioObjectIDRef").text = obj_id
            obj = ET.SubElement(adm, "audioObject", audioObjectID=obj_id, audioObjectName=title,
                                start=ZERO, duration=duration)
            ET.SubElement(obj, "audioPackFormatIDRef").text = pack_id
            group = ET.SubElement(adm, "audioPackFormat", audioPackFormatID=pack_id, audioPackFormatName=title, **kind)
        ET.SubElement(obj, "audioTrackUIDRef").text = uid
        ET.SubElement(group, "audioChannelFormatIDRef").text = channel_id
        channel = ET.SubElement(adm, "audioChannelFormat", audioChannelFormatID=channel_id,
                                audioChannelFormatName=name, **kind)
        if bed and name == "LFE":
            # Make the low-frequency feed unambiguous to ITU/EBU readers as well as RC-label readers.
            ET.SubElement(channel, "frequency", typeDefinition="lowPass").text = "120"
        block = ET.SubElement(channel, "audioBlockFormat", audioBlockFormatID=f"AB_{channel_code}_00000001",
                              **({} if bed else {"rtime": ZERO, "duration": duration}))
        ET.SubElement(block, "cartesian").text = "1"
        if bed:
            ET.SubElement(block, "speakerLabel").text = "RC_" + name
            if name == "LFE":
                ET.SubElement(block, "speakerLabel").text = "LFE1"
        for axis, value in zip("XYZ", xyz):
            ET.SubElement(block, "position", coordinate=axis).text = f"{value:.6f}"
        if not bed:
            ET.SubElement(block, "jumpPosition", interpolationLength="0.005208").text = "1"
        stream = ET.SubElement(adm, "audioStreamFormat", audioStreamFormatID=stream_id, audioStreamFormatName=name, **pcm)
        ET.SubElement(stream, "audioChannelFormatIDRef").text = channel_id
        ET.SubElement(stream, "audioTrackFormatIDRef").text = track_id
        track_format = ET.SubElement(adm, "audioTrackFormat", audioTrackFormatID=track_id,
                                     audioTrackFormatName=name, **pcm)
        ET.SubElement(track_format, "audioStreamFormatIDRef").text = stream_id
        track = ET.SubElement(adm, "audioTrackUID", UID=uid, sampleRate=str(RATE), bitDepth="24")
        ET.SubElement(track, "audioTrackFormatIDRef").text = track_id
        ET.SubElement(track, "audioPackFormatIDRef").text = pack_id
        chna.extend(pack("<H12s14s11sx", i, uid.encode(), track_id.encode(), pack_id.encode()))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), bytes(chna)


def speaker_gains(position):
    """Constant-power interpolation. WAVEX order FL FR FC LFE BL BR SL SR TFL TFR TBL TBR."""
    x, y, z = position.x, position.y, position.z
    weights = np.zeros(12, dtype=np.float32)
    front = max(y, 0) * (1 - z)
    weights[0:3] = front * np.array([max(-x, 0), max(x, 0), 1 - abs(x)])
    lr = np.array([(1 - x) / 2, (1 + x) / 2])
    weights[4:6] = lr * max(-y, 0) * (1 - z)
    weights[6:8] = lr * (1 - abs(y)) * (1 - z)
    weights[8:10] = lr * (1 + y) / 2 * z
    weights[10:12] = lr * (1 - y) / 2 * z
    return np.sqrt(weights)


def chunk(tag, data):
    return tag + pack("<I", len(data)) + data + bytes(len(data) % 2)


def wave_header(objects, frames, adm):
    count = len(BED) + len(objects) if adm else 12
    size = 3 * frames * count
    fmt = pack("<HHIIHH", 1 if adm else 0xfffe, count, RATE, RATE * count * 3, count * 3, 24)
    if adm:
        xml, chna = metadata(objects, frames)
        chunks = (chunk(b"fmt ", fmt) + chunk(b"bext", APP_NAME.encode().ljust(602, b"\0"))
                  + chunk(b"axml", xml) + chunk(b"chna", chna))
    else:
        mask = sum(1 << i for i in (0, 1, 2, 3, 4, 5, 9, 10, 12, 14, 15, 17))
        fmt += pack("<HHI", 22, 24, mask) + bytes.fromhex("0100000000001000800000aa00389b71")
        chunks = chunk(b"fmt ", fmt)
    total = 12 + len(chunks) + size + size % 2
    if total >= 2 ** 32:
        raise ValueError("Spatial export exceeds RIFF's 4 GiB limit. Shorten the arrangement.")
    return b"RIFF" + pack("<I", total) + b"WAVE" + chunks + b"data" + pack("<I", size)


def spatial_blocks(model, mix, direct, objects, settings, adm):
    """`direct` holds (output channel, mono sound) of every track that keeps its own place."""
    speakers = np.zeros((10 + len(objects), 12), dtype=np.float32)
    speakers[np.arange(8), [0, 1, 2, 3, 6, 7, 4, 5]] = 1
    speakers[8, [8, 10]] = speakers[9, [9, 11]] = sqrt(0.5)
    for index, obj in enumerate(objects, 10):
        speakers[index] = speaker_gains(obj.spatial)
    master = 10 ** (model.master_db / 20)
    for start in range(0, len(mix), 16384):
        end = min(len(mix), start + 16384)
        block = np.zeros((end - start, len(speakers)), dtype=np.float32)
        block[:, :2] = mix[start:end]
        for channel, sound in direct:
            part = sound[start:end]
            block[:len(part), channel] += part * master
        if settings.fade_in:
            block *= np.minimum(1, np.arange(start, end) / (settings.fade_in * RATE))[:, None]
        if settings.fade_out:
            block *= np.minimum(1, (len(mix) - 1 - np.arange(start, end)) / (settings.fade_out * RATE))[:, None]
        yield block if adm else block @ speakers


def write_spatial(path, model, samples, settings, adm=True):
    path = Path(path)
    settings = settings.model_copy(update={"sample_rate": RATE, "channels": 2})
    separate = [i for i, track in enumerate(model.tracks) if track.spatial or track.bed_channel]
    if any(model.tracks[i].group for i in separate):
        raise ValueError("Route spatial channels directly to the output or return them to Stereo in the spatial mixer.")
    objects = [track for track in model.tracks if track.spatial]
    mix = render_mix(model, samples, settings, separate=separate)
    controls, _ = mix_controls(model, RATE)
    direct, channel = [], len(BED) - 1
    for row in separate:
        track = model.tracks[row]
        channel += track.spatial is not None
        if any(controls[row].gains):
            sound = render_mix(model, samples, settings, row).mean(axis=1)
            direct.append((channel if track.spatial else list(BED).index(track.bed_channel), sound))
    header = wave_header(objects, len(mix), adm)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        with temp.open("wb") as file:
            file.write(header)
            for block in spatial_blocks(model, mix, direct, objects, settings, adm):
                if not np.isfinite(block).all() or np.abs(block).max() > 1:
                    raise ValueError("Spatial output overload. Lower track or master levels and try again.")
                values = np.clip(np.rint(block * 8388608), -8388608, 8388607).astype("<i4")
                file.write(values.view(np.uint8).reshape(-1, 4)[:, :3].tobytes())
            if file.tell() % 2:
                file.write(b"\0")
        replace_file(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return path

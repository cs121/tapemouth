"""One paid submission per local request identity, with reusable source audio."""
import hashlib
from io import BytesIO
import json
from math import gcd
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

from audio.cancellation import check_cancelled
from services.credentials import api_key
from services.storage import atomic_write

URL = "https://api.elevenlabs.io/v1/sound-generation?output_format=mp3_44100_128"


def source_identity(sound):
    payload = {"text": sound.elevenlabs.prompt, "duration_seconds": sound.duration,
               "model_id": sound.elevenlabs.model_id, "loop": sound.elevenlabs.loop,
               "prompt_influence": sound.elevenlabs.prompt_influence}
    identity = json.dumps({"payload": payload, "take": sound.seed}, sort_keys=True).encode()
    return hashlib.sha256(identity).hexdigest(), payload


class ElevenLabsProvider:
    def __init__(self, directory):
        self.directory = directory

    def source(self, sound, settings, cancelled=None):
        # Seed selects a fresh local take; ElevenLabs offers no deterministic seed.
        key, payload = source_identity(sound)
        self.directory.mkdir(parents=True, exist_ok=True)
        state = self.directory / f"{key}.json"
        audio = self.directory / f"{key}.mp3"
        lock = self.directory / f"{key}.lock"
        check_cancelled(cancelled)
        try:
            handle = lock.open("x")
        except FileExistsError:
            raise RuntimeError("This ElevenLabs take is already running or was interrupted; inspect provider history before choosing a new seed.") from None
        try:
            with handle:
                if state.exists():
                    record = json.loads(state.read_bytes())
                    if record["status"] != "completed":
                        raise RuntimeError("ElevenLabs submission outcome is uncertain. No automatic retry; inspect provider history before choosing a new seed.")
                    data = audio.read_bytes()
                    if hashlib.sha256(data).hexdigest() != record["sha256"]:
                        raise ValueError("ElevenLabs cached source checksum mismatch.")
                else:
                    token = api_key()
                    check_cancelled(cancelled)
                    record = {"provider": "elevenlabs", "payload": payload, "take": sound.seed,
                              "status": "submission_unknown"}
                    atomic_write(state, json.dumps(record, indent=2).encode())
                    request = Request(URL, json.dumps(payload).encode(),
                                      {"xi-api-key": token, "Content-Type": "application/json"})
                    try:
                        with urlopen(request, timeout=120) as response:
                            data = response.read(16 * 1024 * 1024 + 1)
                            record["request_id"] = response.headers.get("request-id")
                            record["character_cost"] = response.headers.get("character-cost")
                    except HTTPError as exc:
                        raise RuntimeError(f"ElevenLabs HTTP {exc.code}; check key permissions, balance and plan. Request was not retried.") from None
                    except (URLError, TimeoutError, OSError):
                        raise RuntimeError("ElevenLabs connection failed; submission may have been billed. Request was not retried.") from None
                    if len(data) > 16 * 1024 * 1024:
                        raise ValueError("ElevenLabs response exceeds 16 MiB.")
                    # Decode before accepting the paid result as reusable.
                    self.decode(data)
                    atomic_write(audio, data)
                    record.update(status="completed", sha256=hashlib.sha256(data).hexdigest())
                    atomic_write(state, json.dumps(record, indent=2).encode())
        finally:
            lock.unlink(missing_ok=True)
        check_cancelled(cancelled)
        samples, rate = self.decode(data)
        if rate != settings.sample_rate:
            divisor = gcd(rate, settings.sample_rate)
            samples = resample_poly(samples, settings.sample_rate // divisor, rate // divisor, axis=0)
        if samples.shape[1] == 1:
            samples = np.repeat(samples, 2, axis=1)
        frames = round(settings.sample_rate * sound.duration)
        samples = samples[:frames]
        return np.pad(samples, ((0, max(0, frames - len(samples)) + round(settings.tail_seconds * settings.sample_rate)), (0, 0)))

    @staticmethod
    def decode(data):
        with sf.SoundFile(BytesIO(data)) as source:
            if source.channels not in (1, 2) or not 0 < source.frames <= source.samplerate * 31:
                raise ValueError("Invalid ElevenLabs audio dimensions.")
            samples = source.read(dtype="float32", always_2d=True)
            if not np.isfinite(samples).all():
                raise ValueError("Invalid ElevenLabs audio samples.")
            return samples, source.samplerate

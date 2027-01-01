from copy import deepcopy
from math import gcd

import numpy as np
from scipy.signal import fftconvolve, resample_poly, sosfilt

from audio import dynamics
from audio.cancellation import check_cancelled
from audio.effect_racks import rack_chain
from audio.filters import biquad, filter_blocks
from audio.modulation import cycle_rate
from audio.native_effects import native_effect, runs_native
from audio.pitch import pitch_shift
from audio.resonator import resonate
from audio.shimmer import shimmer_return
from models.processing import RACK_NAMES, SIDECHAIN_KINDS


def echo(data, delay, feedback, loop=False):
    result = np.zeros_like(data)
    taps = 12 if loop else min(12, (len(data) - 1) // delay)
    for tap in range(1, taps + 1):
        offset = tap * delay
        if loop:
            result += np.roll(data, offset, axis=0) * feedback ** (tap - 1)
        else:
            result[offset:] += data[:-offset] * feedback ** (tap - 1)
    return result


def modulated_delay(data, effect, rate, loop=False):
    length, channels = data.shape
    frames = np.arange(length)
    base, depth = (0.017, 0.009) if effect.kind == "chorus" else (0.003, 0.0028)
    wet = np.empty_like(data)
    frequency = cycle_rate(effect.rate, length, rate, loop)
    for channel in range(channels):
        phase = 2 * np.pi * frequency * frames / rate + channel * np.pi / 2
        indices = frames - rate * (base + depth * effect.amount * np.sin(phase))
        wet[:, channel] = np.interp(indices, frames, data[:, channel], left=0, period=length if loop else None)
    return wet if effect.kind == "chorus" else (wet + data) / 2


def phaser(data, effect, rate, loop=False, cancelled=None):
    frequency = cycle_rate(effect.rate, len(data), rate, loop)

    def coefficients(start):
        phase = 2 * np.pi * frequency * start / rate
        cutoff = effect.frequency * 2 ** (2 * effect.amount * np.sin(phase))
        return biquad("allpass", cutoff, rate, 0.7)

    result = filter_blocks(data, coefficients, rate, loop, cancelled)
    return (result + data) / 2


def convolve(data, response, loop):
    length = len(data)
    wet = fftconvolve(data, response, axes=0)
    if not loop:
        return wet[:length]
    # Fold the convolution tail into the next repeat, even for very short loops.
    for start in range(length, len(wet), length):
        chunk = wet[start:start + length]
        wet[:len(chunk)] += chunk
    return wet[:length]


def process(data, effect, rate, rng, samples=None, loop=False, cancelled=None, key=None):
    kind = effect.kind
    amount = effect.amount
    if runs_native(effect):
        return native_effect(data, effect, rate, loop, key, samples)
    if kind in RACK_NAMES:
        return apply_effects(data, rack_chain(effect), rate, rng, cancelled, samples, loop)
    if kind == "channel_eq":
        return dynamics.channel_eq(data, effect, rate)
    if kind == "compressor":
        return dynamics.compressor(data, effect, rate)
    if kind == "limiter":
        return dynamics.limiter(data, effect, rate)
    if kind == "noise_gate":
        return dynamics.noise_gate(data, effect, rate)
    if kind == "gain":
        return dynamics.gain_stage(data, effect)
    if kind == "tremolo":
        return dynamics.tremolo(data, effect, rate)
    if kind == "pitch_shift":
        return pitch_shift(data, effect.semitones, rate)
    if kind == "material_resonator":
        return resonate(data, rate, effect.frequency, effect.amount, effect.tone, effect.motion, loop)
    if kind == "shimmer":
        return shimmer_return(data, rate, 0.18 + 0.60 * amount, cancelled)
    if kind == "convolution":
        if samples is None:
            raise ValueError("Convolution requires a sample library.")
        response, source_rate = samples.load(effect.ir_sample_id)
        seconds = effect.time if effect.room_part == "early" else 8.0
        response = response[:max(1, round(seconds * source_rate))]
        if source_rate != rate:
            common = gcd(source_rate, rate)
            response = resample_poly(response, rate // common, source_rate // common, axis=0)
        if data.shape[1] == 1 and response.shape[1] == 2:
            response = response.mean(axis=1, keepdims=True)
        if effect.room_part == "early":
            fade = min(len(response), max(1, round(rate * 0.008)))
            response[-fade:] *= np.linspace(1, 0, fade)[:, None]
        response /= max(1, float(np.max(np.linalg.norm(response, axis=0))))
        return convolve(data, response, loop)
    if kind == "reverb":
        size = max(2, round(rate * effect.time * 4))
        if not loop:
            size = min(size, max(2, len(data)))
        impulse = rng.normal(size=(size, data.shape[1]))
        impulse *= np.exp(-np.linspace(0, 6, size))[:, None]
        impulse *= amount / max(1, np.sqrt(size / 12))
        return convolve(data, impulse, loop)
    if kind in ("delay", "filtered_delay"):
        result = echo(data, max(1, round(effect.time * rate)), amount * 0.8, loop)
        if kind == "filtered_delay":
            coefficients = biquad("lowpass", effect.frequency, rate, 0.707)
            return filter_blocks(result, lambda _: coefficients, rate, loop, cancelled)
        return result
    if kind in ("distortion", "saturation"):
        factor = effect.oversample
        padding = 32 if loop and factor > 1 else 0
        signal = np.pad(data, ((padding, padding), (0, 0)), mode="wrap") if padding else data
        if factor > 1:
            signal = resample_poly(signal, factor, 1, axis=0)
        if kind == "distortion":
            wet = np.clip(signal * (1 + 15 * amount), -1, 1)
        else:
            wet = np.tanh(signal * (1 + 6 * amount))
        if factor > 1:
            wet = resample_poly(wet, 1, factor, axis=0)
        return wet[padding:padding + len(data)]
    if kind == "bitcrusher":
        step = 1 + round(31 * amount)
        levels = 2 ** round(15 - 12 * amount)
        return np.round(data[np.arange(len(data)) // step * step] * levels) / levels
    if kind in ("chorus", "flanger"):
        return modulated_delay(data, effect, rate, loop)
    if kind == "phaser":
        return phaser(data, effect, rate, loop, cancelled)
    if kind in ("eq", "lowpass", "highpass"):
        coefficients = biquad(kind, effect.frequency, rate, 0.707, 24 * (amount - 0.5))
        if loop:
            return filter_blocks(data, lambda _: coefficients, rate, loop, cancelled)
        return sosfilt(coefficients, data, axis=0)
    if data.shape[1] == 2:
        mid = data.mean(axis=1, keepdims=True)
        return mid + (data - mid) * 2 * amount
    return data


def settle_seconds(effect):
    """Time after which the past of a signal no longer matters, or None for effects that need all of it."""
    if effect.kind in ("compressor", "noise_gate", "limiter"):
        return min(10, max(effect.attack_ms, effect.release_ms) / 1000 * 6 + 0.05)
    if effect.kind in ("channel_eq", "eq", "lowpass", "highpass"):
        return 0.6
    return 0.02 if effect.kind in ("gain", "saturation", "distortion", "stereo_width") else None


def sweep_parameters(data, effect, rate, rng, beats, curves, samples, loop, cancelled, key=None):
    """Move controls along their curves by crossfading between settings that are at least 0.1 s apart."""
    settle = settle_seconds(effect)
    count = len(data)
    marks = sorted({0, count} | {int(np.searchsorted(beats, point.beat)) for points in curves.values() for point in points})

    def values(frame):
        beat = beats[min(frame, count - 1)]
        return {name: float(np.interp(beat, [point.beat for point in points], [point.value for point in points]))
                for name, points in curves.items()}

    spans = [(first, last, values(first) != values(last)) for first, last in zip(marks, marks[1:])]
    moving = sum(last - first for first, last, moves in spans if moves)
    step = max(rate / 10, moving / (24 if settle is None else 1500))
    frames = [0]
    for first, last, moves in spans:
        parts = max(1, round((last - first) / step)) if moves else 1
        frames += [first + (last - first) * part // parts for part in range(1, parts + 1)]
    frames = sorted(set(frames))
    seeded, output = deepcopy(rng), np.zeros_like(data, dtype=np.result_type(data, np.float32))
    margin = round(rate * 0.05)
    for index, frame in enumerate(frames):
        check_cancelled(cancelled)
        left, right = frames[max(0, index - 1)], frames[min(len(frames) - 1, index + 1)]
        start = 0 if settle is None else max(0, (left - round(settle * rate)) // 4096 * 4096)
        stop = count if settle is None else min(count, right + margin)
        moved = effect.with_parameters(values(frame))
        if key is not None and not runs_native(effect):
            wet = getattr(dynamics, effect.kind)(data[start:stop], moved, rate, key[start:stop])
        else:
            wet = process(data[start:stop], moved, rate, deepcopy(seeded), samples, loop, cancelled,
                          None if key is None else key[start:stop])
        if frame > left:
            output[left:frame] += wet[left - start:frame - start] * (np.arange(frame - left) / (frame - left))[:, None]
        if right > frame:
            fade = 1 - np.arange(right - frame) / (right - frame)
            output[frame:right] += wet[frame - start:right - start] * fade[:, None]
    return output


def rack_automation(data, effect, rate, rng, beats, samples, loop, cancelled):
    curves = {key: points for key, points in effect.macro_automation.items() if points}
    times = sorted({beats[0], beats[-1]} |
                   {point.beat for points in curves.values() for point in points if beats[0] < point.beat < beats[-1]})
    seeded = deepcopy(rng)

    def render(beat, state):
        check_cancelled(cancelled)
        values = {key: float(np.interp(beat, [point.beat for point in points], [point.mix for point in points]))
                  for key, points in curves.items()}
        return process(data, effect.model_copy(update=values), rate, state, samples, loop, cancelled)

    previous = render(times[0], rng)
    output = np.empty_like(previous)
    first = 0
    for a, b in zip(times, times[1:]):
        latest = render(b, deepcopy(seeded))
        last = np.searchsorted(beats, b, side="right")
        phase = ((beats[first:last] - a) / (b - a))[:, None]
        output[first:last] = previous[first:last] * (1 - phase) + latest[first:last] * phase
        previous, first = latest, last
    output[first:] = previous[first:]
    return output


def automation_beats(beat_range, frames, rate):
    first, clock = beat_range
    seconds = (first + np.arange(frames)) / rate
    if not hasattr(clock, "times"):
        return seconds / clock
    end = max(clock.times[-1] + 1, seconds[-1])
    return np.interp(seconds, (*clock.times, end), (*clock.beats, clock.beat(end)))


def apply_effects(data, effects, rate, rng, cancelled=None, samples=None, loop=False, beat_range=None,
                  side_chain=None):
    """`side_chain(uid, first frame, length)` returns the audio of another track in project time, or None."""
    if not effects or not len(data):
        return data
    mono = data.ndim == 1
    output = data[:, None] if mono else data
    for effect in effects:
        check_cancelled(cancelled)
        if effect.plugin is not None:
            raise ValueError(f"{effect.plugin.name} works on tracks and buses, not inside a region or sound.")
        if effect.kind == "hardware":
            raise ValueError("A Hardware Insert works on tracks and buses, not inside a region or sound.")
        mix = effect.mix
        automated = beat_range is not None and (effect.automation or any(effect.macro_automation.values()))
        if automated:
            beats = automation_beats(beat_range, len(output), rate)
            if points := effect.automation:
                mix = np.interp(beats, [point.beat for point in points], [point.mix for point in points])[:, None]
        curves = {} if beat_range is None else {name: points for name, points in effect.parameter_automation.items()
                                                if points}
        if curves:
            beats = automation_beats(beat_range, len(output), rate)
            if points := curves.pop("mix", None):
                mix = np.interp(beats, [point.beat for point in points], [point.value for point in points])[:, None]
        key = None
        if effect.enabled and effect.sidechain and side_chain is not None and effect.kind in SIDECHAIN_KINDS:
            key = side_chain(effect.sidechain, beat_range[0], len(output))
        if effect.enabled and np.any(mix):
            if curves:
                wet = sweep_parameters(output, effect, rate, rng, beats, curves, samples, loop, cancelled, key)
            elif automated and any(effect.macro_automation.values()):
                wet = rack_automation(output, effect, rate, rng, beats, samples, loop, cancelled)
            elif key is not None and not runs_native(effect):
                wet = getattr(dynamics, effect.kind)(output, effect, rate, key)
            else:
                wet = process(output, effect, rate, rng, samples, loop, cancelled, key)
            output = (1 - mix) * output + mix * wet
    return output[:, 0] if mono else output


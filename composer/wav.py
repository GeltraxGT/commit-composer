"""WAV renderer (stdlib ``wave`` only, deterministic).

16-bit PCM, mono, 22050 Hz. Each note is a sine plus two harmonics with
an exponential decay envelope, mixed at its beat time under the
composition tempo. The mix is normalised so the peak sits at 0.89 of
full scale — no clipping, consistent loudness.

Note waveforms are cached per (pitch, duration): durations come from a
small set of beat values, so a 200-commit composition renders in a few
seconds instead of re-synthesing every note sample by sample.
"""

from __future__ import annotations

import math
import os
import sys
import wave
from array import array

SAMPLE_RATE = 22050
_PEAK = 0.89
_ATTACK_SAMPLES = max(1, int(0.005 * SAMPLE_RATE))  # 5 ms fade-in


def _frequency(midi_note):
    return 440.0 * (2.0 ** ((float(midi_note) - 69.0) / 12.0))


def _note_template(pitch, duration, cache):
    """Unit-amplitude waveform for one note, cached by (pitch, duration)."""
    key = (pitch, duration)
    template = cache.get(key)
    if template is not None:
        return template
    step = 2.0 * math.pi * _frequency(pitch) / SAMPLE_RATE
    template = []
    phase = 0.0
    for offset in range(duration):
        envelope = math.exp(-3.0 * offset / duration)
        if offset < _ATTACK_SAMPLES:
            envelope *= offset / _ATTACK_SAMPLES
        tone = (
            math.sin(phase)
            + 0.5 * math.sin(2.0 * phase)
            + 0.25 * math.sin(3.0 * phase)
        ) / 1.75
        template.append(envelope * tone)
        phase += step
    cache[key] = template
    return template


def _render_samples(composition):
    tempo_bpm = float(composition.get("tempo_bpm") or 96)
    if tempo_bpm <= 0:
        raise ValueError("tempo_bpm must be positive")
    seconds_per_beat = 60.0 / tempo_bpm
    total_beats = float(composition.get("total_beats") or 0.0)
    total_samples = int(round(total_beats * seconds_per_beat * SAMPLE_RATE))
    samples = [0.0] * total_samples
    if total_samples == 0:
        return samples

    cache = {}
    for event in composition.get("events") or []:
        start = int(round(float(event["t_beats"]) * seconds_per_beat * SAMPLE_RATE))
        duration = int(
            round(float(event["dur_beats"]) * seconds_per_beat * SAMPLE_RATE)
        )
        if duration <= 0 or start >= total_samples:
            continue
        amplitude = max(0.0, min(1.0, int(event["velocity"]) / 127.0))
        end = min(total_samples, start + duration)
        span = end - start
        for pitch in event["midi"]:
            template = _note_template(int(pitch), duration, cache)
            samples[start:end] = [
                current + amplitude * value
                for current, value in zip(samples[start:end], template[:span])
            ]
    return samples


def write_wav(composition, path):
    """Write the composition to *path* as a 16-bit PCM mono WAV."""
    samples = _render_samples(composition)
    peak = max((abs(sample) for sample in samples), default=0.0)
    scale = (_PEAK * 32767.0 / peak) if peak > 0 else 0.0
    frames = array("h", [int(round(sample * scale)) for sample in samples])
    if sys.byteorder == "big":  # WAV is little-endian
        frames.byteswap()
    parent = os.path.dirname(os.path.abspath(str(path)))
    os.makedirs(parent, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(frames.tobytes())

"""Standard MIDI File writer (stdlib only, deterministic).

Format 0 (single track), 480 ticks per quarter note. The track carries
a tempo meta event derived from ``tempo_bpm`` and a note on/off pair for
every note of every composition event, at the event's velocity.
"""

from __future__ import annotations

import os
import struct

TICKS_PER_BEAT = 480


def _vlq(value):
    """Encode a non-negative int as a MIDI variable-length quantity."""
    if value < 0:
        raise ValueError("negative delta time")
    encoded = [value & 0x7F]
    value >>= 7
    while value:
        encoded.append(0x80 | (value & 0x7F))
        value >>= 7
    return bytes(reversed(encoded))


def _ticks(beats):
    return int(round(float(beats) * TICKS_PER_BEAT))


def midi_bytes(composition):
    """Return the composition as Standard MIDI File bytes."""
    tempo_bpm = float(composition.get("tempo_bpm") or 96)
    if tempo_bpm <= 0:
        raise ValueError("tempo_bpm must be positive")
    microseconds_per_beat = int(round(60_000_000 / tempo_bpm))

    # (tick, order, pitch, payload) — note-offs sort before note-ons at
    # the same tick so a repeated pitch never sticks.
    scheduled = []
    for event in composition.get("events") or []:
        start = _ticks(event["t_beats"])
        end = start + max(1, _ticks(event["dur_beats"]))
        velocity = max(1, min(127, int(event["velocity"])))
        for pitch in event["midi"]:
            pitch = max(0, min(127, int(pitch)))
            scheduled.append((start, 1, pitch, bytes([0x90, pitch, velocity])))
            scheduled.append((end, 0, pitch, bytes([0x80, pitch, 0])))
    scheduled.sort(key=lambda item: (item[0], item[1], item[2]))

    track = bytearray()
    # Tempo meta event at tick 0, then 4/4 time signature.
    track += _vlq(0) + b"\xff\x51\x03" + microseconds_per_beat.to_bytes(3, "big")
    track += _vlq(0) + b"\xff\x58\x04\x04\x02\x18\x08"
    previous_tick = 0
    for tick, _order, _pitch, payload in scheduled:
        track += _vlq(tick - previous_tick) + payload
        previous_tick = tick
    track += _vlq(0) + b"\xff\x2f\x00"  # end of track

    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, TICKS_PER_BEAT)
    return header + b"MTrk" + struct.pack(">I", len(track)) + bytes(track)


def write_midi(composition, path):
    """Write the composition to *path* as a Standard MIDI File."""
    parent = os.path.dirname(os.path.abspath(str(path)))
    os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(midi_bytes(composition))

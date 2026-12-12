import os
import struct
import tempfile
import unittest
import wave

from composer.mapping import compose
from composer.midi import TICKS_PER_BEAT, midi_bytes, write_midi
from composer.wav import SAMPLE_RATE, write_wav
try:
    from test_mapping import fixture_commits
except ImportError:  # when run as a package from the repo root
    from tests.test_mapping import fixture_commits


def parse_midi(data):
    """Minimal SMF parser: returns (format, tracks, division, events)."""
    assert data[:4] == b"MThd"
    header_len, fmt, tracks, division = struct.unpack(">IHHH", data[4:14])
    assert header_len == 6
    offset = 14
    events = []
    for _ in range(tracks):
        assert data[offset : offset + 4] == b"MTrk"
        track_len = struct.unpack(">I", data[offset + 4 : offset + 8])[0]
        track = data[offset + 8 : offset + 8 + track_len]
        assert len(track) == track_len
        pos = 0
        tick = 0
        while pos < len(track):
            delta = 0
            while True:
                byte = track[pos]
                pos += 1
                delta = (delta << 7) | (byte & 0x7F)
                if not byte & 0x80:
                    break
            tick += delta
            status = track[pos]
            pos += 1
            if status == 0xFF:
                meta_type = track[pos]
                pos += 1
                length = track[pos]
                pos += 1
                payload = track[pos : pos + length]
                pos += length
                events.append((tick, "meta", meta_type, payload))
            else:
                pitch, velocity = track[pos], track[pos + 1]
                pos += 2
                events.append((tick, status & 0xF0, pitch, velocity))
        offset += 8 + track_len
    assert offset == len(data)
    return fmt, tracks, division, events


class TestMidi(unittest.TestCase):
    def setUp(self):
        self.composition = compose(fixture_commits(), "GeltraxGT/ci-healer")
        self.data = midi_bytes(self.composition)

    def test_header(self):
        fmt, tracks, division, _events = parse_midi(self.data)
        self.assertIn(fmt, (0, 1))
        self.assertEqual(tracks, 1)
        self.assertEqual(division, TICKS_PER_BEAT)

    def test_tempo_meta(self):
        _fmt, _tracks, _division, events = parse_midi(self.data)
        tempos = [e for e in events if e[1] == "meta" and e[2] == 0x51]
        self.assertEqual(len(tempos), 1)
        # 96 BPM -> 625000 microseconds per beat.
        self.assertEqual(int.from_bytes(tempos[0][3], "big"), 625000)

    def test_note_on_off_balance(self):
        _fmt, _tracks, _division, events = parse_midi(self.data)
        note_ons = [e for e in events if e[1] == 0x90 and e[3] > 0]
        note_offs = [e for e in events if e[1] == 0x80]
        expected_notes = sum(len(e["midi"]) for e in self.composition["events"])
        self.assertEqual(len(note_ons), expected_notes)
        self.assertEqual(len(note_offs), expected_notes)
        self.assertEqual(
            sorted(e[2] for e in note_ons), sorted(e[2] for e in note_offs)
        )

    def test_note_times_and_velocities(self):
        _fmt, _tracks, _division, events = parse_midi(self.data)
        note_ons = [e for e in events if e[1] == 0x90]
        first = self.composition["events"][0]
        self.assertEqual(note_ons[0][0], 0)
        self.assertEqual(note_ons[0][2], first["midi"][0])
        self.assertEqual(note_ons[0][3], first["velocity"])
        # Second event starts at beat 1.0.
        self.assertEqual(note_ons[1][0], TICKS_PER_BEAT)

    def test_write_midi(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "nested", "out.mid")
            write_midi(self.composition, path)
            with open(path, "rb") as handle:
                self.assertEqual(handle.read(), self.data)


class TestWav(unittest.TestCase):
    def setUp(self):
        self.composition = compose(fixture_commits(), "GeltraxGT/ci-healer")

    def test_wav_format_and_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.wav")
            write_wav(self.composition, path)
            with wave.open(path, "rb") as wav:
                self.assertEqual(wav.getnchannels(), 1)
                self.assertEqual(wav.getsampwidth(), 2)  # 16-bit
                self.assertEqual(wav.getframerate(), 22050)
                frames = wav.getnframes()
                raw = wav.readframes(frames)
            self.assertGreater(frames, 0)
            expected = round(
                self.composition["total_beats"] * 60.0 / 96 * SAMPLE_RATE
            )
            self.assertEqual(frames, expected)
            samples = struct.unpack("<%dh" % frames, raw)
            peak = max(abs(s) for s in samples)
            self.assertGreater(peak, 0)  # not silent
            self.assertLessEqual(peak, 32767)  # no clipping

    def test_wav_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = os.path.join(tmp, "a.wav")
            second = os.path.join(tmp, "b.wav")
            write_wav(self.composition, first)
            write_wav(self.composition, second)
            with open(first, "rb") as handle:
                first_bytes = handle.read()
            with open(second, "rb") as handle:
                self.assertEqual(first_bytes, handle.read())

    def test_empty_composition_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "empty.wav")
            write_wav(compose([], "GeltraxGT/empty"), path)
            with wave.open(path, "rb") as wav:
                self.assertEqual(wav.getnframes(), 0)


if __name__ == "__main__":
    unittest.main()

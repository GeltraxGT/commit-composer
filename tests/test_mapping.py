import json
import math
import unittest

from composer.mapping import (
    LANGUAGE_TABLE,
    PENTATONIC,
    compose,
    dominant_language,
    rest_beats,
    root_midi,
    velocity_for,
)
from composer.midi import midi_bytes
from composer.poster import poster_svg


def fixture_commits():
    return [
        {
            "sha": "aaaaaaa1111111",
            "message": "Initial commit\n\nLonger body here.",
            "date": "2026-01-01T00:00:00Z",
            "parents": 0,
            "additions": 100,
            "deletions": 0,
            "files": ["main.py"],
        },
        {
            "sha": "bbbbbbb2222222",
            "message": "Add frontend",
            "date": "2026-01-01T01:00:00Z",  # +1h -> rest 1.0
            "parents": 1,
            "additions": 10,
            "deletions": 5,
            "files": ["app.js", "util.js", "style.css"],
        },
        {
            "sha": "ccccccc3333333",
            "message": "Merge branch feature",
            "date": "2026-01-02T01:00:00Z",  # +24h -> rest 2.75
            "parents": 2,
            "additions": 0,
            "deletions": 0,
            "files": ["main.py"],
        },
        {
            "sha": "ddddddd4444444",
            "message": "Big refactor",
            "date": "2026-01-02T01:00:00Z",  # +0h -> rest 0.5
            "parents": 1,
            "additions": 9999,
            "deletions": 0,
            "files": ["a.py", "b.py", "c.py", "d.py", "e.py"],
        },
    ]


class TestFormulas(unittest.TestCase):
    def test_rest_beats(self):
        self.assertEqual(rest_beats(0), 0.5)
        self.assertEqual(rest_beats(1), 1.0)  # 0.5 + log2(2)/2
        self.assertEqual(rest_beats(3), 1.5)  # 0.5 + log2(4)/2
        self.assertEqual(rest_beats(24), 2.75)  # 2.8219 -> nearest 0.25
        self.assertEqual(rest_beats(100000), 4.0)  # clamped
        self.assertEqual(rest_beats(-5), 0.5)  # out-of-order dates floor

    def test_velocity(self):
        self.assertEqual(velocity_for(0, 0), 40)
        self.assertEqual(velocity_for(99, 0), 76)  # 40 + 18*log10(100)
        self.assertEqual(velocity_for(10, 5), 62)  # 40 + 18*log10(16)
        self.assertEqual(velocity_for(10**6, 0), 120)  # clamped

    def test_pitch_table_is_pentatonic(self):
        for language, (base, degree) in LANGUAGE_TABLE.items():
            self.assertEqual(base % 12, 0, language)  # register base is a C
            self.assertIn(degree, range(len(PENTATONIC)), language)
            self.assertEqual(root_midi(language), base + PENTATONIC[degree])

    def test_pitch_spot_checks(self):
        self.assertEqual(root_midi("Python"), 60)
        self.assertEqual(root_midi("JavaScript"), 62)
        self.assertEqual(root_midi("TypeScript"), 64)
        self.assertEqual(root_midi("Go"), 67)
        self.assertEqual(root_midi("Dart"), 69)
        self.assertEqual(root_midi("HTML"), 72)
        self.assertEqual(root_midi("Rust"), 55)
        self.assertEqual(root_midi("Unknown"), 60)  # neutral middle
        self.assertEqual(root_midi("NoSuchLanguage"), 60)


class TestDominantLanguage(unittest.TestCase):
    def test_by_file_count(self):
        self.assertEqual(
            dominant_language(["a.js", "b.js", "c.css"]), "JavaScript"
        )
        self.assertEqual(dominant_language(["x.tsx"]), "TypeScript")
        self.assertEqual(dominant_language(["lib/main.dart"]), "Dart")
        self.assertEqual(dominant_language(["Program.cs"]), "C#")
        self.assertEqual(dominant_language(["icon.svg"]), "SVG")
        self.assertEqual(dominant_language(["README.md"]), "Markdown")
        self.assertEqual(dominant_language(["Dockerfile"]), "Shell")

    def test_unknown_and_ties(self):
        self.assertEqual(dominant_language([]), "Unknown")
        self.assertEqual(dominant_language(["photo.png"]), "Unknown")
        # Unknown extensions ignored when a known language is present.
        self.assertEqual(dominant_language(["photo.png", "a.py"]), "Python")
        # Ties break alphabetically, regardless of order.
        self.assertEqual(dominant_language(["a.py", "b.js"]), "JavaScript")
        self.assertEqual(dominant_language(["b.js", "a.py"]), "JavaScript")


class TestCompose(unittest.TestCase):
    def setUp(self):
        self.composition = compose(fixture_commits(), "GeltraxGT/ci-healer")

    def test_schema_and_metadata(self):
        comp = self.composition
        self.assertEqual(comp["schema"], 1)
        self.assertEqual(comp["repo"], "GeltraxGT/ci-healer")
        self.assertEqual(comp["title"], "ci-healer")
        self.assertEqual(comp["tempo_bpm"], 96)
        generated = comp["generated_from"]
        self.assertEqual(generated["commits"], 4)
        self.assertEqual(generated["limit"], 200)
        self.assertFalse(generated["truncated"])
        self.assertEqual(generated["first_commit"], "2026-01-01T00:00:00Z")
        self.assertEqual(generated["last_commit"], "2026-01-02T01:00:00Z")
        self.assertEqual(generated["merges"], 1)
        self.assertEqual(generated["languages"], {"Python": 3, "JavaScript": 1})
        json.dumps(comp)  # JSON-serialisable

    def test_rhythm_and_durations(self):
        events = self.composition["events"]
        self.assertEqual([e["t_beats"] for e in events], [0.0, 1.0, 3.75, 4.25])
        # dur = clamp(rest to next, 0.5, 2.0); merge doubled; last 2.0.
        self.assertEqual([e["dur_beats"] for e in events], [1.0, 2.0, 1.0, 2.0])
        self.assertEqual(self.composition["total_beats"], 6.25)

    def test_harmony(self):
        events = self.composition["events"]
        self.assertEqual(events[0]["midi"], [60])  # Python root
        self.assertEqual(events[0]["kind"], "commit")
        self.assertEqual(events[1]["midi"], [62])  # JavaScript root
        # Merge: root + fifth + octave.
        self.assertEqual(events[2]["midi"], [60, 67, 72])
        self.assertEqual(events[2]["kind"], "merge")
        # Regular commit touching 5+ files adds the fifth.
        self.assertEqual(events[3]["midi"], [60, 67])
        self.assertEqual(events[3]["kind"], "commit")

    def test_event_commit_fields(self):
        first = self.composition["events"][0]
        self.assertEqual(first["commit"]["sha"], "aaaaaaa")  # short 7
        self.assertEqual(first["commit"]["message"], "Initial commit")
        self.assertEqual(first["commit"]["date"], "2026-01-01T00:00:00Z")
        self.assertEqual(first["language"], "Python")
        self.assertEqual(first["velocity"], velocity_for(100, 0))

    def test_truncation(self):
        comp = compose(fixture_commits(), "GeltraxGT/ci-healer", limit=3)
        generated = comp["generated_from"]
        self.assertTrue(generated["truncated"])
        self.assertEqual(generated["commits"], 3)
        self.assertEqual(generated["limit"], 3)
        # Most recent commits kept.
        self.assertEqual(generated["first_commit"], "2026-01-01T01:00:00Z")
        self.assertEqual(comp["events"][0]["t_beats"], 0.0)

    def test_exact_limit_not_truncated(self):
        comp = compose(fixture_commits(), "GeltraxGT/ci-healer", limit=4)
        self.assertFalse(comp["generated_from"]["truncated"])

    def test_empty(self):
        comp = compose([], "GeltraxGT/empty")
        self.assertEqual(comp["events"], [])
        self.assertEqual(comp["total_beats"], 0.0)
        self.assertEqual(comp["generated_from"]["commits"], 0)
        self.assertIsNone(comp["generated_from"]["first_commit"])
        self.assertIsNone(comp["generated_from"]["last_commit"])

    def test_velocity_formula_matches_contract(self):
        for total in (0, 1, 7, 50, 500, 5000):
            expected = max(40, min(120, round(40 + 18 * math.log10(1 + total))))
            self.assertEqual(velocity_for(total, 0), expected)


class TestDeterminism(unittest.TestCase):
    def test_identical_outputs(self):
        first = compose(fixture_commits(), "GeltraxGT/ci-healer")
        second = compose(fixture_commits(), "GeltraxGT/ci-healer")
        self.assertEqual(
            json.dumps(first, sort_keys=True).encode(),
            json.dumps(second, sort_keys=True).encode(),
        )
        self.assertEqual(midi_bytes(first), midi_bytes(second))
        self.assertEqual(poster_svg(first), poster_svg(second))


if __name__ == "__main__":
    unittest.main()

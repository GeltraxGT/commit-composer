import unittest
import xml.etree.ElementTree as ET

from composer.mapping import compose
from composer.poster import LANGUAGE_COLORS, poster_svg

try:
    from test_mapping import fixture_commits
except ImportError:  # when run as a package from the repo root
    from tests.test_mapping import fixture_commits


class TestPoster(unittest.TestCase):
    def setUp(self):
        self.composition = compose(fixture_commits(), "GeltraxGT/ci-healer")
        self.svg = poster_svg(self.composition)

    def test_standalone_svg_with_title_and_stats(self):
        self.assertIn('viewBox="0 0 1200 630"', self.svg)
        self.assertIn("GeltraxGT/ci-healer", self.svg)
        self.assertIn("4 commits", self.svg)
        self.assertIn("1 merges", self.svg)
        self.assertIn("2026-01-01", self.svg)
        self.assertIn("2026-01-02", self.svg)
        ET.fromstring(self.svg)  # well-formed XML

    def test_one_circle_per_note(self):
        notes = sum(len(e["midi"]) for e in self.composition["events"])
        self.assertEqual(self.svg.count("<circle"), notes)

    def test_merge_notes_ringed(self):
        merge_notes = sum(
            len(e["midi"])
            for e in self.composition["events"]
            if e["kind"] == "merge"
        )
        self.assertEqual(self.svg.count('stroke="#ffffff"'), merge_notes)

    def test_legend_and_colours(self):
        self.assertIn("Python (3)", self.svg)
        self.assertIn("JavaScript (1)", self.svg)
        self.assertIn(LANGUAGE_COLORS["Python"], self.svg)
        self.assertIn(LANGUAGE_COLORS["JavaScript"], self.svg)

    def test_xml_escaping(self):
        comp = compose(fixture_commits(), "GeltraxGT/a<b>&c")
        svg = poster_svg(comp)
        self.assertIn("GeltraxGT/a&lt;b&gt;&amp;c", svg)
        self.assertNotIn("a<b>", svg)
        ET.fromstring(svg)

    def test_deterministic(self):
        self.assertEqual(self.svg, poster_svg(self.composition))

    def test_empty_composition(self):
        svg = poster_svg(compose([], "GeltraxGT/empty"))
        self.assertIn("No commits", svg)
        self.assertEqual(svg.count("<circle"), 0)
        ET.fromstring(svg)


if __name__ == "__main__":
    unittest.main()

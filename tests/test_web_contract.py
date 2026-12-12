"""Contract tests for Slice B (web gallery + player). No network.

These assert the binding CONTRACT.md requirements for web/: vanilla files,
no external resources, gallery index path, loading/empty/error states,
honest header label, WebAudio playback, downloads, and accessibility hooks.
"""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as handle:
        return handle.read()


class WebFilesTest(unittest.TestCase):
    def test_web_files_exist_and_nonempty(self):
        for name in ("index.html", "composer.css", "composer.js"):
            path = os.path.join(WEB, name)
            self.assertTrue(os.path.isfile(path), name)
            self.assertGreater(os.path.getsize(path), 0, name)

    def test_no_external_resources(self):
        for name in ("index.html", "composer.css", "composer.js"):
            text = read(name)
            self.assertNotRegex(text, r"https?://", name)
            self.assertNotRegex(text, r'(?:src|href)\s*=\s*["\']//', name)
            self.assertNotIn("@import", text, name)
            self.assertNotRegex(text, r"url\(\s*['\"]?https?:", name)

    def test_local_assets_referenced(self):
        html = read("index.html")
        self.assertIn('href="composer.css"', html)
        self.assertIn('src="composer.js"', html)


class GalleryContractTest(unittest.TestCase):
    def test_honest_header_label_exact(self):
        self.assertIn(
            "Data sonification — every note is a real commit.",
            read("index.html"),
        )

    def test_index_json_path_referenced(self):
        self.assertIn("../compositions/index.json", read("composer.js"))

    def test_loading_empty_error_states_present(self):
        html = read("index.html")
        js = read("composer.js")
        for element_id in ("loading-state", "empty-state", "error-state",
                           "retry-button", "composition-list"):
            self.assertIn('id="%s"' % element_id, html)
        # Skeleton is in the initial markup (never a blank page) and the
        # empty/error panels start hidden until JS decides.
        self.assertIn("skeleton", html)
        self.assertRegex(html, r'id="empty-state"[^>]*\bhidden\b')
        self.assertRegex(html, r'id="error-state"[^>]*\bhidden\b')
        self.assertIn("No compositions yet", html)
        self.assertIn("Retry", html)
        # JS drives all three states, including a retry handler.
        for token in ("loadingState", "emptyState", "errorState",
                      "retryButton", "loadGallery"):
            self.assertIn(token, js)

    def test_cards_labelled_with_real_data(self):
        js = read("composer.js")
        for field in ("entry.repo", "entry.commits", "entry.merges",
                      "entry.total_beats", "entry.tempo_bpm",
                      "gen.languages", "gen.first_commit", "gen.last_commit"):
            self.assertIn(field, js)


class PlayerContractTest(unittest.TestCase):
    def test_webaudio_oscillator_playback(self):
        js = read("composer.js")
        for token in ("AudioContext", "createOscillator", "createGain",
                      "exponentialRampToValueAtTime", "midiFrequency"):
            self.assertIn(token, js)

    def test_play_pause_stop_and_progress(self):
        html = read("index.html")
        js = read("composer.js")
        for element_id in ("play-button", "pause-button", "stop-button",
                           "seek", "playhead", "poster", "time-readout"):
            self.assertIn('id="%s"' % element_id, html)
        for token in ("pausePlayback", "stopPlayback", "updateProgress",
                      "requestAnimationFrame"):
            self.assertIn(token, js)

    def test_event_readout_shows_real_commit(self):
        js = read("composer.js")
        for field in ("commit.sha", "commit.message", "commit.date",
                      "event.language", "event.kind"):
            self.assertIn(field, js)

    def test_download_links(self):
        html = read("index.html")
        js = read("composer.js")
        for element_id in ("download-midi", "download-wav",
                           "download-poster", "download-json"):
            self.assertIn('id="%s"' % element_id, html)
        for field in ("entry.midi", "entry.wav", "entry.poster", "entry.json"):
            self.assertIn(field, js)
        self.assertIn("download", html)


class AccessibilityContractTest(unittest.TestCase):
    def test_aria_live_and_labels(self):
        html = read("index.html")
        self.assertGreaterEqual(html.count('aria-live="polite"'), 2)
        self.assertIn('role="status"', html)
        self.assertIn("aria-label", html)
        # Native buttons/inputs keep space/enter keyboard operation.
        self.assertIn('<button type="button" id="play-button"', html)
        self.assertIn('<input type="range" id="seek"', html)

    def test_focus_visible_and_reduced_motion(self):
        css = read("composer.css")
        self.assertIn(":focus-visible", css)
        self.assertIn("prefers-reduced-motion: reduce", css)
        # Decorative animation is gated behind no-preference.
        self.assertIn("prefers-reduced-motion: no-preference", css)

    def test_status_not_colour_only(self):
        # Status/readout/selected state are text, not just colour.
        html = read("index.html")
        js = read("composer.js")
        self.assertIn("Status:", js)
        self.assertIn("Selected in player below", js)
        self.assertIn("Now sounding", html)
        self.assertNotRegex(html, r"<img[^>]*\balt=\"\"")


if __name__ == "__main__":
    unittest.main()

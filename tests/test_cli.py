"""CLI tests (Slice C). Slice A modules are faked/mocked: no network,
and the tests pass whether or not the real Slice A code is present."""

import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import composer
from composer import cli

SLICE_A = ("ingest", "mapping", "midi", "wav", "poster")


def _fake_commits(n=3, merges=1):
    commits = []
    for i in range(n):
        commits.append(
            {
                "sha": f"abc{i:04d}",
                "message": f"commit {i}",
                "date": f"2026-12-12T00:0{i}:00Z",
                "parents": 2 if i < merges else 1,
                "additions": 10,
                "deletions": 2,
                "files": ["main.py"],
            }
        )
    return commits


def _fake_composition(commits, repo_label, limit=200, tempo_bpm=96):
    return {
        "schema": 1,
        "repo": repo_label,
        "title": repo_label.split("/")[-1],
        "generated_from": {
            "commits": len(commits),
            "limit": limit,
            "truncated": False,
            "first_commit": commits[0]["date"] if commits else None,
            "last_commit": commits[-1]["date"] if commits else None,
            "merges": sum(1 for c in commits if c.get("parents", 1) >= 2),
            "languages": {"Python": len(commits)},
        },
        "tempo_bpm": tempo_bpm,
        "total_beats": 4.5,
        "events": [],
    }


def _make_fake_modules():
    modules = {name: types.ModuleType(f"composer.{name}") for name in SLICE_A}
    modules["ingest"].fetch_commits = mock.Mock(
        side_effect=lambda owner, repo, limit=200: _fake_commits()
    )
    modules["mapping"].compose = mock.Mock(side_effect=_fake_composition)
    modules["midi"].write_midi = mock.Mock(
        side_effect=lambda comp, path: Path(path).write_bytes(b"MThd-fake")
    )
    modules["wav"].write_wav = mock.Mock(
        side_effect=lambda comp, path: Path(path).write_bytes(b"RIFF-fake")
    )
    modules["poster"].poster_svg = mock.Mock(
        return_value='<svg xmlns="http://www.w3.org/2000/svg"></svg>\n'
    )
    return modules


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = str(Path(self.tmp.name) / "compositions")

        # Install fake Slice A modules for the duration of each test and
        # restore whatever was there before, so other test modules that
        # use the real Slice A are unaffected.
        self.fakes = _make_fake_modules()
        self._saved = {}
        for name, module in self.fakes.items():
            key = f"composer.{name}"
            self._saved[key] = sys.modules.get(key)
            sys.modules[key] = module
            setattr(composer, name, module)
        self.addCleanup(self._restore_modules)

    def _restore_modules(self):
        for name in SLICE_A:
            key = f"composer.{name}"
            saved = self._saved.get(key)
            if saved is None:
                sys.modules.pop(key, None)
                if hasattr(composer, name):
                    delattr(composer, name)
            else:
                sys.modules[key] = saved
                setattr(composer, name, saved)

    def run_cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def read_index(self):
        return json.loads(
            (Path(self.out) / "index.json").read_text(encoding="utf-8")
        )


class ComposeTests(CliTestCase):
    def test_compose_writes_four_files_and_index_entry(self):
        code, out, err = self.run_cli(
            ["compose", "GeltraxGT/ci-healer", "--out", self.out]
        )
        self.assertEqual(code, 0, err)
        out_dir = Path(self.out)
        for suffix in (".json", ".mid", ".wav", ".svg"):
            self.assertTrue((out_dir / f"ci-healer{suffix}").is_file(), suffix)

        composition = json.loads(
            (out_dir / "ci-healer.json").read_text(encoding="utf-8")
        )
        self.assertEqual(composition["repo"], "GeltraxGT/ci-healer")

        index = self.read_index()
        self.assertEqual(len(index["compositions"]), 1)
        entry = index["compositions"][0]
        self.assertEqual(
            entry,
            {
                "id": "ci-healer",
                "repo": "GeltraxGT/ci-healer",
                "title": "ci-healer",
                "commits": 3,
                "merges": 1,
                "total_beats": 4.5,
                "tempo_bpm": 96,
                "json": "ci-healer.json",
                "midi": "ci-healer.mid",
                "wav": "ci-healer.wav",
                "poster": "ci-healer.svg",
            },
        )
        # Slice A called per contract signatures.
        self.fakes["ingest"].fetch_commits.assert_called_once_with(
            "GeltraxGT", "ci-healer", 200
        )
        self.fakes["mapping"].compose.assert_called_once()
        _, kwargs = self.fakes["mapping"].compose.call_args
        self.assertEqual(kwargs, {"limit": 200, "tempo_bpm": 96})
        # Honest summary mentions repo, counts, beats, files.
        self.assertIn("GeltraxGT/ci-healer", out)
        self.assertIn("3 commits", out)
        self.assertIn("1 merges", out)
        self.assertIn("4.5 beats", out)
        self.assertIn("ci-healer.mid", out)

    def test_compose_passes_limit_and_tempo_and_slugifies_id(self):
        code, _, err = self.run_cli(
            ["compose", "GeltraxGT/My_Repo.v2", "--limit", "5",
             "--tempo", "120", "--out", self.out]
        )
        self.assertEqual(code, 0, err)
        self.fakes["ingest"].fetch_commits.assert_called_once_with(
            "GeltraxGT", "My_Repo.v2", 5
        )
        _, kwargs = self.fakes["mapping"].compose.call_args
        self.assertEqual(kwargs, {"limit": 5, "tempo_bpm": 120})
        self.assertTrue((Path(self.out) / "my-repo-v2.json").is_file())
        entry = self.read_index()["compositions"][0]
        self.assertEqual(entry["id"], "my-repo-v2")
        self.assertEqual(entry["tempo_bpm"], 120)

    def test_index_replace_not_duplicate_and_keeps_others_sorted(self):
        out_dir = Path(self.out)
        out_dir.mkdir(parents=True)
        (out_dir / "index.json").write_text(
            json.dumps({"compositions": [
                {"id": "aaa", "repo": "GeltraxGT/aaa", "title": "aaa",
                 "commits": 1, "merges": 0, "total_beats": 1.0,
                 "tempo_bpm": 96, "json": "aaa.json", "midi": "aaa.mid",
                 "wav": "aaa.wav", "poster": "aaa.svg"},
                {"id": "ci-healer", "repo": "GeltraxGT/ci-healer",
                 "title": "ci-healer", "commits": 99, "merges": 9,
                 "total_beats": 9.0, "tempo_bpm": 96,
                 "json": "ci-healer.json", "midi": "ci-healer.mid",
                 "wav": "ci-healer.wav", "poster": "ci-healer.svg"},
            ]}),
            encoding="utf-8",
        )
        for _ in range(2):
            code, _, err = self.run_cli(
                ["compose", "GeltraxGT/ci-healer", "--out", self.out]
            )
            self.assertEqual(code, 0, err)
        entries = self.read_index()["compositions"]
        self.assertEqual([e["id"] for e in entries], ["aaa", "ci-healer"])
        self.assertEqual(entries[1]["commits"], 3)  # replaced, not stale

    def test_bad_repo_format_exit_2(self):
        for bad in ("ci-healer", "a/b/c", "/repo", "owner/", "own er/repo",
                    "owner/re po", "", "..", "owner/.."):
            with self.subTest(bad=bad):
                code, _, err = self.run_cli(
                    ["compose", bad, "--out", self.out]
                )
                self.assertEqual(code, 2)
                self.assertIn("owner/repo", err)
        self.fakes["ingest"].fetch_commits.assert_not_called()

    def test_fetch_404_exit_2_no_traceback(self):
        self.fakes["ingest"].fetch_commits.side_effect = urllib.error.HTTPError(
            "https://api.github.com/repos/GeltraxGT/nope", 404,
            "Not Found", hdrs=None, fp=None,
        )
        code, _, err = self.run_cli(
            ["compose", "GeltraxGT/nope", "--out", self.out]
        )
        self.assertEqual(code, 2)
        self.assertIn("not found", err.lower())
        self.assertNotIn("Traceback", err)

    def test_fetch_other_error_exit_1(self):
        self.fakes["ingest"].fetch_commits.side_effect = RuntimeError("boom")
        code, _, err = self.run_cli(
            ["compose", "GeltraxGT/ci-healer", "--out", self.out]
        )
        self.assertEqual(code, 1)
        self.assertIn("boom", err)
        self.assertNotIn("Traceback", err)

    def test_invalid_limit_and_tempo_exit_2(self):
        for argv in (["compose", "GeltraxGT/x", "--limit", "0"],
                     ["compose", "GeltraxGT/x", "--tempo", "-3"],
                     ["compose", "GeltraxGT/x", "--limit", "many"]):
            with self.subTest(argv=argv):
                code, _, _ = self.run_cli(argv + ["--out", self.out])
                self.assertEqual(code, 2)


class ListTests(CliTestCase):
    def test_list_output(self):
        code, _, err = self.run_cli(
            ["compose", "GeltraxGT/ci-healer", "--out", self.out]
        )
        self.assertEqual(code, 0, err)
        code, out, err = self.run_cli(["list", "--out", self.out])
        self.assertEqual(code, 0, err)
        self.assertIn("ci-healer", out)
        self.assertIn("GeltraxGT/ci-healer", out)
        self.assertIn("3 commits", out)
        self.assertIn("1 merges", out)

    def test_list_empty_or_missing_is_friendly(self):
        code, out, _ = self.run_cli(["list", "--out", self.out])
        self.assertEqual(code, 0)
        self.assertIn("No compositions yet", out)


class UsageTests(CliTestCase):
    def test_no_subcommand_exit_2(self):
        code, _, err = self.run_cli([])
        self.assertEqual(code, 2)
        self.assertIn("compose", err)

    def test_unknown_flag_exit_2(self):
        code, _, _ = self.run_cli(["compose", "GeltraxGT/x", "--bogus"])
        self.assertEqual(code, 2)

    def test_help_exit_0(self):
        code, out, _ = self.run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("compose", out)


if __name__ == "__main__":
    unittest.main()

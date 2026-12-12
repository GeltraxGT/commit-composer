import os
import unittest
from unittest import mock

from composer import ingest
from composer.ingest import GitHubError, RepoNotFoundError, fetch_commits, parse_commit


def list_item(sha, message, date, parents=1):
    return {
        "sha": sha,
        "commit": {"message": message, "author": {"date": date}},
        "parents": [{"sha": "parent%d" % i} for i in range(parents)],
    }


class TestParseCommit(unittest.TestCase):
    def test_full_fixture(self):
        item = list_item(
            "abc1234def5678", "Fix the thing\n\nDetails.", "2026-01-01T00:00:00Z",
            parents=2,
        )
        detail = dict(item)
        detail["stats"] = {"additions": 42, "deletions": 7}
        detail["files"] = [
            {"filename": "composer/mapping.py"},
            {"filename": "tests/test_mapping.py"},
        ]
        commit = parse_commit(item, detail)
        self.assertEqual(
            commit,
            {
                "sha": "abc1234def5678",
                "message": "Fix the thing\n\nDetails.",
                "date": "2026-01-01T00:00:00Z",
                "parents": 2,
                "additions": 42,
                "deletions": 7,
                "files": ["composer/mapping.py", "tests/test_mapping.py"],
            },
        )

    def test_missing_detail_and_committer_fallback(self):
        item = {
            "sha": "abc1234",
            "commit": {
                "message": "Only committer date",
                "committer": {"date": "2026-02-02T00:00:00Z"},
            },
            "parents": [],
        }
        commit = parse_commit(item, None)
        self.assertEqual(commit["date"], "2026-02-02T00:00:00Z")
        self.assertEqual(commit["parents"], 0)
        self.assertEqual(commit["additions"], 0)
        self.assertEqual(commit["files"], [])


class TestFetchCommits(unittest.TestCase):
    def test_oldest_first_and_detail_fetch(self):
        newest_first = [
            list_item("sha3", "third", "2026-01-03T00:00:00Z"),
            list_item("sha2", "second", "2026-01-02T00:00:00Z", parents=2),
            list_item("sha1", "first", "2026-01-01T00:00:00Z", parents=0),
        ]
        details = {
            item["sha"]: dict(
                item,
                stats={"additions": 1, "deletions": 2},
                files=[{"filename": "main.py"}],
            )
            for item in newest_first
        }

        def fake_get_json(url):
            if "/commits?" in url:
                return newest_first
            return details[url.rsplit("/", 1)[-1]]

        with mock.patch.object(ingest, "_get_json", side_effect=fake_get_json):
            commits = fetch_commits("GeltraxGT", "ci-healer", limit=200)
        self.assertEqual([c["sha"] for c in commits], ["sha1", "sha2", "sha3"])
        self.assertEqual(commits[1]["parents"], 2)
        self.assertEqual(commits[0]["files"], ["main.py"])

    def test_limit_caps_and_paginates(self):
        page_one = [
            list_item("sha%03d" % i, "c%d" % i, "2026-01-01T00:00:00Z")
            for i in range(100)
        ]
        page_two = [
            list_item("sha%03d" % i, "c%d" % i, "2026-01-01T00:00:00Z")
            for i in range(100, 150)
        ]

        def fake_get_json(url):
            if "&page=1" in url:
                return page_one
            if "&page=2" in url:
                return page_two
            sha = url.rsplit("/", 1)[-1]
            return {"sha": sha, "commit": {"message": "", "author": {"date": ""}},
                    "parents": [], "stats": {}, "files": []}

        with mock.patch.object(ingest, "_get_json", side_effect=fake_get_json):
            commits = fetch_commits("GeltraxGT", "big", limit=120)
        self.assertEqual(len(commits), 120)
        # Most recent 120 kept, oldest of those first.
        self.assertEqual(commits[0]["sha"], "sha119")
        self.assertEqual(commits[-1]["sha"], "sha000")

    def test_404_raises_repo_not_found(self):
        with mock.patch.object(
            ingest,
            "_get_json",
            side_effect=GitHubError("GitHub API 404", status=404),
        ):
            with self.assertRaises(RepoNotFoundError) as caught:
                fetch_commits("GeltraxGT", "no-such-repo")
        self.assertIn("GeltraxGT/no-such-repo", str(caught.exception))

    def test_zero_limit_no_network(self):
        with mock.patch.object(ingest, "_get_json") as get_json:
            self.assertEqual(fetch_commits("GeltraxGT", "x", limit=0), [])
        get_json.assert_not_called()

    def test_token_header(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "test-token"}):
            self.assertEqual(
                ingest._headers()["Authorization"], "Bearer test-token"
            )
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertNotIn("Authorization", ingest._headers())


if __name__ == "__main__":
    unittest.main()

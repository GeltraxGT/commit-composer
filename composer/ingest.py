"""Fetch commit history from the GitHub REST API (stdlib urllib only).

``fetch_commits(owner, repo, limit=200)`` lists the most recent *limit*
commits (paginating the list endpoint), then fetches each commit's
detail for diff stats and touched files. The result is oldest -> newest,
ready for :func:`composer.mapping.compose`.

Authentication: if the ``GITHUB_TOKEN`` environment variable is set it
is sent as a Bearer token; otherwise requests are unauthenticated. The
token is never logged or included in error messages.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://api.github.com"
_PER_PAGE = 100


class GitHubError(RuntimeError):
    """A GitHub API request failed."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class RepoNotFoundError(GitHubError, LookupError):
    """The requested repository does not exist (or is not visible)."""


def _headers():
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "commit-composer",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers


def _get_json(url):
    request = urllib.request.Request(url, headers=_headers())
    try:
        with urllib.request.urlopen(request) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise GitHubError("GitHub API 404 for %s" % url, status=404) from None
        if error.code in (403, 429):
            raise GitHubError(
                "GitHub API rate limit or forbidden (HTTP %d) for %s; "
                "set GITHUB_TOKEN to raise the limit" % (error.code, url),
                status=error.code,
            ) from None
        raise GitHubError(
            "GitHub API HTTP %d for %s" % (error.code, url), status=error.code
        ) from None
    except urllib.error.URLError as error:
        raise GitHubError("GitHub API request failed: %s" % error.reason) from None


def parse_commit(list_item, detail):
    """Build a commit dict from a list item and its detail payload.

    Pure helper (no I/O) so tests can exercise it with fixtures. Either
    argument may be ``None`` if the other carries the data; the detail
    payload is preferred for stats and files.
    """
    list_item = list_item or {}
    detail = detail or {}
    source = detail or list_item
    commit = source.get("commit") or list_item.get("commit") or {}
    author = commit.get("author") or {}
    committer = commit.get("committer") or {}
    stats = detail.get("stats") or {}
    files = detail.get("files") or []
    parents = source.get("parents")
    if parents is None:
        parents = list_item.get("parents") or []
    return {
        "sha": source.get("sha") or list_item.get("sha") or "",
        "message": commit.get("message") or "",
        "date": author.get("date") or committer.get("date") or "",
        "parents": len(parents),
        "additions": int(stats.get("additions") or 0),
        "deletions": int(stats.get("deletions") or 0),
        "files": [entry.get("filename", "") for entry in files],
    }


def fetch_commits(owner, repo, limit=200):
    """Fetch the most recent *limit* commits of ``owner/repo``.

    Returns a list of commit dicts (see :func:`parse_commit`), oldest ->
    newest. Raises :class:`RepoNotFoundError` on a 404 from the list
    endpoint and :class:`GitHubError` for other API failures.
    """
    limit = int(limit)
    if limit <= 0:
        return []
    owner_q = urllib.parse.quote(str(owner), safe="")
    repo_q = urllib.parse.quote(str(repo), safe="")

    items = []
    page = 1
    while len(items) < limit:
        # Fixed page size: varying per_page would shift page offsets and
        # duplicate commits. Overshoot is trimmed by the slice below.
        url = "%s/repos/%s/%s/commits?per_page=%d&page=%d" % (
            API_BASE,
            owner_q,
            repo_q,
            _PER_PAGE,
            page,
        )
        try:
            batch = _get_json(url)
        except GitHubError as error:
            if error.status == 404:
                raise RepoNotFoundError(
                    "Repository not found: %s/%s" % (owner, repo), status=404
                ) from None
            raise
        if not batch:
            break
        items.extend(batch)
        if len(batch) < _PER_PAGE:
            break
        page += 1
    items = items[:limit]

    commits = []
    for item in items:
        sha = item.get("sha", "")
        detail_url = "%s/repos/%s/%s/commits/%s" % (
            API_BASE,
            owner_q,
            repo_q,
            urllib.parse.quote(str(sha), safe=""),
        )
        detail = _get_json(detail_url)
        commits.append(parse_commit(item, detail))

    commits.reverse()  # API lists newest first; compose wants oldest first.
    return commits

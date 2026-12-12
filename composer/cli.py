"""Command-line interface for Commit Composer (Slice C).

Contract (see CONTRACT.md):

    composer compose <owner/repo> [--limit N] [--out DIR] [--tempo BPM]
    composer list [--out DIR]

Exit codes: 0 ok, 2 usage error / repo not found, 1 other errors.
Expected failures print a short message to stderr, never a traceback.

Slice A modules (ingest, mapping, midi, wav, poster) are imported lazily
inside the command handlers so tests can mock them and so a missing
Slice A produces a clear runtime error instead of an import crash.
"""

import argparse
import importlib
import json
import re
import sys
import urllib.error
from pathlib import Path

DEFAULT_OUT = "compositions"
DEFAULT_LIMIT = 200
DEFAULT_TEMPO = 96

# owner: alphanumerics and hyphens (GitHub usernames/orgs).
# repo: alphanumerics, dots, underscores, hyphens (GitHub repo names).
_REPO_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9._-]+)$")


def _slug(repo_name):
    """Gallery id for a repo name: lowercased, non-alphanumeric -> '-'."""
    slug = re.sub(r"[^a-z0-9]+", "-", repo_name.lower()).strip("-")
    return slug


def _parse_repo(value):
    """Return (owner, repo) or None if `value` is not a valid owner/repo."""
    if not isinstance(value, str):
        return None
    match = _REPO_RE.match(value.strip())
    if not match:
        return None
    owner, repo = match.group(1), match.group(2)
    if repo in (".", "..") or not _slug(repo):
        return None
    return owner, repo


def _is_not_found(exc):
    """True if an exception from fetch_commits means 'repo not found'."""
    if isinstance(exc, urllib.error.HTTPError) and exc.code == 404:
        return True
    for attr in ("code", "status", "status_code"):
        if getattr(exc, attr, None) == 404:
            return True
    message = str(exc).lower()
    return "404" in message or "not found" in message


def _load_slice_a():
    """Import Slice A modules lazily; raise ImportError with a clear text."""
    modules = {}
    for name in ("ingest", "mapping", "midi", "wav", "poster"):
        try:
            modules[name] = importlib.import_module(f"composer.{name}")
        except ImportError as exc:
            raise ImportError(
                f"required module composer.{name} is unavailable: {exc}"
            ) from exc
    return modules


def _read_index(index_path):
    """Return the list of gallery entries, [] if no index file exists.

    Raises ValueError/OSError for an unreadable or malformed index so the
    caller can fail honestly instead of silently discarding entries.
    """
    if not index_path.exists():
        return []
    data = json.loads(index_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(
        data.get("compositions", []), list
    ):
        raise ValueError(f"{index_path} is not a valid gallery index")
    return data.get("compositions", [])


def _write_json(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def _cmd_compose(args):
    parsed = _parse_repo(args.repo)
    if parsed is None:
        print(
            f"error: {args.repo!r} is not a valid owner/repo "
            "(expected e.g. GeltraxGT/ci-healer)",
            file=sys.stderr,
        )
        return 2
    owner, repo = parsed
    if args.limit < 1:
        print("error: --limit must be a positive integer", file=sys.stderr)
        return 2
    if args.tempo < 1:
        print("error: --tempo must be a positive integer (BPM)", file=sys.stderr)
        return 2

    try:
        modules = _load_slice_a()
    except ImportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    repo_label = f"{owner}/{repo}"
    try:
        commits = modules["ingest"].fetch_commits(owner, repo, args.limit)
    except Exception as exc:  # expected failures: no traceback
        if _is_not_found(exc):
            print(f"error: repository {repo_label} not found", file=sys.stderr)
            return 2
        print(f"error: could not fetch commits for {repo_label}: {exc}",
              file=sys.stderr)
        return 1

    try:
        composition = modules["mapping"].compose(
            commits, repo_label, limit=args.limit, tempo_bpm=args.tempo
        )
    except Exception as exc:
        print(f"error: could not compose {repo_label}: {exc}", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    index_path = out_dir / "index.json"
    # Validate any existing index before writing anything, so a malformed
    # index fails cleanly instead of being silently overwritten.
    try:
        entries = _read_index(index_path)
    except (OSError, ValueError) as exc:
        print(f"error: could not read gallery index: {exc}", file=sys.stderr)
        return 1

    comp_id = _slug(repo)
    json_path = out_dir / f"{comp_id}.json"
    midi_path = out_dir / f"{comp_id}.mid"
    wav_path = out_dir / f"{comp_id}.wav"
    poster_path = out_dir / f"{comp_id}.svg"

    generated = composition.get("generated_from", {}) or {}
    commit_count = generated.get("commits", len(commits))
    merge_count = generated.get(
        "merges",
        sum(1 for c in commits if isinstance(c, dict) and c.get("parents", 1) >= 2),
    )
    total_beats = composition.get("total_beats", 0)
    tempo = composition.get("tempo_bpm", args.tempo)
    title = composition.get("title") or repo

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        _write_json(json_path, composition)
        modules["midi"].write_midi(composition, str(midi_path))
        modules["wav"].write_wav(composition, str(wav_path))
        poster_path.write_text(
            modules["poster"].poster_svg(composition), encoding="utf-8"
        )

        entry = {
            "id": comp_id,
            "repo": repo_label,
            "title": title,
            "commits": commit_count,
            "merges": merge_count,
            "total_beats": total_beats,
            "tempo_bpm": tempo,
            "json": f"{comp_id}.json",
            "midi": f"{comp_id}.mid",
            "wav": f"{comp_id}.wav",
            "poster": f"{comp_id}.svg",
        }
        entries = [e for e in entries if e.get("id") != comp_id]
        entries.append(entry)
        entries.sort(key=lambda e: e.get("id", ""))
        _write_json(index_path, {"compositions": entries})
    except Exception as exc:
        print(f"error: could not write composition files: {exc}", file=sys.stderr)
        return 1

    print(
        f"Composed {repo_label}: {commit_count} commits, {merge_count} merges, "
        f"{total_beats} beats at {tempo} BPM"
    )
    print(
        "Wrote "
        + ", ".join(str(p) for p in (json_path, midi_path, wav_path, poster_path))
        + f"; updated {index_path}"
    )
    return 0


def _cmd_list(args):
    index_path = Path(args.out) / "index.json"
    try:
        entries = _read_index(index_path)
    except (OSError, ValueError) as exc:
        print(f"error: could not read gallery index: {exc}", file=sys.stderr)
        return 1
    if not entries:
        print(
            f"No compositions yet in {args.out}/ — "
            "run `composer compose <owner/repo>` to create one."
        )
        return 0
    for entry in entries:
        print(
            f"{entry.get('id', '?')}\t{entry.get('repo', '?')}\t"
            f"{entry.get('commits', '?')} commits\t"
            f"{entry.get('merges', '?')} merges"
        )
    return 0


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="composer",
        description=(
            "Commit Composer — turn a repository's commit history into "
            "music and generative art (data sonification: every note is "
            "a real commit)."
        ),
    )
    subparsers = parser.add_subparsers(dest="command")

    compose = subparsers.add_parser(
        "compose", help="compose music/art from a repo's commit history"
    )
    compose.add_argument("repo", help="repository as owner/repo")
    compose.add_argument(
        "--limit", type=int, default=DEFAULT_LIMIT,
        help=f"max commits to use (default {DEFAULT_LIMIT})",
    )
    compose.add_argument(
        "--out", default=DEFAULT_OUT,
        help=f"output directory (default {DEFAULT_OUT})",
    )
    compose.add_argument(
        "--tempo", type=int, default=DEFAULT_TEMPO,
        help=f"tempo in BPM (default {DEFAULT_TEMPO})",
    )

    list_cmd = subparsers.add_parser("list", help="list composed galleries")
    list_cmd.add_argument(
        "--out", default=DEFAULT_OUT,
        help=f"gallery directory (default {DEFAULT_OUT})",
    )
    return parser


def main(argv=None):
    """CLI entry point. Returns an exit code (0 ok, 2 usage/not-found, 1 error)."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse usage errors (2) and --help (0)
        return int(exc.code or 0)

    if args.command == "compose":
        return _cmd_compose(args)
    if args.command == "list":
        return _cmd_list(args)
    parser.print_usage(sys.stderr)
    print("error: a subcommand is required (compose or list)", file=sys.stderr)
    return 2

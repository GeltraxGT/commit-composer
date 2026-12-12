"""Deterministic commit -> composition mapping.

Implements the binding mapping in CONTRACT.md exactly. This module is a
pure function of its input: no I/O, no randomness, no clock. The same
commits always produce the identical composition dict.

Mapping summary
---------------
- Rhythm: ``rest_beats = clamp(0.5 + log2(1 + gap_hours) / 2, 0.5, 4.0)``
  rounded to the nearest 0.25 beat; the first commit starts at beat 0.
- Pitch: the dominant language of the files touched selects a register
  (base MIDI note, always a C) and a degree of the C major pentatonic
  scale (C D E G A) via :data:`LANGUAGE_TABLE`, so any combination of
  notes stays consonant. Unknown / no files -> neutral middle register.
- Velocity: ``clamp(round(40 + 18 * log10(1 + additions + deletions)),
  40, 120)``.
- Harmony: merge commits (2+ parents) become root + fifth + octave
  chords with doubled duration; regular commits touching 5+ files add
  the fifth.
- Duration: ``clamp(rest to next commit, 0.5, 2.0)``; last event 2.0
  beats; merges doubled, clamped to 4.0.
"""

from __future__ import annotations

import math
import os
from datetime import datetime, timezone

# C major pentatonic scale degrees: C, D, E, G, A (semitone offsets).
PENTATONIC = (0, 2, 4, 7, 9)

# Fixed language -> (base MIDI note, pentatonic scale degree) table.
# The base note is the C of the language's register (48 = C3, 60 = C4,
# 72 = C5); the sounding pitch is ``base + PENTATONIC[degree]``.
LANGUAGE_TABLE = {
    # Low register (base 48).
    "C++": (48, 0),
    "C": (48, 0),
    "Java": (48, 1),
    "Shell": (48, 1),
    "Kotlin": (48, 2),
    "Rust": (48, 3),
    "C#": (48, 4),
    # Middle register (base 60).
    "Python": (60, 0),
    "JavaScript": (60, 1),
    "TypeScript": (60, 2),
    "Go": (60, 3),
    "Dart": (60, 4),
    "Ruby": (60, 4),
    "PHP": (60, 1),
    "Vue": (60, 3),
    "JSON": (60, 2),
    "YAML": (60, 3),
    "TOML": (60, 3),
    "SQL": (48, 2),
    "Lua": (60, 1),
    "Perl": (48, 1),
    "PowerShell": (48, 1),
    "Svelte": (60, 3),
    "XML": (72, 0),
    # High register (base 72).
    "HTML": (72, 0),
    "SVG": (72, 0),
    "CSS": (72, 1),
    "Swift": (72, 2),
    "Markdown": (72, 3),
    # Neutral middle register for unknown / no files.
    "Unknown": (60, 0),
}

# File extension (lowercase, no dot) -> language.
EXTENSION_TABLE = {
    "py": "Python",
    "pyi": "Python",
    "js": "JavaScript",
    "mjs": "JavaScript",
    "cjs": "JavaScript",
    "jsx": "JavaScript",
    "ts": "TypeScript",
    "mts": "TypeScript",
    "cts": "TypeScript",
    "tsx": "TypeScript",
    "dart": "Dart",
    "go": "Go",
    "html": "HTML",
    "htm": "HTML",
    "css": "CSS",
    "scss": "CSS",
    "sass": "CSS",
    "less": "CSS",
    "swift": "Swift",
    "cs": "C#",
    "cpp": "C++",
    "cc": "C++",
    "cxx": "C++",
    "hpp": "C++",
    "hh": "C++",
    "c": "C",
    "h": "C",
    "java": "Java",
    "kt": "Kotlin",
    "kts": "Kotlin",
    "rs": "Rust",
    "rb": "Ruby",
    "sh": "Shell",
    "bash": "Shell",
    "zsh": "Shell",
    "md": "Markdown",
    "markdown": "Markdown",
    "json": "JSON",
    "yaml": "YAML",
    "yml": "YAML",
    "svg": "SVG",
    "php": "PHP",
    "vue": "Vue",
    "svelte": "Svelte",
    "sql": "SQL",
    "toml": "TOML",
    "xml": "XML",
    "lua": "Lua",
    "pl": "Perl",
    "ps1": "PowerShell",
    "bat": "Shell",
    "cmd": "Shell",
}

# Whole-filename (lowercase basename) -> language, for extensionless files.
FILENAME_TABLE = {
    "dockerfile": "Shell",
    "makefile": "Shell",
    "gemfile": "Ruby",
    "rakefile": "Ruby",
}


def _clamp(value, low, high):
    return max(low, min(high, value))


def language_for_path(path):
    """Return the language for one file path, or ``None`` if unknown."""
    basename = os.path.basename(str(path)).lower()
    if basename in FILENAME_TABLE:
        return FILENAME_TABLE[basename]
    if "." not in basename:
        return None
    extension = basename.rsplit(".", 1)[-1]
    return EXTENSION_TABLE.get(extension)


def dominant_language(files):
    """Dominant language of *files* by file count.

    Unknown extensions are ignored when at least one known language is
    present. Ties break alphabetically by language name so the result is
    deterministic regardless of file order. No known files -> ``"Unknown"``.
    """
    counts = {}
    for path in files or []:
        language = language_for_path(path)
        if language is not None:
            counts[language] = counts.get(language, 0) + 1
    if not counts:
        return "Unknown"
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]


def root_midi(language):
    """Root MIDI note for *language* from the fixed table."""
    base, degree = LANGUAGE_TABLE.get(language, LANGUAGE_TABLE["Unknown"])
    return base + PENTATONIC[degree]


def rest_beats(gap_hours):
    """Rest before a commit, from the gap to the previous commit."""
    gap = max(0.0, float(gap_hours))
    raw = _clamp(0.5 + math.log2(1.0 + gap) / 2.0, 0.5, 4.0)
    return round(raw * 4.0) / 4.0


def velocity_for(additions, deletions):
    """Velocity from diff size, per the contract formula."""
    total = max(0, int(additions or 0)) + max(0, int(deletions or 0))
    return int(_clamp(round(40 + 18 * math.log10(1 + total)), 40, 120))


def _parse_date(value):
    """Parse an ISO-8601 date string into an aware datetime."""
    text = str(value).strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def compose(commits, repo_label, limit=200, tempo_bpm=96):
    """Compose a composition dict from *commits* (oldest -> newest).

    Pure function implementing CONTRACT.md. If more than *limit* commits
    are given, only the most recent *limit* are used and ``truncated``
    is recorded as true in the composition (never silent).
    """
    commits = list(commits or [])
    limit = int(limit)
    truncated = len(commits) > limit
    if truncated:
        commits = commits[-limit:] if limit > 0 else []

    # Start beat of each event: first at 0, then cumulative rests.
    starts = []
    rests = []  # rests[i] = rest before commit i (0.0 for the first)
    beat = 0.0
    previous_date = None
    for index, commit in enumerate(commits):
        date = _parse_date(commit["date"])
        if index == 0:
            rest = 0.0
        else:
            gap_hours = (date - previous_date).total_seconds() / 3600.0
            rest = rest_beats(gap_hours)
            beat += rest
        rests.append(rest)
        starts.append(round(beat, 2))
        previous_date = date

    events = []
    language_counts = {}
    merges = 0
    for index, commit in enumerate(commits):
        files = list(commit.get("files") or [])
        language = dominant_language(files)
        language_counts[language] = language_counts.get(language, 0) + 1
        root = root_midi(language)
        is_merge = int(commit.get("parents") or 0) >= 2

        if is_merge:
            merges += 1
            midi = [root, root + 7, root + 12]
        elif len(files) >= 5:
            midi = [root, root + 7]
        else:
            midi = [root]

        if index + 1 < len(commits):
            duration = _clamp(rests[index + 1], 0.5, 2.0)
        else:
            duration = 2.0
        if is_merge:
            duration = _clamp(duration * 2.0, 0.5, 4.0)

        message = str(commit.get("message") or "")
        first_line = message.splitlines()[0] if message.splitlines() else ""
        events.append(
            {
                "t_beats": round(float(starts[index]), 2),
                "midi": midi,
                "velocity": velocity_for(
                    commit.get("additions"), commit.get("deletions")
                ),
                "dur_beats": round(float(duration), 2),
                "kind": "merge" if is_merge else "commit",
                "language": language,
                "commit": {
                    "sha": str(commit.get("sha") or "")[:7],
                    "message": first_line,
                    "date": str(commit.get("date") or ""),
                },
            }
        )

    if events:
        total_beats = round(events[-1]["t_beats"] + events[-1]["dur_beats"], 2)
        first_commit = str(commits[0].get("date") or "")
        last_commit = str(commits[-1].get("date") or "")
    else:
        total_beats = 0.0
        first_commit = None
        last_commit = None

    languages = {
        language: count
        for language, count in sorted(
            language_counts.items(), key=lambda item: (-item[1], item[0])
        )
    }
    repo = str(repo_label)
    title = repo.rsplit("/", 1)[-1] if repo else repo

    return {
        "schema": 1,
        "repo": repo,
        "title": title,
        "generated_from": {
            "commits": len(commits),
            "limit": limit,
            "truncated": truncated,
            "first_commit": first_commit,
            "last_commit": last_commit,
            "merges": merges,
            "languages": languages,
        },
        "tempo_bpm": tempo_bpm,
        "total_beats": total_beats,
        "events": events,
    }

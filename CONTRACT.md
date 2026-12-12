# Commit Composer — binding contract

Crazy Concepts sibling build. Turns a repository's commit history into music
and generative art: deterministic data sonification, honestly labelled.
Every note and every pixel derives from real commit data through the mapping
below — no hand-tuned compositions, no scripted results.

Owner direction (2026-12-12): **GeltraxGT only.** Compositions are made from
GeltraxGT repos only. Nothing on Geltrax69 is read for compositions, touched,
or deleted.

## Mapping (deterministic, documented, testable)

Input: commits of one repo, oldest → newest, capped at `limit` most recent
(default 200; truncation recorded in the composition, never silent).

- **Rhythm** — each commit is one musical event. The gap to the previous
  commit becomes the rest before it: `rest_beats = clamp(0.5 + log2(1 +
  gap_hours) / 2, 0.5, 4.0)`, rounded to the nearest 0.25 beat. First commit
  starts at beat 0. Tempo default 96 BPM.
- **Pitch** — dominant language of files touched (by file count, extension →
  language table in code) selects a register and a degree of the C major
  pentatonic scale (C D E G A), so any combination stays consonant. Language
  → (base MIDI note, scale degree) table is fixed in `composer/mapping.py`
  and printed in the README. Unknown/no files → neutral middle register.
- **Velocity** — diff size: `velocity = clamp(round(40 + 18 *
  log10(1 + additions + deletions)), 40, 120)`.
- **Harmony** — merge commits (2+ parents) become chords: root + fifth +
  octave, duration doubled. Regular commits touching 5+ files add the fifth.
- **Duration** — `dur_beats = clamp(rest to next commit, 0.5, 2.0)`; last
  event 2.0 beats. Merges ×2 (clamped 4.0).

Same input commits ⇒ byte-identical composition JSON, MIDI and poster SVG.
WAV is deterministic given the same composition.

## Composition JSON schema (single source of truth for web + downloads)

```json
{
  "schema": 1,
  "repo": "GeltraxGT/ci-healer",
  "title": "ci-healer",
  "generated_from": {
    "commits": 42, "limit": 200, "truncated": false,
    "first_commit": "2026-12-12T...", "last_commit": "2026-12-12T...",
    "merges": 8, "languages": {"Python": 30, "HTML": 5}
  },
  "tempo_bpm": 96,
  "total_beats": 123.5,
  "events": [
    {"t_beats": 0.0, "midi": [60], "velocity": 72, "dur_beats": 1.0,
     "kind": "commit", "language": "Python",
     "commit": {"sha": "abc1234", "message": "first line", "date": "..."}}
  ]
}
```

`kind` is `commit` or `merge`. `midi` is a list (chord). Events sorted by
`t_beats`, gapless from 0 in the sense above.

Gallery index `compositions/index.json`:
`{"compositions": [{"id", "repo", "title", "commits", "merges",
"total_beats", "tempo_bpm", "json", "midi", "wav", "poster"}]}` with paths
relative to `compositions/`. Each composition ships
`compositions/<id>.json`, `.mid`, `.wav`, `.svg` (poster).

## Module ownership

- **Slice A** (`composer/ingest.py`, `composer/mapping.py`,
  `composer/midi.py`, `composer/wav.py`, `composer/poster.py`, tests):
  - `fetch_commits(owner, repo, limit=200) -> list[dict]` via GitHub API
    (stdlib urllib; token from `GITHUB_TOKEN` env if present, else
    unauthenticated; per-commit file stats fetched for the capped set).
    Commit dict: `{sha, message, date (ISO), parents: int,
    additions, deletions, files: [paths]}`.
  - `compose(commits, repo_label, limit=200, tempo_bpm=96) -> dict`
    (schema above; pure function, no I/O).
  - `write_midi(composition, path)` — valid Standard MIDI File, stdlib only.
  - `write_wav(composition, path)` — 16-bit PCM WAV, sine + harmonics with
    decay envelope, stdlib `wave` only.
  - `poster_svg(composition) -> str` — standalone SVG: x = time,
    y = pitch, radius ∝ velocity, colour by language, merges ringed.
- **Slice B** (`web/index.html`, `web/composer.css`, `web/composer.js`,
  UI contract tests): gallery from `compositions/index.json`; player using
  WebAudio oscillators (no external resources); play/pause/stop, progress
  playhead over the poster, event readout showing the real commit behind the
  sounding note (sha, message, date); download links for MIDI/WAV/poster;
  immediate loading state, designed empty/error states, keyboard operable,
  `prefers-reduced-motion` respected, status never colour-only. Honest
  header label: "Data sonification — every note is a real commit."
- **Slice C** (`composer/cli.py`, `composer/__main__.py`, `bin/composer`,
  CLI tests): `composer compose <owner/repo> [--limit N] [--out DIR]
  [--tempo BPM]` writes `<repo>.json/.mid/.wav/.svg` into DIR (default
  `compositions/`) and updates `index.json`; `composer list` prints the
  gallery index. Exit codes: 0 ok, 2 usage/not-found, 1 error. Tests mock
  `fetch_commits`; no network in tests.

Coordinator: repo, scaffold, PR sequencing/merging, generating the shipped
compositions from real GeltraxGT repos, Pages deploy, screenshots/GIF,
README, final verification.

## Verification bar

- `python3 -m unittest discover -s tests` green locally, on fresh clone,
  and in CI (Python 3.10 + 3.12). PRs merge only after green PR CI.
- Mapping determinism test: same fixture commits ⇒ identical JSON/MIDI/SVG.
- MIDI validity: parse back header/track, note on/off balance.
- Gallery replays error-free in headless Chromium; audio graph builds
  (AudioContext created, oscillators scheduled) with zero page errors.
- Live Pages 200 for root, `web/`, `compositions/index.json`, media files.
- Compositions labelled with the real data behind them (commit count, date
  range, merges, languages). No fabricated numbers anywhere.

# Commit Composer

**Data sonification — every note is a real commit.**

Turns a repository's commit history into music and generative art. Rhythm
comes from the gaps between commits, pitch from the dominant language
touched, loudness from diff size, and merge commits sound as chords. The
mapping is deterministic and documented below: same commits in, same music
out. No hand-tuned compositions, no scripted results.

**Live gallery:** https://geltraxgt.github.io/commit-composer/ — pick a
composition, press play, and the readout names the actual commit behind
every sounding note.

![Gallery](docs/screenshots/gallery.png)

![Playing ci-healer: playhead over the poster, readout naming the sounding commit](docs/screenshots/player.png)

![Playback](docs/screenshots/gallery-playback.gif)

## Shipped compositions

Generated with the CLI below against the live GitHub API on 2026-12-12,
from GeltraxGT repos only. Each ships JSON (the single source of truth),
MIDI, WAV and a generative poster SVG under [`compositions/`](compositions/).

| Repo | Commits | Merges | Length | Commit dates | Dominant languages |
| --- | ---: | ---: | ---: | --- | --- |
| [GeltraxGT/ci-healer](https://github.com/GeltraxGT/ci-healer) | 20 | 5 | 13.5 beats · 0:08 | 2026-12-12 | Python (9), Markdown (4), JSON (2) |
| [GeltraxGT/agent-arena](https://github.com/GeltraxGT/agent-arena) | 15 | 5 | 11 beats · 0:06 | 2026-12-12 | Python (7), Markdown (3), CSS (2) |
| [GeltraxGT/agent-swarm-theatre](https://github.com/GeltraxGT/agent-swarm-theatre) | 14 | 4 | 11.25 beats · 0:07 | 2026-12-12 | Python (7), CSS (2), JSON (2) |
| [GeltraxGT/paper-to-playable](https://github.com/GeltraxGT/paper-to-playable) | 10 | 4 | 8.75 beats · 0:05 | 2026-12-12 | Python (6), Markdown (3), HTML (1) |
| [GeltraxGT/uniminute_New](https://github.com/GeltraxGT/uniminute_New) | 6 | 0 | 6 beats · 0:03 | 2026-12-06 | Dart (2), Markdown (2), TypeScript (2) |

These repos are young — most were built the same day — so the pieces are
short. That is the honest sound of a one-day build sprint: dense commits,
small rests. Older, slower repos produce longer, sparser music.

## The mapping (deterministic, testable)

Input: a repo's commits, oldest → newest, capped at the most recent
`limit` (default 200; truncation is recorded in the composition, never
silent). Each commit becomes one musical event at 96 BPM by default.

- **Rhythm** — the gap to the previous commit becomes the rest before it:
  `rest_beats = clamp(0.5 + log2(1 + gap_hours) / 2, 0.5, 4.0)`, rounded
  to the nearest 0.25 beat. The first commit starts at beat 0.
- **Pitch** — the dominant language of files touched (by file count)
  selects a register and a degree of the C major pentatonic scale
  (C D E G A), so any combination stays consonant. Fixed table in
  [`composer/mapping.py`](composer/mapping.py): low register (C3) for
  C/C++/Java/Shell/Kotlin/Rust/C#/SQL/Perl/PowerShell, middle (C4) for
  Python/JavaScript/TypeScript/Go/Dart/Ruby/PHP/Vue/JSON/YAML/TOML/Lua/
  Svelte/Unknown, high (C5) for HTML/SVG/CSS/Swift/Markdown/XML. Within a
  register, languages take different pentatonic degrees (e.g. Python = C,
  JavaScript = D, TypeScript = E, Go = G, Dart = A).
- **Velocity** — diff size:
  `velocity = clamp(round(40 + 18 * log10(1 + additions + deletions)), 40, 120)`.
- **Harmony** — merge commits (2+ parents) become chords: root + fifth +
  octave, duration doubled. Regular commits touching 5+ files add the
  fifth.
- **Duration** — `dur_beats = clamp(rest to next commit, 0.5, 2.0)`; the
  last event rings for 2.0 beats; merges ×2 (clamped to 4.0).

Same input commits ⇒ byte-identical composition JSON, MIDI and poster SVG.
The WAV renderer (sine + harmonics, decay envelope) and the browser
WebAudio player use the same recipe, so downloads sound like the gallery.

The poster is the score: x = time, y = pitch, radius ∝ velocity, colour
by language, merges ringed. The player's playhead sweeps it while the
readout names the sounding commit (sha, message, date).

## Quickstart

```bash
git clone https://github.com/GeltraxGT/commit-composer.git
cd commit-composer

# Compose any public repo (set GITHUB_TOKEN to raise API rate limits)
./bin/composer compose GeltraxGT/ci-healer
./bin/composer compose GeltraxGT/uniminute_New --limit 100 --tempo 120
./bin/composer list

# Serve the gallery locally
python3 -m http.server 8000
# open http://localhost:8000/web/
```

`compose` writes `<repo>.json/.mid/.wav/.svg` into `compositions/` (or
`--out DIR`) and updates `compositions/index.json`. Exit codes: 0 ok,
2 usage error / repo not found, 1 other errors. Python 3.10+, standard
library only — no dependencies, no LLM, no external resources in the
gallery.

## Architecture

- `composer/ingest.py` — GitHub REST API commit fetch (list + per-commit
  stats/files), oldest → newest.
- `composer/mapping.py` — the deterministic mapping above; pure function.
- `composer/midi.py` / `composer/wav.py` / `composer/poster.py` —
  Standard MIDI File, 16-bit PCM WAV, standalone poster SVG. Stdlib only.
- `composer/cli.py` — `compose` / `list` commands.
- `web/` — vanilla HTML/CSS/JS gallery + WebAudio player. Loading
  skeleton (never a blank screen), designed empty/error states, keyboard
  operable, `prefers-reduced-motion` respected, status never colour-only.
- `compositions/` — shipped compositions + `index.json` gallery index.
- [`CONTRACT.md`](CONTRACT.md) — the binding contract the slices were
  built against, including the composition JSON schema.

## Honest limits

- This is data sonification, not composition in the artistic sense: the
  pentatonic constraint keeps it consonant, but the "melody" is whatever
  the commit history happens to spell.
- Pitch uses only the dominant language per commit; velocity uses total
  diff size. Richer signals (authors, directories, test files) are not
  mapped yet.
- History is capped at the most recent 200 commits by default (recorded
  in the composition when truncated). Per-commit file stats need one API
  request per commit, so large repos want a `GITHUB_TOKEN`.
- The shipped gallery covers GeltraxGT repos only, by the owner's
  direction; the CLI itself works on any public repo you point it at.
- Browser playback is WebAudio oscillators approximating the WAV recipe,
  not sample-identical audio.

## What it could become

- A living profile panel: your last 30 days of commits as a playable
  strip in the README, refreshed daily.
- Multi-repo orchestration: several repos as instruments in one piece,
  panned by project.
- Author voices: each contributor gets a timbre; pair programming becomes
  harmony.
- Era movements: split long histories into movements at releases, with
  tempo following release cadence.
- Diff-aware harmony: test-only commits as percussion, docs as pads.

## Crazy Concepts series

Sibling of Ask My Repos, Commit Archaeologist, CI Healer,
Paper-to-Playable, Agent Swarm Theatre, Agent Arena, Agent Factory,
Decision Memory and Repo Pet — real working demos, honest limits,
built in public under GeltraxGT.

MIT licence.

"""Generative poster SVG (deterministic string, no I/O).

Standalone 1200x630 SVG: dark background, repo title, real stats
subtitle, one circle per note (x = time, y = pitch, radius proportional
to velocity, fill = language colour), merge notes ringed with a white
stroke, and a legend of the languages present. Legend swatches are
rectangles so the circle count always equals the note count.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

WIDTH = 1200
HEIGHT = 630
_BACKGROUND = "#101418"
_TEXT = "#e8eaed"
_MUTED = "#9aa0a6"
_GRID = "#232a31"
_FALLBACK = "#8a8f98"

# Fixed language -> colour palette (readable on the dark background).
LANGUAGE_COLORS = {
    "Python": "#4b8bbe",
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "Dart": "#00b4ab",
    "Go": "#00add8",
    "HTML": "#e34c26",
    "CSS": "#a074c4",
    "Swift": "#f05138",
    "C#": "#3fb950",
    "C++": "#f34b7d",
    "C": "#a8b9cc",
    "Java": "#d19a4a",
    "Kotlin": "#a97bff",
    "Rust": "#dea584",
    "Ruby": "#e05252",
    "Shell": "#89e051",
    "Markdown": "#6cb6ff",
    "JSON": "#cbcb41",
    "YAML": "#e57373",
    "SVG": "#ffb13b",
    "PHP": "#8892bf",
    "Vue": "#42b883",
    "Svelte": "#ff3e00",
    "SQL": "#e38c00",
    "TOML": "#b07d4f",
    "XML": "#ff8a65",
    "Lua": "#6a7fd7",
    "Perl": "#4fc3f7",
    "PowerShell": "#5391fe",
    "Unknown": _FALLBACK,
}

# Plot area.
_LEFT = 70
_RIGHT = WIDTH - 50
_TOP = 150
_BOTTOM = HEIGHT - 120


def _fmt(value):
    return "%.2f" % float(value)


def _date_part(value):
    return str(value)[:10] if value else ""


def poster_svg(composition):
    """Return the poster for *composition* as an SVG string."""
    events = composition.get("events") or []
    generated = composition.get("generated_from") or {}
    repo = str(composition.get("repo") or composition.get("title") or "")
    commits = generated.get("commits", len(events))
    merges = generated.get("merges", 0)
    first = _date_part(generated.get("first_commit"))
    last = _date_part(generated.get("last_commit"))

    subtitle = "%s commits · %s merges" % (commits, merges)
    if first and last:
        subtitle += " · %s → %s" % (first, last)

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" '
        'width="%d" height="%d" role="img">' % (WIDTH, HEIGHT, WIDTH, HEIGHT),
        "<title>%s — commit composition</title>" % escape(repo),
        '<rect x="0" y="0" width="%d" height="%d" fill="%s"/>'
        % (WIDTH, HEIGHT, _BACKGROUND),
        '<text x="%d" y="72" font-family="sans-serif" font-size="44" '
        'font-weight="bold" fill="%s">%s</text>'
        % (_LEFT, _TEXT, escape(repo)),
        '<text x="%d" y="108" font-family="sans-serif" font-size="20" '
        'fill="%s">%s</text>' % (_LEFT, _MUTED, escape(subtitle)),
    ]

    # Horizontal grid lines across the plot area.
    for step in range(5):
        y = _TOP + (_BOTTOM - _TOP) * step / 4.0
        parts.append(
            '<line x1="%d" y1="%s" x2="%d" y2="%s" stroke="%s" '
            'stroke-width="1"/>' % (_LEFT, _fmt(y), _RIGHT, _fmt(y), _GRID)
        )

    notes = [
        (event, pitch) for event in events for pitch in (event.get("midi") or [])
    ]
    if notes:
        total_beats = float(composition.get("total_beats") or 0.0)
        if total_beats <= 0:
            total_beats = max(
                float(event["t_beats"]) + float(event["dur_beats"])
                for event in events
            )
        pitches = [pitch for _event, pitch in notes]
        low = min(pitches) - 4
        high = max(pitches) + 4
        if high == low:
            high = low + 1
        for event, pitch in notes:
            x = _LEFT + (_RIGHT - _LEFT) * float(event["t_beats"]) / total_beats
            y = _BOTTOM - (_BOTTOM - _TOP) * (pitch - low) / (high - low)
            radius = float(event["velocity"]) * 0.09
            colour = LANGUAGE_COLORS.get(event.get("language"), _FALLBACK)
            if event.get("kind") == "merge":
                ring = ' stroke="#ffffff" stroke-width="3"'
            else:
                ring = ""
            parts.append(
                '<circle cx="%s" cy="%s" r="%s" fill="%s" fill-opacity="0.88"%s/>'
                % (_fmt(x), _fmt(y), _fmt(radius), colour, ring)
            )
        if first and last:
            parts.append(
                '<text x="%d" y="%d" font-family="sans-serif" font-size="14" '
                'fill="%s">%s</text>' % (_LEFT, _BOTTOM + 26, _MUTED, escape(first))
            )
            parts.append(
                '<text x="%d" y="%d" font-family="sans-serif" font-size="14" '
                'text-anchor="end" fill="%s">%s</text>'
                % (_RIGHT, _BOTTOM + 26, _MUTED, escape(last))
            )
    else:
        parts.append(
            '<text x="%d" y="%d" font-family="sans-serif" font-size="20" '
            'text-anchor="middle" fill="%s">No commits</text>'
            % (WIDTH // 2, (_TOP + _BOTTOM) // 2, _MUTED)
        )

    # Legend: languages present, most frequent first, rectangle swatches.
    languages = generated.get("languages") or {}
    if not languages:
        counts = {}
        for event in events:
            language = event.get("language") or "Unknown"
            counts[language] = counts.get(language, 0) + 1
        languages = counts
    ordered = sorted(languages.items(), key=lambda item: (-item[1], item[0]))
    legend_x = _LEFT
    legend_y = HEIGHT - 58
    for language, count in ordered:
        label = "%s (%s)" % (language, count)
        width = 26 + len(label) * 8
        if legend_x + width > _RIGHT and legend_x > _LEFT:
            legend_x = _LEFT
            legend_y += 26
        colour = LANGUAGE_COLORS.get(language, _FALLBACK)
        parts.append(
            '<rect x="%d" y="%d" width="14" height="14" rx="3" fill="%s"/>'
            % (legend_x, legend_y - 12, colour)
        )
        parts.append(
            '<text x="%d" y="%d" font-family="sans-serif" font-size="14" '
            'fill="%s">%s</text>'
            % (legend_x + 20, legend_y, _TEXT, escape(label))
        )
        legend_x += width + 18

    parts.append(
        '<text x="%d" y="%d" font-family="sans-serif" font-size="14" '
        'text-anchor="end" fill="%s">Data sonification — every note is a '
        "real commit.</text>" % (_RIGHT, HEIGHT - 24, _MUTED)
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"

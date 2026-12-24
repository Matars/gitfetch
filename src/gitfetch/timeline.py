"""
The git history drawn sideways, for --graph-timeline.
"""

import subprocess

from .terminal import ANSI_PATTERN, RESET

RESET_CODES = (RESET, '\033[m')


def git_timeline() -> list:
    """Return the current repository's commit graph as lines, newest right."""
    text = subprocess.check_output(
        ['git', '--no-pager', 'log', '--color=always',
         '--graph', '--all', '--pretty=format:""']
    ).decode().replace('"', '')

    # The graph is turned by 90 degrees, and so are its lines
    text = text.translate(str.maketrans('\\/|', '/\\-'))

    rows = [_split_colors(line) for line in text.splitlines()]
    width = max((len(row) for row in rows), default=0)
    padded = [row + [(' ', '')] * (width - len(row)) for row in rows]

    return [_join_colors([row[column] for row in padded])
            for column in reversed(range(width))]


def keep_end(line: str, width: int) -> str:
    """Shorten a colored line by removing its start, and align it right."""
    characters = _split_colors(line)[-width:] if width > 0 else []
    return " " * (width - len(characters)) + _join_colors(characters)


def _split_colors(line: str) -> list:
    """Split a line into (character, color code) pairs."""
    characters = []
    color = ''
    position = 0
    for match in ANSI_PATTERN.finditer(line):
        characters += [(char, color) for char in line[position:match.start()]]
        color = '' if match.group() in RESET_CODES else match.group()
        position = match.end()
    return characters + [(char, color) for char in line[position:]]


def _join_colors(characters: list) -> str:
    """Join (character, color code) pairs, writing each color once."""
    line = ''
    current = ''
    for char, color in characters:
        if color != current:
            line += color or RESET
            current = color
        line += char
    return line + RESET if current else line

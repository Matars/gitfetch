"""
The git history drawn sideways, for --graph-timeline.
"""

import re
import subprocess

from .terminal import ANSI_PATTERN, RESET


def git_timeline() -> str:
    """Return the commit graph of the current repository, oldest left."""
    text = subprocess.check_output(
        ['git', '--no-pager', 'log', '--color=always',
         '--graph', '--all', '--pretty=format:""']
    ).decode().replace('"', '')

    # The graph is turned by 90 degrees, and so are its lines
    text = text.translate(str.maketrans('\\/|', '/\\-'))

    rows = [_split_colors(line) for line in text.splitlines()]
    width = max((len(row) for row in rows), default=0)
    padded = [row + [(' ', '')] * (width - len(row)) for row in rows]

    return '\n'.join(
        _join_colors([row[column] for row in padded])
        for column in reversed(range(width))
    )


def keep_end(line: str, max_width: int) -> str:
    """Shorten a colored line to max_width by removing its start."""
    pattern = r"(\x1b\[[0-9;]*m)(.*?)(?=(\x1b\[[0-9;]*m)|$)"
    segments = [(m[0], m[1])
                for m in re.findall(pattern, line, flags=re.DOTALL)]

    if sum(len(text) for _, text in segments) <= max_width:
        return line.rjust(max_width)

    result = []
    remaining = max_width
    for color, text in reversed(segments):
        if remaining <= 0:
            break
        text = text[-remaining:]
        result.append(color + text)
        remaining -= len(text)
    return ''.join(reversed(result)) + RESET


def _split_colors(line: str) -> list:
    """Split a line into (character, color code) pairs."""
    characters = []
    color = ''
    position = 0
    for match in ANSI_PATTERN.finditer(line):
        characters += [(char, color) for char in line[position:match.start()]]
        color = '' if match.group() == RESET else match.group()
        position = match.end()
    return characters + [(char, color) for char in line[position:]]


def _join_colors(characters: list) -> str:
    """Join (character, color code) pairs, writing each color once."""
    line = ''
    current = ''
    for char, color in characters:
        if color != current:
            line += color
            current = color
        line += char
    return line + RESET if current else line

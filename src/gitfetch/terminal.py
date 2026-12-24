"""
Helpers for writing styled text to a terminal.
"""

import re
import unicodedata
from typing import Dict

RESET = '\033[0m'
ANSI_PATTERN = re.compile(r'\033\[[0-9;]*m')


def hex_to_ansi(hex_color: str, background: bool = False) -> str:
    """Convert a #RRGGBB color to an ANSI escape code."""
    red, green, blue = bytes.fromhex(hex_color.lstrip('#'))
    layer = 48 if background else 38
    return f'\033[{layer};2;{red};{green};{blue}m'


def display_width(text: str) -> int:
    """Return how many terminal columns the text takes up."""
    width = 0
    for char in ANSI_PATTERN.sub('', text):
        if unicodedata.combining(char):
            continue
        # Ambiguous characters count as narrow, as in western fonts
        width += 2 if unicodedata.east_asian_width(char) in 'FW' else 1
    return width


def max_display_width(lines: list) -> int:
    """Return the width of the widest line."""
    return max((display_width(line) for line in lines), default=0)


def truncate_text(text: str, max_width: int) -> str:
    """Shorten the text to max_width columns, ending in an ellipsis."""
    if display_width(text) <= max_width:
        return text

    ellipsis = '…'
    truncated = ''
    for char in text:
        if display_width(truncated + char + ellipsis) > max_width:
            break
        truncated += char
    return truncated + ellipsis


def clip(line: str, width: int) -> str:
    """Cut off a line that may contain colors at width columns."""
    if display_width(line) <= width:
        return line

    result = ''
    # Even parts are text and odd parts are color codes
    for index, part in enumerate(re.split(f'({ANSI_PATTERN.pattern})', line)):
        if index % 2:
            result += part
            continue
        room = width - display_width(result)
        if display_width(part) > room:
            result += truncate_text(part, room) if room > 0 else ''
            break
        result += part
    return result + RESET if ANSI_PATTERN.search(result) else result


class Palette:
    """Applies the configured colors, or none if color is disabled."""

    def __init__(self, ansi_colors: Dict[str, str], enabled: bool):
        """
        Initialize the palette.

        Args:
            ansi_colors: Color names mapped to ANSI codes
            enabled: Whether to color text at all
        """
        self.ansi_colors = ansi_colors
        self.enabled = enabled

    def apply(self, text: str, color: str) -> str:
        """Return the text in the named color."""
        code = self.ansi_colors.get(color)
        if not text or not code or not self.enabled:
            return text
        return f"{code}{text}{self.ansi_colors['reset']}"

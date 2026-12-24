"""
Helpers for writing styled text to a terminal.
"""


def hex_to_ansi(hex_color: str, background: bool = False) -> str:
    """Convert hex color to ANSI escape code."""
    if not hex_color.startswith('#'):
        return hex_color  # Already ANSI or invalid
    hex_color = hex_color.lstrip('#')
    if len(hex_color) != 6:
        return hex_color
    try:
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        if background:
            return f'\033[48;2;{r};{g};{b}m'
        else:
            return f'\033[38;2;{r};{g};{b}m'
    except ValueError:
        return hex_color

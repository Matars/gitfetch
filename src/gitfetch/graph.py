"""
The contribution graph.
"""

from datetime import date
from typing import Any, Dict, List, Optional

from .terminal import RESET, Palette, hex_to_ansi

MARGIN = "    "
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class ContributionGraph:
    """Renders contribution weeks as a grid of colored blocks."""

    def __init__(self, palette: Palette, level_colors: Dict[str, str],
                 box: str, show_date: bool = True, height: int = 7):
        """
        Initialize the graph.

        Args:
            palette: Colors for text
            level_colors: Hex colors for the contribution levels '0' to '4'
            box: Character that stands for one day
            show_date: Whether to show month labels
            height: Number of weekdays to show
        """
        self.palette = palette
        self.level_colors = level_colors
        self.box = box
        self.show_date = show_date
        self.height = min(7, max(1, height))

    def render(self, weeks: List[Dict[str, Any]], width: int,
               spaced: bool = True) -> list:
        """
        Render as many of the most recent weeks as fit.

        Args:
            weeks: Contribution weeks, oldest first
            width: Available width in columns
            spaced: Whether to leave gaps between the blocks

        Returns:
            Lines of the graph
        """
        if not weeks:
            message = self.palette.apply("No contribution data yet", 'muted')
            return [f"{MARGIN}{message}", ""]

        weeks = weeks[-self._max_weeks(width):]
        lines = []

        if self.show_date:
            month_line = self._month_line(weeks)
            if month_line.strip():
                lines.append(month_line)

        for weekday in range(self.height):
            blocks = []
            for week in weeks:
                days = week.get('contributionDays', [])
                day = days[weekday] if weekday < len(days) else {}
                blocks.append(
                    self._block(day.get('contributionCount', 0), spaced))
            lines.append(f"{MARGIN}{''.join(blocks)}")

        return lines

    @staticmethod
    def _max_weeks(width: int) -> int:
        """Return how many weeks fit, each being 2 columns wide."""
        return min(52, max(13, (width - len(MARGIN)) // 2))

    def _block(self, count: int, spaced: bool) -> str:
        """Return the block for one day, which is 2 columns wide."""
        if not self.palette.enabled:
            return f"{self.box} "

        color = self.level_colors[_level(count)]
        if spaced:
            return f"{hex_to_ansi(color)}{self.box}{RESET} "
        # Two colored spaces join up with the neighboring blocks
        return f"{hex_to_ansi(color, background=True)}  {RESET}"

    @staticmethod
    def _month_line(weeks: List[Dict[str, Any]]) -> str:
        """Return month names, each above the first week of the month."""
        line = ""
        previous = None
        for index, week in enumerate(weeks):
            month = _month(week)
            if index == 0 and month:
                line = MONTHS[month - 1]
            elif month and previous and month != previous:
                name = MONTHS[month - 1]
                line += " " * max(1, (index + 1) * 2 - len(line) - len(name))
                line += name
            previous = month
        return f"{MARGIN}{line}"


def _level(count: int) -> str:
    """Return the contribution level, from '0' to '4'."""
    for level, limit in enumerate([1, 3, 7, 13]):
        if count < limit:
            return str(level)
    return '4'


def _month(week: Dict[str, Any]) -> Optional[int]:
    """Return the month a week starts in, or None if it has no valid date."""
    days = week.get('contributionDays') or [{}]
    try:
        return date.fromisoformat(days[0].get('date') or '').month
    except ValueError:
        return None

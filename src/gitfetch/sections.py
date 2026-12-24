"""
The text sections around the contribution graph.

Every section is a list of lines, which is empty if there is nothing to show.
"""

from typing import Any, Dict, List

from .stats import calculate_streaks, total_contributions
from .terminal import (ANSI_PATTERN, Palette, display_width,
                       max_display_width, truncate_text)

BAR_WIDTH = 24

# Contributions needed for a milestone, with its icon, color and label
MILESTONES = [
    (10000, "💎", 'magenta', '10k+'),
    (5000, "👑", 'yellow', '5k+'),
    (1000, "🎖️", 'cyan', '1k+'),
    (100, "🏆", 'yellow', '100+'),
]


class Sections:
    """Formats user data and statistics as sections."""

    def __init__(self, palette: Palette):
        """
        Initialize the sections.

        Args:
            palette: Colors for text
        """
        self.palette = palette

    def headline(self, user_data: Dict[str, Any],
                 stats: Dict[str, Any]) -> str:
        """Return the name and the number of contributions."""
        apply = self.palette.apply
        name = user_data.get('name') or user_data.get('login', 'unknown')
        total = total_contributions(stats.get('contribution_graph', []))
        return (f"{apply(name, 'header')} - {apply(f'{total:,}', 'orange')} "
                f"{apply('contributions this year', 'header')}")

    def account(self, user_data: Dict[str, Any],
                stats: Dict[str, Any]) -> list:
        """Return the headline and the profile details."""
        headline = self.headline(user_data, stats)
        lines = [headline, self._underline(_plain_length(headline))]

        stars = stats.get('total_stars')
        details = {
            'Bio': (user_data.get('bio') or '').strip().replace(
                '\n', ' ')[:80],
            'Company': user_data.get('company'),
            'Website': user_data.get('blog'),
            'Stars': None if stars is None else f"{stars} ⭐",
        }
        for label, value in details.items():
            if value:
                lines.append(f"{self._label(label)} {value}")
        return lines

    def languages(self, stats: Dict[str, Any],
                  width: int = 80) -> list:
        """Return the five most used languages, with bars that fit."""
        languages = stats.get('languages', {})
        if not languages:
            return []

        # Next to the bar are the label, 2 spaces and the percentage
        bar_width = max(0, min(BAR_WIDTH, width - 12 - 2 - 6))
        lines = self._header("Top Languages")
        top = sorted(languages.items(), key=lambda item: item[1],
                     reverse=True)[:5]
        for name, percentage in top:
            if name.lower() == 'jupyter notebook':
                name = 'Jupyter'
            lines.append(f"{self._label(name)} {self._bar(percentage, bar_width)} "
                         f"{percentage:5.1f}%")
        return lines

    def pull_requests(self, stats: Dict[str, Any],
                      max_items: int = 3) -> list:
        """Return the open pull requests that involve the user."""
        data = stats.get('pull_requests') or {}
        return self._dashboard("Pull Requests", {
            'Awaiting Review': data.get('awaiting_review'),
            'Your Open PRs': data.get('open'),
            'Mentions': data.get('mentions'),
        }, max_items)

    def issues(self, stats: Dict[str, Any], max_items: int = 3) -> list:
        """Return the open issues that involve the user."""
        data = stats.get('issues') or {}
        return self._dashboard("Issues", {
            'Assigned': data.get('assigned'),
            'Created (open)': data.get('created'),
            'Mentions': data.get('mentions'),
        }, max_items)

    def achievements(self, weeks: List[Dict[str, Any]]) -> list:
        """Return streaks and the contribution milestone."""
        current, longest = calculate_streaks(weeks)
        total = total_contributions(weeks)

        entries = []
        if current:
            entries.append(("🔥", 'red', 'Current Streak', _days(current)))
        if longest:
            entries.append(("⭐", 'yellow', 'Best Streak', _days(longest)))
        for minimum, icon, color, value in MILESTONES:
            if total >= minimum:
                entries.append((icon, color, 'Contributions', value))
                break
        if not entries:
            return []

        labels = [f"{self.palette.apply(icon, color)} {label}"
                  for icon, color, label, _ in entries]
        width = max_display_width(labels)
        lines = self._header("Achievements")
        for label, entry in zip(labels, entries):
            padding = " " * (width - display_width(label))
            lines.append(f"{label}{padding}  {entry[-1]}")
        return lines

    def _dashboard(self, title: str, groups: Dict[str, Any],
                   max_items: int) -> list:
        """Return a section with a total and some items per group."""
        lines = self._header(title)
        width = max(len(label) for label in groups) + 2
        for label, data in groups.items():
            data = data or {}
            heading = self.palette.apply(f"{label + ':':<{width}}", 'header')
            lines.append(f"{heading} {data.get('total_count', 0)}")

            items = data.get('items', [])[:max_items]
            if not items and max_items:
                lines.append("  • None")
            for item in items:
                line = f"  • {truncate_text(item.get('title', ''), 24)}"
                if item.get('repo'):
                    line += f" ({truncate_text(item['repo'], 16)})"
                lines.append(line)
        return lines

    def _header(self, title: str) -> list:
        """Return an underlined section title."""
        return [self.palette.apply(title.upper(), 'header'),
                self._underline(len(title))]

    def _underline(self, width: int) -> str:
        return self.palette.apply("─" * width, 'muted')

    def _label(self, text: str) -> str:
        """Return a label padded so that the values line up."""
        return self.palette.apply(f"{text + ':':<12}", 'bold')

    def _bar(self, percentage: float, width: int) -> str:
        """Return a progress bar."""
        share = max(0.0, min(percentage, 100.0)) / 100
        filled = int(round(share * width))
        return (self.palette.apply("▰" * filled, 'green')
                + "▱" * (width - filled))


def side_by_side(left: list, right: list, gap: str,
                 left_width: int = 0) -> list:
    """
    Join two blocks of lines.

    Args:
        left: Lines of the left block
        right: Lines of the right block
        gap: Text between the blocks
        left_width: Minimum width of the left block
    """
    left_width = max(left_width, max_display_width(left))
    lines = []
    for i in range(max(len(left), len(right))):
        left_line = left[i] if i < len(left) else ""
        right_line = right[i] if i < len(right) else ""
        padding = " " * (left_width - display_width(left_line))
        lines.append(f"{left_line}{padding}{gap}{right_line}")
    return lines


def _days(count: int) -> str:
    return f"{count} day{'' if count == 1 else 's'}"


def _plain_length(text: str) -> int:
    return len(ANSI_PATTERN.sub('', text))

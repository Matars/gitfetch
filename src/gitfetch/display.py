"""
Display formatter for git provider statistics in neofetch style
"""

import shutil
import sys
from typing import Any, Dict, Optional

from .config import ConfigManager
from .graph import MARGIN, ContributionGraph
from .sections import Sections, side_by_side
from .terminal import RESET, Palette, max_display_width
from .timeline import git_timeline, keep_end

# Languages are only shown on terminals at least this wide
LANGUAGES_MIN_WIDTH = 120


class DisplayFormatter:
    """
    Displays git provider stats in the largest layout that fits.

    - full: graph, pull requests and issues next to all other sections
    - compact: graph next to the headline and achievements
    - minimal: graph only
    """

    def __init__(self, config_manager: ConfigManager,
                 custom_box: Optional[str] = None,
                 show_date: Optional[bool] = None,
                 graph_only: bool = False,
                 show_achievements: bool = True,
                 show_languages: bool = True,
                 show_issues: bool = True,
                 show_pr: bool = True,
                 show_account: bool = True,
                 show_grid: bool = True,
                 custom_width: Optional[int] = None,
                 custom_height: Optional[int] = None,
                 graph_timeline: bool = False):
        """
        Initialize the display formatter.

        Args:
            config_manager: Source of colors and defaults
            custom_box: Character for one day, or None to use the config
            show_date: Whether to show months, or None to use the config
            graph_only: Always use the minimal layout
            show_achievements: Whether to show achievements
            show_languages: Whether to show languages
            show_issues: Whether to show issues
            show_pr: Whether to show pull requests
            show_account: Whether to show account information
            show_grid: Whether to show the contribution graph
            custom_width: Width of the graph in columns
            custom_height: Number of weekdays in the graph
            graph_timeline: Show the git history instead of the graph
        """
        terminal_size = shutil.get_terminal_size()
        self.terminal_width = terminal_size.columns
        # Reserve some lines for prompt/shell status
        self.available_height = max(10, terminal_size.lines - 2)

        self.graph_only = graph_only
        self.show_achievements = show_achievements
        self.show_languages = show_languages
        self.show_issues = show_issues
        self.show_pr = show_pr
        self.show_account = show_account
        self.show_grid = show_grid
        self.custom_width = custom_width
        self.custom_height = custom_height
        self.graph_timeline = graph_timeline

        if show_date is None:
            show_date = config_manager.get_show_date()
        palette = Palette(config_manager.get_ansi_colors(),
                          enabled=sys.stdout.isatty())
        self.sections = Sections(palette)
        self.graph = ContributionGraph(
            palette,
            config_manager.get_colors(),
            box=custom_box or config_manager.get_custom_box() or "■",
            show_date=show_date,
            height=7 if custom_height is None else custom_height,
        )

    def display(self, username: str, user_data: Dict[str, Any],
                stats: Dict[str, Any], spaced=True) -> None:
        """
        Display git provider statistics in neofetch style.

        Args:
            username: Git provider username
            user_data: User profile data
            stats: User statistics data
            spaced: Spaced layout
        """
        layout = self._determine_layout(user_data, stats)

        if layout == 'minimal':
            lines = self._minimal_lines(stats, spaced)
        elif layout == 'compact':
            lines = self._compact_lines(user_data, stats, spaced)
        else:
            lines = self._full_lines(user_data, stats, spaced)

        for line in lines:
            print(line)
        print()  # Empty line at the end

    # Choosing a layout

    def _determine_layout(self, user_data: Dict[str, Any],
                          stats: Dict[str, Any]) -> str:
        """Return the largest layout that fits the terminal."""
        if self.graph_only:
            return 'minimal'
        if self._fits(self._full_size(user_data, stats)):
            return 'full'
        if self._fits(self._compact_size(user_data, stats)):
            return 'compact'
        return 'minimal'

    def _fits(self, size: tuple) -> bool:
        width, height = size
        return (width <= self.terminal_width
                and height <= self.available_height)

    def _full_size(self, user_data: Dict[str, Any],
                   stats: Dict[str, Any]) -> tuple:
        """
        Return the width and height of the full layout.

        Pull requests and issues do not count towards the height, so they
        can make the output scroll.
        """
        left = []
        if self.show_grid:
            left = self._graph_lines(stats, self._full_graph_width())
        right = self._full_sidebar(user_data, stats)
        return (max_display_width(left) + 2 + max_display_width(right),
                max(len(left), len(right)))

    def _compact_size(self, user_data: Dict[str, Any],
                      stats: Dict[str, Any]) -> tuple:
        """Return the width and height of the compact layout."""
        width = height = 0
        if self.show_grid:
            width = (self._compact_graph_width() if self.custom_width is None
                     else self.custom_width)
            height = 7 if self.custom_height is None else self.custom_height
        right = self._compact_sidebar(user_data, stats)
        return (width + 2 + max_display_width(right),
                max(height, len(right)))

    def _full_graph_width(self) -> int:
        if self.custom_width is not None:
            return self.custom_width
        return max(50, (self.terminal_width - 10) * 3 // 4)

    def _compact_graph_width(self) -> int:
        return max(40, (self.terminal_width - 40) * 3 // 4)

    # Rendering the layouts

    def _minimal_lines(self, stats: Dict[str, Any], spaced: bool) -> list:
        """Return the graph on its own."""
        if self.graph_timeline:
            return self._timeline_lines()
        if not self.show_grid:
            return []
        return self._graph_lines(stats, self.terminal_width - 4, spaced)

    def _compact_lines(self, user_data: Dict[str, Any],
                       stats: Dict[str, Any], spaced: bool) -> list:
        """Return the graph next to the compact sidebar."""
        right = self._compact_sidebar(user_data, stats)
        if self.graph_timeline and not right:
            # There is only room for the timeline without a sidebar
            return self._timeline_lines()

        width = self._compact_graph_width()
        left = []
        if self.show_grid:
            left = self._graph_lines(stats, width, spaced)
        if not right:
            return left
        return side_by_side(left, right, gap="  ", left_width=width)

    def _full_lines(self, user_data: Dict[str, Any],
                    stats: Dict[str, Any], spaced: bool) -> list:
        """Return the graph and dashboard next to the full sidebar."""
        right = self._full_sidebar(user_data, stats)
        if self.graph_timeline:
            return self._timeline_with_sidebar(right)

        width = self._full_graph_width()
        left = []
        if self.show_grid:
            left = self._graph_lines(stats, width, spaced)
            dashboard = self._dashboard_lines(stats, width)
            if dashboard:
                left += ["", *dashboard]
        if not right:
            return left
        return side_by_side(left, right, gap="  ")

    def _graph_lines(self, stats: Dict[str, Any], width: int,
                     spaced: bool = True) -> list:
        if self.custom_width is not None:
            width = self.custom_width
        return self.graph.render(
            stats.get('contribution_graph', []), width, spaced)

    def _dashboard_lines(self, stats: Dict[str, Any], width: int) -> list:
        """Return pull requests and issues, or nothing if they don't fit."""
        columns = []
        if self.show_pr:
            columns.append(self.sections.pull_requests(stats))
        if self.show_issues:
            columns.append(self.sections.issues(stats))
        if not columns:
            return []

        lines = columns[0]
        if len(columns) == 2:
            lines = side_by_side(*columns, gap="   ")
            columns_width = max_display_width(lines)
            if columns_width > width:
                return []
            if len(MARGIN) + columns_width > width:
                lines = [*columns[0], "", *columns[1]]
        return [f"{MARGIN}{line}".rstrip() for line in lines]

    def _timeline_lines(self) -> list:
        try:
            return git_timeline().split("\n")
        except Exception as e:
            return [f"Error displaying timeline: {e}"]

    def _timeline_with_sidebar(self, right: list) -> list:
        """Return the end of the timeline next to the sidebar."""
        left = self._timeline_lines()
        if not right:
            return left
        width = self.terminal_width - max_display_width(right) - 80
        return ["", *(f"{keep_end(line, width)} {RESET} {info}"
                      for line, info in zip(left, right))]

    # Sidebars

    def _full_sidebar(self, user_data: Dict[str, Any],
                      stats: Dict[str, Any]) -> list:
        """Return account information, languages and achievements."""
        lines = []
        if self.show_account:
            lines += self.sections.account(user_data, stats)
        if self.show_languages and self.terminal_width >= LANGUAGES_MIN_WIDTH:
            languages = self.sections.languages(stats)
            if languages:
                lines += ["", *languages]
        achievements = self._achievements(stats)
        if achievements:
            lines += ["", *achievements]
        return lines

    def _compact_sidebar(self, user_data: Dict[str, Any],
                         stats: Dict[str, Any]) -> list:
        """Return the headline and achievements."""
        lines = []
        if self.show_account:
            lines.append(self.sections.headline(user_data, stats))
        achievements = self._achievements(stats)
        if lines and achievements:
            lines.append("")
        return lines + achievements

    def _achievements(self, stats: Dict[str, Any]) -> list:
        if not self.show_achievements:
            return []
        weeks = stats.get('contribution_graph', [])
        return self.sections.achievements(weeks[-52:])

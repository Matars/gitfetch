"""
Display formatter for git provider statistics in neofetch style
"""

import shutil
import sys
from itertools import combinations
from typing import Any, Dict, List, Optional

from .config import ConfigManager
from .graph import ContributionGraph
from .sections import Sections, side_by_side
from .terminal import Palette, clip, max_display_width
from .timeline import git_timeline, keep_end

Block = List[str]

# Sections from most to least important. The last ones are dropped first
# when the window is too short.
IMPORTANCE = ['account', 'achievements', 'pull_requests', 'issues',
              'languages']
# The order in which sections flow below the graph
FLOW_ORDER = ['account', 'achievements', 'languages', 'pull_requests',
              'issues']
SIDEBAR_ORDER = ['account', 'languages', 'achievements']
DASHBOARD_ORDER = ['pull_requests', 'issues']

MAX_ITEMS = 3  # Pull requests and issues listed per group
MARGIN = 4
MARGIN_MIN_WIDTH = 80  # Narrower windows have no margin
GRAPH_WIDTH = 52 * 2
MIN_GRAPH_WIDTH = 40 * 2  # Next to the full sidebar
MIN_COMPACT_GRAPH_WIDTH = 20 * 2  # Next to the compact sidebar
TEXT_WIDTH = 48  # Longer lines, such as the bio, are cut off


class DisplayFormatter:
    """
    Arranges the graph and the sections to fit a window.

    There are three arrangements:
    - wide: a sidebar next to the graph, pull requests and issues
    - flow: the graph on top, with the sections in rows below it
    - compact: a small sidebar next to the graph, for short windows

    If nothing fits, fewer pull requests and issues are listed. After that
    the least important sections are dropped.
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
                 graph_timeline: bool = False,
                 spaced: bool = True):
        """
        Initialize the display formatter.

        Args:
            config_manager: Source of colors and defaults
            custom_box: Character for one day, or None to use the config
            show_date: Whether to show months, or None to use the config
            graph_only: Show nothing but the graph
            show_achievements: Whether to show achievements
            show_languages: Whether to show languages
            show_issues: Whether to show issues
            show_pr: Whether to show pull requests
            show_account: Whether to show account information
            show_grid: Whether to show the contribution graph
            custom_width: Width of the graph in columns
            custom_height: Number of weekdays in the graph
            graph_timeline: Show the git history instead of the graph
            spaced: Whether to leave gaps between the days in the graph
        """
        shown = {
            'account': show_account,
            'achievements': show_achievements,
            'pull_requests': show_pr,
            'issues': show_issues,
            'languages': show_languages,
        }
        self.section_names = [
            name for name in IMPORTANCE if shown[name] and not graph_only]
        self.show_grid = show_grid
        self.custom_width = custom_width
        self.spaced = spaced
        self.timeline = self._load_timeline() if graph_timeline else None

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

    def display(self, user_data: Dict[str, Any],
                stats: Dict[str, Any]) -> None:
        """
        Print git provider statistics in neofetch style.

        Args:
            user_data: User profile data
            stats: User statistics data
        """
        size = shutil.get_terminal_size()
        # Reserve some lines for prompt/shell status
        height = max(10, size.lines - 2)
        for line in self.render(user_data, stats, size.columns, height):
            print(line)
        print()  # Empty line at the end

    def render(self, user_data: Dict[str, Any], stats: Dict[str, Any],
               width: int, height: int) -> Block:
        """
        Arrange as much as possible in a window.

        Args:
            user_data: User profile data
            stats: User statistics data
            width: Width of the window in columns
            height: Height of the window in lines

        Returns:
            Lines that fit the window
        """
        arrangements = [self._wide, self._flow, self._compact]
        lines: Optional[Block] = []

        for count in range(len(self.section_names), -1, -1):
            names = self.section_names[:count]
            has_items = any(name in names for name in DASHBOARD_ORDER)
            for items in range(MAX_ITEMS if has_items else 0, -1, -1):
                for arrange in arrangements:
                    lines = arrange(user_data, stats, names, items, width)
                    if lines is not None and len(lines) <= height:
                        return [clip(line, width) for line in lines]

        # Not even the graph fits
        lines = self._flow(user_data, stats, [], 0, width)
        return [clip(line, width) for line in lines[:height]]

    # Arrangements return None if they are not possible at this width

    def _wide(self, user_data: Dict[str, Any], stats: Dict[str, Any],
              names: List[str], items: int, width: int) -> Optional[Block]:
        """Put a sidebar next to the graph, pull requests and issues."""
        if not self.show_grid:
            return None

        # Leave room for a complete graph before widening the sidebar
        text_width = max(TEXT_WIDTH, width - MARGIN - GRAPH_WIDTH - 2)
        sidebar = _stack([
            self._section(name, user_data, stats, items, text_width)
            for name in SIDEBAR_ORDER if name in names])
        if not sidebar:
            return None

        graph_width = self._graph_width(
            width - MARGIN - 2 - max_display_width(sidebar))
        if self.custom_width is None and graph_width < MIN_GRAPH_WIDTH:
            return None

        dashboard: Block = []
        for name in DASHBOARD_ORDER:
            if name in names:
                section = self._section(
                    name, user_data, stats, items, text_width)
                dashboard = (side_by_side(dashboard, section, "   ")
                             if dashboard else section)

        left = _indent(
            _stack([self._graph(stats, graph_width), dashboard]), MARGIN)
        if max_display_width(left) + 2 + max_display_width(sidebar) > width:
            return None
        return side_by_side(left, sidebar, "  ")

    def _flow(self, user_data: Dict[str, Any], stats: Dict[str, Any],
              names: List[str], items: int, width: int) -> Block:
        """Put the graph on top and the sections in rows below it."""
        margin = MARGIN if width >= MARGIN_MIN_WIDTH else 0
        width -= margin

        blocks = [
            self._section(name, user_data, stats, items,
                          min(width, TEXT_WIDTH))
            for name in FLOW_ORDER if name in names]
        rows = _shortest_rows([block for block in blocks if block], width)
        if self.show_grid:
            rows.insert(0, self._graph(stats, self._graph_width(width)))
        return _indent(_stack(rows), margin)

    def _compact(self, user_data: Dict[str, Any], stats: Dict[str, Any],
                 names: List[str], items: int,
                 width: int) -> Optional[Block]:
        """Put the headline and achievements next to the graph."""
        if not self.show_grid or not set(names) <= {'account', 'achievements'}:
            return None

        sidebar = _stack([
            [self.sections.headline(user_data, stats)]
            if name == 'account' else
            self._section(name, user_data, stats, items, TEXT_WIDTH)
            for name in names])
        if not sidebar:
            return None

        sidebar_width = max_display_width(sidebar)
        graph_width = self._graph_width(width - MARGIN - 2 - sidebar_width)
        if graph_width < MIN_COMPACT_GRAPH_WIDTH:
            return None
        graph = _indent(self._graph(stats, graph_width), MARGIN)
        return side_by_side(graph, sidebar, "  ")

    # Contents

    def _section(self, name: str, user_data: Dict[str, Any],
                 stats: Dict[str, Any], items: int, width: int) -> Block:
        """Return a section, with its lines cut off at the width."""
        if name == 'account':
            lines = self.sections.account(user_data, stats)
        elif name == 'achievements':
            weeks = stats.get('contribution_graph') or []
            lines = self.sections.achievements(weeks[-52:])
        elif name == 'languages':
            lines = self.sections.languages(stats, width)
        elif name == 'pull_requests':
            lines = self.sections.pull_requests(stats, items)
        else:
            lines = self.sections.issues(stats, items)
        return [clip(line, width) for line in lines]

    def _graph_width(self, available: int) -> int:
        width = GRAPH_WIDTH if self.custom_width is None else self.custom_width
        return max(0, min(width, available))

    def _graph(self, stats: Dict[str, Any], width: int) -> Block:
        """Return the contribution graph, or the timeline in its place."""
        if self.timeline is not None:
            return [keep_end(line, width) for line in self.timeline]
        return self.graph.render(
            stats.get('contribution_graph') or [], width, self.spaced)

    @staticmethod
    def _load_timeline() -> Block:
        try:
            return git_timeline()
        except Exception as e:
            return [f"Error displaying timeline: {e}"]


def _stack(blocks: List[Block]) -> Block:
    """Put blocks below each other, separated by an empty line."""
    lines: Block = []
    for block in blocks:
        if lines and block:
            lines.append("")
        lines += block
    return lines


def _indent(lines: Block, margin: int) -> Block:
    return [" " * margin + line if line else line for line in lines]


def _shortest_rows(blocks: List[Block], width: int) -> List[Block]:
    """
    Divide the blocks into rows that take up the fewest lines.

    The order of the blocks is kept. Since a wider window allows every
    division that a narrower one does, widening never adds lines.
    """
    gap = "   "
    widths = [max_display_width(block) for block in blocks]
    best = None
    best_height = 0

    for breaks in range(len(blocks)):
        for cuts in combinations(range(1, len(blocks)), breaks):
            edges = [0, *cuts, len(blocks)]
            rows = [range(*edge) for edge in zip(edges, edges[1:])]
            if any(sum(widths[i] for i in row) + len(gap) * (len(row) - 1)
                   > width for row in rows if len(row) > 1):
                continue
            height = sum(1 + max(len(blocks[i]) for i in row) for row in rows)
            if best is None or height < best_height:
                best, best_height = rows, height

    result = []
    for row in best or []:
        lines = blocks[row[0]]
        for i in row[1:]:
            lines = side_by_side(lines, blocks[i], gap)
        result.append(lines)
    return result

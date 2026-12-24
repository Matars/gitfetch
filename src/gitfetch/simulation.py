"""
Contribution graphs drawn from text and shapes, for --text and --shape.

A grid has 7 rows, one per weekday, holding contribution levels from 0 to 4.
"""

from typing import Any, Dict, List

from .text_patterns import CHAR_PATTERNS

LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ '

Grid = List[List[int]]


def text_to_grid(text: str) -> Grid:
    """Convert text to a grid, with an empty column after each letter."""
    grid: Grid = [[] for _ in range(7)]
    for char in text.upper():
        if char not in LETTERS:
            raise ValueError(
                f"Text mode only supports A-Z and space. "
                f"Use --shape for predefined shapes. Got: '{char}'"
            )
        for row, pattern in zip(grid, CHAR_PATTERNS[char]):
            row.extend([*pattern, 0])
    return grid


def shapes_to_grid(names: List[str]) -> Grid:
    """Convert shape names to a grid, with an empty column in between."""
    grid: Grid = [[] for _ in range(7)]
    for name in names:
        key = name.lower()
        if key not in CHAR_PATTERNS:
            available = [k for k in CHAR_PATTERNS if k not in LETTERS]
            raise ValueError(
                f"Shape '{name}' not found. Available shapes: "
                f"{', '.join(available)}"
            )
        for row, pattern in zip(grid, CHAR_PATTERNS[key]):
            if row:
                row.append(0)
            row.extend(pattern)
    return grid


def grid_to_weeks(grid: Grid) -> List[Dict[str, Any]]:
    """Convert a grid to contribution weeks, one per column."""
    return [
        {'contributionDays': [{'contributionCount': level} for level in column]}
        for column in zip(*grid)
    ]
